"""Golden Hour Radar — Early-stage Sources Sought, RFI, Pre-Solicitation, and Recompete Capture."""

from __future__ import annotations

from datetime import date, timedelta

import streamlit as st

from core import alerts, auth, db, govcon_apis
from core.ics_export import build_opportunity_ics
from core.scoring import compute_golden_hour_urgency
from core.ui_helpers import (
    active_workspace_id,
    cached_company_profile,
    cached_opportunities,
    card_header,
    clear_data_cache,
    fmt_currency_m,
    guard_writable,
    is_read_only_demo,
)

ws_id = active_workspace_id()
company = cached_company_profile(ws_id)
opps_df = cached_opportunities(ws_id)

st.caption(
    "Win before the RFP drops — track high-leverage Sources Sought, RFIs, pre-solicitations, "
    "and expiring incumbent contracts during the critical pre-RFP shaping window."
)

# --- Side Drawer Dialogs ---


@st.dialog("Capture brief & shaping plan", width="large", position="right")
def opportunity_drawer(opp_id: int) -> None:
    opp = db.get_opportunity_by_id(opp_id, workspace_id=ws_id)
    if not opp:
        st.error("Opportunity not found in this workspace.")
        return

    st.session_state.selected_opp_id = int(opp_id)
    st.markdown(f"### {opp['title']}")
    st.caption(f"`{opp['notice_id']}` · {opp['agency']} — {opp['sub_agency']} · Workspace `{ws_id}`")

    days_rem = int(opp["golden_hour_days_left"])
    days_label = f"{abs(days_rem)}d overdue" if days_rem < 0 else ("Due today" if days_rem == 0 else f"{days_rem}d left")
    with st.container(horizontal=True):
        st.badge(opp["notice_type"], icon=":material/wb_twilight:", color="orange")
        st.badge(opp["set_aside"], icon=":material/verified:", color="green")
        st.badge(opp["clearance_required"], icon=":material/shield:", color="blue")
        st.badge(days_label, icon=":material/schedule:", color="red")

    st.space("small")
    st.table(
        {
            ":material/payments: Est. ceiling": fmt_currency_m(float(opp["estimated_value"])),
            ":material/gavel: Vehicle": opp["contract_vehicle"],
            ":material/business: NAICS / PSC": f"`{opp['naics']}` / `{opp['psc']}`",
            ":material/schedule: Response due": opp["response_deadline"],
            ":material/groups: Incumbent": f"{opp['incumbent_name'] or 'New Requirement'} (`{opp['incumbent_contract_id'] or 'N/A'}`)",
            ":material/warning: Vulnerability": opp["incumbent_vulnerability"] or "Unassessed",
            ":material/description: Contracting Officer": f"{opp['co_name'] or 'TBD'} ({opp['co_email'] or 'N/A'})",
        },
        border="horizontal",
        alt="Key opportunity metadata and incumbent details",
    )

    st.markdown("**Scope summary**")
    st.write(opp["description"])

    def _export_single_ics() -> bytes:
        data = build_opportunity_ics([opp], workspace_id=ws_id)
        db.log_audit_event(
            ws_id,
            "export_ics",
            "opportunity",
            str(opp_id),
            artifact_bytes=data,
            metadata={"notice_id": opp["notice_id"], "scope": "single"},
        )
        return data

    st.download_button(
        "Download deadline .ics (48h & 24h alerts)",
        data=_export_single_ics,
        file_name=f"{opp['notice_id']}_deadline.ics",
        mime="text/calendar",
        icon=":material/schedule:",
        width="stretch",
        key=f"drawer_ics_{opp_id}",
    )

    with st.form(f"drawer_capture_form_{opp_id}"):
        statuses = ["Tracking", "Qualifying", "Active Capture", "Proposal In Progress", "Submitted", "No-Bid"]
        notice_types = ["Sources Sought", "RFI", "Pre-Solicitation", "Recompete Radar", "RFP / Solicitation"]
        set_asides = ["SDVOSB", "8(a)", "HUBZone", "WOSB", "Total Small Business", "Unrestricted"]
        clearances = ["None", "Public Trust", "Secret", "Top Secret", "Top Secret / SCI"]

        new_status = st.selectbox(
            "Capture pipeline status",
            statuses,
            index=statuses.index(opp["capture_status"]) if opp["capture_status"] in statuses else 0,
        )
        new_shaping = st.text_area(
            "Golden Hour shaping action plan",
            value=opp["shaping_actions"] or "",
            height=85,
        )

        with st.expander("Edit full opportunity fields", expanded=False):
            ed_title = st.text_input("Title", value=str(opp["title"]))
            ec1, ec2 = st.columns(2)
            ed_agency = ec1.text_input("Agency", value=str(opp["agency"]))
            ed_sub = ec2.text_input("Sub-agency", value=str(opp.get("sub_agency") or ""))
            ec3, ec4, ec5 = st.columns(3)
            ed_ntype = ec3.selectbox(
                "Notice type",
                notice_types,
                index=notice_types.index(opp["notice_type"]) if opp["notice_type"] in notice_types else 0,
            )
            ed_sa = ec4.selectbox(
                "Set-aside",
                set_asides,
                index=set_asides.index(opp["set_aside"]) if opp["set_aside"] in set_asides else len(set_asides) - 1,
            )
            ed_naics = ec5.text_input("NAICS", value=str(opp["naics"]))
            ec6, ec7, ec8 = st.columns(3)
            ed_val_m = ec6.number_input(
                "Est. ceiling ($M)",
                min_value=0.0,
                max_value=5000.0,
                value=round(float(opp["estimated_value"]) / 1e6, 2),
                step=0.5,
            )
            try:
                cur_dl = date.fromisoformat(str(opp["response_deadline"])[:10])
            except ValueError:
                cur_dl = date.today() + timedelta(days=14)
            ed_deadline = ec7.date_input("Response deadline", value=cur_dl)
            ed_clr = ec8.selectbox(
                "Clearance",
                clearances,
                index=clearances.index(opp["clearance_required"]) if opp["clearance_required"] in clearances else 1,
            )
            ec9, ec10 = st.columns(2)
            ed_vehicle = ec9.text_input("Contract vehicle", value=str(opp.get("contract_vehicle") or "Open Market"))
            ed_incumbent = ec10.text_input("Incumbent", value=str(opp.get("incumbent_name") or ""))
            ec11, ec12 = st.columns(2)
            ed_co_name = ec11.text_input("Contracting Officer", value=str(opp.get("co_name") or ""))
            ed_co_email = ec12.text_input("CO email", value=str(opp.get("co_email") or ""))
            ed_desc = st.text_area("Scope summary", value=str(opp.get("description") or ""), height=80)

        if st.form_submit_button(
            "Save changes",
            type="primary",
            icon=":material/save:",
            width="stretch",
            disabled=is_read_only_demo(),
        ):
            if guard_writable("Updating opportunity"):
                if not ed_title.strip() or not ed_agency.strip():
                    st.error("Title and agency are required.", title="Missing fields")
                else:
                    days_left = max(1, (ed_deadline - date.today()).days)
                    db.update_opportunity_details(
                        opp_id,
                        {
                            "title": ed_title.strip(),
                            "agency": ed_agency.strip(),
                            "sub_agency": ed_sub.strip(),
                            "notice_type": ed_ntype,
                            "set_aside": ed_sa,
                            "naics": ed_naics.strip() or "541512",
                            "estimated_value": float(ed_val_m) * 1e6,
                            "response_deadline": ed_deadline.isoformat(),
                            "golden_hour_days_left": days_left,
                            "clearance_required": ed_clr,
                            "contract_vehicle": ed_vehicle.strip() or "Open Market",
                            "incumbent_name": ed_incumbent.strip() or "New Requirement",
                            "co_name": ed_co_name.strip(),
                            "co_email": ed_co_email.strip(),
                            "description": ed_desc.strip(),
                            "capture_status": new_status,
                            "shaping_actions": new_shaping,
                        },
                        workspace_id=ws_id,
                    )
                    clear_data_cache()
                    st.toast("Opportunity & capture plan updated.")
                    st.rerun()

    if not is_read_only_demo() and auth.can_delete_records():
        with st.expander("Danger zone — delete opportunity", expanded=False):
            confirm_del = st.checkbox(
                f"Confirm permanent deletion of `{opp['notice_id']}` (and its linked scorecards, compliance matrix, and drafts)",
                key=f"confirm_del_opp_{opp_id}",
            )
            if st.button(
                "Delete opportunity",
                type="secondary",
                icon=":material/delete:",
                disabled=not confirm_del,
                key=f"delete_opp_btn_{opp_id}",
            ):
                if guard_writable("Deleting opportunity"):
                    db.delete_opportunity(opp_id, workspace_id=ws_id)
                    if st.session_state.get("selected_opp_id") == opp_id:
                        st.session_state.pop("selected_opp_id", None)
                    clear_data_cache()
                    st.toast(f"Deleted {opp['notice_id']}.")
                    st.rerun()

    st.caption("Jump directly into another module with this opportunity selected:")
    with st.container(horizontal=True):
        st.page_link("app_pages/bid_intelligence.py", label="Score Bid/No-Bid", icon=":material/analytics:")
        st.page_link("app_pages/rfp_shredder.py", label="Shred RFP", icon=":material/document_scanner:")
        st.page_link("app_pages/teaming_hub.py", label="Find Teaming", icon=":material/handshake:")
        st.page_link("app_pages/proposal_studio.py", label="Draft Response", icon=":material/edit_document:")


