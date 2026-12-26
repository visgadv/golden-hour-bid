"""Workspace-isolated Capture Alert & Deadline Digest Engine (Slack Webhook, SMTP Email, and .eml Draft)."""

from __future__ import annotations

import os
import smtplib
from datetime import date, datetime, timezone
from email.message import EmailMessage
from typing import Any
from urllib.parse import urlparse

import pandas as pd
import requests

from core import db

ALLOWED_SLACK_HOSTS = {"hooks.slack.com", "hooks.gov-slack.com"}


def validate_slack_webhook_url(url: str) -> tuple[bool, str]:
    """Strict SSRF guard: allow only official Slack / GovCloud Slack incoming webhook URLs."""
    parsed = urlparse(url.strip())
    if parsed.scheme != "https":
        return False, "Slack webhook URL must use https://."
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_SLACK_HOSTS:
        return False, "Only official Slack incoming webhooks (hooks.slack.com or hooks.gov-slack.com) are allowed."
    if not parsed.path.startswith("/services/"):
        return False, "Slack webhook path must begin with /services/."
    if parsed.username or parsed.password:
        return False, "Webhook URL must not contain embedded credentials."
    return True, ""


def get_alert_channel_status() -> dict[str, bool]:
    """Check whether outbound Slack webhook or SMTP email delivery is configured via env vars."""
    return {
        "slack": bool(os.environ.get("SLACK_WEBHOOK_URL", "").strip()),
        "smtp": bool(
            os.environ.get("SMTP_HOST", "").strip()
            and os.environ.get("SMTP_USER", "").strip()
            and os.environ.get("SMTP_PASS", "").strip()
        ),
    }


def build_workspace_alert_digest(workspace_id: str) -> dict[str, Any]:
    """Scan only the active workspace's pipeline for closing deadlines, Golden Hour windows, and bridge risks."""
    company = db.get_company_profile(workspace_id)
    opps_df = db.load_opportunities_df(workspace_id)

    urgent_7d: list[dict[str, Any]] = []
    closing_14d: list[dict[str, Any]] = []
    golden_hour_hot: list[dict[str, Any]] = []
    bridge_risks: list[dict[str, Any]] = []

    if not opps_df.empty:
        for _, r in opps_df.iterrows():
            rec = r.to_dict()
            days = int(rec.get("golden_hour_days_left") or 999)
            if days <= 7:
                urgent_7d.append(rec)
            elif days <= 14:
                closing_14d.append(rec)

            if str(rec.get("notice_type")) in {"Sources Sought", "RFI", "Pre-Solicitation"} and days <= 21:
                golden_hour_hot.append(rec)

            ceil_val = float(rec.get("incumbent_ceiling") or 0.0)
            ob_val = float(rec.get("incumbent_obligated") or 0.0)
            if ceil_val > 0 and (ob_val / ceil_val * 100.0) >= 88.0:
                rec["burn_pct"] = round(ob_val / ceil_val * 100.0, 1)
                bridge_risks.append(rec)

    lines = [
        f"GOLDEN HOUR BID — CAPTURE ALERT DIGEST ({date.today().isoformat()})",
        f"Workspace: {workspace_id} | Offeror: {company.get('company_name', 'Your Company')}",
        f"Tracked Pipeline: {len(opps_df)} opportunities",
        "",
    ]

    if urgent_7d:
        lines.append(f"CRITICAL DEADLINES (<= 7 DAYS) [{len(urgent_7d)}]:")
        for o in urgent_7d:
            lines.append(
                f"  - [{o['notice_id']}] {o['title']} ({o['agency']}) — {o['golden_hour_days_left']}d left (Due {o['response_deadline']}, Status: {o['capture_status']})"
            )
        lines.append("")

    if closing_14d:
        lines.append(f"UPCOMING DEADLINES (8-14 DAYS) [{len(closing_14d)}]:")
        for o in closing_14d:
            lines.append(
                f"  - [{o['notice_id']}] {o['title']} ({o['agency']}) — {o['golden_hour_days_left']}d left (Due {o['response_deadline']})"
            )
        lines.append("")

    if golden_hour_hot:
        lines.append(f"PRIME GOLDEN HOUR SHAPING WINDOWS (RFI / SOURCES SOUGHT <= 21d) [{len(golden_hour_hot)}]:")
        for o in golden_hour_hot[:5]:
            lines.append(
                f"  - [{o['notice_id']}] {o['notice_type']} · {o['set_aside']} · ${float(o['estimated_value'])/1e6:.1f}M — {o['title']}"
            )
        lines.append("")

    if bridge_risks:
        lines.append(f"INCUMBENT BRIDGE / CEILING BURN ALERTS (>= 88% BURNED) [{len(bridge_risks)}]:")
        for o in bridge_risks[:5]:
            lines.append(
                f"  - [{o['notice_id']}] {o.get('incumbent_name', 'Incumbent')} at {o['burn_pct']}% ceiling burn — {o['title']}"
            )
        lines.append("")

    if not (urgent_7d or closing_14d or golden_hour_hot or bridge_risks):
        lines.append("All tracked deadlines are currently >14 days out. No immediate escalations.")

    text_body = "\n".join(lines).strip()
    subject = (
        f"[Golden Hour Bid] {len(urgent_7d)} Critical (<=7d) · {len(golden_hour_hot)} Golden Hour Shaping Alerts ({workspace_id})"
    )
    return {
        "subject": subject,
        "text_body": text_body,
        "urgent_7d_count": len(urgent_7d),
        "closing_14d_count": len(closing_14d),
        "golden_hour_count": len(golden_hour_hot),
        "bridge_risk_count": len(bridge_risks),
    }


