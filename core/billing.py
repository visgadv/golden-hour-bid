"""Stripe subscription billing, plan enforcement, checkout/portal REST helpers, and webhook verification."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
from datetime import datetime, timezone
from typing import Any

import requests

from core import alerts, db

STRIPE_API_BASE = "https://api.stripe.com/v1"


def get_trial_days() -> int:
    return db.get_default_trial_days()


PLAN_CATALOG: dict[str, dict[str, Any]] = {
    "trial": {
        "name": "7-Day Capture Trial",
        "price_monthly_usd": 0,
        "price_annual_usd": 0,
        "seat_limit": 3,
        "ai_enabled": True,
        "ai_daily_limit": 15,
        "description": "Full GovCon capture suite evaluation for up to 3 seats (15 AI actions/day).",
    },
    "growth": {
        "name": "Capture Growth",
        "price_monthly_usd": 1495,
        "price_annual_usd": 14950,
        "seat_limit": 5,
        "ai_enabled": True,
        "ai_daily_limit": 150,
        "description": "Up to 5 seats · 7-day free trial, then $1,495/mo (or $14,950/yr — 2 months free) · Live SAM/CALC+, .docx/PDF/NDA/TA, Shipley Red-Team AI.",
    },
    "enterprise": {
        "name": "Enterprise Command",
        "price_monthly_usd": 2995,
        "price_annual_usd": 29950,
        "seat_limit": 25,
        "ai_enabled": True,
        "ai_daily_limit": 500,
        "description": "Up to 25 seats · $2,995/mo (or $29,950/yr — 2 months free) · Multi-team RBAC, priority SLA, custom retention, dedicated PostgreSQL ready.",
    },
}


def get_stripe_config() -> dict[str, str]:
    """Read Stripe configuration from environment variables without raising."""
    return {
        "secret_key": os.environ.get("STRIPE_SECRET_KEY", "").strip(),
        "webhook_secret": os.environ.get("STRIPE_WEBHOOK_SECRET", "").strip(),
        "price_growth": os.environ.get("STRIPE_PRICE_GROWTH", "").strip(),
        "price_enterprise": os.environ.get("STRIPE_PRICE_ENTERPRISE", "").strip(),
        "price_growth_annual": os.environ.get("STRIPE_PRICE_GROWTH_ANNUAL", "").strip(),
        "price_enterprise_annual": os.environ.get("STRIPE_PRICE_ENTERPRISE_ANNUAL", "").strip(),
        "public_app_url": os.environ.get("GHB_PUBLIC_URL", "").strip().rstrip("/"),
    }


def is_stripe_configured() -> bool:
    cfg = get_stripe_config()
    return bool(cfg["secret_key"])


def create_checkout_session(
    workspace_id: str,
    plan_tier: str,
    customer_email: str,
    *,
    billing_interval: str = "month",
    success_url: str | None = None,
    cancel_url: str | None = None,
    include_trial: bool = True,
) -> tuple[str | None, str | None]:
    """Create a Stripe Subscription Checkout Session (Monthly or Annual) with optional 7-day auto-billing trial."""
    tier = plan_tier.strip().lower()
    if tier not in {"growth", "enterprise"}:
        return None, f"Unsupported paid plan tier '{plan_tier}'."
    interval = "year" if billing_interval.strip().lower() in {"year", "annual", "yearly"} else "month"

    cfg = get_stripe_config()
    if not cfg["secret_key"]:
        return None, "Set STRIPE_SECRET_KEY in Railway Variables to enable live Stripe Checkout."
    if interval == "year":
        price_id = cfg["price_growth_annual"] if tier == "growth" else cfg["price_enterprise_annual"]
        env_name = "STRIPE_PRICE_GROWTH_ANNUAL" if tier == "growth" else "STRIPE_PRICE_ENTERPRISE_ANNUAL"
    else:
        price_id = cfg["price_growth"] if tier == "growth" else cfg["price_enterprise"]
        env_name = "STRIPE_PRICE_GROWTH" if tier == "growth" else "STRIPE_PRICE_ENTERPRISE"
    if not price_id:
        return None, f"Set {env_name} in Railway Variables to link the Stripe recurring Price ID."

    base_url = (cfg["public_app_url"] or "http://localhost:8501").rstrip("/")
    ok_url = success_url or f"{base_url}/profile?billing=success&plan={tier}&session_id={{CHECKOUT_SESSION_ID}}"
    no_url = cancel_url or f"{base_url}/profile?billing=canceled"

    existing_sub = db.get_workspace_subscription(workspace_id)
    already_subscribed_before = bool(str(existing_sub.get("stripe_subscription_id") or "").strip())
    trial_days = get_trial_days() if (include_trial and not already_subscribed_before) else 0

    form_data = {
        "mode": "subscription",
        "success_url": ok_url,
        "cancel_url": no_url,
        "client_reference_id": workspace_id,
        "payment_method_collection": "always",
        "line_items[0][price]": price_id,
        "line_items[0][quantity]": "1",
        "metadata[workspace_id]": workspace_id,
        "metadata[plan_tier]": tier,
        "metadata[billing_interval]": interval,
        "subscription_data[metadata][workspace_id]": workspace_id,
        "subscription_data[metadata][plan_tier]": tier,
        "subscription_data[metadata][billing_interval]": interval,
    }
    if trial_days > 0:
        form_data["subscription_data[trial_period_days]"] = str(trial_days)
    if customer_email.strip():
        form_data["customer_email"] = customer_email.strip()

    try:
        resp = requests.post(
            f"{STRIPE_API_BASE}/checkout/sessions",
            auth=(cfg["secret_key"], ""),
            data=form_data,
            timeout=20,
        )
        resp.raise_for_status()
        data = resp.json()
    except requests.RequestException as exc:
        return None, f"Unable to create Stripe Checkout session ({type(exc).__name__})."

    checkout_url = str(data.get("url") or "").strip()
    if not checkout_url:
        return None, "Stripe did not return a Checkout URL."

    db.log_audit_event(
        workspace_id,
        "billing_checkout_created",
        "subscription",
        workspace_id,
        metadata={"plan_tier": tier, "session_id": str(data.get("id") or "")},
    )
    return checkout_url, None


def create_billing_portal_session(
    workspace_id: str,
    stripe_customer_id: str,
    *,
    return_url: str | None = None,
) -> tuple[str | None, str | None]:
    """Create a self-serve Stripe Customer Billing Portal link for invoices, cards, and plan changes."""
    cfg = get_stripe_config()
    if not cfg["secret_key"]:
        return None, "Set STRIPE_SECRET_KEY in Railway Variables to enable the Stripe Billing Portal."
    if not stripe_customer_id.strip():
        return None, "No Stripe customer is linked to this workspace yet. Complete Checkout first."

    base_url = (cfg["public_app_url"] or "http://localhost:8501").rstrip("/")
    ret_url = return_url or f"{base_url}/profile"

    try:
        resp = requests.post(
            f"{STRIPE_API_BASE}/billing_portal/sessions",
            auth=(cfg["secret_key"], ""),
            data={"customer": stripe_customer_id.strip(), "return_url": ret_url},
            timeout=20,
        )
        resp.raise_for_status()
        data = resp.json()
    except requests.RequestException as exc:
        return None, f"Unable to open Stripe Billing Portal ({type(exc).__name__})."

    url = str(data.get("url") or "").strip()
    if not url:
        return None, "Stripe did not return a Billing Portal URL."
    return url, None


def verify_stripe_webhook_signature(
    raw_payload: bytes,
    sig_header: str,
    webhook_secret: str,
    *,
    tolerance_seconds: int = 300,
) -> bool:
    """Verify Stripe-Signature (t=...,v1=...) HMAC-SHA256 with replay-window protection."""
    if not webhook_secret or not sig_header:
        return False
    parts: dict[str, list[str]] = {}
    for item in sig_header.split(","):
        if "=" in item:
            k, v = item.split("=", 1)
            parts.setdefault(k.strip(), []).append(v.strip())
    ts_list = parts.get("t") or []
    v1_list = parts.get("v1") or []
    if not ts_list or not v1_list:
        return False
    try:
        ts_int = int(ts_list[0])
    except ValueError:
        return False
    if abs(int(time.time()) - ts_int) > tolerance_seconds:
        return False

    signed_payload = f"{ts_int}.".encode("utf-8") + raw_payload
    expected = hmac.new(webhook_secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, cand) for cand in v1_list)


def _plan_from_price_id(price_id: str) -> str | None:
    cfg = get_stripe_config()
    if price_id and price_id in {cfg["price_enterprise"], cfg["price_enterprise_annual"]}:
        return "enterprise"
    if price_id and price_id in {cfg["price_growth"], cfg["price_growth_annual"]}:
        return "growth"
    return None


def process_stripe_event(event: dict[str, Any]) -> tuple[bool, str]:
    """Process verified Stripe webhook events idempotently into workspace_subscriptions."""
    etype = str(event.get("type") or "")
    obj = (event.get("data") or {}).get("object") or {}
    meta = obj.get("metadata") or {}
    ws_id = str(meta.get("workspace_id") or obj.get("client_reference_id") or "").strip()
    stripe_cust = str(obj.get("customer") or "").strip()

    if not ws_id and stripe_cust:
        existing = db.get_subscription_by_stripe_customer(stripe_cust)
        if existing:
            ws_id = str(existing["workspace_id"])

    if not ws_id:
        return False, f"Ignored event '{etype}': no workspace_id metadata or matching Stripe customer."

    if etype == "checkout.session.completed":
        tier = str(meta.get("plan_tier") or "growth").strip().lower()
        plan = PLAN_CATALOG.get(tier, PLAN_CATALOG["growth"])
        db.upsert_workspace_subscription(
            ws_id,
            plan_tier=tier if tier in PLAN_CATALOG else "growth",
            status="active",
            seat_limit=int(plan["seat_limit"]),
            stripe_customer_id=stripe_cust,
            stripe_subscription_id=str(obj.get("subscription") or ""),
            actor="stripe_webhook",
        )
        alerts.notify_owner_email(
            f"[GHB Revenue] Workspace '{ws_id}' activated {plan['name']} (${plan['price_monthly_usd']:,}/mo)",
            f"Workspace: {ws_id}\nPlan: {plan['name']} (${plan['price_monthly_usd']:,}/mo)\nStripe Customer: {stripe_cust}\nEvent: checkout.session.completed",
        )
        return True, f"Activated '{tier}' subscription for workspace '{ws_id}'."

    if etype in {"customer.subscription.updated", "customer.subscription.created"}:
        stripe_status = str(obj.get("status") or "active").lower()
        tier = str(meta.get("plan_tier") or "").strip().lower()
        if not tier:
            items = ((obj.get("items") or {}).get("data") or [])
            price_id = str(((items[0].get("price") or {}).get("id") or "")) if items else ""
            tier = _plan_from_price_id(price_id) or "growth"
        plan = PLAN_CATALOG.get(tier, PLAN_CATALOG["growth"])
        period_end_ts = obj.get("current_period_end")
        period_end_iso = (
            datetime.fromtimestamp(int(period_end_ts), tz=timezone.utc).date().isoformat()
            if period_end_ts
            else ""
        )
        db.upsert_workspace_subscription(
            ws_id,
            plan_tier=tier if tier in PLAN_CATALOG else "growth",
            status=stripe_status,
            seat_limit=int(plan["seat_limit"]),
            stripe_customer_id=stripe_cust,
            stripe_subscription_id=str(obj.get("id") or ""),
            current_period_end=period_end_iso,
            actor="stripe_webhook",
        )
        return True, f"Synced subscription ({tier}/{stripe_status}) for workspace '{ws_id}'."

    if etype == "customer.subscription.deleted":
        db.upsert_workspace_subscription(
            ws_id,
            plan_tier="trial",
            status="canceled",
            seat_limit=1,
            stripe_customer_id=stripe_cust,
            stripe_subscription_id=str(obj.get("id") or ""),
            actor="stripe_webhook",
        )
        alerts.notify_owner_email(
            f"[GHB Churn Alert] Workspace '{ws_id}' canceled subscription",
            f"Workspace: {ws_id}\nStripe Customer: {stripe_cust}\nStatus: canceled (access locked to billing/export only).",
        )
        return True, f"Marked subscription canceled for workspace '{ws_id}'."

    if etype == "invoice.payment_failed":
        sub = db.get_workspace_subscription(ws_id)
        db.upsert_workspace_subscription(
            ws_id,
            plan_tier=str(sub["plan_tier"]),
            status="past_due",
            seat_limit=int(sub["seat_limit"]),
            stripe_customer_id=stripe_cust or str(sub.get("stripe_customer_id") or ""),
            stripe_subscription_id=str(sub.get("stripe_subscription_id") or ""),
            actor="stripe_webhook",
        )
        alerts.notify_owner_email(
            f"[GHB Payment Failed] Workspace '{ws_id}' invoice past_due",
            f"Workspace: {ws_id}\nPlan: {sub['plan_tier']}\nStripe Customer: {stripe_cust}\nStatus: past_due",
        )
        return True, f"Marked subscription past_due for workspace '{ws_id}'."

    return True, f"Event '{etype}' acknowledged (no subscription state change)."


def get_trial_status(sub: dict[str, Any]) -> dict[str, Any]:
    """Compute trial countdown and subscription activation metadata from a workspace subscription row."""
    plan_tier = str(sub.get("plan_tier") or "trial").strip().lower()
    status = str(sub.get("status") or "trialing").strip().lower()
    period_end_raw = str(sub.get("current_period_end") or "").strip()

    days_left: int | None = None
    if period_end_raw:
        try:
            end_date = datetime.fromisoformat(period_end_raw[:10]).date()
            today = datetime.now(timezone.utc).date()
            days_left = (end_date - today).days
        except ValueError:
            days_left = None

    is_trial = (plan_tier == "trial") or (status == "trialing")
    is_paid_active = (plan_tier in {"growth", "enterprise"}) and (status in {"active", "trialing"})
    is_expired = (plan_tier == "trial") and (days_left is not None and days_left < 0)

    return {
        "plan_tier": plan_tier,
        "status": status,
        "is_trial": is_trial,
        "is_paid_active": is_paid_active,
        "is_expired": is_expired,
        "days_remaining": max(0, days_left) if days_left is not None else None,
        "period_end": period_end_raw,
    }


def is_workspace_access_locked(sub: dict[str, Any], workspace_id: str) -> tuple[bool, str]:
    """Enforce hard paywall for expired trials, canceled, unpaid, or past-due customer workspaces.

    Always leaves 'default' (founder workspace) and 'demo' (read-only sandbox) unlocked.
    """
    ws = (workspace_id or "default").strip().lower()
    if ws in {"default", "demo"}:
        return False, ""

    ts = get_trial_status(sub)
    status = ts["status"]
    if status in {"canceled", "unpaid"}:
        return True, "Your subscription has been canceled. Reactivate a plan below to restore capture tools (your data backup remains downloadable)."
    if status == "past_due":
        return True, "Your latest invoice payment failed (past_due). Update your card in the Stripe Billing Portal to restore access."
    if ts["is_expired"] and not ts["is_paid_active"]:
        return True, f"Your {get_trial_days()}-day Capture Trial has ended. Start a Capture Growth or Enterprise plan below to keep working in this workspace."
    return False, ""


def get_workspace_ai_daily_limit(workspace_id: str) -> int:
    """Return daily Gemini AI call limit for workspace_id based on active plan tier."""
    ws = (workspace_id or "default").strip().lower()
    if ws == "default":
        return 0  # Unlimited for founder workspace
    if ws == "demo":
        return 5
    sub = db.get_workspace_subscription(ws)
    tier = str(sub.get("plan_tier") or "trial").strip().lower()
    plan = PLAN_CATALOG.get(tier, PLAN_CATALOG["trial"])
    return int(plan.get("ai_daily_limit", 15))


def verify_and_sync_checkout_session(session_id: str, workspace_id: str) -> tuple[bool, str]:
    """Verify a returned Stripe Checkout Session ID directly against Stripe API and activate the workspace plan.

    Strictly verifies that the session's metadata.workspace_id (or client_reference_id) matches workspace_id
    so a session from another tenant can never be replayed across workspaces.
    """
    clean_sid = (session_id or "").strip()
    clean_ws = (workspace_id or "").strip()
    if not clean_sid or not clean_sid.startswith("cs_"):
        return False, "Invalid Stripe Checkout session ID."
    if not clean_ws:
        return False, "Workspace ID is required."

    cfg = get_stripe_config()
    if not cfg["secret_key"]:
        return False, "Stripe secret key is not configured on this server."

    try:
        resp = requests.get(
            f"{STRIPE_API_BASE}/checkout/sessions/{clean_sid}",
            auth=(cfg["secret_key"], ""),
            timeout=20,
        )
        resp.raise_for_status()
        session_obj = resp.json()
    except requests.RequestException as exc:
        return False, f"Unable to verify Stripe Checkout session ({type(exc).__name__})."

    meta = session_obj.get("metadata") or {}
    session_ws = str(meta.get("workspace_id") or session_obj.get("client_reference_id") or "").strip()
    if session_ws != clean_ws:
        return False, "Checkout session does not belong to the active workspace."

    payment_status = str(session_obj.get("payment_status") or "").lower()
    session_status = str(session_obj.get("status") or "").lower()
    if payment_status not in {"paid", "no_payment_required"} and session_status != "complete":
        return False, f"Checkout session is not yet completed (status={session_status or 'unknown'})."

    tier = str(meta.get("plan_tier") or "growth").strip().lower()
    if tier not in {"growth", "enterprise"}:
        tier = "growth"
    plan = PLAN_CATALOG[tier]

    db.upsert_workspace_subscription(
        clean_ws,
        plan_tier=tier,
        status="active",
        seat_limit=int(plan["seat_limit"]),
        stripe_customer_id=str(session_obj.get("customer") or ""),
        stripe_subscription_id=str(session_obj.get("subscription") or ""),
        actor="stripe_checkout_return",
    )
    db.log_audit_event(
        clean_ws,
        "billing_checkout_verified",
        "subscription",
        clean_ws,
        metadata={"plan_tier": tier, "session_id": clean_sid},
        actor="stripe_checkout_return",
    )
    interval = str(meta.get("billing_interval") or "month").strip().lower()
    rate_txt = f"${plan['price_annual_usd']:,}/yr" if interval == "year" else f"${plan['price_monthly_usd']:,}/mo"
    return True, f"Activated {plan['name']} ({rate_txt} · {plan['seat_limit']} seats) for workspace '{clean_ws}'."