@st.dialog("Add opportunity to Golden Hour Radar", width="medium")
def add_opportunity_dialog() -> None:
    with st.form("add_opp_form"):
        col1, col2 = st.columns(2)
        notice_id = col1.text_input("Notice or solicitation ID", placeholder="VA-26-SS-0991")
        notice_type = col2.selectbox(
            "Notice type",
            ["Sources Sought", "RFI", "Pre-Solicitation", "Recompete Radar", "RFP / Solicitation"],
        )
        title = st.text_input("Opportunity title", placeholder="Cloud Zero-Trust Security Engineering Support")
        col3, col4 = st.columns(2)
        agency = col3.text_input("Agency", value="Department of Veterans Affairs")
        sub_agency = col4.text_input("Sub-agency / office", placeholder="OIT")
        col5, col6, col7 = st.columns(3)
        set_aside = col5.selectbox(
            "Set-aside",
            ["SDVOSB", "8(a)", "HUBZone", "WOSB", "Total Small Business", "Unrestricted"],
        )
        naics = col6.text_input("NAICS code", value=company.get("primary_naics", "541512"))
        est_m = col7.number_input("Est. value ($M)", min_value=0.1, max_value=500.0, value=12.5, step=0.5)
        col8, col9 = st.columns(2)
        deadline = col8.date_input("Response deadline", value=date.today() + timedelta(days=14))
        clearance = col9.selectbox("Clearance required", ["Public Trust", "Secret", "Top Secret", "Top Secret / SCI"])
        incumbent = st.text_input("Incumbent contractor (if recompete)", placeholder="Leave blank if new requirement")
        description = st.text_area("Scope & Golden Hour shaping notes", height=90)

        if st.form_submit_button("Add to pipeline", type="primary", icon=":material/add:", width="stretch"):
            if not guard_writable("Adding opportunities"):
                return
            if not notice_id.strip() or not title.strip():
                st.error("Notice ID and title are required.", title="Missing fields")
            else:
                days_left = max(1, (deadline - date.today()).days)
                db.upsert_opportunity(
                    {
                        "notice_id": notice_id.strip(),
                        "title": title.strip(),
                        "agency": agency.strip() or "Federal Agency",
                        "sub_agency": sub_agency.strip(),
                        "notice_type": notice_type,
                        "set_aside": set_aside,
                        "naics": naics.strip() or "541512",
                        "estimated_value": est_m * 1e6,
                        "response_deadline": deadline.isoformat(),
                        "golden_hour_days_left": days_left,
                        "golden_hour_stage": "Prime Golden Hour" if notice_type in {"Sources Sought", "RFI"} else "Shaping Window",
                        "clearance_required": clearance,
                        "incumbent_name": incumbent.strip() or "New Requirement",
                        "description": description.strip() or "Added manually to Golden Hour Radar.",
                        "source": "Manual Entry",
                    },
                    workspace_id=ws_id,
                )
                clear_data_cache()
                st.toast(f"Added {notice_id.strip()} to Golden Hour Radar.")
                st.rerun()


