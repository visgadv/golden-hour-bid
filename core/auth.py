"""Multi-tenant workspace access-key authentication and authorization helpers."""

from __future__ import annotations

import hmac
import os
import threading
import time

import streamlit as st

from core import db

_AUTH_LOCK = threading.Lock()
_FAILED_ATTEMPTS: dict[str, tuple[int, float]] = {}  # key -> (fail_count, locked_until_monotonic)
MAX_FAILED_BEFORE_LOCKOUT = 5
BASE_LOCKOUT_SECONDS = 30.0
MAX_LOCKOUT_SECONDS = 300.0


def reset_auth_rate_limits() -> None:
    """Clear in-memory auth throttle counters (used on successful unlock or in tests)."""
    with _AUTH_LOCK:
        _FAILED_ATTEMPTS.clear()


def get_lockout_remaining_seconds(workspace_id: str) -> int:
    """Return remaining lockout seconds for workspace_id (0 if not currently throttled)."""
    key = (workspace_id or "default").strip().lower()
    now = time.monotonic()
    with _AUTH_LOCK:
        entry = _FAILED_ATTEMPTS.get(key)
        if not entry:
            return 0
        _, locked_until = entry
        if locked_until > now:
            return int(locked_until - now) + 1
    return 0


def is_production_env() -> bool:
    """Return True when running in Railway or explicit production mode."""
    return bool(
        os.environ.get("RAILWAY_ENVIRONMENT")
        or os.environ.get("RAILWAY_PROJECT_ID")
        or os.environ.get("GHB_ENV", "").strip().lower() == "production"
    )


def parse_workspace_keys() -> dict[str, str]:
    """Parse GHB_WORKSPACE_KEYS ('ws1:key1,ws2:key2') and optional fallback GHB_ACCESS_KEY."""
    keys: dict[str, str] = {}
    raw_map = os.environ.get("GHB_WORKSPACE_KEYS", "").strip()
    if raw_map:
        for pair in raw_map.split(","):
            if ":" in pair:
                ws, secret = pair.split(":", 1)
                if ws.strip() and secret.strip():
                    keys[ws.strip()] = secret.strip()
    single = os.environ.get("GHB_ACCESS_KEY", "").strip()
    if single and "default" not in keys:
        keys["default"] = single
    return keys


def is_self_serve_signup_enabled() -> bool:
    """Allow self-serve workspace creation unless explicitly disabled via GHB_ALLOW_SELF_SERVE_SIGNUP=false."""
    raw = os.environ.get("GHB_ALLOW_SELF_SERVE_SIGNUP", "").strip().lower()
    if raw in {"0", "false", "no", "off"}:
        return False
    return True


def is_auth_gate_enabled() -> bool:
    """Return True whenever workspace keys are configured OR any per-user account exists in SQLite."""
    if bool(parse_workspace_keys()):
        return True
    try:
        with db.db_conn() as conn:
            row = conn.execute("SELECT 1 FROM workspace_users WHERE is_active = 1 LIMIT 1").fetchone()
            return row is not None
    except Exception:
        return False


def current_user_role() -> str:
    """Return active RBAC role ('admin', 'capture_manager', 'proposal_writer', 'reviewer')."""
    role = str(st.session_state.get("auth_user_role") or "").strip().lower()
    if role in db.VALID_USER_ROLES:
        return role
    # Default role for legacy workspace-key sessions or local dev mode
    return "admin"


def current_user_email() -> str:
    return str(st.session_state.get("auth_user_email") or "").strip().lower()


def can_write_data() -> bool:
    return current_user_role() in {"admin", "capture_manager", "proposal_writer"}


def can_approve_final() -> bool:
    """Only Admin and Capture Manager may mark a proposal Final Ready (removing DRAFT watermark)."""
    return current_user_role() in {"admin", "capture_manager"}


def can_delete_records() -> bool:
    """Only Admin and Capture Manager may permanently delete opportunities, partners, or CPARS."""
    return current_user_role() in {"admin", "capture_manager"}


def can_manage_team() -> bool:
    """Only workspace Admin may manage team seats, billing, retention, or data purge."""
    return current_user_role() == "admin"


def is_auth_misconfigured_for_prod() -> bool:
    """Return True in production when no workspace access keys have been configured (fail closed)."""
    return is_production_env() and not is_auth_gate_enabled()


def get_authorized_workspaces() -> set[str]:
    """Return the set of workspace IDs unlocked in the current user session."""
    if "authorized_workspaces" not in st.session_state:
        st.session_state.authorized_workspaces = set()
    return set(st.session_state.authorized_workspaces)


