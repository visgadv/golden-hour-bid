"""Bid / No-Bid Scorecard, Incumbent Intelligence, and Price-to-Win (PTW) Wrap Calculator."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from core import db, govcon_apis
from core.proposal_engine import build_executive_gate_brief_pdf
from core.scoring import (
    SCORECARD_LABELS,
    build_multiyear_pricing_schedule,
    build_pricing_summary,
    compute_pwin,
)
from core.ui_helpers import (
    active_workspace_id,
    cached_agency_spend,
    cached_company_profile,
    card_header,
    clear_data_cache,
    fmt_currency_m,
    guard_writable,
    is_read_only_demo,
    opportunity_selector,
)

ws_id = active_workspace_id()
company = cached_company_profile(ws_id)
opp = opportunity_selector("bid_intel", label="Select opportunity to evaluate")

if opp is None:
    st.stop()

opp_id = int(opp["id"])
st.caption(
    f"`{opp['notice_id']}` · {opp['agency']} ({opp['sub_agency']}) · "
    f"Set-aside: **{opp['set_aside']}** · Est. ceiling: **{fmt_currency_m(float(opp['estimated_value']))}**"
)

section = st.segmented_control(
    "Intelligence view",
    ["Bid / No-Bid Gate", "Incumbent & Agency Spend", "Price-to-Win & Wrap Rates"],
    default="Bid / No-Bid Gate",
    selection_mode="single",
    key="bid_intel_view",
    label_visibility="collapsed",
)

# ==============================================================================
# VIEW 1: Weighted Bid / No-Bid Gate & PWin Scorecard
# ==============================================================================
if section == "Bid / No-Bid Gate":
    existing = db.get_bid_scorecard(opp_id, workspace_id=ws_id) or {}
    col_form, col_result = st.columns([3, 2])

    with col_form:
        with st.container(border=True):
            card_header(
                "8-factor capture gate scorecard",
                "Score each GovCon dimension from 1 (Weak) to 5 (Dominant) to calculate weighted PWin.",
            )
            with st.form(f"bid_gate_form_{opp_id}"):
                live_scores: dict[str, int] = {}
                left_c, right_c = st.columns(2)
                keys = list(SCORECARD_LABELS.keys())
                for idx, key in enumerate(keys):
                    label, help_txt = SCORECARD_LABELS[key]
                    default_val = int(existing.get(key, 3))
                    target_col = left_c if idx % 2 == 0 else right_c
                    live_scores[key] = target_col.slider(
                        label,
                        min_value=1,
                        max_value=5,
                        value=default_val,
                        help=help_txt,
                        key=f"slider_{opp_id}_{key}",
                    )

                rationale = st.text_area(
                    "Executive gate rationale & action items",
                    value=str(existing.get("rationale") or ""),
                    placeholder="Capture decision rationale, required shaping moves, or walk-away triggers...",
                    height=80,
                )
                submitted = st.form_submit_button(
                    "Save Bid / No-Bid decision",
                    type="primary",
                    icon=":material/verified:",
                    width="stretch",
                    disabled=is_read_only_demo(),
                )
                pwin_val, rec_label = compute_pwin(live_scores)
                if submitted and guard_writable("Saving Bid / No-Bid scorecard"):
                    db.save_bid_scorecard(
                        opp_id,
                        {
                            **live_scores,
                            "pwin_score": pwin_val,
                            "recommendation": rec_label,
                            "rationale": rationale.strip(),
                        },
                        workspace_id=ws_id,
                    )
                    clear_data_cache()
                    st.success(
                        f"Saved Bid Gate decision: {rec_label} ({pwin_val:.1f}% PWin).",
                        title="Scorecard saved",
                    )

    preview_scores = {
        k: int(st.session_state.get(f"slider_{opp_id}_{k}", existing.get(k, 3)))
        for k in SCORECARD_LABELS
    }
    pwin_now, rec_now = compute_pwin(preview_scores)
    expected_val = float(opp["estimated_value"]) * (pwin_now / 100.0)

    with col_result:
        with st.container(border=True):
            gate_controls = card_header("Gate recommendation", "Weighted PWin & expected capture value")
            live_rationale = str(existing.get("rationale") or "")

            def _export_gate_brief() -> bytes:
                boe_df = db.load_pricing_lines_df(opp_id, workspace_id=ws_id)
                _, ptw_sum = build_pricing_summary(
                    boe_df,
                    float(company["fringe_rate"]),
                    float(company["overhead_rate"]),
                    float(company["ga_rate"]),
                    float(company["target_fee"]),
                )
                audit_rec = db.log_audit_event(
                    ws_id,
                    "export_gate_brief_pdf",
                    "bid_scorecard",
                    str(opp_id),
                    metadata={"notice_id": opp["notice_id"], "pwin_score": pwin_now, "verdict": rec_now},
                )
                return build_executive_gate_brief_pdf(
                    company,
                    opp,
                    preview_scores,
                    pwin_now,
                    rec_now,
                    live_rationale,
                    ptw_sum,
                    workspace_id=ws_id,
                    audit_id=audit_rec["audit_id"],
                )

            gate_controls.download_button(
                "Gate Brief PDF",
                data=_export_gate_brief,
                file_name=f"{opp['notice_id']}_Capture_Gate_Brief.pdf",
                mime="application/pdf",
                icon=":material/download:",
                key=f"dl_gate_brief_{opp_id}",
            )
            m1, m2 = st.columns(2)
            m1.metric("Probability of win", f"{pwin_now:.1f}%", rec_now, border=True, height="stretch")
            m2.metric("Risk-adjusted value", fmt_currency_m(expected_val), f"of {fmt_currency_m(float(opp['estimated_value']))}", border=True, height="stretch")

            if rec_now == "Strong Go":
                st.success("Strong Go — prioritize capture resources and lock in shaping milestones.", title="Gate verdict")
            elif rec_now in {"Go (With Teaming)", "Conditional Go"}:
                st.warning(
                    f"{rec_now} — close clearance, set-aside, or incumbent intel gaps before investing full B&P.",
                    title="Gate verdict",
                )
            else:
                st.error("No-Bid — preserve B&P budget for higher-probability Golden Hour leads.", title="Gate verdict")

            chart_df = pd.DataFrame(
                {
                    "dimension": [SCORECARD_LABELS[k][0].split(" &")[0] for k in SCORECARD_LABELS],
                    "score": [preview_scores[k] for k in SCORECARD_LABELS],
                }
            )
            st.echarts_chart(
                {
                    "tooltip": {"trigger": "axis"},
                    "dataset": {"source": chart_df},
                    "grid": {"left": 145, "right": 20, "top": 12, "bottom": 24},
                    "xAxis": {"type": "value", "min": 0, "max": 5},
                    "yAxis": {"type": "category"},
                    "series": [
                        {
                            "type": "bar",
                            "name": "Score (1–5)",
                            "encode": {"x": "score", "y": "dimension"},
                        }
                    ],
                },
                height=290,
                alt="Horizontal bar chart of the eight Bid No-Bid evaluation dimension scores out of five",
            )

# ==============================================================================
# VIEW 2: Incumbent & Agency Spend Intelligence
# ==============================================================================
elif section == "Incumbent & Agency Spend":
    ceiling = float(opp.get("incumbent_ceiling") or 0.0)
    obligated = float(opp.get("incumbent_obligated") or 0.0)
    burn_pct = (obligated / ceiling * 100.0) if ceiling > 0 else 0.0

    with st.grid(4, gap="medium"):
        st.metric(
            "Incumbent contractor",
            str(opp.get("incumbent_name") or "New Requirement")[:22],
            f"Contract {opp.get('incumbent_contract_id') or 'N/A'}",
            border=True,
            height="stretch",
        )
        st.metric(
            "Current ceiling",
            fmt_currency_m(ceiling) if ceiling else "N/A",
            f"Expires {opp.get('incumbent_expiration') or 'TBD'}",
            border=True,
            height="stretch",
        )
        st.metric(
            "Ceiling burn rate",
            f"{burn_pct:.1f}%",
            "Bridge risk (>88%)" if burn_pct >= 88 else "Normal burn",
            delta_color="inverse" if burn_pct >= 88 else "normal",
            border=True,
            height="stretch",
        )
        st.metric(
            "Target vehicle",
            str(opp.get("contract_vehicle") or "Open Market")[:22],
            f"NAICS {opp['naics']}",
            border=True,
            height="stretch",
        )

    with st.container(border=True):
        card_header("Incumbent vulnerability dossier", "Actionable capture intelligence to unseat the incumbent")
        st.info(
            str(opp.get("incumbent_vulnerability") or "No vulnerability notes logged yet."),
            title="Capture intelligence signal",
        )
        st.markdown(f"**Recommended Golden Hour shaping moves:** {opp.get('shaping_actions') or 'Schedule OSDBU & PM discovery call.'}")

    spend_df = cached_agency_spend(opp["agency"])
    if spend_df.empty:
        spend_df = cached_agency_spend()
        chart_caption = "Federal multi-agency IT/services obligation trajectory and small business share."
        spend_df = spend_df.groupby("fiscal_year", as_index=False).agg(
            obligations_m=("obligations_m", "sum"),
            small_biz_share=("small_biz_share", "mean"),
        )
    else:
        chart_caption = f"{opp['agency']} historical obligations ($M) and small business award share."

    with st.container(border=True):
        card_header("Agency spend & small business share trend", chart_caption)
        spend_plot = spend_df[["fiscal_year", "obligations_m", "small_biz_share"]].copy()
        spend_plot["small_biz_pct"] = (spend_plot["small_biz_share"] * 100.0).round(1)
        st.echarts_chart(
            {
                "tooltip": {"trigger": "axis"},
                "legend": {},
                "dataset": {"source": spend_plot[["fiscal_year", "obligations_m", "small_biz_pct"]]},
                "grid": {"left": 56, "right": 56, "top": 40, "bottom": 32},
                "xAxis": {"type": "category"},
                "yAxis": [
                    {"type": "value", "name": "Obligations ($M)"},
                    {"type": "value", "name": "Small Biz %", "min": 0, "max": 60},
                ],
                "series": [
                    {
                        "type": "bar",
                        "name": "Obligations ($M)",
                        "yAxisIndex": 0,
                        "encode": {"x": "fiscal_year", "y": "obligations_m"},
                    },
                    {
                        "type": "line",
                        "name": "Small Business Share (%)",
                        "yAxisIndex": 1,
                        "encode": {"x": "fiscal_year", "y": "small_biz_pct"},
                    },
                ],
            },
            height=300,
            alt="Agency annual contract obligations and small business participation share from FY22 to FY26",
        )

# ==============================================================================
# VIEW 3: Price-to-Win (PTW) & Indirect Wrap Rate Builder
# ==============================================================================
else:
    col_rates, col_ptw = st.columns([2, 3])
    with col_rates:
        with st.container(border=True):
            card_header("Indirect wrap rate levers", "Model fringe, overhead, G&A, and fee against the IGCE.")
            r1, r2 = st.columns(2)
            fringe = r1.number_input("Fringe rate (%)", 0.0, 80.0, float(company["fringe_rate"]) * 100.0, 0.5, key=f"ptw_fringe_{opp_id}") / 100.0
            overhead = r2.number_input("Overhead rate (%)", 0.0, 120.0, float(company["overhead_rate"]) * 100.0, 0.5, key=f"ptw_oh_{opp_id}") / 100.0
            r3, r4 = st.columns(2)
            ga = r3.number_input("G&A rate (%)", 0.0, 40.0, float(company["ga_rate"]) * 100.0, 0.5, key=f"ptw_ga_{opp_id}") / 100.0
            fee = r4.number_input("Target fee / profit (%)", 0.0, 20.0, float(company["target_fee"]) * 100.0, 0.5, key=f"ptw_fee_{opp_id}") / 100.0
            r5, r6 = st.columns(2)
            years = r5.number_input("Contract years (Base + Options)", 1, 10, 5, 1, key=f"ptw_yrs_{opp_id}")
            esc = r6.number_input("Annual escalation (%)", 0.0, 8.0, 3.0, 0.25, key=f"ptw_esc_{opp_id}") / 100.0
            annual_odc = st.number_input(
                "Annual ODCs & Travel ($)",
                min_value=0.0,
                max_value=50_000_000.0,
                value=0.0,
                step=5_000.0,
                key=f"ptw_odc_{opp_id}",
                help="Other Direct Costs (cloud hosting, licenses, equipment, and travel) escalated across option years.",
            )

    raw_lines = db.load_pricing_lines_df(opp_id, workspace_id=ws_id)
    with st.container(border=True):
        card_header(
            "Basis of Estimate (BOE) staffing table",
            "Edit labor categories, FTEs, and unburdened hourly rates; add or delete rows as needed.",
        )
        edited_lines = st.data_editor(
            raw_lines,
            key=f"pricing_editor_{opp_id}",
            num_rows="dynamic",
            column_config={
                "lcat": st.column_config.TextColumn("Labor category (LCAT)", width="large"),
                "fte": st.column_config.NumberColumn("FTEs", min_value=0.1, max_value=100.0, step=0.5, format="%.1f"),
                "annual_hours": st.column_config.NumberColumn("Annual hours", min_value=100, max_value=2080, step=40),
                "base_hourly_rate": st.column_config.NumberColumn("Direct base ($/hr)", min_value=15.0, max_value=300.0, format="$%.2f"),
                "role_owner": st.column_config.SelectboxColumn("Owner", options=["Prime", "Subcontractor"]),
            },
            hide_index=True,
            alt="Editable labor category staffing table for Basis of Estimate pricing",
        )
        if st.button(
            "Save BOE staffing table",
            type="primary",
            icon=":material/save:",
            key=f"save_boe_{opp_id}",
            disabled=is_read_only_demo(),
        ):
            if guard_writable("Saving BOE table"):
                db.save_pricing_lines(opp_id, edited_lines, workspace_id=ws_id)
                st.toast("Basis of Estimate saved to database.")

    computed_df, summary = build_pricing_summary(edited_lines, fringe, overhead, ga, fee, int(years), esc)
    schedule_df, schedule_totals = build_multiyear_pricing_schedule(
        summary["annual_total"],
        period_years=int(years),
        escalation_rate=esc,
        annual_odc_travel=float(annual_odc),
    )
    proposed_grand_total = float(schedule_totals["grand_total"])
    igce_est = float(opp["estimated_value"])
    ptw_target = igce_est * 0.91
    delta_vs_igce = ((proposed_grand_total - igce_est) / igce_est * 100.0) if igce_est > 0 else 0.0

    with col_ptw:
        with st.container(border=True):
            card_header("Price-to-Win positioning", "Compounding wrap rate + Base/Option escalation & ODCs vs. IGCE")
            p1, p2, p3 = st.columns(3)
            p1.metric("Wrap multiplier", f"{summary['wrap_multiplier']:.3f}x", f"{summary['total_fte']:.1f} FTEs", border=True, height="stretch")
            p2.metric(
                f"{int(years)}-yr proposed total",
                fmt_currency_m(proposed_grand_total),
                f"{delta_vs_igce:+.1f}% vs ceiling",
                delta_color="inverse" if delta_vs_igce > 0 else "normal",
                border=True,
                height="stretch",
            )
            p3.metric(
                "Prime labor share",
                f"{summary['prime_share_pct']:.1f}%",
                "FAR 52.219-14 OK" if summary["prime_share_pct"] >= 50 else "Check 50% rule",
                delta_color="normal" if summary["prime_share_pct"] >= 50 else "inverse",
                border=True,
                height="stretch",
            )

            bench_df = pd.DataFrame(
                {
                    "scenario": ["Aggressive PTW (-12%)", "Target Win Band (-9%)", "Your Proposed Price", "Est. Agency Ceiling"],
                    "total_m": [
                        round(igce_est * 0.88 / 1e6, 2),
                        round(ptw_target / 1e6, 2),
                        round(proposed_grand_total / 1e6, 2),
                        round(igce_est / 1e6, 2),
                    ],
                }
            )
            st.echarts_chart(
                {
                    "tooltip": {"trigger": "axis", "valueFormatter": "$%.2fM"},
                    "dataset": {"source": bench_df},
                    "grid": {"left": 155, "right": 28, "top": 12, "bottom": 24},
                    "xAxis": {"type": "value", "name": "$M"},
                    "yAxis": {"type": "category"},
                    "series": [
                        {
                            "type": "bar",
                            "name": "Total Price ($M)",
                            "encode": {"x": "total_m", "y": "scenario"},
                        }
                    ],
                },
                height=210,
                alt="Comparison of your proposed multi-year contract price against competitive Price-to-Win bands and agency ceiling",
            )

    if not computed_df.empty:
        with st.container(border=True):
            boe_ctrl = card_header(
                "Base + Option Year Cost Volume Schedule",
                f"Includes {esc * 100:.2f}% annual escalation and ${float(annual_odc):,.0f}/yr base ODCs/Travel.",
            )

            def _export_boe_csv() -> bytes:
                out_buf = computed_df[
                    ["lcat", "role_owner", "fte", "annual_hours", "base_hourly_rate", "loaded_hourly_rate", "annual_cost"]
                ].to_csv(index=False)
                out_buf += "\n\nMULTI-YEAR CONTRACT SCHEDULE\n"
                out_buf += schedule_df.to_csv(index=False)
                data = out_buf.encode("utf-8")
                db.log_audit_event(
                    ws_id,
                    "export_boe_csv",
                    "pricing_lines",
                    str(opp_id),
                    artifact_bytes=data,
                    metadata={"notice_id": opp["notice_id"], "grand_total": proposed_grand_total},
                )
                return data

            boe_ctrl.download_button(
                "Export Cost Volume (.csv)",
                data=_export_boe_csv,
                file_name=f"{opp['notice_id']}_Cost_Volume_BOE.csv",
                mime="text/csv",
                icon=":material/download:",
                key=f"dl_boe_csv_{opp_id}",
            )

            st.dataframe(
                schedule_df,
                column_config={
                    "period": "Contract Period",
                    "escalation_factor": st.column_config.NumberColumn("Escalation", format="%.4fx"),
                    "labor_cost": st.column_config.NumberColumn("Burdened Labor", format="$%,.0f"),
                    "odc_travel_cost": st.column_config.NumberColumn("ODCs & Travel", format="$%,.0f"),
                    "period_total": st.column_config.NumberColumn("Period Total", format="$%,.0f"),
                    "cumulative_total": st.column_config.NumberColumn("Cumulative Total", format="$%,.0f"),
                },
                hide_index=True,
                alt="Multi-year contract cost volume breakdown across Base Year and Option Years including escalation and ODCs",
            )

        with st.expander("View loaded hourly bill rates by labor category", expanded=False):
            st.dataframe(
                computed_df[["lcat", "role_owner", "fte", "base_hourly_rate", "loaded_hourly_rate", "annual_cost"]],
                column_config={
                    "lcat": "Labor category",
                    "role_owner": "Owner",
                    "fte": st.column_config.NumberColumn("FTEs", format="%.1f"),
                    "base_hourly_rate": st.column_config.NumberColumn("Direct ($/hr)", format="$%.2f"),
                    "loaded_hourly_rate": st.column_config.NumberColumn("Loaded bill ($/hr)", format="$%.2f"),
                    "annual_cost": st.column_config.NumberColumn("Year 1 cost", format="$%,.0f"),
                },
                hide_index=True,
                alt="Calculated fully burdened hourly bill rates and Year 1 costs per labor category",
            )

    # Live GSA CALC+ Federal Labor Rate Benchmark
    with st.container(border=True):
        card_header(
            "Live GSA CALC+ Federal Labor Rate Benchmark",
            "Query real awarded GSA MAS hourly ceiling rates (free public federal API) to validate your loaded PTW rates.",
        )
        default_lcat = (
            str(computed_df.iloc[0]["lcat"])
            if not computed_df.empty and str(computed_df.iloc[0]["lcat"]).strip()
            else "Senior Cloud Architect"
        )
        bc1, bc2, bc3, bc4 = st.columns([2.2, 0.9, 1.0, 1.1])
        calc_query = bc1.text_input("Labor category search", value=default_lcat, key=f"calc_q_{opp_id}")
        calc_exp = bc2.number_input("Min yrs exp", min_value=0, max_value=30, value=0, step=1, key=f"calc_exp_{opp_id}")
        calc_edu = bc3.selectbox(
            "Education",
            ["Any", "Bachelors", "Masters", "Doctorate", "Associates", "High School"],
            key=f"calc_edu_{opp_id}",
        )
        calc_size = bc4.selectbox(
            "Business size",
            ["Any", "Small Business", "Other Than Small"],
            key=f"calc_size_{opp_id}",
        )

        calc_cache_key = f"gsa_calc_res_{ws_id}_{opp_id}"
        if st.button("Query Live GSA CALC+ Rates", type="primary", icon=":material/query_stats:", key=f"calc_btn_{opp_id}"):
            with st.spinner(f"Querying public GSA CALC+ ceiling rates for '{calc_query}'..."):
                c_sum, c_rows, c_err = govcon_apis.fetch_gsa_calc_labor_rates(
                    calc_query,
                    min_experience=int(calc_exp),
                    education=calc_edu,
                    business_size=calc_size,
                    limit=50,
                )
            st.session_state[calc_cache_key] = {"query": calc_query, "summary": c_sum, "rows": c_rows, "error": c_err}

        calc_res = st.session_state.get(calc_cache_key)
        if calc_res:
            if calc_res["error"]:
                st.warning(calc_res["error"], title="GSA CALC+ notice")
            else:
                cs = calc_res["summary"]
                cm1, cm2, cm3, cm4 = st.columns(4)
                cm1.metric("GSA MAS Min", f"${cs['min_rate']:,.2f}/hr", f"{int(cs['count'])} awarded rates", border=True, height="stretch")
                cm2.metric("25th Percentile", f"${cs['p25_rate']:,.2f}/hr", "Aggressive PTW floor", border=True, height="stretch")
                cm3.metric("Federal Median", f"${cs['median_rate']:,.2f}/hr", f"Mean: ${cs['mean_rate']:,.2f}/hr", border=True, height="stretch")
                cm4.metric("75th / Ceiling Max", f"${cs['p75_rate']:,.2f}/hr", f"Max: ${cs['max_rate']:,.2f}/hr", border=True, height="stretch")

                if not computed_df.empty:
                    q_low = str(calc_res["query"]).strip().lower()
                    matched_boe = computed_df[computed_df["lcat"].astype(str).str.lower().str.contains(q_low[:12], regex=False)]
                    if not matched_boe.empty:
                        our_rate = float(matched_boe.iloc[0]["loaded_hourly_rate"])
                        our_name = str(matched_boe.iloc[0]["lcat"])
                        diff_med = our_rate - cs["median_rate"]
                        if our_rate <= cs["median_rate"]:
                            st.success(
                                f"Your BOE loaded rate for **{our_name}** (`${our_rate:,.2f}/hr`) is **${abs(diff_med):,.2f}/hr below** the GSA CALC+ median (`${cs['median_rate']:,.2f}/hr`) — strongly competitive.",
                                title="Competitive PTW rate check",
                            )
                        elif our_rate <= cs["p75_rate"]:
                            st.info(
                                f"Your BOE loaded rate for **{our_name}** (`${our_rate:,.2f}/hr`) is **${diff_med:,.2f}/hr above** the median (`${cs['median_rate']:,.2f}/hr`) but within the 75th percentile (`${cs['p75_rate']:,.2f}/hr`).",
                                title="Mid-upper PTW band",
                            )
                        else:
                            st.warning(
                                f"Your BOE loaded rate for **{our_name}** (`${our_rate:,.2f}/hr`) exceeds the GSA CALC+ 75th percentile (`${cs['p75_rate']:,.2f}/hr`). Consider tuning indirect wrap rates or labor mix.",
                                title="Rate above federal 75th percentile",
                            )

                st.dataframe(
                    pd.DataFrame(calc_res["rows"]),
                    column_config={
                        "labor_category": st.column_config.TextColumn("Awarded LCAT", width="large"),
                        "vendor_name": "GSA Vendor",
                        "current_price": st.column_config.NumberColumn("Ceiling ($/hr)", format="$%.2f"),
                        "min_years_experience": "Min Exp (yrs)",
                        "education_level": "Education",
                        "business_size": "Size",
                        "contract_number": "Contract #",
                    },
                    hide_index=True,
                    alt="Awarded federal GSA MAS ceiling hourly labor rates from GSA CALC+ API",
                )