# --- Filter Toolbar ---

def reset_radar_filters() -> None:
    st.session_state.radar_stage_filter = "All"
    st.session_state.radar_set_asides = []
    st.session_state.radar_search = ""
    st.session_state.radar_only_eligible = False


with st.container(horizontal=True, vertical_alignment="center"):
    stage_filter = st.segmented_control(
        "Notice stage",
        ["All", "Golden Hour (RFI/SS)", "Recompete Radar", "Active RFPs"],
        default="All",
        selection_mode="single",
        key="radar_stage_filter",
        label_visibility="collapsed",
    )
    search_query = st.text_input(
        "Search opportunities",
        placeholder="Search title, agency, NAICS, or incumbent...",
        key="radar_search",
        label_visibility="collapsed",
    )
    with st.popover("Filters", icon=":material/tune:"):
        set_aside_filter = st.pills(
            "Set-aside type",
            ["SDVOSB", "8(a)", "HUBZone", "WOSB", "Total Small Business", "Unrestricted"],
            selection_mode="multi",
            key="radar_set_asides",
        )
        only_eligible = st.toggle(
            "Highlight my company's eligible set-asides only",
            value=False,
            key="radar_only_eligible",
        )
    st.button("Reset", icon=":material/restart_alt:", type="tertiary", on_click=reset_radar_filters, key="radar_reset_btn")
    if st.button(
        "Add opportunity",
        icon=":material/add:",
        type="primary",
        key="radar_add_btn",
        disabled=is_read_only_demo(),
    ):
        add_opportunity_dialog()

