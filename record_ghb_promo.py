#!/usr/bin/env python3
"""Golden Hour Bid — Low-Memory Chapter-by-Chapter Executive Promo Video Producer (720p HD).

Designed for constrained-RAM hosts:
  - Synthesizes crisp Neural TTS voiceovers via edge-tts (cached on disk).
  - Runs each chapter (`ch01`..`ch05`) in its own isolated subprocess (`--chapter ch0X`):
      1. Captures real live UI screenshots via headless Chromium against an isolated demo DB.
      2. Stamps Golden Hour Bid lower-third callouts + chapter slates using Cinzel & Inter fonts.
      3. Closes browser & runs gc.collect() BEFORE encoding with FFmpeg (`-preset veryfast -threads 2`).
      4. Exits subprocess so the OS reclaims 100% of RAM between chapters.
  - Stitches all 5 chapter MP4s via stream copy (`ffmpeg -f concat -safe 0 -i concat_list.txt -c copy`).

Usage:
  ./venv/bin/python golden_hour_bid/record_ghb_promo.py
"""

from __future__ import annotations

import argparse
import asyncio
import gc
import hashlib
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import edge_tts
import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont
from playwright.sync_api import Page, sync_playwright

GHB_DIR = Path(__file__).resolve().parent
OUT_DIR = GHB_DIR / "video_output"
CHAPTERS_DIR = OUT_DIR / "chapters"
WORK_DIR = Path(
    "/home/visgadv/.gemini/antigravity/brain/8005d1f5-fb79-430d-9472-d95e91ee57f9/scratch/ghb_promo_work"
)
DEMO_DB = WORK_DIR / "ghb_promo_demo.db"
DEMO_ASSETS = WORK_DIR / "ghb_promo_assets"
PORT = 8598
BASE_URL = f"http://127.0.0.1:{PORT}"
VOICE = "en-US-AndrewMultilingualNeural"

THEME_DIR = GHB_DIR / "static" / "golden-hour-intel-theme"
WALLPAPER_PATH = THEME_DIR / "art" / "golden-hour-bid-promenade.jpeg"
VISK_PATH = THEME_DIR / "art" / "visk_default.png"
FONT_DISPLAY = THEME_DIR / "fonts" / "Cinzel-Bold.ttf"
FONT_UI = THEME_DIR / "fonts" / "Inter-Regular.ttf"
FONT_UI_BOLD = THEME_DIR / "fonts" / "Inter-SemiBold.ttf"

