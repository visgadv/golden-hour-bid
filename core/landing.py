"""Golden Hour Bid — Executive Public Landing Page & Self-Serve Conversion Gate."""

from __future__ import annotations

import html
import os
from typing import Any

import streamlit as st

from core import alerts, auth, billing, compliance_legal, db
from core.theme import THEME_STATIC_URL, apply_golden_hour_bid_theme, get_active_theme_mode
from core.visk_assets import load_visk_avatar_data_uri


def _inject_landing_css(is_light: bool) -> None:
    """Inject executive landing-page styling layered cleanly atop Golden Hour City theme."""
    card_bg = "rgba(255, 253, 247, 0.90)" if is_light else "rgba(18, 16, 39, 0.84)"
    card_bg_strong = "rgba(255, 253, 247, 0.96)" if is_light else "rgba(21, 19, 43, 0.93)"
    border_col = "rgba(122, 84, 16, 0.24)" if is_light else "rgba(233, 185, 73, 0.24)"
    border_gold = "rgba(184, 134, 42, 0.72)" if is_light else "rgba(233, 185, 73, 0.68)"
    sub_col = "#4E4663" if is_light else "#C5BDD9"
    pill_bg = "rgba(122, 84, 16, 0.10)" if is_light else "rgba(233, 185, 73, 0.12)"
    pill_text = "#7A5410" if is_light else "#F6D98A"
    hero_overlay = (
        "linear-gradient(105deg, rgba(251,246,234,0.95) 0%, rgba(251,246,234,0.84) 50%, rgba(251,246,234,0.34) 100%)"
        if is_light
        else "linear-gradient(105deg, rgba(11,10,26,0.95) 0%, rgba(16,14,38,0.82) 52%, rgba(11,10,26,0.35) 100%)"
    )

    st.markdown(
        f"""
        <style>
        .ghb-land-hero {{
            position: relative;
            overflow: hidden;
            border-radius: 18px;
            border: 1px solid {border_gold};
            background: {card_bg_strong};
            box-shadow: 0 24px 64px rgba(0, 0, 0, 0.34), 0 0 0 1px rgba(233, 185, 73, 0.18);
            margin-bottom: 1.25rem;
        }}
        .ghb-land-hero-bg {{
            position: absolute;
            inset: 0;
            width: 100%;
            height: 100%;
            object-fit: cover;
            object-position: center 52%;
            opacity: 0.78;
            z-index: 0;
        }}
        .ghb-land-hero::after {{
            content: "";
            position: absolute;
            inset: 0;
            background: {hero_overlay};
            z-index: 1;
        }}
        .ghb-land-hero-body {{
            position: relative;
            z-index: 2;
            padding: 2.2rem 2.3rem 1.9rem 2.3rem;
            max-width: 820px;
        }}
        .ghb-land-eyebrow {{
            display: inline-flex;
            align-items: center;
            gap: 0.5rem;
            padding: 0.28rem 0.72rem;
            border-radius: 999px;
            background: {pill_bg};
            border: 1px solid {border_col};
            font-family: var(--ghi-font-mono);
            font-size: 0.72rem;
            font-weight: 600;
            letter-spacing: 0.12em;
            text-transform: uppercase;
            color: {pill_text};
            margin-bottom: 0.85rem;
        }}
        .ghb-land-title {{
            font-family: var(--ghi-font-display);
            font-size: clamp(2.0rem, 3.6vw, 3.15rem);
            font-weight: 700;
            line-height: 1.08;
            letter-spacing: 0.02em;
            margin: 0 0 0.75rem 0;
            background: var(--ghi-gradient-gold-text);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
        }}
        .ghb-land-sub {{
            font-size: 1.04rem;
            line-height: 1.55;
            color: {sub_col};
            margin: 0 0 1.2rem 0;
            max-width: 680px;
        }}
        .ghb-land-pills {{
            display: flex;
            flex-wrap: wrap;
            gap: 0.45rem;
        }}
        .ghb-kpi-strip {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
            gap: 0.75rem;
            margin-bottom: 1.35rem;
        }}
        .ghb-kpi-box {{
            background: {card_bg};
            backdrop-filter: blur(12px);
            border: 1px solid {border_col};
            border-radius: 14px;
            padding: 0.95rem 1.05rem;
        }}
        .ghb-kpi-num {{
            font-family: var(--ghi-font-display);
            font-size: 1.45rem;
            font-weight: 700;
            color: var(--ghi-primary);
            line-height: 1.1;
        }}
        .ghb-kpi-lbl {{
            font-size: 0.79rem;
            color: {sub_col};
            margin-top: 0.25rem;
            line-height: 1.35;
        }}
        .ghb-feature-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(230px, 1fr));
            gap: 0.85rem;
            margin-bottom: 1.35rem;
        }}
        .ghb-feature-card {{
            background: {card_bg};
            backdrop-filter: blur(12px);
            border: 1px solid {border_col};
            border-radius: 14px;
            padding: 1.05rem 1.1rem;
            transition: border-color 0.2s ease, transform 0.2s ease;
        }}
        .ghb-feature-card:hover {{
            border-color: {border_gold};
            transform: translateY(-2px);
        }}
        .ghb-feature-kicker {{
            font-family: var(--ghi-font-mono);
            font-size: 0.68rem;
            letter-spacing: 0.1em;
            text-transform: uppercase;
            color: {pill_text};
            margin-bottom: 0.3rem;
        }}
        .ghb-feature-title {{
            font-family: var(--ghi-font-display);
            font-size: 1.02rem;
            font-weight: 700;
            color: var(--ghi-text);
            margin-bottom: 0.35rem;
        }}
        .ghb-feature-desc {{
            font-size: 0.84rem;
            line-height: 1.45;
            color: {sub_col};
        }}
        .ghb-price-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 0.85rem;
            margin-bottom: 1.25rem;
        }}
        .ghb-price-card {{
            background: {card_bg};
            backdrop-filter: blur(12px);
            border: 1px solid {border_col};
            border-radius: 14px;
            padding: 1.1rem 1.15rem;
            display: flex;
            flex-direction: column;
            justify-content: space-between;
        }}
        .ghb-price-card.featured {{
            border: 1.5px solid {border_gold};
            box-shadow: 0 0 0 1px rgba(233, 185, 73, 0.22), 0 12px 30px rgba(0, 0, 0, 0.24);
        }}
        .ghb-price-tag {{
            font-family: var(--ghi-font-mono);
            font-size: 0.68rem;
            letter-spacing: 0.1em;
            text-transform: uppercase;
            color: {pill_text};
        }}
        .ghb-price-name {{
            font-family: var(--ghi-font-display);
            font-size: 1.1rem;
            font-weight: 700;
            color: var(--ghi-text);
            margin-top: 0.2rem;
        }}
        .ghb-price-amt {{
            font-family: var(--ghi-font-display);
            font-size: 1.7rem;
            font-weight: 700;
            color: var(--ghi-primary);
            margin: 0.35rem 0;
        }}
        .ghb-price-amt span {{
            font-family: var(--ghi-font-ui);
            font-size: 0.8rem;
            color: {sub_col};
            font-weight: 500;
        }}
        .ghb-price-list {{
            margin: 0.45rem 0 0 0;
            padding-left: 1.05rem;
            font-size: 0.81rem;
            line-height: 1.5;
            color: {sub_col};
        }}
        .ghb-compare-box {{
            background: {card_bg};
            backdrop-filter: blur(12px);
            border: 1px solid {border_col};
            border-radius: 14px;
            padding: 1.0rem 1.15rem;
            margin-bottom: 1rem;
        }}
        .ghb-compare-table {{
            width: 100%;
            border-collapse: collapse;
            font-size: 0.82rem;
            margin-top: 0.5rem;
        }}
        .ghb-compare-table th, .ghb-compare-table td {{
            text-align: left;
            padding: 0.48rem 0.55rem;
            border-bottom: 1px solid {border_col};
        }}
        .ghb-compare-table th {{
            font-family: var(--ghi-font-mono);
            font-size: 0.72rem;
            text-transform: uppercase;
            letter-spacing: 0.08em;
            color: {pill_text};
        }}
        .ghb-compare-table td {{
            color: {sub_col};
        }}
        .ghb-compare-table td.ghb-win {{
            color: var(--ghi-text);
            font-weight: 600;
        }}
        .ghb-visk-welcome {{
            display: flex;
            align-items: center;
            gap: 0.85rem;
            padding: 0.85rem 1rem;
            border-radius: 12px;
            background: {pill_bg};
            border: 1px solid {border_col};
            margin-bottom: 0.9rem;
        }}
        .ghb-visk-welcome img {{
            width: 52px;
            height: 52px;
            border-radius: 999px;
            object-fit: cover;
            object-position: center 20%;
            border: 2px solid var(--ghi-primary);
            flex-shrink: 0;
        }}
        .ghb-legal-footer {{
            margin-top: 1.75rem;
            padding: 1.15rem 1.3rem;
            border-radius: 14px;
            background: {card_bg};
            border-top: 1.5px solid {border_gold};
            border-left: 1px solid {border_col};
            border-right: 1px solid {border_col};
            border-bottom: 1px solid {border_col};
            color: {sub_col};
            font-size: 0.77rem;
            line-height: 1.52;
        }}
        .ghb-legal-footer-top {{
            display: flex;
            flex-wrap: wrap;
            justify-content: space-between;
            align-items: center;
            gap: 0.6rem;
            padding-bottom: 0.65rem;
            margin-bottom: 0.65rem;
            border-bottom: 1px solid {border_col};
        }}
        .ghb-legal-brand {{
            font-family: var(--ghi-font-display);
            font-weight: 700;
            font-size: 0.88rem;
            color: var(--ghi-text);
        }}
        .ghb-legal-meta {{
            font-family: var(--ghi-font-mono);
            font-size: 0.70rem;
            letter-spacing: 0.05em;
            color: {pill_text};
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_public_landing_and_gate(ws_id: str) -> None:
    """Render the executive Golden Hour Bid marketing storefront & multi-tenant access gate."""
    mode = get_active_theme_mode()
    is_light = mode == "light"
    visk_uri = load_visk_avatar_data_uri(workspace_id="default")

    apply_golden_hour_bid_theme(
        visk_avatar_url=visk_uri,
        visk_note="Perimeter locked • Ready for capture",
        mode=mode,
        workspace_id=ws_id,
        show_hero=False,
    )
    _inject_landing_css(is_light)

    # Top bar: subtle theme toggle in sidebar so visitors can preview Dark & Light modes
    with st.sidebar:
        st.caption("**Golden Hour Bid**  \nFederal GovCon Capture & Proposal Intelligence")
        st.divider()
        light_toggle = st.toggle("Light mode", value=is_light, key="ghb_landing_light_toggle")
        desired_mode = "light" if light_toggle else "dark"
        if desired_mode != mode:
            st.session_state.ghb_theme_mode = desired_mode
            st.rerun()
        st.caption(
            "Security posture: **Multi-Tenant Isolated**  \n"
            "AI Data Policy: **Zero Model Training**  \n"
            "Audit Trail: **SHA-256 Hash-Chained**"
        )

    # 1. Executive Hero Showcase
    st.markdown(
        f"""
        <div class="ghb-land-hero">
            <img class="ghb-land-hero-bg" src="{THEME_STATIC_URL}/art/golden-hour-bid-promenade.jpeg" alt="Golden Hour Bid Capitol Promenade" />
            <div class="ghb-land-hero-body">
                <div class="ghb-land-eyebrow">
                    BUILT FOR FEDERAL GOVERNMENT CONTRACTORS TIRED OF CLUNKY BIDDING PORTALS
                </div>
                <h1 class="ghb-land-title">Win Federal Contracts Before the RFP Drops.</h1>
                <p class="ghb-land-sub">
                    Purpose-built for Federal Government Contractors (8(a), SDVOSB, HUBZone, WOSB &amp; Small/Mid Primes).
                    Unify live SAM.gov, USASpending &amp; GSA CALC+ intelligence, deterministic Section C/L/M RFP shredding
                    (Federal &amp; SLED PDF/Word RFPs), FAR 52.219-14 teaming compliance, Shipley Red-Team AI grading, and
                    boardroom-ready <code>.docx</code> &amp; watermarked PDF exports inside one isolated workspace.
                </p>
                <div class="ghb-land-pills">
                    <span class="ghi-badge ghi-badge-gold">Zero-Training AI Guarantee</span>
                    <span class="ghi-badge ghi-badge-purple">Shipley Red-Team &amp; Section M Grader</span>
                    <span class="ghi-badge ghi-badge-success">SHA-256 Hash-Chained Audit Vault</span>
                    <span class="ghi-badge ghi-badge-gold">Live SAM.gov + GSA CALC+</span>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # 1b. Executive Demo & Sandbox Action Bar (high-ticket GovCon conversion bar)
    booking_url = os.environ.get("GHB_DEMO_BOOKING_URL", "").strip()
    has_booking_url = booking_url.startswith("https://") or booking_url.startswith("http://")
    cta_c1, cta_c2, cta_c3 = st.columns([1.3, 1.3, 1.4], vertical_alignment="center")
    with cta_c1:
        if has_booking_url:
            st.link_button(
                "Book a 10-Min Live Demo",
                booking_url,
                type="primary",
                icon=":material/calendar_month:",
                width="stretch",
            )
        else:
            with st.popover("Book a 10-Min Live Demo", type="primary", icon=":material/calendar_month:", width="stretch"):
                st.caption("See Golden Hour Bid run live against your primary NAICS code.")
                with st.form("landing_demo_request_form", clear_on_submit=True):
                    dr_name = st.text_input("Your name", placeholder="Alex Morgan")
                    dr_email = st.text_input("Work email", placeholder="alex@yourgovcon.com")
                    dr_company = st.text_input("Company name", placeholder="Apex Federal Solutions LLC")
                    dr_naics = st.text_input("Primary NAICS", placeholder="e.g. 541512")
                    dr_note = st.text_input("Preferred time / target agency", placeholder="Tue/Thu afternoons EST · DHS or VA")
                    if st.form_submit_button("Request 10-Min Demo", type="primary", width="stretch"):
                        if not dr_email.strip() or "@" not in dr_email:
                            st.error("Please enter a valid work email.")
                        else:
                            db.log_audit_event(
                                "default",
                                "demo_booking_requested",
                                "lead",
                                dr_email.strip().lower(),
                                metadata={
                                    "name": dr_name.strip()[:120],
                                    "company": dr_company.strip()[:160],
                                    "naics": dr_naics.strip()[:32],
                                    "note": dr_note.strip()[:240],
                                },
                                actor="public_landing",
                            )
                            alerts.notify_owner_email(
                                f"[GHB Demo Lead] {dr_company.strip() or dr_email.strip()} (NAICS {dr_naics.strip() or 'N/A'})",
                                f"New 10-Min Demo Request on goldenhourbid.com:\n\n"
                                f"Name: {dr_name.strip()}\n"
                                f"Email: {dr_email.strip()}\n"
                                f"Company: {dr_company.strip()}\n"
                                f"Primary NAICS: {dr_naics.strip()}\n"
                                f"Notes: {dr_note.strip()}",
                            )
                            st.success("Demo request received! We'll send your 10-minute calendar invite shortly.")
    with cta_c2:
        if db.is_demo_mode_allowed():
            if st.button(
                "Explore Live Demo Sandbox",
                icon=":material/visibility:",
                type="secondary",
                width="stretch",
                key="hero_open_demo_btn",
            ):
                db.seed_workspace_sample_bids("demo", reset_existing=False)
                st.session_state.workspace_id = "demo"
                st.session_state.demo_read_only = True
                st.session_state.pop("selected_opp_id", None)
                st.rerun()
        else:
            st.caption(f"Launch a free {billing.get_trial_days()}-day isolated workspace on the right.")
    with cta_c3:
        st.caption(
            f"**{billing.get_trial_days()}-Day Free Trial · Auto-Bills via Stripe or Cancel Anytime**  \n"
            "Capture Growth **\\$1,495/mo** · Enterprise **\\$2,995/mo**"
        )

    # 2. Executive Value Strip
    st.markdown(
        """
        <div class="ghb-kpi-strip">
            <div class="ghb-kpi-box">
                <div class="ghb-kpi-num">10x Faster</div>
                <div class="ghb-kpi-lbl">RFP shredding with exact page, section, and FAR/DFARS clause citations—including scanned PDFs.</div>
            </div>
            <div class="ghb-kpi-box">
                <div class="ghb-kpi-num">60 Seconds</div>
                <div class="ghb-kpi-lbl">Shipley Red-Team SSEB critique, compliance matrix scoring, and Executive Capture Gate Brief PDF.</div>
            </div>
            <div class="ghb-kpi-box">
                <div class="ghb-kpi-num">One-Click .docx</div>
                <div class="ghb-kpi-lbl">Export editable Proposal Volumes, Mutual NDAs, and FAR 52.219-14 Teaming Agreements directly.</div>
            </div>
            <div class="ghb-kpi-box">
                <div class="ghb-kpi-num">~75% Savings</div>
                <div class="ghb-kpi-lbl">Replaces fragmented $50k+/yr GovCon radar + AI proposal seats starting at $1,495/mo.</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # 3. Split Conversion Layout: Left (Capabilities, Pricing, Comparison) | Right (Trial & Sign-In Gate)
    left_col, right_col = st.columns([1.45, 1.0], gap="large")

    with right_col:
        with st.container(border=True):
            safe_visk = html.escape(visk_uri or f"{THEME_STATIC_URL}/art/visk_default.png", quote=True)
            st.markdown(
                f"""
                <div class="ghb-visk-welcome">
                    <img src="{safe_visk}" alt="Visk" />
                    <div>
                        <div class="visk-name">Visk on Watch · Access Gate</div>
                        <div class="visk-note">Launch your isolated {billing.get_trial_days()}-day workspace or unlock an existing team tenant.</div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            if auth.is_auth_misconfigured_for_prod():
                st.error(
                    "Production fail-closed mode is active, but neither `GHB_WORKSPACE_KEYS` nor `GHB_ACCESS_KEY` is configured. "
                    "Set `GHB_WORKSPACE_KEYS=workspace:strong-secret` in your Railway environment variables and redeploy.",
                    title="Access keys required in production",
                )
            else:
                trial_days = billing.get_trial_days()
                signup_enabled = auth.is_self_serve_signup_enabled()
                tab_labels: list[str] = []
                if signup_enabled:
                    tab_labels.append(f"Start {trial_days}-Day Trial")
                tab_labels.extend(["Team Sign In", "Workspace Key"])
                gate_tabs = st.tabs(tab_labels)

                tab_idx = 0
                if signup_enabled:
                    with gate_tabs[tab_idx]:
                        st.caption(f"Includes 3 seats, 10 starter GovCon bids & 15 AI calls/day for {trial_days} days.")
                        with st.form("self_serve_signup_form"):
                            su_company = st.text_input("Company legal name", placeholder="Apex Federal Solutions LLC")
                            su_slug = st.text_input("Workspace ID slug", placeholder="apex-federal")
                            sc1, sc2 = st.columns(2)
                            su_name = sc1.text_input("Your full name", placeholder="Jordan Rivera")
                            su_email = sc2.text_input("Work email", placeholder="jordan@apexfederal.com")
                            su_pw = st.text_input("Create password (min 10 chars)", type="password")
                            su_seed = st.checkbox(
                                "Pre-load 10 starter GovCon sample bids for instant evaluation",
                                value=True,
                            )
                            su_terms = st.checkbox(
                                f"I agree to the Golden Hour Bid Terms, Privacy Policy, SLA, and Zero-Training AI Guarantee (v{compliance_legal.CURRENT_TERMS_VERSION})."
                            )
                            if st.form_submit_button(f"Launch {trial_days}-Day Free Workspace", type="primary", width="stretch"):
                                if not su_terms:
                                    st.error(
                                        "Please accept the Terms, Privacy & Zero-Training AI Guarantee to continue.",
                                        title="Agreement required",
                                    )
                                else:
                                    try:
                                        new_user = db.self_serve_signup_workspace(
                                            su_slug,
                                            su_company,
                                            su_email,
                                            su_name,
                                            su_pw,
                                            terms_version=compliance_legal.CURRENT_TERMS_VERSION,
                                            seed_starter=su_seed,
                                        )
                                        alerts.notify_owner_email(
                                            f"[GHB New Signup] {su_company.strip()} ({new_user['workspace_id']})",
                                            f"New self-serve {trial_days}-day trial workspace created:\n\n"
                                            f"Company: {su_company.strip()}\n"
                                            f"Workspace: {new_user['workspace_id']}\n"
                                            f"Admin: {su_name.strip()} <{new_user['email']}>",
                                        )
                                        auth.authorize_new_signup_session(new_user)
                                        st.session_state.pop("selected_opp_id", None)
                                        st.rerun()
                                    except ValueError as exc:
                                        st.error(str(exc), title="Signup error")
                    tab_idx += 1

                with gate_tabs[tab_idx]:
                    with st.form("email_user_login_gate"):
                        login_email = st.text_input("Work email", placeholder="capture.lead@yourcompany.com")
                        login_pw = st.text_input("Password", type="password", placeholder="Enter your password...")
                        if st.form_submit_button("Sign in with email", type="primary", width="stretch"):
                            ok_em, err_em = auth.verify_and_authorize_email(login_email, login_pw)
                            if ok_em:
                                st.session_state.pop("selected_opp_id", None)
                                st.rerun()
                            else:
                                st.error(err_em, title="Sign-in failed")

                    with st.expander("Forgot password?", expanded=False):
                        st.caption("Request an 8-character reset code by email (valid for 15 minutes), or ask your Workspace Admin.")
                        with st.form("pw_reset_request_form", clear_on_submit=True):
                            pr_email = st.text_input("Registered work email", placeholder="you@company.com")
                            if st.form_submit_button("Email reset code", type="secondary", width="stretch"):
                                code, r_ws, r_name = db.create_password_reset_code(pr_email)
                                if code:
                                    ok_mail, _ = alerts.send_transactional_email(
                                        pr_email.strip(),
                                        "Golden Hour Bid — Password Reset Code",
                                        f"Hi {r_name},\n\nYour Golden Hour Bid password reset code for workspace '{r_ws}' is:\n\n"
                                        f"    {code}\n\nThis code expires in 15 minutes. If you did not request this, ignore this email.",
                                    )
                                    if not ok_mail:
                                        st.info("SMTP email is not yet configured on this server. Ask your Workspace Admin to reset your password in Company Profile → Team Members.")
                                # Always show neutral confirmation to prevent account enumeration
                                st.success("If that work email is active and SMTP is configured, a 15-minute reset code has been sent.")
                        with st.form("pw_reset_confirm_form", clear_on_submit=True):
                            pc_email = st.text_input("Work email", placeholder="you@company.com", key="pc_email")
                            pc_code = st.text_input("8-character reset code", placeholder="A1B2C3D4", key="pc_code")
                            pc_new_pw = st.text_input("New password (min 10 chars)", type="password", key="pc_new_pw")
                            if st.form_submit_button("Reset password", type="primary", width="stretch"):
                                ok_r, msg_r = db.consume_password_reset_code(pc_email, pc_code, pc_new_pw)
                                if ok_r:
                                    st.success(msg_r)
                                else:
                                    st.error(msg_r)
                tab_idx += 1

                with gate_tabs[tab_idx]:
                    with st.form("workspace_auth_gate"):
                        req_ws = st.text_input("Workspace ID", value=ws_id, key="gate_ws_id")
                        req_key = st.text_input(
                            "Workspace access key",
                            type="password",
                            placeholder="Enter matching workspace key...",
                            key="gate_ws_key",
                        )
                        if st.form_submit_button("Unlock workspace", type="primary", width="stretch"):
                            wait_sec = auth.get_lockout_remaining_seconds(req_ws)
                            if wait_sec > 0:
                                st.error(
                                    f"Too many failed attempts for `{req_ws.strip() or ws_id}`. Try again in {wait_sec}s.",
                                    title="Temporarily throttled",
                                )
                            elif auth.verify_and_authorize_workspace(req_ws, req_key):
                                st.session_state.pop("selected_opp_id", None)
                                st.rerun()
                            else:
                                wait_after = auth.get_lockout_remaining_seconds(req_ws)
                                if wait_after > 0:
                                    st.error(
                                        f"Invalid Workspace ID or access key. Locked out for {wait_after}s.",
                                        title="Access denied",
                                    )
                                else:
                                    st.error("Invalid Workspace ID or access key.", title="Access denied")

            if db.is_demo_mode_allowed():
                st.divider()
                st.caption("Want to explore the full dashboard before signing up?")
                if st.button(
                    "Open Interactive Read-Only Demo Sandbox",
                    icon=":material/visibility:",
                    type="secondary",
                    width="stretch",
                ):
                    db.seed_workspace_sample_bids("demo", reset_existing=False)
                    st.session_state.workspace_id = "demo"
                    st.session_state.demo_read_only = True
                    st.session_state.pop("selected_opp_id", None)
                    st.rerun()

        with st.expander("B2B Terms, Non-CUI Acceptable Use, Liability & Zero-Training AI", icon=":material/verified_user:", expanded=False):
            st.markdown(
                "- **100% Customer Data Ownership:** Your RFPs, indirect wrap rates, CPARS, and teaming terms stay strictly inside your isolated workspace.\n"
                "- **Zero Model Training:** Prompts and documents sent to optional AI features are never retained to train foundation models.\n"
                "- **Decision-Support & Non-CUI Notice:** Draft `.docx` NDAs, Teaming Agreements, and AI outputs require customer review prior to submission. Standard cloud tier is for non-classified / non-CUI / non-ITAR capture.\n"
                "- **7-Day Auto-Billing Trial & Cancel Anytime:** First-time Stripe plans include 7 days free ($0 today), auto-renewing monthly unless canceled in 1 click via Stripe Billing Portal.\n"
                "- **Tamper-Evident Audit Chain & Right to Delete:** SHA-256 hash-chained audit logs, full JSON backup, and Admin one-click workspace purge anytime."
            )
            st.download_button(
                "Download Full B2B Terms & Disclaimers (.md)",
                data=lambda: compliance_legal.build_b2b_terms_markdown(),
                file_name=f"golden_hour_bid_b2b_terms_v{compliance_legal.CURRENT_TERMS_VERSION}.md",
                mime="text/markdown",
                icon=":material/gavel:",
                key="landing_dl_b2b_terms",
            )

    with left_col:
        st.markdown(
            """
            <div class="ghb-feature-grid">
                <div class="ghb-feature-card">
                    <div class="ghb-feature-kicker">01 · Capture Intelligence</div>
                    <div class="ghb-feature-title">Golden Hour Radar</div>
                    <div class="ghb-feature-desc">Live SAM.gov &amp; USASpending sync for Sources Sought, RFIs, and expiring recompetes—with 48h/24h <code>.ics</code> deadline exports and Slack/SMTP capture digests.</div>
                </div>
                <div class="ghb-feature-card">
                    <div class="ghb-feature-kicker">02 · Gate Review &amp; PTW</div>
                    <div class="ghb-feature-title">Bid/No-Bid, Wrap-Rate BOE &amp; GSA CALC+</div>
                    <div class="ghb-feature-desc">Weighted 8-factor PWin scorecard, live GSA CALC+ federal hourly rate benchmarks, Base + 4 Option Year escalation with ODCs, and 1-click Executive Capture Gate Brief PDFs.</div>
                </div>
                <div class="ghb-feature-card">
                    <div class="ghb-feature-kicker">03 · Compliance Matrix</div>
                    <div class="ghb-feature-title">RFP Shredder, CO Q&amp;A &amp; Amendment Diff</div>
                    <div class="ghb-feature-desc">Shreds PDF, Word <code>.docx</code>, and scanned RFPs into Section C/L/M citations, auto-drafts formal Contracting Officer Q&amp;As (<code>.docx</code>), and diffs Amendment 0001/0002 changes.</div>
                </div>
                <div class="ghb-feature-card">
                    <div class="ghb-feature-kicker">04 · Set-Aside Strategy</div>
                    <div class="ghb-feature-title">Teaming &amp; FAR 52.219-14 Hub</div>
                    <div class="ghb-feature-desc">Matches 8(a), SDVOSB, HUBZone, and WOSB partners, validates the 50% Limitations on Subcontracting rule, and exports editable <code>.docx</code> NDAs &amp; Teaming Agreements.</div>
                </div>
                <div class="ghb-feature-card">
                    <div class="ghb-feature-kicker">05 · Proposal Execution</div>
                    <div class="ghb-feature-title">Proposal Studio, 1-Pager &amp; Red-Team AI</div>
                    <div class="ghb-feature-desc">1-click agency-tailored Federal Capability Statement PDFs, Sources Sought RFI responses, Shipley Section M grading, and watermarked <code>.docx</code>/PDF proposal packages.</div>
                </div>
                <div class="ghb-feature-card">
                    <div class="ghb-feature-kicker">06 · Governance</div>
                    <div class="ghb-feature-title">RBAC &amp; Audit-Verified Vault</div>
                    <div class="ghb-feature-desc">4-role team access (Admin, Capture Manager, Proposal Writer, Reviewer), server-verified Final Ready gating, SHA-256 export footers, and isolated JSON backup/restore.</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # Transparent Pricing Section (Monthly / Annual Toggle — 2 Months Free Annual)
        trial_p: dict[str, Any] = billing.PLAN_CATALOG["trial"]
        growth_p: dict[str, Any] = billing.PLAN_CATALOG["growth"]
        ent_p: dict[str, Any] = billing.PLAN_CATALOG["enterprise"]
        price_cadence = st.segmented_control(
            "Pricing billing cadence",
            ["Monthly", "Annual (Save 2 Months)"],
            default="Monthly",
            selection_mode="single",
            label_visibility="collapsed",
            key="ghb_landing_price_cadence",
        ) or "Monthly"
        show_annual = price_cadence.startswith("Annual")
        growth_amt_html = (
            f"${int(growth_p['price_annual_usd']):,} <span>/ year · Save $2,990</span>"
            if show_annual
            else f"${int(growth_p['price_monthly_usd']):,} <span>/ month</span>"
        )
        ent_amt_html = (
            f"${int(ent_p['price_annual_usd']):,} <span>/ year · Save $5,990</span>"
            if show_annual
            else f"${int(ent_p['price_monthly_usd']):,} <span>/ month</span>"
        )
        st.markdown(
            f"""
            <div class="ghb-price-grid">
                <div class="ghb-price-card">
                    <div>
                        <div class="ghb-price-tag">Evaluate Risk-Free</div>
                        <div class="ghb-price-name">{html.escape(trial_p["name"])}</div>
                        <div class="ghb-price-amt">$0 <span>/ {billing.get_trial_days()} days</span></div>
                        <ul class="ghb-price-list">
                            <li>Up to {int(trial_p["seat_limit"])} team seats</li>
                            <li>10 pre-loaded sample GovCon bids</li>
                            <li>15 live AI calls/day + unlimited offline tools</li>
                            <li>Upgrade to Stripe 7-day auto-trial anytime</li>
                        </ul>
                    </div>
                </div>
                <div class="ghb-price-card featured">
                    <div>
                        <div class="ghb-price-tag">Most Popular · Small Business Primes</div>
                        <div class="ghb-price-name">{html.escape(growth_p["name"])}</div>
                        <div class="ghb-price-amt">{growth_amt_html}</div>
                        <ul class="ghb-price-list">
                            <li>Up to {int(growth_p["seat_limit"])} seats with RBAC</li>
                            <li>Live SAM.gov &amp; USASpending sync</li>
                            <li>.docx Proposal, NDA &amp; Teaming exports</li>
                            <li>Shipley Red-Team AI + Vision OCR</li>
                            <li>Slack &amp; SMTP Capture Alert Digests</li>
                        </ul>
                    </div>
                </div>
                <div class="ghb-price-card">
                    <div>
                        <div class="ghb-price-tag">Multi-Team Capture Orgs</div>
                        <div class="ghb-price-name">{html.escape(ent_p["name"])}</div>
                        <div class="ghb-price-amt">{ent_amt_html}</div>
                        <ul class="ghb-price-list">
                            <li>Up to {int(ent_p["seat_limit"])} seats across capture teams</li>
                            <li>Custom retention (90–730 days)</li>
                            <li>Priority SLA &amp; DPA Trust Package</li>
                            <li>Dedicated PostgreSQL deployment ready</li>
                        </ul>
                    </div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # Anchor Comparison Table vs Legacy Stack
        st.markdown(
            """
            <div class="ghb-compare-box">
                <div class="ghb-feature-kicker">Why Capture Teams Switch</div>
                <div class="ghb-feature-title">One Sovereign Command Center vs. Fragmented Legacy GovCon Tools</div>
                <table class="ghb-compare-table">
                    <thead>
                        <tr>
                            <th>Capability</th>
                            <th>Golden Hour Bid</th>
                            <th>Legacy Radar + AI Proposal Stack</th>
                        </tr>
                    </thead>
                    <tbody>
                        <tr>
                            <td>Annual Investment (5-seat team)</td>
                            <td class="ghb-win">$17,940 / yr (all-in, monthly flex)</td>
                            <td>$45,000 – $95,000+ / yr (multi-year lock-in)</td>
                        </tr>
                        <tr>
                            <td>Radar + PTW + Shredder + Teaming + Studio</td>
                            <td class="ghb-win">Unified in 1 workspace</td>
                            <td>3–4 separate tools &amp; spreadsheets</td>
                        </tr>
                        <tr>
                            <td>FAR 52.219-14 Workshare &amp; .docx NDA/TA</td>
                            <td class="ghb-win">Built-in &amp; 1-click export</td>
                            <td>Manual legal templates</td>
                        </tr>
                        <tr>
                            <td>Audit Integrity &amp; Final Ready Watermark</td>
                            <td class="ghb-win">SHA-256 hash-chained &amp; server-verified</td>
                            <td>Not included</td>
                        </tr>
                    </tbody>
                </table>
            </div>
            """,
            unsafe_allow_html=True,
        )

    # 4. Executive Copyright, Non-CUI & Legal Disclaimer Footer
    legal_entity = html.escape(compliance_legal.PROVIDER_LEGAL_NAME)
    support_email = html.escape(compliance_legal.SUPPORT_EMAIL)
    terms_ver = html.escape(compliance_legal.CURRENT_TERMS_VERSION)
    st.markdown(
        f"""
        <footer class="ghb-legal-footer">
            <div class="ghb-legal-footer-top">
                <div class="ghb-legal-brand">&copy; 2026 {legal_entity} &middot; Golden Hour Studio. All rights reserved.</div>
                <div class="ghb-legal-meta">B2B Terms &amp; Privacy v{terms_ver} &middot; Zero-Training AI &middot; Contact: {support_email}</div>
            </div>
            <div>
                <strong>Non-CUI &amp; Acceptable Use Notice:</strong> Standard cloud workspaces are designed for public federal/SLED solicitations and non-classified capture workflows. Do not upload Classified data, Controlled Unclassified Information (CUI/CDI), or ITAR/EAR export-controlled technical data without a dedicated enclave agreement.<br/>
                <strong>Decision-Support Disclaimer:</strong> Draft NDAs, FAR 52.219-14 Teaming Agreements, compliance matrices, wrap-rate BOE math, and Shipley AI reviews are software decision-support workflows and do not constitute legal advice, DCAA accounting certification, or a guarantee of contract award. Customer&rsquo;s capture, pricing, and legal teams remain responsible for final review prior to submission.<br/>
                <strong>Independent Platform:</strong> SAM.gov, USASpending.gov, and GSA CALC+ are official U.S. government public data sources; Golden Hour Bid is an independent software platform not affiliated with or endorsed by the U.S. Government.
            </div>
        </footer>
        """,
        unsafe_allow_html=True,
    )