# Enrich dataframe with urgency scores
if not opps_df.empty:
    urgencies = [
        compute_golden_hour_urgency(
            str(r["notice_type"]),
            int(r["golden_hour_days_left"]),
            str(r["set_aside"]),
            company.get("certifications", ""),
        )
        for _, r in opps_df.iterrows()
    ]
    opps_df = opps_df.copy()
    opps_df["urgency_score"] = [u["urgency_score"] for u in urgencies]
    opps_df["urgency_label"] = [u["urgency_label"] for u in urgencies]
    opps_df["value_m"] = (opps_df["estimated_value"] / 1e6).round(2)

# Apply filters
filtered_df = opps_df.copy()
if not filtered_df.empty:
    if stage_filter == "Golden Hour (RFI/SS)":
        filtered_df = filtered_df[filtered_df["notice_type"].isin(["Sources Sought", "RFI", "Pre-Solicitation"])]
    elif stage_filter == "Recompete Radar":
        filtered_df = filtered_df[filtered_df["notice_type"] == "Recompete Radar"]
    elif stage_filter == "Active RFPs":
        filtered_df = filtered_df[filtered_df["notice_type"] == "RFP / Solicitation"]

    if set_aside_filter:
        filtered_df = filtered_df[filtered_df["set_aside"].isin(set_aside_filter)]

    if only_eligible:
        certs_lower = company.get("certifications", "").lower()
        eligible_mask = filtered_df["set_aside"].apply(
            lambda sa: (
                "unrestricted" in str(sa).lower()
                or "total small business" in str(sa).lower()
                or any(c in str(sa).lower() and c in certs_lower for c in ["sdvosb", "8(a)", "hubzone", "wosb"])
            )
        )
        filtered_df = filtered_df[eligible_mask]

    if search_query.strip():
        q = search_query.strip().lower()
        mask = (
            filtered_df["title"].str.lower().str.contains(q, na=False)
            | filtered_df["agency"].str.lower().str.contains(q, na=False)
            | filtered_df["naics"].str.lower().str.contains(q, na=False)
            | filtered_df["incumbent_name"].fillna("").str.lower().str.contains(q, na=False)
            | filtered_df["notice_id"].str.lower().str.contains(q, na=False)
        )
        filtered_df = filtered_df[mask]

# --- KPI Row ---
total_pipeline = float(filtered_df["estimated_value"].sum()) if not filtered_df.empty else 0.0
gh_window_count = int(
    filtered_df["notice_type"].isin(["Sources Sought", "RFI", "Pre-Solicitation"]).sum()
) if not filtered_df.empty else 0
weighted_pipeline = float(
    (filtered_df["estimated_value"] * (filtered_df["pwin_score"] / 100.0)).sum()
) if not filtered_df.empty else 0.0
urgent_count = int((filtered_df["golden_hour_days_left"] <= 14).sum()) if not filtered_df.empty else 0