CHAPTERS: list[dict[str, str]] = [
    {
        "id": "ch01",
        "num": "GOLDEN HOUR BID",
        "title": "Win Federal Contracts Before the RFP Drops",
        "subtitle": "Sovereign GovCon Capture, RFP Shredding & Proposal Command Center",
        "narration": (
            "Federal contractors spend fifty to ninety thousand dollars a year stitching together clunky databases, "
            "pricing spreadsheets, and disconnected AI tools. "
            "Meet Golden Hour Bid — the sovereign GovCon capture and proposal command center "
            "built to win federal contracts before the RFP drops."
        ),
    },
    {
        "id": "ch02",
        "num": "01 · CAPTURE & PTW",
        "title": "Live Radar, PWin & GSA CALC+ Pricing",
        "subtitle": "SAM.gov & USASpending Sync  ·  Wrap-Rate BOE  ·  Base + 4 Option Years",
        "narration": (
            "Sync live SAM dot gov solicitations and U S A Spending expiring recompetes in seconds. "
            "Score Bid or No-Bid with an eight-factor P-Win engine, model Fringe, Overhead, and G-and-A wrap rates "
            "across Base and Option Years, benchmark hourly rates against live G S A CALC-Plus federal ceilings, "
            "and export a boardroom-ready Capture Gate Brief PDF."
        ),
    },
    {
        "id": "ch03",
        "num": "02 · COMPLIANCE",
        "title": "Deterministic RFP Shredder & CO Q&A",
        "subtitle": "PDF, Word .docx & Vision OCR  ·  Exact Page/FAR Citations  ·  Amendment Diff",
        "narration": (
            "Drop any PDF, Word document, or scanned RFP into the Deterministic Shredder. "
            "Extract Section C, L, and M requirements with exact page and FAR clause citations, "
            "auto-generate formal Contracting Officer Q-and-A submittals in Word, "
            "and diff Amendment changes in seconds."
        ),
    },
    {
        "id": "ch04",
        "num": "03 · TEAMING & PROPOSALS",
        "title": "FAR 52.219-14 Teaming & Shipley Red-Team",
        "subtitle": "1-Click .docx NDA & Teaming Agreements  ·  1-Page Capability Statement PDF",
        "narration": (
            "Verify FAR fifty-two-two-nineteen-fourteen fifty-percent workshare rules and generate editable Word "
            "Mutual NDAs and Teaming Agreements in one click. "
            "Then draft compliance-linked proposals and Sources Sought responses, export an agency-tailored "
            "One-Page Capability Statement PDF, and run a Shipley Red-Team Section M critique inside Proposal Studio."
        ),
    },
    {
        "id": "ch05",
        "num": "04 · SOVEREIGN TRUST",
        "title": "Start Your 14-Day Isolated Trial Today",
        "subtitle": "Zero-Training AI Guarantee  ·  SHA-256 Audit Chain  ·  $1,495/mo for 5 Seats",
        "narration": (
            "Every workspace is strictly isolated with role-based access control, "
            "a tamper-evident SHA-256 audit chain, and a Zero-Training AI Guarantee. "
            "Replace fifty thousand dollars in fragmented legacy tools starting at fourteen ninety-five a month — "
            "or launch your isolated fourteen-day free trial right now."
        ),
    },
]


def chapter_mp4_path(ch: dict[str, str]) -> Path:
    slug = re.sub(r"[^a-z0-9]+", "_", ch["title"].lower()).strip("_")[:42]
    return CHAPTERS_DIR / f"{ch['id']}_{slug}.mp4"


def voiceover_mp3_path(ch: dict[str, str]) -> Path:
    digest = hashlib.sha256(f"{VOICE}|{ch['narration']}".encode("utf-8")).hexdigest()[:8]
    return WORK_DIR / f"{ch['id']}_{digest}.mp3"


