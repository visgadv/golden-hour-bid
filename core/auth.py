"""Multi-tenant workspace access-key authentication and authorization helpers."""

from __future__ import annotations

import hmac
import os

import streamlit as st

from core import db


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


def is_auth_gate_enabled() -> bool:
    """Return True whenever GHB_WORKSPACE_KEYS or GHB_ACCESS_KEY is configured."""
    return bool(parse_workspace_keys())


def is_auth_misconfigured_for_prod() -> bool:
    """Return True in production when no workspace access keys have been configured (fail closed)."""
    return is_production_env() and not is_auth_gate_enabled()


def get_authorized_workspaces() -> set[str]:
    """Return the set of workspace IDs unlocked in the current user session."""
    if "authorized_workspaces" not in st.session_state:
        st.session_state.authorized_workspaces = set()
    return set(st.session_state.authorized_workspaces)


def verify_and_authorize_workspace(workspace_id: str, provided_key: str) -> bool:
    """Verify provided_key against the exact workspace_id key using constant-time comparison."""
    keys = parse_workspace_keys()
    ws = workspace_id.strip()
    expected = keys.get(ws)
    if expected and hmac.compare_digest(provided_key.strip(), expected):
        unlocked = get_authorized_workspaces()
        unlocked.add(ws)
        st.session_state.authorized_workspaces = unlocked
        st.session_state.workspace_id = ws
        st.session_state.demo_read_only = False
        db.log_audit_event(ws, "workspace_unlocked", "auth", ws, metadata={"method": "workspace_key"})
        return True
    if ws:
        db.log_audit_event(ws, "workspace_unlock_denied", "auth", ws, metadata={"reason": "invalid_key_or_workspace"})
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


def lock_all_workspaces() -> None:
    """Clear all unlocked tenant authorizations in the current session."""
    ws = str(st.session_state.get("workspace_id") or "default").strip()
    st.session_state.authorized_workspaces = set()
    st.session_state.demo_read_only = False
    db.log_audit_event(ws, "session_locked", "auth", ws)