def build_alert_eml_bytes(digest: dict[str, Any], to_email: str, from_email: str = "alerts@goldenhourbid.local") -> bytes:
    """Build a standard RFC 5322 .eml email draft downloadable with zero SMTP credentials."""
    msg = EmailMessage()
    msg["Subject"] = digest["subject"]
    msg["From"] = from_email.strip() or "alerts@goldenhourbid.local"
    msg["To"] = to_email.strip() or "capture-team@company.com"
    msg["Date"] = datetime.now(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S +0000")
    msg.set_content(digest["text_body"])
    return msg.as_bytes()


def send_slack_alert(digest: dict[str, Any], workspace_id: str, webhook_url: str | None = None) -> tuple[bool, str]:
    """Post the workspace capture alert digest to an incoming Slack webhook."""
    url = (webhook_url or os.environ.get("SLACK_WEBHOOK_URL", "")).strip()
    if not url:
        return False, "Set SLACK_WEBHOOK_URL in Railway Variables (or paste a webhook URL) to send Slack alerts."
    ok_url, url_err = validate_slack_webhook_url(url)
    if not ok_url:
        return False, url_err

    payload = {"text": f"*{digest['subject']}*\n```{digest['text_body']}```"}
    try:
        resp = requests.post(url, json=payload, timeout=15, allow_redirects=False)
        if 300 <= resp.status_code < 400:
            return False, "Slack webhook returned a redirect, which is blocked for security."
        resp.raise_for_status()
    except requests.RequestException as exc:
        return False, f"Slack delivery failed ({type(exc).__name__}). Verify the webhook URL."

    db.log_audit_event(
        workspace_id,
        "alert_digest_sent",
        "alert_digest",
        "slack",
        artifact_bytes=digest["text_body"].encode("utf-8"),
        metadata={"channel": "slack", "urgent_7d": digest["urgent_7d_count"]},
    )
    return True, "Capture alert digest delivered to Slack."


def send_smtp_alert(digest: dict[str, Any], workspace_id: str, to_email: str) -> tuple[bool, str]:
    """Send the workspace capture alert digest via configured SMTP credentials."""
    host = os.environ.get("SMTP_HOST", "").strip()
    port = int(os.environ.get("SMTP_PORT", "587").strip() or "587")
    user = os.environ.get("SMTP_USER", "").strip()
    password = os.environ.get("SMTP_PASS", "").strip()
    sender = os.environ.get("SMTP_FROM", user).strip()

    if not (host and user and password):
        return False, "Set SMTP_HOST, SMTP_USER, and SMTP_PASS in Railway Variables (or download the .eml draft instead)."
    if not to_email.strip() or "@" not in to_email:
        return False, "Enter a valid recipient email address."

    msg = EmailMessage()
    msg["Subject"] = digest["subject"]
    msg["From"] = sender
    msg["To"] = to_email.strip()
    msg.set_content(digest["text_body"])

    try:
        with smtplib.SMTP(host, port, timeout=20) as smtp:
            smtp.starttls()
            smtp.login(user, password)
            smtp.send_message(msg)
    except Exception as exc:
        return False, f"SMTP delivery failed ({type(exc).__name__}). Check SMTP host/credentials."

    db.log_audit_event(
        workspace_id,
        "alert_digest_sent",
        "alert_digest",
        "smtp_email",
        artifact_bytes=digest["text_body"].encode("utf-8"),
        metadata={"channel": "smtp", "recipient": to_email.strip(), "urgent_7d": digest["urgent_7d_count"]},
    )
    return True, f"Capture alert digest emailed to {to_email.strip()}."


def send_transactional_email(to_email: str, subject: str, body_text: str) -> tuple[bool, str]:
    """Send a clean transactional email (password reset, owner lead ping, billing alert) via SMTP."""
    host = os.environ.get("SMTP_HOST", "").strip()
    port = int(os.environ.get("SMTP_PORT", "587").strip() or "587")
    user = os.environ.get("SMTP_USER", "").strip()
    password = os.environ.get("SMTP_PASS", "").strip()
    sender = os.environ.get("SMTP_FROM", user).strip()

    if not (host and user and password):
        return False, "SMTP is not configured on this server."
    if not to_email.strip() or "@" not in to_email:
        return False, "Invalid recipient email."

    msg = EmailMessage()
    msg["Subject"] = subject.strip()
    msg["From"] = sender
    msg["To"] = to_email.strip()
    msg.set_content(body_text)

    try:
        with smtplib.SMTP(host, port, timeout=15) as smtp:
            smtp.starttls()
            smtp.login(user, password)
            smtp.send_message(msg)
        return True, "Sent"
    except Exception as exc:
        return False, f"SMTP error ({type(exc).__name__})"


def notify_owner_email(subject: str, body_text: str) -> bool:
    """Best-effort instant email alert to GHB_OWNER_EMAIL on signups, demo requests, and Stripe revenue events."""
    owner_email = os.environ.get("GHB_OWNER_EMAIL", "").strip()
    if not owner_email:
        return False
    ok, _ = send_transactional_email(owner_email, subject, body_text)
    return ok
