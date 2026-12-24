"""Golden Hour Radar — Early-stage Sources Sought, RFI, Pre-Solicitation, and Recompete Capture."""

from __future__ import annotations

from datetime import date, timedelta

import streamlit as st

from core import db, govcon_apis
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

    with st.container(horizontal=True):
        st.badge(opp["notice_type"], icon=":material/wb_twilight:", color="orange")
        st.badge(opp["set_aside"], icon=":material/verified:", color="green")
        st.badge(opp["clearance_required"], icon=":material/shield:", color="blue")
        st.badge(f"{opp['golden_hour_days_left']}d left", icon=":material/schedule:", color="red")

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
        new_status = st.selectbox(
            "Capture pipeline status",
            statuses,
            index=statuses.index(opp["capture_status"]) if opp["capture_status"] in statuses else 0,
        )
        new_shaping = st.text_area(
            "Golden Hour shaping action plan",
            value=opp["shaping_actions"] or "",
            height=90,
        )
        if st.form_submit_button(
            "Save capture plan",
            type="primary",
            icon=":material/save:",
            width="stretch",
            disabled=is_read_only_demo(),
        ):
            if guard_writable("Saving capture plan"):
                db.update_opportunity_capture_status(opp_id, new_status, new_shaping, workspace_id=ws_id)
                clear_data_cache()
                st.toast("Capture plan updated.")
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

# --- Interactive Pipeline Table with Side-Drawer Action & .ics Export ---
with st.container(border=True):
    controls = card_header(
        "Federal opportunity radar",
        "Click Inspect on any row for the capture brief, or export 48h/24h VALARM calendar reminders.",
        badge_text="Golden Hour Window",
    )
    if not filtered_df.empty:
        export_records = filtered_df.to_dict(orient="records")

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

    if filtered_df.empty:
        st.info("No opportunities match your active filters. Click Reset or seed sample bids in Company Profile.", title="No matches")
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