with st.grid(4, gap="medium"):
    st.metric(
        "Tracked ceiling",
        fmt_currency_m(total_pipeline),
        f"{len(filtered_df)} notices matched",
        border=True,
        height="stretch",
        help="Sum of estimated contract ceilings across currently filtered opportunities.",
    )
    st.metric(
        "PWin-weighted pipeline",
        fmt_currency_m(weighted_pipeline),
        f"Avg PWin {filtered_df['pwin_score'].mean():.0f}%" if not filtered_df.empty else "0%",
        border=True,
        height="stretch",
        help="Expected contract value weighted by each opportunity's Bid/No-Bid PWin score.",
    )
    st.metric(
        "Golden Hour shaping leads",
        str(gh_window_count),
        "Pre-RFP leverage window",
        border=True,
        height="stretch",
        help="Sources Sought, RFIs, and Pre-Solicitations where you can still shape requirements and set-asides.",
    )
    st.metric(
        "Closing within 14 days",
        str(urgent_count),
        "Action required" if urgent_count else "On track",
        delta_color="inverse" if urgent_count else "normal",
        border=True,
        height="stretch",
        help="Notices with a response deadline in the next 14 days.",
    )

# --- Automated Capture Alerts & Push Digest ---
alert_exp = st.expander(
    f"Capture alerts & executive digest ({urgent_count} closing <=14d)",
    icon=":material/notifications:",
    expanded=False,
    on_change="rerun",
)
if alert_exp.open:
    digest = alerts.build_workspace_alert_digest(ws_id)
    ch_status = alerts.get_alert_channel_status()
    alert_exp.code(digest["text_body"], language="text")
    ac1, ac2 = alert_exp.columns(2)
    recipient_email = ac1.text_input(
        "Digest recipient email",
        placeholder="capture-lead@yourcompany.com",
        key=f"radar_alert_email_{ws_id}",
    )
    custom_webhook = ac2.text_input(
        "Slack webhook URL (optional override)",
        type="password",
        placeholder="Uses SLACK_WEBHOOK_URL env var if blank",
        key=f"radar_alert_slack_{ws_id}",
    )
    with alert_exp.container(horizontal=True):
        st.download_button(
            "Download .eml draft",
            data=lambda: alerts.build_alert_eml_bytes(digest, recipient_email),
            file_name=f"ghb_{ws_id}_capture_digest.eml",
            mime="message/rfc822",
            icon=":material/mail:",
            key=f"radar_dl_eml_{ws_id}",
        )
        if st.button(
            "Send to Slack",
            type="secondary",
            icon=":material/send:",
            disabled=is_read_only_demo() or (not ch_status["slack"] and not custom_webhook.strip()),
            key=f"radar_send_slack_{ws_id}",
        ):
            if guard_writable("Sending Slack alert"):
                ok_s, msg_s = alerts.send_slack_alert(digest, ws_id, webhook_url=custom_webhook.strip() or None)
                if ok_s:
                    alert_exp.success(msg_s, title="Slack delivered")
                else:
                    alert_exp.warning(msg_s, title="Slack notice")
        if st.button(
            "Send SMTP email",
            type="secondary",
            icon=":material/forward_to_inbox:",
            disabled=is_read_only_demo() or not ch_status["smtp"],
            key=f"radar_send_smtp_{ws_id}",
        ):
            if guard_writable("Sending email digest"):
                ok_e, msg_e = alerts.send_smtp_alert(digest, ws_id, recipient_email)
                if ok_e:
                    alert_exp.success(msg_e, title="Email sent")
                else:
                    alert_exp.warning(msg_e, title="SMTP notice")

