"""Shared Streamlit workspace helpers, cached loaders, and reusable BI card chrome."""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from core import auth, db


def active_workspace_id() -> str:
    """Return the active isolated workspace_id from session state."""
    return str(st.session_state.get("workspace_id") or "default")


def is_read_only_demo() -> bool:
    """Return True when the user is browsing the shareable Demo workspace in read-only mode."""
    return bool(st.session_state.get("demo_read_only", False)) and active_workspace_id() == "demo"


def is_read_only_session() -> bool:
    """Return True if either in Read-Only Demo Mode OR signed in as an RBAC 'reviewer'."""
    return is_read_only_demo() or (not auth.can_write_data())


def guard_writable(action_name: str = "This action") -> bool:
    """Show a non-destructive notice and return False if read-only demo or Reviewer RBAC role."""
    if is_read_only_demo():
        st.warning(
            f"{action_name} is disabled in Read-Only Demo Mode. Switch off Read-Only in Company Profile or switch to a live workspace to save changes.",
            title="Read-only demo sandbox",
        )
        return False
    if not auth.can_write_data():
        st.warning(
            f"{action_name} is restricted for the `{auth.current_user_role()}` role. Contact your workspace Admin for edit access.",
            title="Read-only Reviewer role",
        )
        return False
    return True


@st.cache_data(ttl=30, max_entries=64)
def cached_company_profile(workspace_id: str) -> dict[str, Any]:
    return db.get_company_profile(workspace_id)


@st.cache_data(ttl=30, max_entries=64)
def cached_opportunities(workspace_id: str) -> pd.DataFrame:
    return db.load_opportunities_df(workspace_id)


@st.cache_data(ttl=30, max_entries=64)
def cached_teaming_partners(workspace_id: str) -> pd.DataFrame:
    return db.load_teaming_partners_df(workspace_id)


@st.cache_data(ttl=30, max_entries=64)
def cached_past_performance(workspace_id: str) -> pd.DataFrame:
    return db.load_past_performance_df(workspace_id)


@st.cache_data(ttl=60, max_entries=64)
def cached_agency_spend(agency: str | None = None) -> pd.DataFrame:
    return db.load_agency_spend_df(agency)


def clear_data_cache() -> None:
    """Clear cached loaders immediately after any SQLite write."""
    cached_company_profile.clear()
    cached_opportunities.clear()
    cached_teaming_partners.clear()
    cached_past_performance.clear()
    cached_agency_spend.clear()


def fmt_currency_m(val: float) -> str:
    if val >= 1e9:
        return f"${val / 1e9:.2f}B"
    if val >= 1e6:
        return f"${val / 1e6:.1f}M"
    if val >= 1e3:
        return f"${val / 1e3:.0f}K"
    return f"${val:,.0f}"


def card_header(title: str, caption: str | None = None, *, badge_text: str | None = None) -> Any:
    """Consistent BI card header with bold title, optional caption/badge, and right-aligned controls slot."""
    with st.container(horizontal=True, vertical_alignment="center"):
        with st.container(gap=None):
            badge = f" :orange-badge[{badge_text}]" if badge_text else ""
            st.markdown(f"**{title}**{badge}")
            if caption:
                st.caption(caption)
        return st.container(horizontal=True, horizontal_alignment="right", width="content")


def opportunity_selector(key_prefix: str, label: str = "Active opportunity") -> dict[str, Any] | None:
    """Shared opportunity picker scoped to the active workspace_id."""
    ws_id = active_workspace_id()
    opps_df = cached_opportunities(ws_id)
    if opps_df.empty:
        st.warning(
            f"No opportunities in workspace `{ws_id}` yet. Add one on Golden Hour Radar or seed the Demo workspace.",
            title="Empty pipeline",
        )
        return None

    options = opps_df["id"].tolist()
    labels_map = {
        int(r["id"]): f"{r['notice_id']} — {r['title']} ({r['agency']} · {fmt_currency_m(float(r['estimated_value']))})"
        for _, r in opps_df.iterrows()
    }

    current_id = st.session_state.get("selected_opp_id")
    if current_id not in options:
        current_id = options[0]
        st.session_state.selected_opp_id = current_id

    chosen_id = st.selectbox(
        label,
        options=options,
        index=options.index(current_id),
        format_func=lambda oid: labels_map.get(int(oid), str(oid)),
        key=f"{key_prefix}_opp_select_{ws_id}",
    )
    st.session_state.selected_opp_id = int(chosen_id)
    row = opps_df.loc[opps_df["id"] == chosen_id].iloc[0]
    return row.to_dict()
