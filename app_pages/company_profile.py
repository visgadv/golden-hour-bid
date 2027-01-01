"""Company Profile, Visk Avatar Upload, Shareable Demo Mode, SQLite WAL Diagnostics, and Live APIs."""

from __future__ import annotations

import os
import secrets

import streamlit as st

from core import ai_engine, alerts, auth, billing, compliance_legal, db, govcon_apis, outbound, pg_adapter
from core.rfp_shredder import MAX_PDF_PAGES, MAX_UPLOAD_MB
from core.scoring import calculate_wrap_multiplier
from core.ui_helpers import (
    active_workspace_id,
    cached_company_profile,
    cached_opportunities,
    card_header,
    clear_data_cache,
    guard_writable,
    is_read_only_demo,
)
from core.visk_assets import (
    resolve_visk_avatar_file,
    save_validated_visk_avatar,
)

ws_id = active_workspace_id()
company = cached_company_profile(ws_id)
diag = db.get_db_diagnostics()

st.caption(
    f"Active workspace: `{ws_id}` · Configure GovCon identity, Visk mascot asset, shareable Demo Mode, "
    "deployment guardrails, and live federal API connectors."
)

col_profile, col_ops = st.columns([3, 2])

# ==============================================================================
# LEFT: Corporate Profile + Visk Avatar Uploader
# ==============================================================================
with col_profile:
    with st.container(border=True):
        card_header("Corporate GovCon identity & indirect rates", f"Saved to persistent SQLite workspace `{ws_id}`")
        with st.form(f"company_profile_form_{ws_id}"):
            c1, c2, c3 = st.columns([2, 1, 1])
            company_name = c1.text_input("Legal business name", value=company.get("company_name", ""))
            uei = c2.text_input("SAM.gov UEI", value=company.get("uei", ""))
            cage_code = c3.text_input("CAGE code", value=company.get("cage_code", ""))

            c4, c5, c6 = st.columns([1, 2, 1])
            primary_naics = c4.text_input("Primary NAICS", value=company.get("primary_naics", ""))
            secondary_naics = c5.text_input("Secondary NAICS (comma-separated)", value=company.get("secondary_naics", ""))
            location = c6.text_input("HQ location", value=company.get("location", ""))

            c7, c8 = st.columns([2, 1])
            certifications = c7.text_input(
                "Socioeconomic certifications (comma-separated)",
                value=company.get("certifications", ""),
                help="Examples: SDVOSB, 8(a), HUBZone, WOSB, Small Business (SDB)",
            )
            clr_opts = ["None", "Public Trust", "Secret", "Top Secret", "Top Secret / SCI"]
            cur_clr = company.get("clearance_level", "Secret")
            clearance_level = c8.selectbox(
                "Facility clearance (FCL)",
                clr_opts,
                index=clr_opts.index(cur_clr) if cur_clr in clr_opts else 2,
            )

            gsa_schedules = st.text_input("Contract vehicles & schedules", value=company.get("gsa_schedules", ""))
            capabilities_summary = st.text_area("Core capabilities summary", value=company.get("capabilities_summary", ""), height=90)
            differentiators = st.text_area("Key differentiators & certifications", value=company.get("differentiators", ""), height=85)

            st.markdown("**Default GovCon indirect wrap rates**")
            r1, r2, r3, r4 = st.columns(4)
            fringe_pct = r1.number_input("Fringe (%)", 0.0, 80.0, float(company.get("fringe_rate", 0.31)) * 100.0, 0.5)
            oh_pct = r2.number_input("Overhead (%)", 0.0, 120.0, float(company.get("overhead_rate", 0.40)) * 100.0, 0.5)
            ga_pct = r3.number_input("G&A (%)", 0.0, 40.0, float(company.get("ga_rate", 0.13)) * 100.0, 0.5)
            fee_pct = r4.number_input("Target Fee (%)", 0.0, 20.0, float(company.get("target_fee", 0.08)) * 100.0, 0.5)

            wrap = calculate_wrap_multiplier(fringe_pct / 100.0, oh_pct / 100.0, ga_pct / 100.0, fee_pct / 100.0)
            st.caption(f"Compounding fully burdened wrap multiplier: **{wrap:.3f}x**")

            if st.form_submit_button(
                "Save company profile",
                type="primary",
                icon=":material/save:",
                width="stretch",
                disabled=is_read_only_demo(),
            ):
                if guard_writable("Saving company profile"):
                    db.update_company_profile(
                        {
                            "company_name": company_name.strip(),
                            "uei": uei.strip(),
                            "cage_code": cage_code.strip(),
                            "primary_naics": primary_naics.strip(),
                            "secondary_naics": secondary_naics.strip(),
                            "certifications": certifications.strip(),
                            "clearance_level": clearance_level,
                            "gsa_schedules": gsa_schedules.strip(),
                            "capabilities_summary": capabilities_summary.strip(),
                            "differentiators": differentiators.strip(),
                            "fringe_rate": fringe_pct / 100.0,
                            "overhead_rate": oh_pct / 100.0,
                            "ga_rate": ga_pct / 100.0,
                            "target_fee": fee_pct / 100.0,
                            "location": location.strip(),
                        },
                        workspace_id=ws_id,
                    )
                    clear_data_cache()
                    st.success("Company profile updated across all Golden Hour Bid modules.", title="Profile saved")

    # Visk Mascot Asset Manager
    with st.container(border=True):
        card_header(
            "Visk on Watch avatar asset",
            "Upload a PNG, JPG, or WEBP avatar (max 2 MB, auto-cropped to 128x128) or use the local static fallback.",
        )
        v_col1, v_col2 = st.columns([1, 3], vertical_alignment="center")
        active_avatar = str(resolve_visk_avatar_file(company.get("visk_avatar_path"), workspace_id=ws_id))
        v_col1.image(active_avatar, width=88, alt="Active Visk on Watch sidebar avatar")

        with v_col2:
            visk_upload = st.file_uploader(
                "Upload custom Visk avatar (PNG/JPG/WEBP, <= 2 MB)",
                type=["png", "jpg", "jpeg", "webp"],
                key=f"visk_uploader_{ws_id}",
                disabled=is_read_only_demo(),
            )
            with st.container(horizontal=True):
                if st.button(
                    "Save Visk avatar",
                    type="primary",
                    icon=":material/save:",
                    disabled=visk_upload is None or is_read_only_demo(),
                    key=f"save_visk_{ws_id}",
                ):
                    if visk_upload is not None and guard_writable("Updating Visk avatar"):
                        saved_path, err = save_validated_visk_avatar(
                            visk_upload.getvalue(), visk_upload.name, ws_id
                        )
                        if err:
                            st.error(err, title="Invalid avatar upload")
                        elif saved_path:
                            db.update_visk_avatar_path(saved_path, workspace_id=ws_id)
                            clear_data_cache()
                            st.toast("Visk avatar updated.")
                            st.rerun()
                if st.button(
                    "Use local static fallback",
                    type="secondary",
                    icon=":material/restart_alt:",
                    disabled=is_read_only_demo(),
                    key=f"reset_visk_{ws_id}",
                ):
                    if guard_writable("Resetting Visk avatar"):
                        db.update_visk_avatar_path("", workspace_id=ws_id)
                        clear_data_cache()
                        st.toast("Restored local static Visk emblem.")
                        st.rerun()