def _load_font(path: Path, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    if path.exists():
        try:
            return ImageFont.truetype(str(path), size)
        except Exception:
            pass
    for fallback in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        if Path(fallback).exists():
            return ImageFont.truetype(fallback, size)
    return ImageFont.load_default()


def _probe_audio_duration(mp3_path: Path) -> float:
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    res = subprocess.run(
        [ffmpeg, "-i", str(mp3_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", res.stderr)
    if not m:
        return 12.0
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


async def synthesize_voiceover(ch: dict[str, str]) -> tuple[Path, float]:
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    mp3 = voiceover_mp3_path(ch)
    if not mp3.exists() or mp3.stat().st_size < 4096:
        last_err: Exception | None = None
        for attempt, voice_name in enumerate((VOICE, VOICE, "en-US-GuyNeural", "en-US-ChristopherNeural"), start=1):
            try:
                comm = edge_tts.Communicate(ch["narration"], voice=voice_name, rate="+4%")
                await comm.save(str(mp3))
                if mp3.exists() and mp3.stat().st_size >= 4096:
                    last_err = None
                    break
            except Exception as exc:
                last_err = exc
                await asyncio.sleep(1.5 * attempt)
        if last_err is not None:
            raise last_err
    return mp3, _probe_audio_duration(mp3)


def render_title_card(ch: dict[str, str], out_png: Path, width: int, height: int, *, is_cta: bool = False) -> None:
    """Render an executive Golden Hour Bid slate over the Capitol & Visk promenade artwork."""
    sx = width / 1920.0
    sy = height / 1080.0
    if WALLPAPER_PATH.exists():
        with Image.open(WALLPAPER_PATH) as raw_bg:
            bg = raw_bg.convert("RGB")
            bw, bh = bg.size
            scale = max(width / bw, height / bh)
            bg = bg.resize((int(bw * scale), int(bh * scale)), Image.Resampling.LANCZOS)
            left = (bg.width - width) // 2
            top = (bg.height - height) // 2
            bg = bg.crop((left, top, left + width, top + height))
            bg = bg.filter(ImageFilter.GaussianBlur(radius=max(1, int(3 * sx))))
            bg = ImageEnhance.Brightness(bg).enhance(0.42)
    else:
        bg = Image.new("RGB", (width, height), (11, 10, 26))

    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    card_box = (int(140 * sx), int(205 * sy), width - int(140 * sx), height - int(205 * sy))
    od.rounded_rectangle(
        card_box,
        radius=int(26 * sx),
        fill=(15, 13, 34, 226),
        outline=(233, 185, 73, 240),
        width=max(2, int(4 * sx)),
    )
    od.rounded_rectangle(
        (int(195 * sx), int(252 * sy), int(460 * sx), int(260 * sy)),
        radius=max(2, int(4 * sx)),
        fill=(242, 193, 78, 255),
    )

    canvas = Image.alpha_composite(bg.convert("RGBA"), overlay)
    bg.close()
    overlay.close()

    # Stamp circular Visk portrait emblem on top-right of slate
    if VISK_PATH.exists():
        try:
            with Image.open(VISK_PATH) as raw_v:
                sz = int(165 * sx)
                v = raw_v.convert("RGBA").resize((sz, sz), Image.Resampling.LANCZOS)
                mask = Image.new("L", (sz, sz), 0)
                ImageDraw.Draw(mask).ellipse((0, 0, sz - 1, sz - 1), fill=255)
                ring = Image.new("RGBA", (sz + 10, sz + 10), (0, 0, 0, 0))
                ImageDraw.Draw(ring).ellipse((0, 0, sz + 9, sz + 9), fill=(233, 185, 73, 255))
                ring.paste(v, (5, 5), mask)
                canvas.alpha_composite(ring, (width - int(205 * sx) - sz, int(245 * sy)))
        except Exception:
            pass

    draw = ImageDraw.Draw(canvas)
    f_eyebrow = _load_font(FONT_UI_BOLD, max(16, int(30 * sx)))
    f_title = _load_font(FONT_DISPLAY, max(30, int(54 * sx)))
    f_sub = _load_font(FONT_UI, max(16, int(27 * sx)))
    f_footer = _load_font(FONT_UI_BOLD, max(14, int(21 * sx)))

    draw.text((int(195 * sx), int(290 * sy)), ch["num"], font=f_eyebrow, fill=(246, 200, 95, 255))

    # Word-wrap title cleanly to avoid touching right Visk emblem
    max_title_w = width - int(590 * sx)
    words = ch["title"].split()
    lines: list[str] = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip()
        if draw.textbbox((0, 0), cand, font=f_title)[2] <= max_title_w or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)

    ty = int(365 * sy)
    for ln in lines[:2]:
        draw.text((int(195 * sx), ty), ln, font=f_title, fill=(255, 251, 240, 255))
        ty += int(72 * sy)

    draw.text((int(195 * sx), ty + int(22 * sy)), ch["subtitle"], font=f_sub, fill=(214, 209, 232, 255))

    draw.line(
        (int(195 * sx), height - int(288 * sy), width - int(195 * sx), height - int(288 * sy)),
        fill=(233, 185, 73, 145),
        width=max(1, int(2 * sx)),
    )
    footer_txt = (
        "CAPTURE GROWTH $1,495/MO (5 SEATS)  •  ENTERPRISE $2,995/MO (25 SEATS)  •  14-DAY FREE TRIAL"
        if is_cta
        else "GOLDEN HOUR BID  •  SOVEREIGN FEDERAL GOVCON CAPTURE & PROPOSAL INTELLIGENCE"
    )
    draw.text((int(195 * sx), height - int(265 * sy)), footer_txt, font=f_footer, fill=(233, 185, 73, 255))

    rgb = canvas.convert("RGB")
    canvas.close()
    rgb.save(out_png)
    rgb.close()


def add_lower_third_badge(img_path: Path, kicker: str, caption_text: str) -> None:
    """Stamp a sleek Golden Hour Bid lower-third callout bar onto a captured screenshot."""
    with Image.open(img_path) as raw:
        im = raw.convert("RGBA")
    W, H = im.size
    sx = W / 1920.0
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    f_cap = _load_font(FONT_UI_BOLD, max(16, int(24 * sx)))

    label = f"{kicker}  ·  {caption_text}"
    bbox = od.textbbox((0, 0), label, font=f_cap)
    tw = bbox[2] - bbox[0]
    box_w = min(W - int(76 * sx), tw + int(64 * sx))
    x0, y0 = int(38 * sx), H - int(80 * sx)
    x1, y1 = x0 + box_w, H - int(24 * sx)

    od.rounded_rectangle(
        (x0, y0, x1, y1),
        radius=max(8, int(14 * sx)),
        fill=(14, 12, 32, 232),
        outline=(233, 185, 73, 235),
        width=max(1, int(2 * sx)),
    )
    od.rounded_rectangle(
        (x0 + int(10 * sx), y0 + int(12 * sx), x0 + int(16 * sx), y1 - int(12 * sx)),
        radius=max(2, int(3 * sx)),
        fill=(242, 193, 78, 255),
    )
    od.text((x0 + int(30 * sx), y0 + int(14 * sx)), label, font=f_cap, fill=(255, 251, 240, 255))

    out = Image.alpha_composite(im, overlay).convert("RGB")
    im.close()
    overlay.close()
    out.save(img_path)
    out.close()


def _wait_streamlit_idle(page: Page, expected_text: str = "", settle_sec: float = 2.6) -> None:
    try:
        page.wait_for_selector('[data-testid="stAppViewContainer"]', timeout=45000)
    except Exception:
        pass
    if expected_text:
        try:
            page.get_by_text(expected_text, exact=False).first.wait_for(timeout=45000)
        except Exception:
            pass
    # Wait up to 30s for Streamlit running-man / Stop button to finish
    for _ in range(60):
        running = page.locator('[data-testid="stStatusWidget"]').count()
        stop_btn = page.get_by_role("button", name="Stop").count()
        if running == 0 and stop_btn == 0:
            break
        time.sleep(0.5)
    # Wait for any Streamlit skeleton loaders to clear
    for _ in range(16):
        skels = page.locator('[data-testid="stSkeleton"]').count()
        if skels == 0:
            break
        time.sleep(0.4)
    time.sleep(settle_sec)


def _scroll_main(page: Page, y: int) -> None:
    page.evaluate(
        f"""() => {{
            const el = document.querySelector('section.main') || document.querySelector('[data-testid="stMain"]') || window;
            if (el === window) {{ window.scrollTo(0, {y}); }} else {{ el.scrollTop = {y}; }}
        }}"""
    )
    time.sleep(0.6)


def _snap(page: Page, out_path: Path, kicker: str, caption: str) -> Path:
    page.screenshot(path=str(out_path), full_page=False)
    add_lower_third_badge(out_path, kicker, caption)
    return out_path


def seed_promo_db() -> None:
    """Create a fresh isolated SQLite DB seeded with rich GovCon capture, BOE, RFP, and teaming data."""
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    DEMO_ASSETS.mkdir(parents=True, exist_ok=True)
    if DEMO_DB.exists():
        DEMO_DB.unlink()

    env_bak = os.environ.copy()
    os.environ["GHB_DB_PATH"] = str(DEMO_DB)
    os.environ["GHB_ASSETS_DIR"] = str(DEMO_ASSETS)
    os.environ["GHB_ALLOW_DEMO_MODE"] = "true"
    sys.path.insert(0, str(GHB_DIR))

    from core import db, rfp_shredder

    db.init_db("default")
    opps = db.load_opportunities_df("default")
    if not opps.empty:
        opp_id = int(opps.iloc[0]["id"])
        # Pre-shred a realistic RFP so Compliance Matrix & CO Q&A look immediately rich
        sample_rfp = next(iter(rfp_shredder.SAMPLE_RFPS.values()))
        shred_res = rfp_shredder.shred_rfp_text(sample_rfp)
        if not shred_res["matrix_df"].empty:
            mdf = shred_res["matrix_df"].copy()
            # Mark varied color-team statuses for a rich readiness donut chart
            statuses = ["Compliant", "Red Team", "Pink Team", "Drafting", "Compliant", "Red Team"]
            for i in range(len(mdf)):
                mdf.at[i, "status"] = statuses[i % len(statuses)]
            db.replace_compliance_items(opp_id, mdf, workspace_id="default")

    os.environ.clear()
    os.environ.update(env_bak)


def start_demo_server(*, gated: bool = False) -> subprocess.Popen:
    env = os.environ.copy()
    env["GHB_DB_PATH"] = str(DEMO_DB)
    env["GHB_ASSETS_DIR"] = str(DEMO_ASSETS)
    env["GHB_ALLOW_DEMO_MODE"] = "true"
    env.pop("GHB_ENV", None)
    env.pop("RAILWAY_ENVIRONMENT", None)
    if gated:
        env["GHB_WORKSPACE_KEYS"] = "default:PromoGateKey#2026"
    else:
        env.pop("GHB_WORKSPACE_KEYS", None)
        env.pop("GHB_ACCESS_KEY", None)

    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            str(GHB_DIR / "streamlit_app.py"),
            f"--server.port={PORT}",
            "--server.address=127.0.0.1",
            "--server.headless=true",
            "--browser.gatherUsageStats=false",
        ],
        cwd=str(GHB_DIR),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    import requests

    for _ in range(60):
        try:
            if requests.get(f"{BASE_URL}/_stcore/health", timeout=1.5).status_code == 200:
                return proc
        except Exception:
            pass
        time.sleep(0.4)
    raise RuntimeError("Timed out starting Golden Hour Bid Streamlit server for promo capture.")


def capture_single_chapter_scenes(cid: str, width: int, height: int) -> list[Path]:
    scenes_dir = WORK_DIR / f"scenes_{cid}_{width}x{height}"
    if scenes_dir.exists():
        shutil.rmtree(scenes_dir)
    scenes_dir.mkdir(parents=True, exist_ok=True)
    scenes: list[Path] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=[
                "--disable-dev-shm-usage",
                "--no-sandbox",
                "--disable-gpu",
                "--disable-extensions",
                "--disable-background-networking",
                "--renderer-process-limit=1",
                "--js-flags=--max-old-space-size=192",
            ],
        )
        try:
            ctx = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1)
            page = ctx.new_page()

            if cid == "ch01":
                page.goto(BASE_URL, wait_until="domcontentloaded", timeout=60000)
                _wait_streamlit_idle(page, expected_text="Win Federal Contracts", settle_sec=2.8)
                _scroll_main(page, 0)
                scenes.append(_snap(page, scenes_dir / "01_storefront_hero.png", "GOLDEN HOUR BID", "Executive GovCon Storefront · Capitol Promenade & Self-Serve 14-Day Trial"))
                _scroll_main(page, 640)
                time.sleep(0.8)
                scenes.append(_snap(page, scenes_dir / "02_storefront_pricing.png", "GOLDEN HOUR BID", "6 Sovereign Modules · Transparent $1,495/mo & $2,995/mo Plans (No Lock-In)"))
                demo_btn = page.get_by_role("button", name="Open Interactive Read-Only Demo Sandbox")
                if demo_btn.count() > 0:
                    demo_btn.first.click()
                    _wait_streamlit_idle(page, expected_text="Golden Hour Radar", settle_sec=2.8)
                    _scroll_main(page, 0)
                    scenes.append(_snap(page, scenes_dir / "03_radar_overview.png", "GOLDEN HOUR RADAR", "Visk on Watch · Live Capture Pipeline, Urgency Badges & Deadline Sync"))

            elif cid == "ch02":
                page.goto(f"{BASE_URL}/radar", wait_until="domcontentloaded", timeout=60000)
                _wait_streamlit_idle(page, expected_text="Golden Hour Radar", settle_sec=2.8)
                _scroll_main(page, 300)
                scenes.append(_snap(page, scenes_dir / "01_radar_table.png", "GOLDEN HOUR RADAR", "SAM.gov & USASpending Early Capture · 48h/24h .ics Calendar Exports"))

                page.goto(f"{BASE_URL}/bid_intel", wait_until="domcontentloaded", timeout=60000)
                _wait_streamlit_idle(page, expected_text="Bid / No-Bid", settle_sec=2.8)
                _scroll_main(page, 200)
                scenes.append(_snap(page, scenes_dir / "02_pwin_scorecard.png", "BID / NO-BID", "8-Factor Weighted PWin Scorecard & 1-Click Executive Capture Gate Brief PDF"))

                ptw_btn = page.get_by_role("button", name=re.compile("Price-to-Win", re.I))
                if ptw_btn.count() > 0:
                    ptw_btn.first.click()
                    _wait_streamlit_idle(page, expected_text="Indirect wrap rate", settle_sec=2.6)
                    _scroll_main(page, 240)
                    scenes.append(_snap(page, scenes_dir / "03_ptw_wrap.png", "PRICE-TO-WIN BOE", "Fringe/OH/G&A Wrap Rates · Base + 4 Option Years · Live GSA CALC+ Benchmark"))
                    _scroll_main(page, 980)
                    time.sleep(0.8)
                    scenes.append(_snap(page, scenes_dir / "04_calc_schedule.png", "GSA CALC+ & COST VOLUME", "Multi-Year Escalation Schedule + Live Federal GSA MAS Ceiling Lookup"))

            elif cid == "ch03":
                page.goto(f"{BASE_URL}/shredder", wait_until="domcontentloaded", timeout=60000)
                _wait_streamlit_idle(page, expected_text="Solicitation ingestion", settle_sec=3.0)
                _scroll_main(page, 180)
                scenes.append(_snap(page, scenes_dir / "01_shredder_ingest.png", "RFP SHREDDER", "PDF, Word .docx & Scanned-PDF Vision OCR Ingestion with Safety Guardrails"))
                _scroll_main(page, 720)
                time.sleep(1.2)
                scenes.append(_snap(page, scenes_dir / "02_compliance_matrix.png", "COMPLIANCE MATRIX", "Deterministic Section C/L/M Requirements, Exact Page Citations & FAR Flags"))
                _scroll_main(page, 1380)
                time.sleep(1.0)
                scenes.append(_snap(page, scenes_dir / "03_co_qa_builder.png", "CO Q&A & AMENDMENT DIFF", "Auto-Generated Contracting Officer Q&A (.docx) & Solicitation Amendment Diff"))

            elif cid == "ch04":
                page.goto(f"{BASE_URL}/teaming", wait_until="domcontentloaded", timeout=60000)
                _wait_streamlit_idle(page, expected_text="Teaming & Set-Aside", settle_sec=2.8)
                _scroll_main(page, 220)
                scenes.append(_snap(page, scenes_dir / "01_teaming_far.png", "TEAMING & SET-ASIDES", "8(a)/SDVOSB/HUBZone/WOSB Gap Match · FAR 52.219-14 & 1-Click .docx NDA/TA"))

                page.goto(f"{BASE_URL}/studio", wait_until="domcontentloaded", timeout=60000)
                _wait_streamlit_idle(page, expected_text="Proposal Studio", settle_sec=2.8)
                _scroll_main(page, 220)
                scenes.append(_snap(page, scenes_dir / "02_proposal_studio.png", "PROPOSAL STUDIO", "Sources Sought / RFI & Volume Drafting · 1-Page Tailored Capability Statement PDF"))
                _scroll_main(page, 820)
                time.sleep(0.8)
                scenes.append(_snap(page, scenes_dir / "03_red_team.png", "SHIPLEY RED-TEAM AI", "Section M Evaluator Critique, CPARS Proof Links & Watermarked .docx/PDF Vault"))

            elif cid == "ch05":
                page.goto(f"{BASE_URL}/profile", wait_until="domcontentloaded", timeout=60000)
                _wait_streamlit_idle(page, expected_text="Company Profile", settle_sec=2.8)
                _scroll_main(page, 980)
                time.sleep(0.8)
                scenes.append(_snap(page, scenes_dir / "01_billing_rbac.png", "ENTERPRISE SAAS & RBAC", "Stripe Billing, Seat Limits, 4-Role RBAC & SHA-256 Hash-Chained Audit Vault"))

                light_lbl = page.locator('[data-testid="stSidebar"] label:has-text("Light mode")')
                if light_lbl.count() > 0:
                    light_lbl.first.click()
                    _wait_streamlit_idle(page, expected_text="Company Profile", settle_sec=2.4)
                    _scroll_main(page, 0)
                    scenes.append(_snap(page, scenes_dir / "02_light_mode.png", "DARK & LIGHT THEMES", "Instant Executive Light Mode · Zero-Training AI Guarantee & Data Sovereignty"))

                cta_png = scenes_dir / "03_cta_card.png"
                render_title_card(
                    {
                        "num": "LAUNCH YOUR ISOLATED WORKSPACE TODAY",
                        "title": "Golden Hour Bid",
                        "subtitle": "Start your 14-day free trial (3 seats, 10 starter bids, no credit card required).",
                    },
                    cta_png,
                    width,
                    height,
                    is_cta=True,
                )
                scenes.append(cta_png)

            ctx.close()
        finally:
            browser.close()

    gc.collect()
    return scenes


