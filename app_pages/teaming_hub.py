"""Teaming & Set-Aside Hub — Gap Analysis, Partner Matching, and FAR 52.219-14 Compliance."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from core import auth, db
from core.docx_export import build_teaming_doc_docx_bytes
from core.teaming_engine import (
    detect_opportunity_gaps,
    evaluate_far_52_219_14,
    rank_teaming_partners,
)
from core.ui_helpers import (
    active_workspace_id,
    cached_company_profile,
    cached_teaming_partners,
    card_header,
    clear_data_cache,
    guard_writable,
    is_read_only_demo,
    opportunity_selector,
)

ws_id = active_workspace_id()
company = cached_company_profile(ws_id)
opp = opportunity_selector("teaming", label="Select opportunity to build a winning team")
if opp is None:
    st.stop()

opp_id = int(opp["id"])
st.caption(
    f"Target: `{opp['notice_id']}` · Set-aside: **{opp['set_aside']}** · "
    f"Clearance: **{opp['clearance_required']}** · NAICS: `{opp['naics']}`"
)

gaps = detect_opportunity_gaps(company, opp)
if gaps:
    for g in gaps:
        if "Blocking" in g["severity"]:
            st.error(g["detail"], title=f"{g['gap_type']} — {g['severity']}")
        elif "High" in g["severity"]:
            st.warning(g["detail"], title=f"{g['gap_type']} — {g['severity']}")
        else:
            st.info(g["detail"], title=f"{g['gap_type']} — {g['severity']}")
else:
    st.success(
        f"{company['company_name']} satisfies set-aside ({opp['set_aside']}), clearance ({opp['clearance_required']}), "
        f"and NAICS ({opp['naics']}) requirements to bid as Prime. Use teaming strategically to add agency past performance or surge labor.",
        title="Prime-eligible — zero blocking gaps",
    )

deals_df = db.load_teaming_deals_df(opp_id, workspace_id=ws_id)
col_roster, col_far = st.columns([3, 2])

with col_far:
    with st.container(border=True):
        card_header(
            "FAR 52.219-14 compliance check",
            "50% Limitations on Subcontracting & Similarly Situated Entity (SSE) simulator.",
        )
        default_role = "Subcontractor" if any("Blocking" in g["severity"] for g in gaps) else "Prime"
        user_role = st.segmented_control(
            "Your company's role",
            ["Prime", "Subcontractor"],
            default=default_role,
            selection_mode="single",
            key=f"teaming_role_{opp_id}",
        )
        far_res = evaluate_far_52_219_14(
            str(opp["set_aside"]),
            str(company.get("certifications", "")),
            deals_df,
            user_role=user_role or "Prime",
        )
        if far_res["compliant"]:
            st.success(far_res["summary"], title="FAR 52.219-14 compliant")
        else:
            st.error(far_res["summary"], title="FAR 52.219-14 violation risk")

        split_rows = [
            {"party": f"{company['company_name']} ({user_role})", "workshare": far_res["self_share"]},
        ]
        if not deals_df.empty:
            for _, d in deals_df.iterrows():
                split_rows.append({"party": d["company_name"], "workshare": float(d["workshare_pct"])})
        split_df = pd.DataFrame(split_rows)
        st.echarts_chart(
            {
                "tooltip": {"trigger": "item", "formatter": "{b}: {c}%"},
                "dataset": {"source": split_df},
                "series": [
                    {
                        "type": "pie",
                        "radius": ["45%", "72%"],
                        "encode": {"itemName": "party", "value": "workshare"},
                        "label": {"formatter": "{b}: {c}%"},
                    }
                ],
            },
            height=230,
            alt="Workshare allocation pie chart comparing Prime and subcontractor percentages for FAR 52.219-14 compliance",
        )

with col_roster:
    with st.container(border=True):
        card_header(
            "Assigned teaming roster & agreements",
            "Track workshare splits, NDA execution, and Teaming Agreement (TA) milestones.",
        )
        if deals_df.empty:
            st.info("No teaming partners assigned to this opportunity yet. Select a recommended partner below.", title="Solo bid")
        else:
            st.dataframe(
                deals_df[["company_name", "certifications", "proposed_role", "workshare_pct", "nda_status", "ta_status", "notes"]],
                column_config={
                    "company_name": "Partner",
                    "certifications": "Certs",
                    "proposed_role": "Role",
                    "workshare_pct": st.column_config.NumberColumn("Workshare", format="%.1f%%"),
                    "nda_status": "NDA",
                    "ta_status": "Teaming Agmt",
                    "notes": st.column_config.TextColumn("Notes", width="medium"),
                },
                hide_index=True,
                alt="Active teaming partners assigned to this opportunity with workshare percentages and NDA/TA status",
            )
            rm_col1, rm_col2 = st.columns([3, 1], vertical_alignment="bottom")
            deal_map = {int(r["id"]): f"{r['company_name']} ({r['workshare_pct']:.0f}%)" for _, r in deals_df.iterrows()}
            to_remove = rm_col1.selectbox(
                "Remove partner from bid team",
                options=list(deal_map.keys()),
                format_func=lambda did: deal_map[did],
                key=f"rm_deal_select_{opp_id}",
            )
            if rm_col2.button(
                "Remove",
                icon=":material/delete:",
                type="secondary",
                width="stretch",
                key=f"rm_deal_btn_{opp_id}",
                disabled=is_read_only_demo(),
            ):
                if guard_writable("Removing partner"):
                    db.delete_teaming_deal(int(to_remove), workspace_id=ws_id)
                    st.toast("Partner removed from team.")
                    st.rerun()

            selected_deal_row = deals_df.loc[deals_df["id"] == int(to_remove)].iloc[0].to_dict()
            all_partners_lookup = cached_teaming_partners(ws_id)
            p_match = all_partners_lookup.loc[all_partners_lookup["id"] == int(selected_deal_row["partner_id"])]
            partner_full = p_match.iloc[0].to_dict() if not p_match.empty else selected_deal_row

            def _export_teaming_doc(doc_kind: str) -> bytes:
                audit_rec = db.log_audit_event(
                    ws_id,
                    "export_teaming_docx",
                    "teaming_deal",
                    f"{opp_id}:{selected_deal_row['partner_id']}:{doc_kind}",
                    metadata={
                        "doc_type": doc_kind,
                        "partner": selected_deal_row["company_name"],
                        "workshare_pct": float(selected_deal_row["workshare_pct"]),
                    },
                )
                return build_teaming_doc_docx_bytes(
                    doc_kind,
                    company,
                    partner_full,
                    opp,
                    user_role=user_role or "Prime",
                    workshare_pct=float(selected_deal_row["workshare_pct"]),
                    far_summary=far_res["summary"],
                    workspace_id=ws_id,
                    audit_id=audit_rec["audit_id"],
                )

            with st.container(horizontal=True):
                st.download_button(
                    "Export Mutual NDA (.docx)",
                    data=lambda: _export_teaming_doc("nda"),
                    file_name=f"{opp['notice_id']}_{selected_deal_row['company_name'].replace(' ', '_')}_NDA.docx",
                    mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    icon=":material/description:",
                    key=f"dl_nda_docx_{opp_id}",
                )
                st.download_button(
                    "Export Teaming Agreement (.docx)",
                    data=lambda: _export_teaming_doc("ta"),
                    file_name=f"{opp['notice_id']}_{selected_deal_row['company_name'].replace(' ', '_')}_Teaming_Agreement.docx",
                    mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    icon=":material/gavel:",
                    key=f"dl_ta_docx_{opp_id}",
                )

partners_df = cached_teaming_partners(ws_id)
ranked_df = rank_teaming_partners(partners_df, company, opp)

with st.container(border=True):
    controls = card_header(
        "Recommended teaming partners",
        "Ranked automatically by set-aside gap closure, clearance match, NAICS, agency past performance, and CPARS.",
        badge_text="Complementarity Match",
    )

    @st.dialog("Add partner to directory", width="medium")
    def add_partner_dialog() -> None:
        with st.form("new_partner_form"):
            c1, c2 = st.columns(2)
            p_name = c1.text_input("Company name")
            p_uei = c2.text_input("UEI", placeholder="12-char SAM UEI")
            c3, c4 = st.columns(2)
            p_role = c3.selectbox("Role preference", ["Prime or Sub", "Prime", "Subcontractor", "Large Prime"])
            p_certs = c4.text_input("Certifications", value="8(a), Small Business")
            c5, c6, c7 = st.columns(3)
            p_naics = c5.text_input("Primary NAICS", value="541512")
            p_clr = c6.selectbox("Clearance", ["Public Trust", "Secret", "Top Secret", "Top Secret / SCI"])
            p_cpars = c7.number_input("Avg CPARS (1-5)", 1.0, 5.0, 4.7, 0.1)
            p_agencies = st.text_input("Agency experience", placeholder="VA OIT, DHS CISA, USAF")
            p_caps = st.text_area("Core capabilities", height=70)
            c8, c9 = st.columns(2)
            p_contact = c8.text_input("BD contact name")
            p_email = c9.text_input("BD contact email")
            if st.form_submit_button("Save partner", type="primary", width="stretch"):
                if not guard_writable("Adding partner"):
                    return
                if not p_name.strip():
                    st.error("Company name is required.")
                else:
                    db.add_teaming_partner(
                        {
                            "company_name": p_name.strip(),
                            "uei": p_uei.strip() or "TBD000000001",
                            "role_preference": p_role,
                            "certifications": p_certs.strip(),
                            "primary_naics": p_naics.strip(),
                            "secondary_naics": "",
                            "clearance_level": p_clr,
                            "agency_experience": p_agencies.strip(),
                            "past_awards_m": 15.0,
                            "cpars_avg": p_cpars,
                            "location": "DC Metro",
                            "core_capabilities": p_caps.strip(),
                            "contact_name": p_contact.strip() or "BD Lead",
                            "contact_email": p_email.strip() or "bd@partner.com",
                        },
                        workspace_id=ws_id,
                    )
                    clear_data_cache()
                    st.toast(f"Added {p_name.strip()} to partner directory.")
                    st.rerun()

    if controls.button("Add partner", icon=":material/add:", type="secondary", key="open_add_partner", disabled=is_read_only_demo()):
        add_partner_dialog()

    cert_filter = st.pills(
        "Filter partners by certification",
        ["SDVOSB", "8(a)", "HUBZone", "WOSB", "Large Business"],
        selection_mode="multi",
        key="teaming_cert_filter",
    )
    shown_partners = ranked_df.copy()
    if cert_filter and not shown_partners.empty:
        mask = shown_partners["certifications"].apply(
            lambda c: any(f.lower() in str(c).lower() for f in cert_filter)
        )
        shown_partners = shown_partners[mask]

    if shown_partners.empty:
        st.info("No teaming partners in this workspace yet. Add a partner or seed sample data in Company Profile.", title="Empty partner directory")
    else:
        st.dataframe(
            shown_partners[
                [
                    "company_name",
                    "match_score",
                    "certifications",
                    "clearance_level",
                    "primary_naics",
                    "cpars_avg",
                    "agency_experience",
                    "why_match",
                ]
            ],
            column_config={
                "company_name": st.column_config.TextColumn("Partner company", pinned=True),
                "match_score": st.column_config.ProgressColumn("Fit score", min_value=0, max_value=100, format="%.0f%%"),
                "certifications": "Certifications",
                "clearance_level": "Clearance",
                "primary_naics": "NAICS",
                "cpars_avg": st.column_config.NumberColumn("CPARS", format="%.1f / 5"),
                "agency_experience": "Agencies",
                "why_match": st.column_config.TextColumn("Why they fit", width="large"),
            },
            hide_index=True,
            alt="Ranked teaming partner candidates scored by set-aside gap closure, clearance, and agency experience",
        )

        @st.dialog("Edit teaming partner", width="medium")
        def edit_partner_dialog(p_row: dict) -> None:
            with st.form(f"edit_partner_form_{p_row['id']}"):
                c1, c2 = st.columns(2)
                p_name = c1.text_input("Company name", value=str(p_row["company_name"]))
                p_uei = c2.text_input("UEI", value=str(p_row["uei"]))
                c3, c4 = st.columns(2)
                role_opts = ["Prime or Sub", "Prime", "Subcontractor", "Large Prime"]
                p_role = c3.selectbox(
                    "Role preference",
                    role_opts,
                    index=role_opts.index(p_row["role_preference"]) if p_row["role_preference"] in role_opts else 0,
                )
                p_certs = c4.text_input("Certifications", value=str(p_row["certifications"]))
                c5, c6, c7 = st.columns(3)
                p_naics = c5.text_input("Primary NAICS", value=str(p_row["primary_naics"]))
                clr_opts = ["None", "Public Trust", "Secret", "Top Secret", "Top Secret / SCI"]
                p_clr = c6.selectbox(
                    "Clearance",
                    clr_opts,
                    index=clr_opts.index(p_row["clearance_level"]) if p_row["clearance_level"] in clr_opts else 1,
                )
                p_cpars = c7.number_input("Avg CPARS (1-5)", 1.0, 5.0, float(p_row["cpars_avg"]), 0.1)
                p_agencies = st.text_input("Agency experience", value=str(p_row["agency_experience"]))
                p_caps = st.text_area("Core capabilities", value=str(p_row["core_capabilities"]), height=70)
                c8, c9 = st.columns(2)
                p_contact = c8.text_input("BD contact name", value=str(p_row["contact_name"]))
                p_email = c9.text_input("BD contact email", value=str(p_row["contact_email"]))
                if st.form_submit_button("Save partner changes", type="primary", width="stretch", disabled=is_read_only_demo()):
                    if guard_writable("Updating partner"):
                        if not p_name.strip():
                            st.error("Company name is required.")
                        else:
                            db.update_teaming_partner(
                                int(p_row["id"]),
                                {
                                    "company_name": p_name.strip(),
                                    "uei": p_uei.strip(),
                                    "role_preference": p_role,
                                    "certifications": p_certs.strip(),
                                    "primary_naics": p_naics.strip(),
                                    "secondary_naics": str(p_row.get("secondary_naics") or ""),
                                    "clearance_level": p_clr,
                                    "agency_experience": p_agencies.strip(),
                                    "past_awards_m": float(p_row.get("past_awards_m") or 0.0),
                                    "cpars_avg": float(p_cpars),
                                    "location": str(p_row.get("location") or ""),
                                    "core_capabilities": p_caps.strip(),
                                    "contact_name": p_contact.strip(),
                                    "contact_email": p_email.strip(),
                                },
                                workspace_id=ws_id,
                            )
                            clear_data_cache()
                            st.toast(f"Updated {p_name.strip()}.")
                            st.rerun()

        if not is_read_only_demo():
            pm1, pm2, pm3 = st.columns([3, 1, 1], vertical_alignment="bottom")
            pm_map = {int(r["id"]): f"{r['company_name']} ({r['certifications']})" for _, r in ranked_df.iterrows()}
            chosen_manage_pid = pm1.selectbox(
                "Manage partner directory entry",
                options=list(pm_map.keys()),
                format_func=lambda pid: pm_map[pid],
                key=f"manage_partner_sel_{ws_id}",
            )
            if pm2.button("Edit", icon=":material/edit:", type="secondary", width="stretch", key=f"edit_partner_btn_{ws_id}"):
                p_sel_row = ranked_df.loc[ranked_df["id"] == int(chosen_manage_pid)].iloc[0].to_dict()
                edit_partner_dialog(p_sel_row)
            if pm3.button(
                "Delete",
                icon=":material/delete:",
                type="secondary",
                width="stretch",
                disabled=not auth.can_delete_records(),
                key=f"del_partner_btn_{ws_id}",
            ):
                if guard_writable("Deleting partner") and auth.can_delete_records():
                    db.delete_teaming_partner(int(chosen_manage_pid), workspace_id=ws_id)
                    clear_data_cache()
                    st.toast("Partner deleted from workspace directory.")
                    st.rerun()

        st.divider()
        st.markdown("**Add or update partner on this bid team**")
        with st.form(f"assign_partner_form_{opp_id}"):
            p_options = ranked_df["id"].tolist()
            p_labels = {
                int(r["id"]): f"{r['company_name']} ({r['certifications']} · {r['match_score']:.0f}% fit)"
                for _, r in ranked_df.iterrows()
            }
            f1, f2, f3 = st.columns([2, 2, 1])
            chosen_pid = f1.selectbox("Partner", options=p_options, format_func=lambda pid: p_labels[int(pid)])
            proposed_role = f2.text_input("Proposed role", value="Subcontractor (Technical SME)")
            workshare_pct = f3.number_input("Workshare (%)", min_value=1.0, max_value=80.0, value=25.0, step=1.0)
            f4, f5, f6 = st.columns([1, 1, 2])
            nda_status = f4.selectbox("NDA status", ["Not Started", "Drafted", "Sent", "Executed"])
            ta_status = f5.selectbox("TA / JV status", ["Not Started", "Drafted", "In Negotiation", "Executed"])
            deal_notes = f6.text_input("Teaming notes", placeholder="Scope ownership, clearance coverage, or SSE verification...")
            if st.form_submit_button(
                "Assign partner to opportunity",
                type="primary",
                icon=":material/handshake:",
                width="stretch",
                disabled=is_read_only_demo(),
            ):
                if guard_writable("Assigning partner"):
                    db.upsert_teaming_deal(
                        opp_id,
                        int(chosen_pid),
                        proposed_role.strip(),
                        float(workshare_pct),
                        nda_status,
                        ta_status,
                        deal_notes.strip(),
                        workspace_id=ws_id,
                    )
                    st.toast("Teaming roster updated.")
                    st.rerun()