# ==============================================================================
# RIGHT: Demo Mode & Workspace Switcher + Deployment Guardrails + Live APIs
# ==============================================================================
with col_ops:
    with st.container(border=True):
        card_header(
            "Workspace isolation & shareable Demo Mode",
            "Test Radar, BOE math, and Teaming in an isolated `demo` workspace without polluting real bids.",
            badge_text="Demo Ready" if diag["demo_allowed"] else "Prod Locked",
        )
        auth_enabled = auth.is_auth_gate_enabled()
        hide_other_tenants = auth_enabled or auth.is_production_env()
        if hide_other_tenants:
            # Never expose other tenants' workspace IDs when multi-tenant keys or production mode are active
            allowed_ws = sorted(
                auth.get_authorized_workspaces()
                | {ws_id}
                | ({"demo"} if diag["demo_allowed"] else set())
            )
        else:
            allowed_ws = sorted(set(["default", ws_id] + diag["workspaces"] + (["demo"] if diag["demo_allowed"] else [])))

        w_col1, w_col2 = st.columns([2, 1], vertical_alignment="bottom")
        chosen_ws = w_col1.selectbox(
            "Switch active workspace",
            options=allowed_ws,
            index=allowed_ws.index(ws_id),
            key="profile_ws_select",
        )
        if w_col2.button("Switch", type="secondary", width="stretch", key="profile_ws_switch"):
            prev_ro = bool(st.session_state.get("demo_read_only", False))
            target_ro = (
                True
                if chosen_ws == "demo" and auth_enabled and chosen_ws not in auth.get_authorized_workspaces()
                else (False if chosen_ws != "demo" else prev_ro)
            )
            # Check authorization BEFORE mutating active session_state flags
            if chosen_ws == "demo" and diag["demo_allowed"] and target_ro:
                can_switch = True
            else:
                can_switch = auth.is_workspace_authorized(chosen_ws)
            if can_switch:
                st.session_state.workspace_id = chosen_ws
                st.session_state.demo_read_only = target_ro
                st.session_state.pop("selected_opp_id", None)
                st.session_state.visk_help_history = []
                clear_data_cache()
                st.rerun()
            else:
                st.error("Unlock this workspace with its matching access key below.", title="Authorization required")

        if auth_enabled:
            with st.expander("Unlock another tenant workspace (requires matching key)", expanded=False):
                with st.form("switch_tenant_auth_form"):
                    t_ws = st.text_input("Target Workspace ID", placeholder="e.g. acme_prod")
                    t_key = st.text_input("Matching workspace key", type="password")
                    if st.form_submit_button("Verify & switch workspace", type="primary", width="stretch"):
                        if auth.verify_and_authorize_workspace(t_ws, t_key):
                            st.session_state.pop("selected_opp_id", None)
                            clear_data_cache()
                            st.toast(f"Unlocked and switched to `{t_ws.strip()}`.")
                            st.rerun()
                        else:
                            st.error("Invalid workspace ID or key.", title="Access denied")

        if diag["demo_allowed"]:
            st.caption("Demo controls are enabled (`GHB_ALLOW_DEMO_MODE`). In production/Railway they stay off by default unless `GHB_ALLOW_DEMO_MODE=true`.")
            demo_write_allowed = (not auth_enabled) or ("demo" in auth.get_authorized_workspaces())
            ro_toggle = st.toggle(
                "Read-Only Demo Mode (when inside `demo` workspace)",
                value=True if not demo_write_allowed else bool(st.session_state.get("demo_read_only", True)),
                disabled=not demo_write_allowed,
                key="profile_demo_ro_toggle",
            )
            st.session_state.demo_read_only = True if not demo_write_allowed else ro_toggle

            with st.container(horizontal=True):
                if st.button(
                    "Launch / Reset Demo Sandbox",
                    type="primary",
                    icon=":material/bolt:",
                    disabled=not demo_write_allowed,
                    key="profile_seed_demo_btn",
                ):
                    counts = db.seed_workspace_sample_bids("demo", reset_existing=True)
                    st.session_state.workspace_id = "demo"
                    st.session_state.demo_read_only = st.session_state.demo_read_only
                    st.session_state.pop("selected_opp_id", None)
                    clear_data_cache()
                    st.success(
                        f"Seeded isolated `demo` workspace with {counts['opportunities']} bids, "
                        f"{counts['partners']} teaming partners, and {counts['past_performance']} CPARS citations.",
                        title="Demo workspace ready",
                    )
                    st.rerun()
        else:
            st.info(
                "Demo seeding is disabled in production. Set `GHB_ALLOW_DEMO_MODE=true` to enable a shareable `demo` sandbox.",
                title="Production mode active",
            )

    with st.container(border=True):
        card_header("Live federal data connectors", "Sync directly with SAM.gov and USASpending.gov")
        key_input = st.text_input(
            "SAM.gov Public API key",
            value=st.session_state.get("sam_api_key", ""),
            type="password",
            placeholder="Paste SAM.gov API key...",
            key="profile_sam_key_input",
        )
        st.session_state.sam_api_key = key_input

        sync_naics = st.text_input(
            "Target NAICS for live import",
            value=company.get("primary_naics", "541512"),
            key="profile_sync_naics",
        )
        with st.container(horizontal=True):
            if st.button("Sync live SAM.gov", type="primary", icon=":material/sync:", key="profile_sam_sync_btn", disabled=is_read_only_demo()):
                if guard_writable("Syncing SAM.gov"):
                    with st.spinner("Fetching live notices from SAM.gov..."):
                        rows, err = govcon_apis.fetch_sam_opportunities(key_input, sync_naics, days_back=30, limit=8)
                    if err:
                        st.warning(err, title="SAM.gov sync notice")
                    else:
                        for rec in rows:
                            db.upsert_opportunity(rec, workspace_id=ws_id)
                        clear_data_cache()
                        st.success(f"Imported {len(rows)} live opportunities from SAM.gov.", title="SAM.gov synced")

            if st.button("Sync USASpending", type="secondary", icon=":material/bolt:", key="profile_usa_sync_btn", disabled=is_read_only_demo()):
                if guard_writable("Syncing USASpending"):
                    with st.spinner("Querying public USASpending.gov API..."):
                        rows, err = govcon_apis.fetch_usaspending_expiring_contracts(sync_naics, limit=6)
                    if err:
                        st.warning(err, title="USASpending sync notice")
                    else:
                        for rec in rows:
                            db.upsert_opportunity(rec, workspace_id=ws_id)
                        clear_data_cache()
                        st.success(f"Imported {len(rows)} live expiring contracts from USASpending.gov.", title="USASpending synced")

    with st.container(border=True):
        card_header(
            "Workspace backup & starter pipeline",
            f"Download an isolated JSON backup for `{ws_id}` or populate sample GovCon bids on an empty workspace.",
        )
        ws_opps = cached_opportunities(ws_id)
        with st.container(horizontal=True):
            st.download_button(
                "Download Workspace Backup (.json)",
                data=lambda: db.export_workspace_backup_json(ws_id),
                file_name=f"ghb_{ws_id}_backup.json",
                mime="application/json",
                icon=":material/download:",
                key=f"profile_backup_json_{ws_id}",
            )
            if st.button(
                "Load starter sample bids",
                type="secondary",
                icon=":material/bolt:",
                disabled=is_read_only_demo() or not ws_opps.empty,
                help="Available when this workspace has 0 opportunities so existing capture data is never overwritten.",
                key=f"profile_seed_starter_{ws_id}",
            ):
                if guard_writable("Seeding starter pipeline"):
                    counts = db.seed_workspace_sample_bids(ws_id, reset_existing=False)
                    db.log_audit_event(ws_id, "starter_pipeline_seeded", "workspace", ws_id, metadata=counts)
                    clear_data_cache()
                    st.success(
                        f"Loaded {counts['opportunities']} sample bids, {counts['partners']} partners, and {counts['past_performance']} CPARS citations.",
                        title="Starter pipeline loaded",
                    )
                    st.rerun()

        if not is_read_only_demo():
            with st.expander("Restore workspace from JSON backup", expanded=False):
                backup_upload = st.file_uploader(
                    "Upload a Golden Hour Bid backup (.json)",
                    type=["json"],
                    key=f"profile_restore_upload_{ws_id}",
                )
                confirm_restore = st.checkbox(
                    f"Replace current opportunities, partners, CPARS, and drafts in `{ws_id}` with this backup (audit history is preserved)",
                    key=f"profile_restore_confirm_{ws_id}",
                )
                if st.button(
                    "Restore backup into active workspace",
                    type="secondary",
                    icon=":material/restore:",
                    disabled=(backup_upload is None) or (not confirm_restore),
                    key=f"profile_restore_btn_{ws_id}",
                ):
                    if backup_upload is not None and guard_writable("Restoring workspace backup"):
                        try:
                            restored = db.restore_workspace_backup_json(backup_upload.getvalue(), workspace_id=ws_id)
                            st.session_state.pop("selected_opp_id", None)
                            clear_data_cache()
                            st.success(
                                f"Restored {restored['opportunities']} opportunities, {restored['partners']} partners, "
                                f"{restored['past_performance']} CPARS citations, and {restored['proposal_drafts']} drafts into `{ws_id}`.",
                                title="Workspace restored",
                            )
                            st.rerun()
                        except ValueError as exc:
                            st.error(str(exc), title="Invalid backup file")

    with st.container(border=True):
        sub = db.get_workspace_subscription(ws_id)
        plan_key = str(sub.get("plan_tier") or "trial")
        plan_info = billing.PLAN_CATALOG.get(plan_key, billing.PLAN_CATALOG["trial"])
        active_seats = db.count_active_workspace_seats(ws_id)
        seat_limit = int(sub.get("seat_limit") or plan_info["seat_limit"])
        card_header(
            "Subscription, seats & Stripe billing",
            f"Active plan: {plan_info['name']} · Status: {sub.get('status', 'trialing')} · Seats: {active_seats}/{seat_limit}",
            badge_text=plan_info["name"],
        )
        ai_used_today = db.get_ai_usage_today(ws_id)
        ai_cap_today = billing.get_workspace_ai_daily_limit(ws_id)
        ai_cap_label = "Unlimited" if ai_cap_today <= 0 else f"{ai_used_today} / {ai_cap_today} today"
        bm1, bm2, bm3, bm4 = st.columns(4)
        bm1.metric("Monthly tier", f"${plan_info['price_monthly_usd']:,}/mo" if plan_info["price_monthly_usd"] else "Trial", str(sub.get("status", "trialing")), border=True, height="stretch")
        bm2.metric("Active team seats", f"{active_seats} / {seat_limit}", "Enforced automatically", border=True, height="stretch")
        bm3.metric("Renewal / trial end", str(sub.get("current_period_end") or "Active"), f"Retention: {sub.get('data_retention_days', 365)}d", border=True, height="stretch")
        bm4.metric("Daily AI quota", ai_cap_label, "Offline tools unlimited", border=True, height="stretch")

        if auth.can_manage_team() and not is_read_only_demo():
            stripe_ready = billing.is_stripe_configured()
            t_days = billing.get_trial_days()
            bc1, bc2 = st.columns([2, 1])
            b_email = auth.current_user_email() or bc1.text_input(
                "Billing email for Stripe receipt",
                placeholder="billing@yourcompany.com",
                key=f"billing_email_{ws_id}",
            )
            bill_choice = bc2.segmented_control(
                "Billing interval",
                ["Monthly", "Annual (Save 2 Mo)"],
                default="Monthly",
                selection_mode="single",
                key=f"billing_interval_{ws_id}",
            ) or "Monthly"
            is_annual = bill_choice.startswith("Annual")
            interval_arg = "year" if is_annual else "month"
            g_lbl = f"Start {t_days}-Day Trial → Growth ($16,445/yr · Save $1,495)" if is_annual else f"Start {t_days}-Day Trial → Growth ($1,495/mo)"
            e_lbl = f"Start {t_days}-Day Trial → Enterprise ($32,945/yr · Save $2,995)" if is_annual else f"Start {t_days}-Day Trial → Enterprise ($2,995/mo)"

            with st.container(horizontal=True):
                if st.button(g_lbl, type="primary", icon=":material/payments:", key=f"sub_growth_{ws_id}"):
                    url, err = billing.create_checkout_session(ws_id, "growth", b_email, billing_interval=interval_arg, include_trial=True)
                    if err:
                        st.info(err, title="Stripe Checkout configuration")
                    elif url:
                        st.link_button("Continue to Stripe Checkout (Growth)", url, type="primary")
                if st.button(e_lbl, type="secondary", icon=":material/workspace_premium:", key=f"sub_ent_{ws_id}"):
                    url, err = billing.create_checkout_session(ws_id, "enterprise", b_email, billing_interval=interval_arg, include_trial=True)
                    if err:
                        st.info(err, title="Stripe Checkout configuration")
                    elif url:
                        st.link_button("Continue to Stripe Checkout (Enterprise)", url, type="primary")
                if sub.get("stripe_customer_id") and st.button("Manage Billing Portal", type="secondary", icon=":material/receipt_long:", key=f"sub_portal_{ws_id}"):
                    p_url, p_err = billing.create_billing_portal_session(ws_id, str(sub["stripe_customer_id"]))
                    if p_err:
                        st.warning(p_err, title="Billing portal notice")
                    elif p_url:
                        st.link_button("Open Stripe Customer Portal", p_url)
            st.caption(
                f"**Auto-Renewal Disclosure:** First-time subscriptions include a {t_days}-day free trial (\\$0 due today). "
                "Your selected plan bills automatically each month or year after the trial ends unless canceled anytime in 1 click via the Stripe Billing Portal."
            )
            if not stripe_ready:
                st.caption("Configure `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `STRIPE_PRICE_GROWTH`, `STRIPE_PRICE_ENTERPRISE` (and optional `STRIPE_PRICE_GROWTH_ANNUAL` / `STRIPE_PRICE_ENTERPRISE_ANNUAL`) in Railway Variables to activate live Stripe billing.")
        else:
            st.caption("Only workspace Admins can manage subscription billing and seat upgrades.")

    if auth.can_manage_team() and not is_read_only_demo():
        with st.container(border=True):
            card_header(
                "Team members & RBAC roles (zero-redeploy)",
                "Provision named users with Admin, Capture Manager, Proposal Writer, or Reviewer roles inside this workspace.",
            )
            users_list = db.list_workspace_users(ws_id)
            if users_list:
                st.dataframe(
                    [
                        {
                            "Full Name": u["full_name"],
                            "Email": u["email"],
                            "Role": u["role"],
                            "Active": "Yes" if u["is_active"] else "Disabled",
                            "Created": str(u["created_at"])[:10],
                        }
                        for u in users_list
                    ],
                    hide_index=True,
                    alt="Workspace team members with RBAC roles and active seat status",
                )
            else:
                st.caption("No named email logins provisioned yet for this workspace (currently using Workspace Key access).")

            with st.expander("Add team member (seat-limit enforced)", expanded=False):
                with st.form(f"add_ws_user_form_{ws_id}", clear_on_submit=True):
                    uc1, uc2 = st.columns(2)
                    u_name = uc1.text_input("Full name", placeholder="Taylor Brooks")
                    u_email = uc2.text_input("Work email", placeholder="taylor@yourcompany.com")
                    uc3, uc4 = st.columns(2)
                    u_role = uc3.selectbox("RBAC role", list(db.VALID_USER_ROLES), index=2)
                    gen_pw = secrets.token_urlsafe(12)
                    u_pw = uc4.text_input("Temporary password (min 10 chars)", value=gen_pw)
                    if st.form_submit_button("Create team member", type="primary", width="stretch"):
                        try:
                            created = db.create_workspace_user(ws_id, u_email, u_name, u_pw, role=u_role)
                            st.session_state[f"last_invite_{ws_id}"] = (
                                f"Welcome to Golden Hour Bid ({company.get('company_name', ws_id)})\n"
                                f"Workspace: {ws_id} | Role: {created['role']}\n"
                                f"Email: {created['email']}\n"
                                f"Temporary Password: {u_pw}\n"
                                f"Sign in via the 'Team Email Sign In' tab."
                            )
                            st.success(f"Added {created['email']} ({created['role']}).", title="Seat provisioned")
                            st.rerun()
                        except ValueError as exc:
                            st.error(str(exc), title="Unable to add user")

            if st.session_state.get(f"last_invite_{ws_id}"):
                st.text_area("Copyable team invite", value=st.session_state[f"last_invite_{ws_id}"], height=110)

            if users_list:
                with st.expander("Update role, reset password, or deactivate user", expanded=False):
                    u_map = {int(u["id"]): f"{u['full_name']} ({u['email']} · {u['role']})" for u in users_list}
                    sel_uid = st.selectbox("Select user", options=list(u_map.keys()), format_func=lambda i: u_map[i], key=f"mod_u_sel_{ws_id}")
                    sel_u = next(u for u in users_list if int(u["id"]) == int(sel_uid))
                    mc1, mc2 = st.columns(2)
                    new_u_role = mc1.selectbox(
                        "Role",
                        list(db.VALID_USER_ROLES),
                        index=list(db.VALID_USER_ROLES).index(sel_u["role"]) if sel_u["role"] in db.VALID_USER_ROLES else 2,
                        key=f"mod_u_role_{ws_id}_{sel_uid}",
                    )
                    new_u_active = mc2.toggle("Active seat", value=bool(sel_u["is_active"]), key=f"mod_u_act_{ws_id}_{sel_uid}")
                    reset_pw_val = st.text_input("Optional new password (leave blank to keep)", type="password", key=f"mod_u_pw_{ws_id}_{sel_uid}")
                    if st.button("Save user changes", type="secondary", key=f"mod_u_save_{ws_id}_{sel_uid}"):
                        try:
                            db.update_workspace_user_role_or_status(
                                int(sel_uid),
                                workspace_id=ws_id,
                                role=new_u_role,
                                is_active=new_u_active,
                                new_password=reset_pw_val.strip() or None,
                            )
                            st.success("User updated.", title="Team updated")
                            st.rerun()
                        except (ValueError, PermissionError) as exc:
                            st.error(str(exc), title="Update blocked")

    if ws_id == "default" and auth.can_manage_team() and not is_read_only_demo():
        with st.container(border=True):
            card_header(
                "Founder Console — Outbound Engine, Demo Leads & Customer Tenants",
                "Visible strictly inside your `default` founder workspace. Run daily 100-prime outreach, SAM.gov POC enrichment, and 1-click email/LinkedIn follow-ups.",
                badge_text="Owner Only",
            )
            founder_view = st.segmented_control(
                "Founder Console view",
                ["Outbound Engine (100 Primes)", "Inbound Demo Requests", "Active Customer Workspaces"],
                default="Outbound Engine (100 Primes)",
                selection_mode="single",
                key="founder_console_view",
                label_visibility="collapsed",
            )

            if founder_view == "Outbound Engine (100 Primes)":
                prospects_df = outbound.load_prospects_df(auto_seed=True)
                om = outbound.get_outbound_metrics(prospects_df)
                alert_cfg = alerts.get_alert_channel_status()

                with st.grid(4, gap="medium"):
                    st.metric("Due follow-ups", str(om["due_followups"]), f"{om['in_sequence']} active in sequence", border=True, height="stretch")
                    st.metric("Untouched primes", str(om["not_contacted"]), f"of {om['total']} total primes", border=True, height="stretch")
                    st.metric("Touched today", str(om["touched_today"]), f"SMTP cap {outbound.get_daily_email_cap()}/day", border=True, height="stretch")
                    st.metric("Replied / booked", str(om["replied_or_booked"]), f"{om['emails_enriched']} emails enriched", border=True, height="stretch")

                # Batch config & automation toolbar
                cfg1, cfg2, cfg3 = st.columns([2, 2, 1], vertical_alignment="bottom")
                sender_name = cfg1.text_input("Founder sender name", value="Josh Visga", key="ob_sender_name")
                default_pub_url = os.environ.get("GHB_PUBLIC_URL", "").strip() or "https://goldenhourbid.com"
                app_url = cfg2.text_input("Live Golden Hour Bid URL", value=default_pub_url, key="ob_app_url")
                daily_limit = cfg3.number_input("Daily queue size", min_value=5, max_value=25, value=12, step=1, key="ob_daily_limit")

                with st.container(horizontal=True, vertical_alignment="center"):
                    sam_key_live = st.session_state.get("sam_api_key", "") or os.environ.get("SAM_API_KEY", "")
                    if st.button(
                        "Enrich next 10 from SAM.gov",
                        icon=":material/person_search:",
                        type="secondary",
                        key="ob_enrich_batch_btn",
                        help="Uses SAM_API_KEY to pull official Government Business POC name, email, website & certifications.",
                    ):
                        with st.spinner("Enriching next 10 primes from SAM.gov Entity API..."):
                            _, _, summary_msg = outbound.enrich_batch_from_sam(prospects_df, sam_key_live, limit=10)
                        st.info(summary_msg, title="SAM.gov enrichment")
                        st.rerun()

                    if st.button(
                        "Sync 100-prime CSV",
                        icon=":material/sync:",
                        type="tertiary",
                        key="ob_reimport_csv_btn",
                    ):
                        added = outbound.import_prospects_from_csv()
                        st.toast(f"Imported {added} new prime(s) from govcon_prospects_100.csv.")
                        st.rerun()

                    if not prospects_df.empty:
                        st.download_button(
                            "Export updated CRM CSV",
                            data=prospects_df.to_csv(index=False).encode("utf-8"),
                            file_name="golden_hour_bid_outbound_crm.csv",
                            mime="text/csv",
                            icon=":material/download:",
                            key="ob_export_crm_csv",
                        )

                queue_df = outbound.get_daily_queue(prospects_df, daily_limit=int(daily_limit))
                if queue_df.empty:
                    st.success(
                        "Today's action queue is clear! Every due follow-up and untouched prime has been worked.",
                        title="Queue complete",
                    )
                else:
                    q_ids = queue_df["id"].tolist()
                    q_labels = {
                        int(r["id"]): (
                            f"[{r['queue_reason']}] #{int(r['rank'])} {r['company_name']} — "
                            f"${float(r['total_award_usd'])/1e6:.1f}M ({r['top_agency']} · NAICS {r['primary_naics']})"
                        )
                        for _, r in queue_df.iterrows()
                    }
                    active_pid = st.selectbox(
                        f"Today's action queue ({len(queue_df)} primes prioritized)",
                        options=q_ids,
                        format_func=lambda pid: q_labels[int(pid)],
                        key="ob_active_prospect_select",
                    )
                    p = queue_df.loc[queue_df["id"] == active_pid].iloc[0].to_dict()
                    pid = int(p["id"])

                    # Quick external links + single-prospect SAM enrich
                    with st.container(horizontal=True, vertical_alignment="center"):
                        if p.get("linkedin_dm_search_url"):
                            st.link_button(
                                "Find CEO / BD on LinkedIn",
                                url=str(p["linkedin_dm_search_url"]),
                                icon=":material/open_in_new:",
                                type="primary",
                            )
                        if p.get("sam_entity_url"):
                            st.link_button(
                                "Open SAM.gov Entity",
                                url=str(p["sam_entity_url"]),
                                icon=":material/open_in_new:",
                                type="secondary",
                            )
                        if p.get("company_website"):
                            web = str(p["company_website"]).strip()
                            if not web.startswith(("http://", "https://")):
                                web = f"https://{web}"
                            st.link_button("Company website", url=web, icon=":material/open_in_new:", type="tertiary")
                        if st.button("Enrich this UEI", icon=":material/person_search:", type="tertiary", key=f"ob_enrich_one_{pid}"):
                            ok_e, msg_e = outbound.enrich_prospect_from_sam(pid, str(p["uei"]), sam_key_live)
                            if ok_e:
                                st.success(msg_e, title="SAM.gov enriched")
                                st.rerun()
                            else:
                                st.warning(msg_e, title="Enrichment notice")

                    st.caption(
                        f"UEI: `{p['uei']}` · Status: **{p['outreach_status']}** · Touches: **{int(p['touch_count'])}** · "
                        f"Recompete: `{p['next_expiration'] or 'TBD'}` · Scope: {str(p['sample_scope'])[:140]}"
                    )

                    # Inline contact save bar (updates personalized messages immediately)
                    with st.form(f"ob_contact_form_{pid}"):
                        cf1, cf2, cf3, cf4 = st.columns([2, 2, 2, 1], vertical_alignment="bottom")
                        c_name = cf1.text_input("Decision-maker name", value=str(p.get("contact_name") or ""), placeholder="e.g. Jane Doe")
                        c_title = cf2.text_input("Title", value=str(p.get("contact_title") or ""), placeholder="e.g. VP Business Development")
                        c_email = cf3.text_input("Email", value=str(p.get("contact_email") or ""), placeholder="jane@company.com")
                        c_stat = cf4.selectbox(
                            "Status",
                            outbound.OUTREACH_STATUSES,
                            index=outbound.OUTREACH_STATUSES.index(p["outreach_status"]) if p["outreach_status"] in outbound.OUTREACH_STATUSES else 0,
                        )
                        c_notes = st.text_input("Outreach notes", value=str(p.get("notes") or ""), placeholder="LinkedIn accepted, asked for NAICS 541519 shred...")
                        if st.form_submit_button("Save contact & refresh copy", icon=":material/save:", type="secondary"):
                            outbound.update_prospect_record(
                                pid,
                                contact_name=c_name.strip(),
                                contact_title=c_title.strip(),
                                contact_email=c_email.strip(),
                                outreach_status=c_stat,
                                notes=c_notes.strip(),
                            )
                            st.toast("Prospect contact saved.")
                            st.rerun()

                    msgs = outbound.generate_prospect_messages(
                        p, sender_name=sender_name.strip() or "Josh Visga", app_url=app_url.strip()
                    )

                    # Dual-channel cockpit: LinkedIn (left) + Email (right)
                    ch_li, ch_em = st.columns(2)
                    with ch_li:
                        with st.container(border=True):
                            st.markdown(f"**LinkedIn Invite Note** ({msgs['linkedin_invite_len']}/250 chars · no link)")
                            st.code(msgs["linkedin_invite"], language="text")
                            st.markdown("**LinkedIn Follow-Up DM** (after accept)")
                            st.code(msgs["linkedin_dm"], language="text")
                            with st.container(horizontal=True):
                                if st.button(
                                    "Log LI Invite (+3d)",
                                    icon=":material/check_circle:",
                                    type="primary",
                                    key=f"ob_li_inv_{pid}",
                                ):
                                    outbound.update_prospect_record(pid, outreach_status="LI Invite Sent", log_touch=True, followup_days=3)
                                    st.toast("Logged LinkedIn invite — follow-up scheduled in 3 days.")
                                    st.rerun()
                                if st.button(
                                    "Log DM Sent (+3d)",
                                    icon=":material/send:",
                                    type="secondary",
                                    key=f"ob_li_dm_{pid}",
                                ):
                                    outbound.update_prospect_record(pid, outreach_status="DM Sent", log_touch=True, followup_days=3)
                                    st.toast("Logged LinkedIn DM — follow-up scheduled in 3 days.")
                                    st.rerun()

                    with ch_em:
                        with st.container(border=True):
                            touch_mode = st.segmented_control(
                                "Email touch",
                                ["Email 1 (Opener)", "Email 2 (Day-3 Bump)"],
                                default="Email 1 (Opener)",
                                selection_mode="single",
                                key=f"ob_email_mode_{pid}",
                                label_visibility="collapsed",
                            )
                            is_e2 = touch_mode == "Email 2 (Day-3 Bump)"
                            e_subj = st.text_input(
                                "Email subject",
                                value=msgs["email_2_subject"] if is_e2 else msgs["email_1_subject"],
                                key=f"ob_subj_{pid}_{is_e2}",
                            )
                            e_body = st.text_area(
                                "Email body (plain text)",
                                value=msgs["email_2_body"] if is_e2 else msgs["email_1_body"],
                                height=215,
                                key=f"ob_body_{pid}_{is_e2}",
                            )
                            target_email = str(p.get("contact_email") or "").strip()
                            eml_data = outbound.build_prospect_eml_bytes(target_email, e_subj, e_body)

                            with st.container(horizontal=True):
                                if st.button(
                                    "Send via SMTP (+3d)",
                                    icon=":material/send:",
                                    type="primary",
                                    disabled=not (alert_cfg["smtp"] and "@" in target_email),
                                    help="Requires SMTP_* env vars and a saved prospect email address.",
                                    key=f"ob_send_smtp_{pid}",
                                ):
                                    ok_s, msg_s = outbound.send_prospect_email_smtp(
                                        pid,
                                        to_email=target_email,
                                        subject=e_subj,
                                        body_text=e_body,
                                        next_status="Follow-Up Sent" if is_e2 else "Email 1 Sent",
                                        followup_days=3,
                                    )
                                    if ok_s:
                                        st.success(msg_s, title="Email dispatched")
                                        st.rerun()
                                    else:
                                        st.error(msg_s, title="Email blocked")

                                st.link_button(
                                    "Open in Mail App",
                                    url=msgs["mailto_url"],
                                    icon=":material/mail:",
                                    type="secondary",
                                )
                                st.download_button(
                                    ".eml Draft",
                                    data=eml_data,
                                    file_name=f"ghb_outreach_{p['uei']}.eml",
                                    mime="message/rfc822",
                                    icon=":material/download:",
                                    key=f"ob_dl_eml_{pid}",
                                )

                            if not alert_cfg["smtp"]:
                                st.caption("Tip: Set `SMTP_HOST`, `SMTP_USER`, `SMTP_PASS`, and `SMTP_FROM` in Railway Variables to unlock 1-click SMTP dispatch.")

                    # Fast outcome buttons
                    with st.container(horizontal=True):
                        if st.button("Mark Replied", icon=":material/check_circle:", type="secondary", key=f"ob_replied_{pid}"):
                            outbound.update_prospect_record(pid, outreach_status="Replied", log_touch=True)
                            st.toast("Marked Replied!")
                            st.rerun()
                        if st.button("Demo Booked", icon=":material/schedule:", type="primary", key=f"ob_booked_{pid}"):
                            outbound.update_prospect_record(pid, outreach_status="Demo Booked", log_touch=True)
                            st.toast("Demo Booked logged!")
                            st.rerun()
                        if st.button("Do Not Contact", icon=":material/block:", type="tertiary", key=f"ob_dnc_{pid}"):
                            outbound.update_prospect_record(pid, outreach_status="Do Not Contact")
                            st.toast("Suppressed from future outreach.")
                            st.rerun()

                    with st.expander("Quick Reply & Objection Bank (1-click copy)", expanded=False):
                        for label_q, tmpl in outbound.REPLY_BANK.items():
                            st.markdown(f"**{label_q}**")
                            st.code(
                                tmpl.format(app_url=app_url.strip() or default_pub_url, naics=p.get("primary_naics") or "541512"),
                                language="text",
                            )

                with st.expander(f"View full 100-prime outbound CRM ({len(prospects_df)} rows)", expanded=False):
                    f_status = st.pills(
                        "Filter CRM by status",
                        outbound.OUTREACH_STATUSES,
                        selection_mode="multi",
                        key="ob_crm_status_filter",
                    )
                    crm_view = prospects_df.copy()
                    if f_status:
                        crm_view = crm_view[crm_view["outreach_status"].isin(f_status)]
                    crm_view["awards_m"] = (crm_view["total_award_usd"] / 1e6).round(1)
                    st.dataframe(
                        crm_view[
                            [
                                "rank",
                                "company_name",
                                "awards_m",
                                "top_agency",
                                "primary_naics",
                                "contact_name",
                                "contact_email",
                                "outreach_status",
                                "next_followup_date",
                            ]
                        ],
                        column_config={
                            "rank": "#",
                            "company_name": st.column_config.TextColumn("Company", pinned=True),
                            "awards_m": st.column_config.NumberColumn("Awards ($M)", format="$%.1fM"),
                            "top_agency": "Top agency",
                            "primary_naics": "NAICS",
                            "contact_name": "Contact",
                            "contact_email": "Email",
                            "outreach_status": "Status",
                            "next_followup_date": "Next follow-up",
                        },
                        hide_index=True,
                        alt="Founder-only outbound CRM tracking all 100 small-business federal GovCon primes",
                    )

            elif founder_view == "Inbound Demo Requests":
                owner_data = db.list_owner_leads_and_tenants()
                if owner_data["demo_leads"]:
                    st.dataframe(
                        owner_data["demo_leads"],
                        hide_index=True,
                        alt="Inbound 10-minute demo booking requests captured from the Golden Hour Bid public storefront",
                    )
                else:
                    st.caption("No inbound demo requests logged yet. Submissions from 'Book a 10-Min Live Demo' will appear here automatically.")
            else:
                owner_data = db.list_owner_leads_and_tenants()
                if owner_data["tenants"]:
                    st.dataframe(
                        owner_data["tenants"],
                        hide_index=True,
                        alt="All provisioned Golden Hour Bid workspaces with plan tier, subscription status, and active seat counts",
                    )
                else:
                    st.caption("No customer workspaces provisioned yet.")

    with st.container(border=True):
        card_header(
            "GovCon Trust Center — Terms, Privacy, SLA & Data Retention",
            f"100% customer data ownership · Zero-training AI guarantee · Terms v{compliance_legal.CURRENT_TERMS_VERSION}",
        )
        sub_legal = db.get_workspace_subscription(ws_id)
        with st.expander("View Terms of Service, Privacy, Zero-Training AI & SLA summary", expanded=False):
            for sec_title, sec_body in compliance_legal.TRUST_SUMMARY_SECTIONS.items():
                st.markdown(f"**{sec_title}**")
                st.caption(sec_body)

        with st.container(horizontal=True):
            st.download_button(
                "Download GovCon Trust & DPA Brief (.md)",
                data=lambda: compliance_legal.build_trust_and_dpa_markdown(
                    ws_id,
                    str(company.get("company_name", ws_id)),
                    int(sub_legal.get("data_retention_days", 365)),
                ),
                file_name=f"ghb_{ws_id}_trust_dpa_brief.md",
                mime="text/markdown",
                icon=":material/verified_user:",
                key=f"dl_trust_brief_{ws_id}",
            )
            st.download_button(
                "Download Full B2B Terms & Disclaimers (.md)",
                data=lambda: compliance_legal.build_b2b_terms_markdown(),
                file_name=f"golden_hour_bid_b2b_terms_v{compliance_legal.CURRENT_TERMS_VERSION}.md",
                mime="text/markdown",
                icon=":material/gavel:",
                key=f"dl_b2b_terms_{ws_id}",
            )

        if auth.can_manage_team() and not is_read_only_demo():
            ret_labels = list(compliance_legal.RETENTION_OPTIONS_DAYS.keys())
            cur_days = int(sub_legal.get("data_retention_days", 365))
            cur_idx = next((i for i, k in enumerate(ret_labels) if compliance_legal.RETENTION_OPTIONS_DAYS[k] == cur_days), 2)
            rc1, rc2 = st.columns([3, 1], vertical_alignment="bottom")
            chosen_ret = rc1.selectbox("Workspace data retention policy", ret_labels, index=cur_idx, key=f"ret_sel_{ws_id}")
            if rc2.button("Save policy", type="secondary", width="stretch", key=f"ret_save_{ws_id}"):
                db.update_workspace_retention_and_terms(
                    ws_id, data_retention_days=compliance_legal.RETENTION_OPTIONS_DAYS[chosen_ret]
                )
                st.toast("Data retention policy updated.")
                st.rerun()

            with st.expander("Danger zone — Right-to-Delete (purge all workspace bid data)", expanded=False):
                st.caption(
                    f"Permanently deletes all opportunities, scorecards, pricing, compliance items, teaming partners, "
                    f"CPARS citations, proposal drafts, and custom avatars in `{ws_id}`. Audit log deletion certificate is preserved."
                )
                confirm_slug = st.text_input(
                    f"Type `{ws_id}` to confirm permanent data purge",
                    key=f"purge_confirm_input_{ws_id}",
                )
                if st.button(
                    "Purge all workspace data",
                    type="secondary",
                    icon=":material/delete_forever:",
                    disabled=confirm_slug.strip() != ws_id,
                    key=f"purge_ws_btn_{ws_id}",
                ):
                    purged = db.purge_workspace_data(ws_id)
                    st.session_state.pop("selected_opp_id", None)
                    clear_data_cache()
                    st.success(
                        f"Purged {purged['opportunities_purged']} opportunities, {purged['partners_purged']} partners, "
                        f"and {purged['past_performance_purged']} CPARS citations. Deletion certificate logged.",
                        title="Workspace data purged",
                    )
                    st.rerun()

    with st.container(border=True):
        card_header("Pre-deploy persistence & security diagnostics", "Live Railway / production readiness checks")
        auth_active = auth.is_auth_gate_enabled()
        gemini_cfg = ai_engine.get_gemini_config()
        alert_ch = alerts.get_alert_channel_status()
        storage_info = pg_adapter.get_storage_backend_info()
        chain_ok, chain_count, chain_msg = db.verify_audit_chain(ws_id)
        alert_label = (
            ":green-badge[Slack + SMTP Ready]"
            if (alert_ch["slack"] and alert_ch["smtp"])
            else (
                ":blue-badge[Slack Ready]"
                if alert_ch["slack"]
                else (":blue-badge[SMTP Ready]" if alert_ch["smtp"] else ":gray-badge[.eml Draft Ready · Set SLACK_WEBHOOK_URL / SMTP_*]")
            )
        )
        st.table(
            {
                ":material/database: Storage backend": f":green-badge[{storage_info['label']}]" if storage_info["driver_ready"] else f":orange-badge[{storage_info['label']}]",
                ":material/folder_open: SQLite DB path": f"`{diag['db_path']}`",
                ":material/folder_open: Visk assets dir": f"`{db.resolve_assets_dir()}`",
                ":material/verified: SQLite journal mode": f":green-badge[{diag['journal_mode']}]" if diag["journal_mode"] == "WAL" else diag["journal_mode"],
                ":material/upload_file: RFP upload guardrail": f"Max **{MAX_UPLOAD_MB} MB** · Max **{MAX_PDF_PAGES} pages**",
                ":material/shield: Access-key / RBAC gate": ":green-badge[Enabled (Per-Workspace + RBAC)]" if auth_active else (":red-badge[Fail-Closed in Prod — Set GHB_WORKSPACE_KEYS]" if auth.is_production_env() else ":orange-badge[Open locally — set GHB_WORKSPACE_KEYS before public deploy]"),
                ":material/payments: Stripe billing": ":green-badge[Configured]" if billing.is_stripe_configured() else ":gray-badge[Optional — set STRIPE_SECRET_KEY]",
                ":material/auto_awesome: Gemini AI (Draft / OCR / Help)": f":green-badge[Enabled ({gemini_cfg['model']})]" if gemini_cfg else ":gray-badge[Optional — set GEMINI_API_KEY]",
                ":material/notifications: Capture alert channels": alert_label,
                ":material/fact_check: Audit hash chain": f":green-badge[{chain_msg}]" if chain_ok else f":red-badge[{chain_msg}]",
                ":material/wb_twilight: Demo Mode flag": ":blue-badge[Allowed]" if diag["demo_allowed"] else ":gray-badge[Disabled in prod]",
            },
            border="horizontal",
            alt="Deployment diagnostics showing SQLite WAL status, persistent assets directory, upload guardrails, access gate, Gemini AI status, and audit chain integrity",
        )
        audit_exp = st.expander(f"Recent deterministic audit trail (`{ws_id}` · {chain_count} events)", expanded=False, on_change="rerun")
        if audit_exp.open:
            audit_df = db.load_audit_logs_df(ws_id, limit=25)
            if audit_df.empty:
                audit_exp.info("No audit events recorded for this workspace yet.", title="Empty audit log")
            else:
                show_audit = audit_df[["id", "created_at", "action", "entity_type", "entity_id", "artifact_sha256", "event_hash"]].copy()
                show_audit["artifact_sha256"] = show_audit["artifact_sha256"].str.slice(0, 12)
                show_audit["event_hash"] = show_audit["event_hash"].str.slice(0, 16)
                audit_exp.dataframe(
                    show_audit,
                    hide_index=True,
                    alt="Deterministic hash-chained audit trail scoped to the active workspace",
                )
