"""Standalone zero-dependency Stripe Webhook HTTP listener for Railway or sidecar deployment.

Run alongside Golden Hour Bid sharing the same /data/golden_hour_bid.db volume (or GHB_DATABASE_URL):
    python billing_webhook.py
"""

from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from core import billing, db


class StripeWebhookHandler(BaseHTTPRequestHandler):
    def _send_json(self, status_code: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/health":
            self._send_json(200, {"status": "ok", "service": "ghb-stripe-webhook"})
            return
        self._send_json(404, {"error": "not_found"})

    def do_POST(self) -> None:
        if self.path != "/webhooks/stripe":
            self._send_json(404, {"error": "not_found"})
            return

        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0 or length > 2 * 1024 * 1024:
            self._send_json(400, {"error": "invalid_payload_size"})
            return

        raw_body = self.rfile.read(length)
        sig_header = self.headers.get("Stripe-Signature", "")
        webhook_secret = billing.get_stripe_config()["webhook_secret"]

        if not billing.verify_stripe_webhook_signature(raw_body, sig_header, webhook_secret):
            self._send_json(400, {"error": "invalid_stripe_signature"})
            return

        try:
            event = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json(400, {"error": "invalid_json"})
            return

        ok, msg = billing.process_stripe_event(event)
        self._send_json(200 if ok else 202, {"status": "processed" if ok else "ignored", "detail": msg})

    def log_message(self, format: str, *args) -> None:
        return


def main() -> None:
    db.init_db("default")
    port = int(os.environ.get("BILLING_WEBHOOK_PORT", os.environ.get("PORT", "8502")))
    server = ThreadingHTTPServer(("0.0.0.0", port), StripeWebhookHandler)
    print(f"Golden Hour Bid Stripe webhook listening on 0.0.0.0:{port}/webhooks/stripe")
    server.serve_forever()


if __name__ == "__main__":
    main()