def encode_single_chapter(ch: dict[str, str], width: int, height: int) -> Path:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    CHAPTERS_DIR.mkdir(parents=True, exist_ok=True)
    WORK_DIR.mkdir(parents=True, exist_ok=True)

    out_mp4 = chapter_mp4_path(ch)
    if out_mp4.exists() and out_mp4.stat().st_size > 80_000:
        print(f"  [SKIP] {ch['id']} exists: {out_mp4.name} ({out_mp4.stat().st_size / (1024 * 1024):.2f} MB)", flush=True)
        return out_mp4

    cid = ch["id"]
    print(f"\n=== Rendering {cid}: {ch['title']} ({width}x{height}) ===", flush=True)

    mp3_path, audio_dur = asyncio.run(synthesize_voiceover(ch))
    scenes = capture_single_chapter_scenes(cid, width, height)

    card_png = WORK_DIR / f"{cid}_card_{width}x{height}.png"
    render_title_card(ch, card_png, width, height)
    gc.collect()

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    all_slides = [card_png] + scenes
    title_sec = 2.0
    total_ch_dur = audio_dur + 0.55
    remaining_dur = max(3.0, total_ch_dur - title_sec)
    per_scene_dur = remaining_dur / max(len(scenes), 1)
    durations = [title_sec] + [per_scene_dur] * len(scenes)

    seg_paths: list[Path] = []
    for s_idx, (spng, sdur) in enumerate(zip(all_slides, durations)):
        seg_mp4 = WORK_DIR / f"{cid}_seg_{s_idx:02d}.mp4"
        subprocess.run(
            [
                ffmpeg, "-y", "-loop", "1", "-i", str(spng),
                "-t", f"{sdur:.3f}",
                "-vf", f"scale={width}:{height},fps=30,format=yuv420p",
                "-c:v", "libx264", "-preset", "veryfast", "-threads", "1",
                "-crf", "20", "-tune", "stillimage", "-an",
                str(seg_mp4),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        seg_paths.append(seg_mp4)

    ch_list = WORK_DIR / f"{cid}_segs.txt"
    ch_list.write_text("\n".join(f"file '{p.resolve()}'" for p in seg_paths) + "\n", encoding="utf-8")

    silent_mp4 = WORK_DIR / f"{cid}_silent.mp4"
    subprocess.run(
        [ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(ch_list), "-c", "copy", str(silent_mp4)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    subprocess.run(
        [
            ffmpeg, "-y",
            "-i", str(silent_mp4),
            "-i", str(mp3_path),
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2",
            "-shortest", "-movflags", "+faststart",
            str(out_mp4),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    # Clean temp chapter segments immediately
    for p in seg_paths + [silent_mp4]:
        if p.exists():
            p.unlink()
    gc.collect()
    print(f"  [DONE] {out_mp4} ({out_mp4.stat().st_size / (1024 * 1024):.2f} MB, ~{total_ch_dur:.1f}s)", flush=True)
    return out_mp4


def stitch_all() -> Path:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    clips = [chapter_mp4_path(ch) for ch in CHAPTERS]
    missing = [c.name for c in clips if not c.exists()]
    if missing:
        raise FileNotFoundError(f"Missing chapter clips: {missing}")

    concat_file = OUT_DIR / "concat_list.txt"
    concat_file.write_text("\n".join(f"file '{c.resolve()}'" for c in clips) + "\n", encoding="utf-8")
    final_mp4 = OUT_DIR / "golden_hour_bid_promo.mp4"

    subprocess.run(
        [
            ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file),
            "-c", "copy", "-movflags", "+faststart",
            str(final_mp4),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    print(f"\n=== FINAL PROMO VIDEO READY ===", flush=True)
    for c in clips:
        print(f"  Chapter: {c} ({c.stat().st_size / (1024 * 1024):.2f} MB)", flush=True)
    print(f"  FINAL:   {final_mp4} ({final_mp4.stat().st_size / (1024 * 1024):.2f} MB)", flush=True)
    return final_mp4


def main() -> int:
    parser = argparse.ArgumentParser(description="Golden Hour Bid Promo Video Producer")
    parser.add_argument("--voiceovers", action="store_true", help="Synthesize and cache all 5 voiceover MP3s only")
    parser.add_argument("--chapter", default="", help="Render one specific chapter (ch01..ch05)")
    parser.add_argument("--stitch", action="store_true", help="Stitch existing chapter clips")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    args = parser.parse_args()

    if args.voiceovers:
        async def _synth_all() -> None:
            for ch in CHAPTERS:
                mp3, dur = await synthesize_voiceover(ch)
                print(f"  [TTS] {ch['id']} -> {mp3.name} ({dur:.1f}s)", flush=True)

        asyncio.run(_synth_all())
        return 0

    if args.stitch:
        stitch_all()
        return 0

    if args.chapter:
        target = next((c for c in CHAPTERS if c["id"] == args.chapter), None)
        if target is None:
            print(f"Unknown chapter '{args.chapter}'", file=sys.stderr)
            return 1
        encode_single_chapter(target, args.width, args.height)
        return 0

    # Full low-memory orchestrated build:
    # 1. Seed isolated demo DB only if missing
    if not DEMO_DB.exists():
        seed_promo_db()

    # 2. Render each missing chapter one at a time, starting/stopping Streamlit strictly around capture
    for ch in CHAPTERS:
        out_mp4 = chapter_mp4_path(ch)
        if out_mp4.exists() and out_mp4.stat().st_size > 80_000:
            print(f"  [SKIP] {ch['id']} already rendered: {out_mp4.name}", flush=True)
            continue
        srv = start_demo_server(gated=(ch["id"] == "ch01"))
        try:
            subprocess.run(
                [sys.executable, str(__file__), "--chapter", ch["id"], "--width", str(args.width), "--height", str(args.height)],
                check=True,
            )
        finally:
            srv.terminate()
            try:
                srv.wait(timeout=8)
            except subprocess.TimeoutExpired:
                srv.kill()
        time.sleep(1.0)

    # 3. Stream-copy stitch all 5 chapters
    stitch_all()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