def verify_and_authorize_workspace(workspace_id: str, provided_key: str) -> bool:
    """Verify provided_key against the exact workspace_id key with constant-time check & brute-force lockout."""
    ws = workspace_id.strip()
    ws_key = (ws or "default").lower()
    now = time.monotonic()

    with _AUTH_LOCK:
        fail_count, locked_until = _FAILED_ATTEMPTS.get(ws_key, (0, 0.0))
        if locked_until > now:
            if ws:
                db.log_audit_event(ws, "workspace_unlock_throttled", "auth", ws, metadata={"fail_count": fail_count})
            return False

    keys = parse_workspace_keys()
    expected = keys.get(ws)
    if expected and hmac.compare_digest(provided_key.strip(), expected):
        with _AUTH_LOCK:
            _FAILED_ATTEMPTS.pop(ws_key, None)
        unlocked = get_authorized_workspaces()
        unlocked.add(ws)
        st.session_state.authorized_workspaces = unlocked
        st.session_state.workspace_id = ws
        st.session_state.demo_read_only = False
        st.session_state.auth_user_email = ""
        st.session_state.auth_user_role = "admin"
        db.log_audit_event(ws, "workspace_unlocked", "auth", ws, metadata={"method": "workspace_key"}, actor=f"key:{ws} (admin)")
        return True

    with _AUTH_LOCK:
        fail_count, _ = _FAILED_ATTEMPTS.get(ws_key, (0, 0.0))
        fail_count += 1
        if fail_count >= MAX_FAILED_BEFORE_LOCKOUT:
            backoff = min(MAX_LOCKOUT_SECONDS, BASE_LOCKOUT_SECONDS * (2 ** (fail_count - MAX_FAILED_BEFORE_LOCKOUT)))
            _FAILED_ATTEMPTS[ws_key] = (fail_count, now + backoff)
        else:
            _FAILED_ATTEMPTS[ws_key] = (fail_count, 0.0)
    if ws:
        db.log_audit_event(
            ws,
            "workspace_unlock_denied",
            "auth",
            ws,
            metadata={"reason": "invalid_key_or_workspace", "fail_count": fail_count},
        )
    return False


def is_workspace_authorized(workspace_id: str) -> bool:
    """Return True if the session is authorized to access the given workspace_id."""
    ws = workspace_id.strip()
    # Read-only demo sandbox is permitted only when GHB_ALLOW_DEMO_MODE is enabled
    if ws == "demo" and db.is_demo_mode_allowed() and bool(st.session_state.get("demo_read_only", False)):
        return True
    if is_auth_misconfigured_for_prod():
        return False
    if not is_auth_gate_enabled():
        return True
    return ws in get_authorized_workspaces()


def verify_and_authorize_email(email: str, password: str) -> tuple[bool, str]:
    """Authenticate an individual named user with PBKDF2 hash verification and brute-force throttling."""
    clean_email = email.strip().lower()
    throttle_key = f"email:{clean_email or 'unknown'}"
    now = time.monotonic()

    with _AUTH_LOCK:
        fail_count, locked_until = _FAILED_ATTEMPTS.get(throttle_key, (0, 0.0))
        if locked_until > now:
            wait_s = int(locked_until - now) + 1
            return False, f"Too many failed login attempts for this email. Try again in {wait_s}s."

    user = db.authenticate_user_by_email(clean_email, password)
    if user:
        with _AUTH_LOCK:
            _FAILED_ATTEMPTS.pop(throttle_key, None)
        ws = user["workspace_id"]
        unlocked = get_authorized_workspaces()
        unlocked.add(ws)
        st.session_state.authorized_workspaces = unlocked
        st.session_state.workspace_id = ws
        st.session_state.demo_read_only = False
        st.session_state.auth_user_email = user["email"]
        st.session_state.auth_user_role = user["role"]
        db.log_audit_event(
            ws,
            "user_signed_in",
            "auth",
            str(user["id"]),
            metadata={"email": user["email"], "role": user["role"]},
            actor=f"{user['email']} ({user['role']})",
        )
        return True, ""

    with _AUTH_LOCK:
        fail_count, _ = _FAILED_ATTEMPTS.get(throttle_key, (0, 0.0))
        fail_count += 1
        if fail_count >= MAX_FAILED_BEFORE_LOCKOUT:
            backoff = min(MAX_LOCKOUT_SECONDS, BASE_LOCKOUT_SECONDS * (2 ** (fail_count - MAX_FAILED_BEFORE_LOCKOUT)))
            _FAILED_ATTEMPTS[throttle_key] = (fail_count, now + backoff)
        else:
            _FAILED_ATTEMPTS[throttle_key] = (fail_count, 0.0)
    return False, "Invalid email or password (or account deactivated)."


def authorize_new_signup_session(user: dict[str, str | int]) -> None:
    """Sign in a newly self-registered workspace Admin immediately after signup."""
    ws = str(user["workspace_id"])
    unlocked = get_authorized_workspaces()
    unlocked.add(ws)
    st.session_state.authorized_workspaces = unlocked
    st.session_state.workspace_id = ws
    st.session_state.demo_read_only = False
    st.session_state.auth_user_email = str(user["email"])
    st.session_state.auth_user_role = str(user["role"])


def lock_all_workspaces() -> None:
    """Clear all unlocked tenant authorizations and user identity in the current session."""
    ws = str(st.session_state.get("workspace_id") or "default").strip()
    db.log_audit_event(ws, "session_locked", "auth", ws)
    st.session_state.authorized_workspaces = set()
    st.session_state.demo_read_only = False
    st.session_state.pop("auth_user_email", None)
    st.session_state.pop("auth_user_role", None)
