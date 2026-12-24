"""Golden Hour Bid — Government Contracting Intelligence & Capture Platform."""

from __future__ import annotations

import os
from pathlib import Path

import streamlit as st

from core import auth, db
from core.theme import apply_golden_hour_bid_theme, get_active_theme_mode
from core.ui_helpers import (
    active_workspace_id,
    cached_company_profile,
    cached_opportunities,
    fmt_currency_m,
    is_read_only_demo,
)
from core.visk_assets import load_visk_avatar_data_uri

_FAVICON_PATH = Path(__file__).resolve().parent / "static" / "golden-hour-intel-theme" / "logo" / "golden-hour-intel-icon-64.png"

st.set_page_config(
    page_title="Golden Hour Bid",
    page_icon=str(_FAVICON_PATH) if _FAVICON_PATH.exists() else ":material/wb_twilight:",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Initialize SQLite schema & WAL mode once per DB path per server process
@st.cache_resource
def _bootstrap_db_once(db_path_str: str) -> str:
    db.init_db("default")
    return db_path_str


_bootstrap_db_once(str(db.resolve_db_path()))

# Session defaults
if "workspace_id" not in st.session_state:
    q_ws = str(st.query_params.get("workspace", "")).strip()
    if q_ws == "demo" and db.is_demo_mode_allowed():
        st.session_state.workspace_id = "demo"
        st.session_state.demo_read_only = True
    else:
        st.session_state.workspace_id = "default"
if "demo_read_only" not in st.session_state:
    st.session_state.demo_read_only = st.session_state.workspace_id == "demo"
if "sam_api_key" not in st.session_state:
    st.session_state.sam_api_key = os.environ.get("SAM_API_KEY", "")

# Strict per-workspace authorization gate on EVERY rerun when keys are configured (or fail-closed in prod)
ws_id = active_workspace_id()
if not auth.is_workspace_authorized(ws_id):
    apply_golden_hour_bid_theme(
        visk_avatar_url=load_visk_avatar_data_uri(workspace_id="default"),
        visk_note="Perimeter locked • Key required",
        workspace_id=ws_id,
    )
    with st.container(border=True):
        st.subheader("Workspace access gate", icon=":material/shield:")
        if auth.is_auth_misconfigured_for_prod():
            st.error(
                "Production fail-closed mode is active, but neither `GHB_WORKSPACE_KEYS` nor `GHB_ACCESS_KEY` is configured. "
                "Set `GHB_WORKSPACE_KEYS=workspace:strong-secret` in your Railway environment variables and redeploy.",
                title="Access keys required in production",
            )
        else:
            st.caption(
                "Multi-tenant access protection is active (`GHB_WORKSPACE_KEYS` / `GHB_ACCESS_KEY`). "
                "Enter the exact Workspace ID and its matching access key to continue."
            )
            with st.form("workspace_auth_gate"):
                req_ws = st.text_input("Workspace ID", value=ws_id)
                req_key = st.text_input("Workspace access key", type="password", placeholder="Enter matching workspace key...")
                if st.form_submit_button("Unlock workspace", type="primary", width="stretch"):
                    if auth.verify_and_authorize_workspace(req_ws, req_key):
                        st.session_state.pop("selected_opp_id", None)
                        st.rerun()
                    else:
                        st.error("Invalid Workspace ID or access key.", title="Access denied")
        if db.is_demo_mode_allowed():
            if st.button("Open Read-Only Demo Sandbox", icon=":material/visibility:", type="secondary"):
                db.seed_workspace_sample_bids("demo", reset_existing=False)
                st.session_state.workspace_id = "demo"
                st.session_state.demo_read_only = True
                st.session_state.pop("selected_opp_id", None)
                st.rerun()
    st.stop()

# Ensure selected workspace has a profile and opportunity selection
company = cached_company_profile(ws_id)
opps_df = cached_opportunities(ws_id)

if "selected_opp_id" not in st.session_state or (
    not opps_df.empty and st.session_state.selected_opp_id not in opps_df["id"].tolist()
):
    st.session_state.selected_opp_id = int(opps_df.iloc[0]["id"]) if not opps_df.empty else None

pages = {
    "Capture & Intelligence": [
        st.Page(
            "app_pages/golden_hour_radar.py",
            title="Golden Hour Radar",
            icon=":material/wb_twilight:",
            url_path="radar",
            help=(
                "Early-stage federal capture radar for Sources Sought, RFIs, pre-solicitations, "
                "and expiring recompetes. Export 48h/24h .ics reminders and inspect capture briefs."
            ),
        ),
        st.Page(
            "app_pages/bid_intelligence.py",
            title="Bid / No-Bid & Pricing",
            icon=":material/analytics:",
            url_path="bid_intel",
            help=(
                "Weighted PWin scorecard, incumbent vulnerability & agency spend trends, "
                "and GovCon indirect wrap-rate Price-to-Win builder."
            ),
        ),
    ],
    "Proposal Execution": [
        st.Page(
            "app_pages/rfp_shredder.py",
            title="RFP Shredder & Compliance",
            icon=":material/document_scanner:",
            url_path="shredder",
            help=(
                "Upload PDF or text solicitations with size/scan guardrails to extract Section C, L, and M "
                "requirements with deterministic page/clause citations and FAR/DFARS risk flags."
            ),
        ),
        st.Page(
            "app_pages/teaming_hub.py",
            title="Teaming & Set-Aside Hub",
            icon=":material/handshake:",
            url_path="teaming",
            help=(
                "Detect set-aside and clearance gaps, match 8(a)/SDVOSB/HUBZone/WOSB partners, "
                "verify FAR 52.219-14 workshare rules, and track NDAs and TAs."
            ),
        ),
        st.Page(
            "app_pages/proposal_studio.py",
            title="Proposal Studio & Vault",
            icon=":material/edit_document:",
            url_path="studio",
            help=(
                "Match past performance CPARS citations, build Feature-Benefit-Proof win themes, "
                "draft compliance-linked sections, and export watermarked PDF capability briefs."
            ),
        ),
    ],
    "Organization": [
        st.Page(
            "app_pages/company_profile.py",
            title="Company Profile & APIs",
            icon=":material/business:",
            url_path="profile",
            help=(
                "Configure UEI, NAICS, clearances, indirect wrap rates, Visk avatar, "
                "Demo Mode sandbox, SQLite WAL status, and SAM.gov / USASpending connectors."
            ),
        ),
    ],
}

current_page = st.navigation(pages, position="sidebar")

# Load workspace Visk avatar strictly from active workspace's isolated dir in GHB_ASSETS_DIR (or bundled Visk face portrait)
visk_uri = load_visk_avatar_data_uri(company.get("visk_avatar_path"), workspace_id=ws_id)
urgent_n = int((opps_df["golden_hour_days_left"] <= 14).sum()) if not opps_df.empty else 0
visk_status_line = (
    f"{urgent_n} closing <14d • Deadlines synced" if urgent_n else "Overlook quiet • Deadlines synced"
)
apply_golden_hour_bid_theme(
    visk_avatar_url=visk_uri,
    visk_note=visk_status_line,
    mode=get_active_theme_mode(),
    opp_count=len(opps_df),
    urgent_count=urgent_n,
    workspace_id=ws_id,
)

with st.sidebar:
    st.space("small")
    mode_tag = "Read-Only Demo" if is_read_only_demo() else ("Demo Sandbox" if ws_id == "demo" else "Live Workspace")
    st.caption(
        f"**{company.get('company_name', 'Your Company')}**  \n"
        f"Workspace: `{ws_id}` ({mode_tag})  \n"
        f"{company.get('certifications', '')} · {company.get('clearance_level', '')}"
    )
    if not opps_df.empty:
        active_df = opps_df[opps_df["capture_status"].isin(["Active Capture", "Proposal In Progress"])]
        st.divider()
        st.caption(
            f"Pipeline: **{len(opps_df)} opportunities** ({fmt_currency_m(float(opps_df['estimated_value'].sum()))})  \n"
            f"Active capture: **{len(active_df)} deals** ({fmt_currency_m(float(active_df['estimated_value'].sum()))})"
        )
    st.divider()
    is_light_now = get_active_theme_mode() == "light"
    light_toggle = st.toggle("Light mode", value=is_light_now, key="ghb_light_mode_toggle")
    desired_mode = "light" if light_toggle else "dark"
    if desired_mode != get_active_theme_mode():
        st.session_state.ghb_theme_mode = desired_mode
        st.rerun()
    if auth.is_auth_gate_enabled() and st.button("Lock session", icon=":material/shield:", type="tertiary"):
        auth.lock_all_workspaces()
        st.rerun()

if is_read_only_demo():
    st.info(
        "You are viewing the isolated `demo` workspace in Read-Only mode. Explore Radar, BOE pricing, RFP shredding, "
        "and exports freely without modifying any real workspace data.",
        title="Shareable Demo Sandbox (Read-Only)",
    )

st.header(current_page.title, icon=current_page.icon, anchor=False)
current_page.run()