# --- Interactive Pipeline Table with Side-Drawer Action & .ics Export ---
with st.container(border=True):
    controls = card_header(
        "Federal opportunity radar",
        "Click Inspect on any row for the capture brief, or export 48h/24h VALARM calendar reminders.",
        badge_text="Golden Hour Window",
    )
    if not filtered_df.empty:
        export_records = filtered_df.to_dict(orient="records")
        export_csv_cols = [
            c
            for c in [
                "notice_id",
                "title",
                "agency",
                "sub_agency",
                "notice_type",
                "set_aside",
                "naics",
                "estimated_value",
                "response_deadline",
                "golden_hour_days_left",
                "urgency_score",
                "pwin_score",
                "capture_status",
                "incumbent_name",
                "contract_vehicle",
                "source",
            ]
            if c in filtered_df.columns
        ]
        export_csv_df = filtered_df[export_csv_cols].copy()

        def _export_pipeline_csv() -> bytes:
            data = export_csv_df.to_csv(index=False).encode("utf-8")
            db.log_audit_event(
                ws_id,
                "export_csv",
                "opportunity_batch",
                ws_id,
                artifact_bytes=data,
                metadata={"count": len(export_csv_df), "scope": "filtered_radar"},
            )
            return data

        def _export_filtered_ics() -> bytes:
            data = build_opportunity_ics(export_records, workspace_id=ws_id)
            db.log_audit_event(
                ws_id,
                "export_ics",
                "opportunity_batch",
                ws_id,
                artifact_bytes=data,
                metadata={"count": len(export_records), "scope": "filtered_radar"},
            )
            return data

        controls.download_button(
            "Export CSV",
            data=_export_pipeline_csv,
            file_name=f"golden_hour_{ws_id}_pipeline.csv",
            mime="text/csv",
            icon=":material/download:",
            key="radar_export_all_csv",
        )
        controls.download_button(
            "Export .ics (48h/24h)",
            data=_export_filtered_ics,
            file_name=f"golden_hour_{ws_id}_deadlines.ics",
            mime="text/calendar",
            icon=":material/schedule:",
            key="radar_export_all_ics",
        )
    sync_choice = controls.menu_button(
        ":material/sync: Live sync",
        [
            ":material/bolt: Pull live USASpending recompetes (no key)",
            ":material/search: Sync live SAM.gov notices (uses API key)",
        ],
        type="secondary",
        key="radar_sync_menu",
        disabled=is_read_only_demo(),
    )
    if sync_choice and guard_writable("Live API sync"):
        primary_naics = company.get("primary_naics", "541512")
        if "USASpending" in sync_choice:
            with st.spinner(f"Querying USASpending.gov for expiring NAICS {primary_naics} awards..."):
                rows, err = govcon_apis.fetch_usaspending_expiring_contracts(primary_naics, limit=5)
            if err:
                st.warning(err, title="Live USASpending sync unavailable")
            else:
                for rec in rows:
                    db.upsert_opportunity(rec, workspace_id=ws_id)
                clear_data_cache()
                st.success(f"Imported {len(rows)} live expiring contracts from USASpending.gov.", title="Sync complete")
                st.rerun()
        else:
            api_key = st.session_state.get("sam_api_key", "")
            with st.spinner(f"Querying SAM.gov Opportunities v2 for NAICS {primary_naics}..."):
                rows, err = govcon_apis.fetch_sam_opportunities(api_key, primary_naics, days_back=30, limit=5)
            if err:
                st.info(err, title="SAM.gov API key needed")
            else:
                for rec in rows:
                    db.upsert_opportunity(rec, workspace_id=ws_id)
                clear_data_cache()
                st.success(f"Synced {len(rows)} live notices from SAM.gov.", title="Sync complete")
                st.rerun()

    if opps_df.empty:
        st.info(
            f"Workspace `{ws_id}` has no opportunities yet. Pull live awards with **Live sync**, add a notice manually, "
            "or load a starter GovCon sample pipeline below to test all 6 modules right away.",
            title="Fresh workspace ready",
        )
        if not is_read_only_demo() and st.button(
            "Load starter GovCon pipeline (10 sample bids)",
            type="primary",
            icon=":material/bolt:",
            key=f"radar_seed_starter_{ws_id}",
        ):
            if guard_writable("Seeding starter pipeline"):
                counts = db.seed_workspace_sample_bids(ws_id, reset_existing=False)
                db.log_audit_event(
                    ws_id,
                    "starter_pipeline_seeded",
                    "workspace",
                    ws_id,
                    metadata=counts,
                )
                clear_data_cache()
                st.success(
                    f"Loaded {counts['opportunities']} sample bids, {counts['partners']} teaming partners, "
                    f"and {counts['past_performance']} CPARS citations into `{ws_id}`.",
                    title="Starter pipeline ready",
                )
                st.rerun()
    elif filtered_df.empty:
        st.info("No opportunities match your active filters. Click Reset to view all opportunities in this workspace.", title="No matches")
    else:
        display_df = filtered_df[
            [
                "id",
                "notice_id",
                "title",
                "agency",
                "notice_type",
                "set_aside",
                "value_m",
                "golden_hour_days_left",
                "urgency_score",
                "pwin_score",
                "capture_status",
            ]
        ].copy()
        display_df["inspect"] = ":material/visibility: Inspect"

        st.dataframe(
            display_df,
            column_config={
                "id": None,
                "notice_id": st.column_config.TextColumn("Notice ID", pinned=True),
                "title": st.column_config.TextColumn("Opportunity", width="large"),
                "agency": st.column_config.TextColumn("Agency"),
                "notice_type": st.column_config.TextColumn("Stage"),
                "set_aside": st.column_config.TextColumn("Set-aside"),
                "value_m": st.column_config.NumberColumn("Ceiling ($M)", format="$%.1fM"),
                "golden_hour_days_left": st.column_config.NumberColumn("Days left", format="%dd"),
                "urgency_score": st.column_config.ProgressColumn("Golden Hour score", min_value=0, max_value=100),
                "pwin_score": st.column_config.ProgressColumn("PWin %", min_value=0, max_value=100, format="%.0f%%"),
                "capture_status": st.column_config.TextColumn("Capture status"),
                "inspect": st.column_config.ButtonColumn(
                    "Brief",
                    key="radar_inspect_click",
                    type="secondary",
                ),
            },
            hide_index=True,
            alt="Filtered federal government contracting opportunities with Golden Hour urgency and PWin scores",
        )

        click = st.session_state.get("radar_inspect_click")
        if click is not None:
            clicked_row_idx = int(click.row)
            if 0 <= clicked_row_idx < len(display_df):
                clicked_opp_id = int(display_df.iloc[clicked_row_idx]["id"])
                opportunity_drawer(clicked_opp_id)

