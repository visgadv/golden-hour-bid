"""Golden Hour Bid — Government Contracting Intelligence & Capture Platform."""

from __future__ import annotations

import os
from pathlib import Path

import streamlit as st

from core import ai_engine, auth, billing, compliance_legal, db, landing
from core.theme import apply_golden_hour_bid_theme, get_active_theme_mode
from core.ui_helpers import (
    active_workspace_id,
    cached_company_profile,
    cached_opportunities,
    fmt_currency_m,
    is_read_only_demo,
    is_read_only_session,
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
    landing.render_public_landing_and_gate(ws_id)
    st.stop()

# Handle Stripe Checkout return redirect (?billing=success&session_id=cs_... or ?billing=canceled)
_billing_flag = str(st.query_params.get("billing", "")).strip().lower()
_billing_sid = str(st.query_params.get("session_id", "")).strip()
if _billing_flag == "success" and _billing_sid and not is_read_only_demo():
    if st.session_state.get("_last_verified_checkout_sid") != _billing_sid:
        ok_sync, msg_sync = billing.verify_and_sync_checkout_session(_billing_sid, ws_id)
        st.session_state._last_verified_checkout_sid = _billing_sid
        st.session_state._billing_return_flash = ("success" if ok_sync else "warning", msg_sync)
        st.query_params.pop("billing", None)
        st.query_params.pop("session_id", None)
        st.query_params.pop("plan", None)
elif _billing_flag == "canceled":
    st.session_state._billing_return_flash = (
        "info",
        "Stripe Checkout was canceled. Your workspace remains active on its current plan.",
    )
    st.query_params.pop("billing", None)
    st.query_params.pop("session_id", None)
    st.query_params.pop("plan", None)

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
    # Clear sidebar Q&A history automatically if workspace changed
    if st.session_state.get("_visk_help_ws") != ws_id:
        st.session_state._visk_help_ws = ws_id
        st.session_state.visk_help_history = []

    with st.expander("Ask Visk Help", icon=":material/help:", expanded=False):
        gemini_cfg = ai_engine.get_gemini_config()
        if gemini_cfg is None:
            st.caption("Set `GEMINI_API_KEY` in Railway Variables to enable live AI Q&A.")
            st.markdown(
                "**Quick-start workflow:**\n"
                "1. **Radar:** Sync USASpending/SAM.gov or click *Inspect* for `.ics` alerts.\n"
                "2. **Bid / No-Bid:** Score 8 factors & model wrap-rate PTW.\n"
                "3. **RFP Shredder:** Upload PDF/TXT for deterministic page/FAR citations.\n"
                "4. **Teaming Hub:** Verify FAR 52.219-14 50% workshare compliance.\n"
                "5. **Proposal Studio:** Draft, save as *Final Ready*, & export audited PDFs."
            )
        else:
            with st.form("visk_help_form", clear_on_submit=True):
                visk_q = st.text_input(
                    "Ask how to use any GHB feature",
                    placeholder="e.g. How does FAR 52.219-14 SSE work?",
                    label_visibility="collapsed",
                    key="visk_help_input",
                )
                if st.form_submit_button("Ask Visk", type="primary", width="stretch"):
                    if visk_q.strip():
                        with st.spinner("Visk is checking the playbook..."):
                            ans, err = ai_engine.ask_visk_help(visk_q, gemini_cfg=gemini_cfg)
                        hist = list(st.session_state.get("visk_help_history", []))
                        hist.append(
                            {
                                "q": visk_q.strip(),
                                "a": ans if ans else f"Unable to answer right now: {err}",
                            }
                        )
                        st.session_state.visk_help_history = hist[-6:]

            for item in reversed(st.session_state.get("visk_help_history", [])):
                st.markdown(f"**Q:** {item['q']}")
                st.caption(item["a"])
                st.divider()

    st.space("small")
    mode_tag = "Read-Only Demo" if is_read_only_demo() else ("Demo Sandbox" if ws_id == "demo" else "Live Workspace")
    sub_info = db.get_workspace_subscription(ws_id)
    plan_meta = billing.PLAN_CATALOG.get(str(sub_info.get("plan_tier", "trial")), billing.PLAN_CATALOG["trial"])
    trial_info = billing.get_trial_status(sub_info)
    user_email_now = auth.current_user_email()
    user_role_now = auth.current_user_role().replace("_", " ").title()
    user_line = f"User: `{user_email_now}` ({user_role_now})  \n" if user_email_now else f"Role: **{user_role_now}**  \n"
    st.caption(
        f"**{company.get('company_name', 'Your Company')}**  \n"
        f"Workspace: `{ws_id}` ({mode_tag})  \n"
        f"{user_line}"
        f"Plan: **{plan_meta['name']}** (`{sub_info.get('status', 'trialing')}`)  \n"
        f"{company.get('certifications', '')} · {company.get('clearance_level', '')}"
    )
    if trial_info["is_trial"] and not is_read_only_demo():
        days_rem = trial_info["days_remaining"]
        t_days = billing.get_trial_days()
        if trial_info["is_expired"]:
            st.warning(f"Your {t_days}-day Capture Trial has ended. Upgrade to restore capture tools.")
        elif days_rem is not None:
            st.info(f"{t_days}-Day Trial · **{days_rem} day(s) remaining**")
        if st.button("Upgrade Plan", icon=":material/workspace_premium:", type="primary", width="stretch", key="sidebar_upgrade_btn"):
            st.switch_page("app_pages/company_profile.py")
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
        st.session_state.visk_help_history = []
        auth.lock_all_workspaces()
        st.rerun()

_flash = st.session_state.pop("_billing_return_flash", None)
if _flash:
    _lvl, _fmsg = _flash
    if _lvl == "success":
        st.success(_fmsg, title="Subscription activated")
    elif _lvl == "warning":
        st.warning(_fmsg, title="Billing sync notice")
    else:
        st.info(_fmsg, title="Stripe Checkout")

if is_read_only_demo():
    st.info(
        "You are viewing the isolated `demo` workspace in Read-Only mode. Explore Radar, BOE pricing, RFP shredding, "
        "and exports freely without modifying any real workspace data.",
        title="Shareable Demo Sandbox (Read-Only)",
    )
elif not auth.can_write_data():
    st.info(
        f"Signed in as `{auth.current_user_email()}` with the **Reviewer** role (read-only access). "
        "You can inspect capture briefs, run offline Red-Team checks, and download watermarked draft exports.",
        title="Reviewer Role (Read-Only)",
    )

# Hard subscription / trial paywall enforcement (keeps Company Profile & Billing accessible for upgrade/backup)
is_locked, lock_reason = billing.is_workspace_access_locked(sub_info, ws_id)
if is_locked and current_page.url_path != "profile":
    st.error(lock_reason, title="Subscription required to continue")
    with st.container(border=True):
        st.subheader("Restore full access to Golden Hour Bid", icon=":material/workspace_premium:")
        st.markdown(
            f"- **Capture Growth (\\$1,495/mo · 5 seats):** {billing.get_trial_days()}-day free Stripe trial (\\$0 due today, auto-bills monthly unless canceled in 1 click).\n"
            "- **Enterprise Command (\\$2,995/mo · 25 seats):** Multi-team RBAC, priority SLA, custom retention.\n"
            "- **Full Data Ownership:** You can still open **Company Profile** to download a complete JSON backup of your workspace."
        )
        if st.button("Go to Subscription & Billing", type="primary", icon=":material/payments:", key="paywall_goto_billing"):
            st.switch_page("app_pages/company_profile.py")
    st.stop()

st.header(current_page.title, icon=current_page.icon, anchor=False)
current_page.run()
