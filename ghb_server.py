#!/usr/bin/env python3
"""Single-container Golden Hour Bid gateway for Railway & production deployments.

Binds $PORT (default 8501), serves:
  - GET  /health           (healthcheck + SQLite WAL / Stripe readiness status)
  - POST /webhooks/stripe  (HMAC-SHA256 verified Stripe subscription webhook sharing /data volume)
and reverse-proxies all other HTTP and WebSocket traffic transparently to internal Streamlit
on 127.0.0.1:8502 so Railway runs one service, one persistent /data volume, and one public port.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import subprocess
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import requests
import uvicorn
import websockets
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

from core import billing, db

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("ghb_server")

APP_DIR = Path(__file__).resolve().parent
STREAMLIT_HOST = os.environ.get("GHB_STREAMLIT_HOST", "127.0.0.1")
STREAMLIT_PORT = int(os.environ.get("GHB_STREAMLIT_PORT") or "8502")
HOP_BY_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "host",
    "content-length",
}

_streamlit_proc: subprocess.Popen[Any] | None = None
_http_session: requests.Session | None = None


def public_port() -> int:
    raw = (os.environ.get("PORT") or "8501").strip()
    try:
        return int(raw)
    except ValueError:
        return 8501


def _wait_for_streamlit_ready(timeout_seconds: float = 30.0) -> None:
    deadline = time.monotonic() + timeout_seconds
    health_url = f"http://{STREAMLIT_HOST}:{STREAMLIT_PORT}/_stcore/health"
    while time.monotonic() < deadline:
        try:
            resp = requests.get(health_url, timeout=1.5)
            if resp.status_code == 200:
                logger.info("Internal Streamlit healthy on %s:%s", STREAMLIT_HOST, STREAMLIT_PORT)
                return
        except requests.RequestException:
            pass
        time.sleep(0.35)
    logger.warning("Timed out waiting for internal Streamlit healthcheck; continuing gateway startup.")


@asynccontextmanager
async def lifespan(_app: Starlette):
    global _streamlit_proc, _http_session
    db.init_db("default")
    _http_session = requests.Session()

    if os.environ.get("GHB_GATEWAY_SKIP_STREAMLIT", "").strip().lower() not in {"1", "true", "yes"}:
        cmd = [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            str(APP_DIR / "streamlit_app.py"),
            f"--server.port={STREAMLIT_PORT}",
            f"--server.address={STREAMLIT_HOST}",
            "--server.headless=true",
            "--browser.gatherUsageStats=false",
            "--server.enableCORS=false",
            "--server.enableXsrfProtection=false",
        ]
        logger.info("Launching internal Streamlit on %s:%s", STREAMLIT_HOST, STREAMLIT_PORT)
        _streamlit_proc = subprocess.Popen(cmd, cwd=str(APP_DIR))
        await asyncio.to_thread(_wait_for_streamlit_ready)

    try:
        yield
    finally:
        if _http_session is not None:
            _http_session.close()
            _http_session = None
        if _streamlit_proc is not None and _streamlit_proc.poll() is None:
            _streamlit_proc.terminate()
            try:
                _streamlit_proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                _streamlit_proc.kill()
            _streamlit_proc = None


async def health_endpoint(_request: Request) -> JSONResponse:
    diag = db.get_db_diagnostics()
    return JSONResponse(
        {
            "status": "ok",
            "service": "golden-hour-bid",
            "db_journal_mode": diag.get("journal_mode"),
            "stripe_configured": billing.is_stripe_configured(),
        }
    )


async def stripe_webhook_endpoint(request: Request) -> JSONResponse:
    raw_body = await request.body()
    if not raw_body or len(raw_body) > 2 * 1024 * 1024:
        return JSONResponse({"error": "invalid_payload_size"}, status_code=400)

    sig_header = request.headers.get("stripe-signature") or request.headers.get("Stripe-Signature") or ""
    webhook_secret = billing.get_stripe_config()["webhook_secret"]
    if not billing.verify_stripe_webhook_signature(raw_body, sig_header, webhook_secret):
        return JSONResponse({"error": "invalid_stripe_signature"}, status_code=400)

    try:
        event = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JSONResponse({"error": "invalid_json"}, status_code=400)

    ok, msg = billing.process_stripe_event(event)
    return JSONResponse(
        {"status": "processed" if ok else "ignored", "detail": msg},
        status_code=200 if ok else 202,
    )


def _forward_http_sync(
    method: str,
    target_url: str,
    headers: dict[str, str],
    body: bytes,
) -> tuple[int, bytes, dict[str, str]]:
    sess = _http_session or requests.Session()
    resp = sess.request(
        method=method,
        url=target_url,
        headers=headers,
        data=body if body else None,
        allow_redirects=False,
        timeout=60,
    )
    out_headers = {
        k: v
        for k, v in resp.headers.items()
        if k.lower() not in HOP_BY_HOP and k.lower() != "content-encoding"
    }
    return resp.status_code, resp.content, out_headers


async def proxy_http(request: Request) -> Response:
    path = request.url.path
    query = request.url.query
    target_url = f"http://{STREAMLIT_HOST}:{STREAMLIT_PORT}{path}"
    if query:
        target_url += f"?{query}"

    fwd_headers = {
        k: v
        for k, v in request.headers.items()
        if k.lower() not in HOP_BY_HOP and k.lower() != "accept-encoding"
    }
    fwd_headers["X-Forwarded-For"] = request.client.host if request.client else "127.0.0.1"
    fwd_headers["X-Forwarded-Proto"] = request.headers.get("x-forwarded-proto", request.url.scheme)
    body = await request.body()

    try:
        status_code, content, out_headers = await asyncio.to_thread(
            _forward_http_sync, request.method, target_url, fwd_headers, body
        )
    except requests.RequestException as exc:
        logger.error("Upstream proxy error for %s: %s", path, type(exc).__name__)
        return JSONResponse({"error": "upstream_unavailable"}, status_code=502)

    return Response(content=content, status_code=status_code, headers=out_headers)


async def proxy_websocket(websocket: WebSocket) -> None:
    subprotocols = [
        p.strip()
        for p in (websocket.headers.get("sec-websocket-protocol") or "").split(",")
        if p.strip()
    ]
    await websocket.accept(subprotocol=subprotocols[0] if subprotocols else None)

    path = websocket.url.path
    query = websocket.url.query
    target_ws = f"ws://{STREAMLIT_HOST}:{STREAMLIT_PORT}{path}"
    if query:
        target_ws += f"?{query}"

    extra_headers: dict[str, str] = {}
    for hdr in ("cookie", "origin", "user-agent"):
        val = websocket.headers.get(hdr)
        if val:
            extra_headers[hdr] = val

    try:
        async with websockets.connect(
            target_ws,
            additional_headers=extra_headers,
            subprotocols=subprotocols or None,
            max_size=None,
        ) as upstream:
            async def client_to_upstream() -> None:
                try:
                    while True:
                        msg = await websocket.receive()
                        if msg["type"] == "websocket.disconnect":
                            break
                        if msg.get("bytes") is not None:
                            await upstream.send(msg["bytes"])
                        elif msg.get("text") is not None:
                            await upstream.send(msg["text"])
                except WebSocketDisconnect:
                    pass

            async def upstream_to_client() -> None:
                try:
                    async for data in upstream:
                        if isinstance(data, bytes):
                            await websocket.send_bytes(data)
                        else:
                            await websocket.send_text(data)
                except Exception:
                    pass

            t1 = asyncio.create_task(client_to_upstream())
            t2 = asyncio.create_task(upstream_to_client())
            done, pending = await asyncio.wait({t1, t2}, return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
            for task in done:
                try:
                    task.result()
                except Exception:
                    pass
    except Exception as exc:
        logger.debug("WebSocket proxy closed for %s (%s)", path, type(exc).__name__)
    finally:
        try:
            await websocket.close()
        except Exception:
            pass


def create_app() -> Starlette:
    return Starlette(
        lifespan=lifespan,
        routes=[
            Route("/health", health_endpoint, methods=["GET"]),
            Route("/webhooks/stripe", stripe_webhook_endpoint, methods=["POST"]),
            WebSocketRoute("/{path:path}", proxy_websocket),
            Route("/", proxy_http, methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]),
            Route("/{path:path}", proxy_http, methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]),
        ],
    )


app = create_app()


if __name__ == "__main__":
    uvicorn.run(
        "ghb_server:app",
        host="0.0.0.0",
        port=public_port(),
        log_level="info",
        proxy_headers=True,
        forwarded_allow_ips="*",
    )