# --- Analytics Charts Row (ECharts) ---
if not filtered_df.empty:
    col_left, col_right = st.columns(2)
    with col_left:
        with st.container(border=True):
            card_header(
                "Pipeline value by agency",
                "Total estimated contract ceiling ($M) grouped by federal department.",
            )
            agency_df = (
                filtered_df.groupby("agency", as_index=False)["value_m"]
                .sum()
                .sort_values("value_m", ascending=True)
            )
            agency_df["short_agency"] = agency_df["agency"].str.replace("Department of ", "", regex=False)
            st.echarts_chart(
                {
                    "tooltip": {"trigger": "axis", "valueFormatter": "$%.1fM"},
                    "dataset": {"source": agency_df[["short_agency", "value_m"]]},
                    "grid": {"left": 140, "right": 24, "top": 16, "bottom": 28},
                    "xAxis": {"type": "value", "name": "$M"},
                    "yAxis": {"type": "category"},
                    "series": [
                        {
                            "type": "bar",
                            "name": "Ceiling ($M)",
                            "encode": {"x": "value_m", "y": "short_agency"},
                        }
                    ],
                },
                height=max(240, 56 + 34 * len(agency_df)),
                alt="Horizontal bar chart comparing tracked federal contract ceiling in millions across agencies",
            )

    with col_right:
        with st.container(border=True):
            card_header(
                "Golden Hour window breakdown",
                "Opportunity count and ceiling by procurement lifecycle stage.",
            )
            stage_df = (
                filtered_df.groupby("notice_type", as_index=False)
                .agg(opportunities=("id", "count"), ceiling_m=("value_m", "sum"))
            )
            st.echarts_chart(
                {
                    "tooltip": {"trigger": "axis"},
                    "legend": {},
                    "dataset": {"source": stage_df},
                    "grid": {"left": 48, "right": 48, "top": 36, "bottom": 36},
                    "xAxis": {"type": "category"},
                    "yAxis": [
                        {"type": "value", "name": "$M"},
                        {"type": "value", "name": "Count", "minInterval": 1},
                    ],
                    "series": [
                        {
                            "type": "bar",
                            "name": "Ceiling ($M)",
                            "yAxisIndex": 0,
                            "encode": {"x": "notice_type", "y": "ceiling_m"},
                        },
                        {
                            "type": "line",
                            "name": "Notices",
                            "yAxisIndex": 1,
                            "encode": {"x": "notice_type", "y": "opportunities"},
                        },
                    ],
                },
                height=max(240, 56 + 34 * len(agency_df)),
                alt="Combined bar and line chart showing contract ceiling and notice counts across procurement stages",
            )
