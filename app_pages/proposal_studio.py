"""Proposal Studio & Past Performance Vault — Win Themes, Section Drafting, and Watermarked PDF Export."""

from __future__ import annotations

import json

import streamlit as st

from core import ai_engine, auth, db
from core.docx_export import build_proposal_docx_bytes
from core.ics_export import build_opportunity_ics
from core.proposal_engine import (
    build_capability_pdf_bytes,
    build_one_page_capability_statement_pdf,
    build_watermarked_markdown,
    generate_section_draft,
    generate_win_themes,
    rank_past_performance,
)
from core.ui_helpers import (
    active_workspace_id,
    cached_company_profile,
    cached_past_performance,
    card_header,
    clear_data_cache,
    fmt_currency_m,
    guard_writable,
    is_read_only_demo,
    is_read_only_session,
    opportunity_selector,
)

ws_id = active_workspace_id()
company = cached_company_profile(ws_id)
opp = opportunity_selector("studio", label="Select opportunity for proposal drafting")
if opp is None:
    st.stop()

opp_id = int(opp["id"])
pp_df = cached_past_performance(ws_id)
ranked_pp = rank_past_performance(pp_df, opp)
compliance_df = db.load_compliance_df(opp_id, workspace_id=ws_id)

studio_view = st.segmented_control(
    "Studio workspace",
    ["Proposal & Sources Sought Drafter", "Past Performance & CPARS Vault"],
    default="Proposal & Sources Sought Drafter",
    selection_mode="single",
    key="studio_view_mode",
    label_visibility="collapsed",
)

# ==============================================================================
# VIEW 1: Compliance-Linked Section Drafter & Watermarked PDF Exporter
# ==============================================================================
if studio_view == "Proposal & Sources Sought Drafter":
    existing_drafts = db.load_proposal_drafts(opp_id, workspace_id=ws_id)
    draft_map = {d["section_name"]: d for d in existing_drafts}

    section_choices = [
        "Sources Sought / RFI Capability Response",
        "Vol I — Technical Approach Executive Summary",
        "Vol I — Management & Transition Plan",
        "Vol II — Past Performance Narrative",
    ]
    for name in draft_map:
        if name not in section_choices:
            section_choices.append(name)

    col_left, col_right = st.columns([3, 2])
    with col_left:
        with st.container(border=True):
            card_header(
                "Compliance-linked section drafter",
                "PDFs strip decorative chrome, stamp workspace & solicitation IDs, and watermark unapproved drafts.",
            )
            c1, c2 = st.columns([2, 1], vertical_alignment="bottom")
            section_name = c1.selectbox("Document / volume section", section_choices, key=f"studio_sec_{opp_id}")
            status_opts = (
                ["Outline", "Pink Team", "Red Team", "Gold Team", "Final Ready"]
                if auth.can_approve_final()
                else ["Outline", "Pink Team", "Red Team", "Gold Team"]
            )
            saved_draft = draft_map.get(section_name)
            default_status = saved_draft["status"] if saved_draft and saved_draft["status"] in status_opts else "Pink Team"
            draft_status = c2.selectbox(
                "Review stage",
                status_opts,
                index=status_opts.index(default_status),
                key=f"studio_stat_{opp_id}",
                disabled=is_read_only_session(),
                help="Only Admin and Capture Manager roles can sign off Final Ready to strip the DRAFT watermark.",
            )

            auto_themes = generate_win_themes(company, opp, ranked_pp)
            if saved_draft:
                try:
                    initial_themes = json.loads(saved_draft["win_themes"])
                except (json.JSONDecodeError, TypeError):
                    initial_themes = auto_themes
                initial_md = saved_draft["draft_markdown"]
            else:
                initial_themes = auto_themes
                initial_md = generate_section_draft(section_name, company, opp, ranked_pp, compliance_df, initial_themes)

            editor_key = f"draft_text_{ws_id}_{opp_id}_{section_name}"
            themes_key = f"themes_text_{ws_id}_{opp_id}_{section_name}"
            if editor_key not in st.session_state:
                st.session_state[editor_key] = initial_md
            if themes_key not in st.session_state:
                st.session_state[themes_key] = "\n".join(initial_themes)

            current_editor_text = str(st.session_state.get(editor_key, initial_md))
            # Watermark is removed ONLY when persisted in SQLite as Final Ready and matches current text (never in read-only demo)
            is_approved_persisted = (
                (not is_read_only_demo())
                and saved_draft is not None
                and str(saved_draft.get("status", "")).strip() == "Final Ready"
                and str(saved_draft.get("draft_markdown", "")) == current_editor_text
                and draft_status == "Final Ready"
            )
            with st.container(horizontal=True):
                if is_approved_persisted:
                    st.badge(
                        "Approved PDF (Verified Final — No watermark)",
                        icon=":material/verified:",
                        color="green",
                    )
                elif draft_status == "Final Ready":
                    st.badge(
                        "Unsaved / Unverified Final — PDF stays DRAFT watermarked until saved",
                        icon=":material/warning:",
                        color="orange",
                    )
                else:
                    st.badge(
                        f"Unapproved PDF (DRAFT — {draft_status.upper()} watermark)",
                        icon=":material/warning:",
                        color="orange",
                    )
                st.badge(f"Workspace: {ws_id}", color="blue")
                st.badge(f"Solicitation: {opp['notice_id']}", color="gray")

            gemini_cfg = ai_engine.get_gemini_config()
            ai_focus = st.text_input(
                "Optional AI drafting guidance (Gemini)",
                placeholder="e.g. Emphasize 30-day transition-in, Zero-Trust cATO, and SDVOSB Rule-of-Two...",
                key=f"ai_focus_{ws_id}_{opp_id}_{section_name}",
                disabled=is_read_only_demo() or gemini_cfg is None,
            )
            with st.container(horizontal=True):
                if st.button(
                    "Regenerate from vault & matrix",
                    icon=":material/auto_awesome:",
                    type="secondary",
                    key=f"regen_{opp_id}",
                    disabled=is_read_only_demo(),
                ):
                    fresh_themes = generate_win_themes(company, opp, ranked_pp)
                    st.session_state[themes_key] = "\n".join(fresh_themes)
                    st.session_state[editor_key] = generate_section_draft(
                        section_name, company, opp, ranked_pp, compliance_df, fresh_themes
                    )
                    st.toast("Draft refreshed with latest past performance & compliance citations.")
                    st.rerun()
                if st.button(
                    "AI Enhance Draft (Gemini)",
                    icon=":material/bolt:",
                    type="secondary",
                    key=f"ai_enhance_{opp_id}",
                    disabled=is_read_only_demo() or gemini_cfg is None,
                    help="Polishes the section using only this workspace's selected opportunity, CPARS vault, and compliance matrix.",
                ):
                    if guard_writable("AI proposal drafting"):
                        cur_themes = [t.strip() for t in str(st.session_state.get(themes_key, "")).splitlines() if t.strip()]
                        with st.spinner("Drafting evaluator-ready section with Gemini..."):
                            ai_md, ai_err = ai_engine.enhance_proposal_draft_with_gemini(
                                section_name,
                                company,
                                opp,
                                ranked_pp,
                                compliance_df,
                                cur_themes,
                                str(st.session_state.get(editor_key, initial_md)),
                                focus_instruction=ai_focus,
                                gemini_cfg=gemini_cfg,
                            )
                        if ai_err:
                            st.error(ai_err, title="AI drafting error")
                        elif ai_md:
                            st.session_state[editor_key] = ai_md
                            db.log_audit_event(
                                ws_id,
                                "proposal_ai_drafted",
                                "proposal_draft",
                                f"{opp_id}:{section_name}",
                                artifact_bytes=ai_md.encode("utf-8"),
                                metadata={"section_name": section_name, "model": gemini_cfg["model"]},
                            )
                            st.toast("AI-enhanced draft ready — review and click Save draft to persist.")
                            st.rerun()
            if gemini_cfg is None:
                st.caption("Tip: Set `GEMINI_API_KEY` in Railway Variables to unlock AI-assisted proposal polishing.")

            themes_text = st.text_area(
                "Win themes (one Feature -> Benefit -> Proof theme per line)",
                key=themes_key,
                height=105,
                disabled=is_read_only_demo(),
            )
            draft_text = st.text_area(
                "Proposal narrative (Markdown)",
                key=editor_key,
                height=320,
                disabled=is_read_only_demo(),
            )

            themes_list = [t.strip() for t in themes_text.splitlines() if t.strip()]

            def _export_pdf() -> bytes:
                # Re-verify server-side persisted approval state at export time
                persisted = db.get_saved_proposal_draft(opp_id, section_name, workspace_id=ws_id)
                verified_final = (
                    (not is_read_only_demo())
                    and persisted is not None
                    and str(persisted.get("status", "")).strip() == "Final Ready"
                    and str(persisted.get("draft_markdown", "")) == draft_text
                    and draft_status == "Final Ready"
                )
                audit_rec = db.log_audit_event(
                    ws_id,
                    "export_pdf",
                    "proposal_draft",
                    f"{opp_id}:{section_name}",
                    artifact_bytes=draft_text.encode("utf-8"),
                    metadata={
                        "notice_id": opp["notice_id"],
                        "section_name": section_name,
                        "draft_status": draft_status,
                        "approved_verified": verified_final,
                    },
                )
                return build_capability_pdf_bytes(
                    company,
                    opp,
                    ranked_pp,
                    draft_text,
                    workspace_id=ws_id,
                    draft_status=draft_status,
                    approved_verified=verified_final,
                    audit_id=audit_rec["audit_id"],
                )

            def _export_docx() -> bytes:
                persisted = db.get_saved_proposal_draft(opp_id, section_name, workspace_id=ws_id)
                verified_final = (
                    (not is_read_only_demo())
                    and persisted is not None
                    and str(persisted.get("status", "")).strip() == "Final Ready"
                    and str(persisted.get("draft_markdown", "")) == draft_text
                    and draft_status == "Final Ready"
                )
                audit_rec = db.log_audit_event(
                    ws_id,
                    "export_docx",
                    "proposal_draft",
                    f"{opp_id}:{section_name}",
                    artifact_bytes=draft_text.encode("utf-8"),
                    metadata={
                        "notice_id": opp["notice_id"],
                        "section_name": section_name,
                        "draft_status": draft_status,
                        "approved_verified": verified_final,
                    },
                )
                return build_proposal_docx_bytes(
                    company,
                    opp,
                    ranked_pp,
                    compliance_df,
                    themes_list,
                    draft_text,
                    section_name=section_name,
                    workspace_id=ws_id,
                    draft_status=draft_status,
                    approved_verified=verified_final,
                    audit_id=audit_rec["audit_id"],
                )

            def _export_one_page_cap_stmt() -> bytes:
                audit_rec = db.log_audit_event(
                    ws_id,
                    "export_capability_statement_pdf",
                    "opportunity",
                    str(opp_id),
                    metadata={"notice_id": opp["notice_id"], "agency": opp["agency"]},
                )
                return build_one_page_capability_statement_pdf(
                    company,
                    opp,
                    ranked_pp,
                    workspace_id=ws_id,
                    audit_id=audit_rec["audit_id"],
                )

            def _export_ics() -> bytes:
                data = build_opportunity_ics([opp], workspace_id=ws_id)
                db.log_audit_event(
                    ws_id,
                    "export_ics",
                    "opportunity",
                    str(opp_id),
                    artifact_bytes=data,
                    metadata={"notice_id": opp["notice_id"], "scope": "proposal_studio"},
                )
                return data

            def _export_md() -> bytes:
                persisted = db.get_saved_proposal_draft(opp_id, section_name, workspace_id=ws_id)
                verified_final = (
                    (not is_read_only_demo())
                    and persisted is not None
                    and str(persisted.get("status", "")).strip() == "Final Ready"
                    and str(persisted.get("draft_markdown", "")) == draft_text
                    and draft_status == "Final Ready"
                )
                audit_rec = db.log_audit_event(
                    ws_id,
                    "export_markdown",
                    "proposal_draft",
                    f"{opp_id}:{section_name}",
                    artifact_bytes=draft_text.encode("utf-8"),
                    metadata={
                        "notice_id": opp["notice_id"],
                        "section_name": section_name,
                        "draft_status": draft_status,
                        "approved_verified": verified_final,
                    },
                )
                return build_watermarked_markdown(
                    draft_text,
                    workspace_id=ws_id,
                    solicitation_id=str(opp["notice_id"]),
                    draft_status=draft_status,
                    approved_verified=verified_final,
                    audit_id=audit_rec["audit_id"],
                )

            with st.container(horizontal=True):
                if st.button(
                    "Save draft",
                    type="primary",
                    icon=":material/save:",
                    key=f"save_draft_{opp_id}",
                    disabled=is_read_only_session(),
                ):
                    if guard_writable("Saving proposal draft"):
                        if draft_status == "Final Ready" and not auth.can_approve_final():
                            st.error("Only Admin or Capture Manager roles may approve Final Ready.", title="Role restricted")
                        else:
                            audit_rec = db.save_proposal_draft(
                                opp_id,
                                section_name,
                                themes_list,
                                draft_text,
                                draft_status,
                                workspace_id=ws_id,
                            )
                            st.toast(f"Saved '{section_name}' ({draft_status}) · Audit {audit_rec['audit_id']}.")
                            st.rerun()
                st.download_button(
                    "Download Capability PDF",
                    data=_export_pdf,
                    file_name=f"{opp['notice_id']}_{'FINAL' if is_approved_persisted else 'DRAFT'}_Brief.pdf",
                    mime="application/pdf",
                    icon=":material/download:",
                    key=f"dl_pdf_{opp_id}",
                )
                st.download_button(
                    "Export Word (.docx)",
                    data=_export_docx,
                    file_name=f"{opp['notice_id']}_{'FINAL' if is_approved_persisted else 'DRAFT'}_Proposal.docx",
                    mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    icon=":material/article:",
                    key=f"dl_docx_{opp_id}",
                )
                st.download_button(
                    "1-Page Capability Statement (.pdf)",
                    data=_export_one_page_cap_stmt,
                    file_name=f"{opp['notice_id']}_Capability_Statement_1Pager.pdf",
                    mime="application/pdf",
                    icon=":material/badge:",
                    key=f"dl_cap_stmt_{opp_id}",
                    help="Agency-tailored 1-page Federal Capability Statement flyer ready for OSDBU, Industry Days, and Sources Sought.",
                )
                st.download_button(
                    "Deadline .ics (48h/24h)",
                    data=_export_ics,
                    file_name=f"{opp['notice_id']}_deadline.ics",
                    mime="text/calendar",
                    icon=":material/schedule:",
                    key=f"dl_ics_{opp_id}",
                )
                st.download_button(
                    "Export Markdown",
                    data=_export_md,
                    file_name=f"{opp['notice_id']}_{'FINAL' if is_approved_persisted else 'DRAFT'}.md",
                    mime="text/markdown",
                    icon=":material/description:",
                    key=f"dl_md_{opp_id}",
                )

    with col_right:
        with st.container(border=True):
            card_header(
                "Top matched past performance",
                "Auto-ranked citations from your CPARS vault for this solicitation.",
                badge_text="Proof Bank",
            )
            if ranked_pp.empty:
                st.info("Add past performance citations in the Vault tab.", title="No citations")
            else:
                for _, row in ranked_pp.head(3).iterrows():
                    with st.container(border=True):
                        st.markdown(
                            f"**{row['project_title']}**  \n"
                            f"`{row['contract_number']}` · {row['agency']} · {fmt_currency_m(float(row['contract_value']))}"
                        )
                        with st.container(horizontal=True):
                            st.badge(f"{row['relevance_score']:.0f}% match", color="orange")
                            st.badge(f"CPARS: {row['cpars_rating']}", color="green")
                            st.badge(row["role"], color="blue")
                        st.caption(f"{row['match_basis']} — {row['quantified_outcomes']}")

        with st.container(border=True):
            card_header(
                "Shipley Red-Team & Section M grader",
                "Instant compliance coverage check + FAR Part 15 SSEB AI critique.",
                badge_text="Red Team",
            )
            det_rt = ai_engine.evaluate_draft_red_team_deterministic(draft_text, compliance_df, ranked_pp)
            rt_c1, rt_c2, rt_c3 = st.columns(3)
            rt_c1.metric("Readiness", f"{det_rt['readiness_score']:.0f}/100", det_rt["adjectival_rating"], border=True, height="stretch")
            rt_c2.metric(
                "Shall coverage",
                f"{det_rt['addressed_count']}/{det_rt['total_reqs']}" if det_rt["total_reqs"] else "N/A",
                f"{det_rt['compliance_pct']:.0f}%" if det_rt["total_reqs"] else "Shred RFP first",
                border=True,
                height="stretch",
            )
            rt_c3.metric(
                "Proof density",
                str(det_rt["quantified_proof_count"]),
                f"{det_rt['pp_cited_count']} CPARS cited",
                border=True,
                height="stretch",
            )
            if det_rt["buzzword_hits"]:
                st.warning(
                    f"Weak Shipley buzzwords detected: `{', '.join(det_rt['buzzword_hits'])}`. Replace with quantified proof.",
                    title="Buzzword flag",
                )
            if det_rt["missing_requirements"]:
                with st.expander(f"Unaddressed requirements ({len(det_rt['missing_requirements'])})", expanded=False):
                    st.dataframe(
                        det_rt["missing_requirements"],
                        hide_index=True,
                        alt="Compliance requirements not yet referenced in the active proposal draft",
                    )

            rt_state_key = f"ai_red_team_{ws_id}_{opp_id}_{section_name}"
            if st.button(
                "Run AI Red-Team Critique (Gemini)",
                icon=":material/fact_check:",
                type="secondary",
                width="stretch",
                disabled=is_read_only_demo() or gemini_cfg is None,
                key=f"run_rt_{opp_id}",
            ):
                if guard_writable("Running AI Red-Team review"):
                    with st.spinner("SSEB Red-Team evaluator is grading your draft..."):
                        rt_md, rt_err = ai_engine.run_ai_red_team_review(
                            section_name, opp, compliance_df, draft_text, det_rt, gemini_cfg=gemini_cfg
                        )
                    if rt_err:
                        st.error(rt_err, title="Red-Team review error")
                    elif rt_md:
                        st.session_state[rt_state_key] = rt_md
                        db.log_audit_event(
                            ws_id,
                            "proposal_red_team_reviewed",
                            "proposal_draft",
                            f"{opp_id}:{section_name}",
                            artifact_bytes=rt_md.encode("utf-8"),
                            metadata={
                                "readiness_score": det_rt["readiness_score"],
                                "adjectival_rating": det_rt["adjectival_rating"],
                            },
                        )
            if rt_state_key in st.session_state:
                st.markdown(st.session_state[rt_state_key])

        with st.container(border=True):
            card_header("Live preview", "Formatted Markdown rendering")
            st.markdown(draft_text)

# ==============================================================================
# VIEW 2: Past Performance & CPARS Vault
# ==============================================================================
else:
    with st.container(border=True):
        controls = card_header(
            "Reusable Past Performance & CPARS Vault",
            "Centralize quantified federal delivery outcomes so every bid automatically surfaces its strongest proof points.",
        )

        @st.dialog("Add Past Performance citation", width="medium")
        def add_pp_dialog() -> None:
            with st.form("add_pp_form"):
                c1, c2 = st.columns(2)
                cnum = c1.text_input("Contract / task order number", placeholder="36C10B24F0301")
                agency = c2.text_input("Agency", value="Department of Veterans Affairs")
                title = st.text_input("Project title", placeholder="Enterprise Cloud Security & DevSecOps Support")
                c3, c4, c5 = st.columns(3)
                role = c3.selectbox("Role", ["Prime", "Subcontractor", "JV Managing Member"])
                naics = c4.text_input("NAICS", value=company.get("primary_naics", "541512"))
                val_m = c5.number_input("Value ($M)", min_value=0.1, max_value=500.0, value=9.5, step=0.5)
                c6, c7 = st.columns(2)
                pop = c6.text_input("Period of performance", value="Jan 2023 – Dec 2026")
                cpars = c7.selectbox("CPARS rating", ["Exceptional", "Very Good", "Satisfactory"])
                tags = st.text_input("Capability tags (comma-separated)", placeholder="Zero-Trust, FedRAMP High, DevSecOps, AI")
                outcomes = st.text_area("Quantified outcomes & metrics", height=85, placeholder="Cut ATO time by 44%; 99.98% uptime...")
                ref = st.text_input("COR / reference contact", placeholder="Name, Title (email@agency.gov)")
                if st.form_submit_button("Save citation to vault", type="primary", width="stretch"):
                    if not guard_writable("Adding past performance"):
                        return
                    if not cnum.strip() or not title.strip():
                        st.error("Contract number and project title are required.")
                    else:
                        db.add_past_performance(
                            {
                                "contract_number": cnum.strip(),
                                "project_title": title.strip(),
                                "agency": agency.strip(),
                                "role": role,
                                "naics": naics.strip(),
                                "contract_value": val_m * 1e6,
                                "period_of_performance": pop.strip(),
                                "cpars_rating": cpars,
                                "capabilities_tags": tags.strip(),
                                "quantified_outcomes": outcomes.strip(),
                                "reference_contact": ref.strip(),
                            },
                            workspace_id=ws_id,
                        )
                        clear_data_cache()
                        st.toast("Past performance citation added.")
                        st.rerun()

        if controls.button("Add citation", icon=":material/add:", type="primary", key="open_add_pp", disabled=is_read_only_demo()):
            add_pp_dialog()

        if ranked_pp.empty:
            st.info("No past performance citations in this workspace yet.", title="Empty CPARS vault")
        else:
            show_pp = ranked_pp.copy()
            show_pp["value_m"] = (show_pp["contract_value"] / 1e6).round(1)
            st.dataframe(
                show_pp[
                    [
                        "contract_number",
                        "project_title",
                        "agency",
                        "role",
                        "naics",
                        "value_m",
                        "cpars_rating",
                        "relevance_score",
                        "quantified_outcomes",
                    ]
                ],
                column_config={
                    "contract_number": st.column_config.TextColumn("Contract #", pinned=True),
                    "project_title": st.column_config.TextColumn("Project", width="medium"),
                    "agency": "Agency",
                    "role": "Role",
                    "naics": "NAICS",
                    "value_m": st.column_config.NumberColumn("Value ($M)", format="$%.1fM"),
                    "cpars_rating": "CPARS",
                    "relevance_score": st.column_config.ProgressColumn("Match to current opp", min_value=0, max_value=100, format="%.0f%%"),
                    "quantified_outcomes": st.column_config.TextColumn("Quantified proof", width="large"),
                },
                hide_index=True,
                alt="Past performance citations vault ranked by relevance to the active opportunity",
            )

            @st.dialog("Edit Past Performance citation", width="medium")
            def edit_pp_dialog(pp_row: dict) -> None:
                with st.form(f"edit_pp_form_{pp_row['id']}"):
                    c1, c2 = st.columns(2)
                    cnum = c1.text_input("Contract / task order number", value=str(pp_row["contract_number"]))
                    agency = c2.text_input("Agency", value=str(pp_row["agency"]))
                    title = st.text_input("Project title", value=str(pp_row["project_title"]))
                    c3, c4, c5 = st.columns(3)
                    role_opts = ["Prime", "Subcontractor", "JV Managing Member"]
                    role = c3.selectbox("Role", role_opts, index=role_opts.index(pp_row["role"]) if pp_row["role"] in role_opts else 0)
                    naics = c4.text_input("NAICS", value=str(pp_row["naics"]))
                    val_m = c5.number_input("Value ($M)", min_value=0.1, max_value=5000.0, value=round(float(pp_row["contract_value"]) / 1e6, 2), step=0.5)
                    c6, c7 = st.columns(2)
                    pop = c6.text_input("Period of performance", value=str(pp_row["period_of_performance"]))
                    cpars_opts = ["Exceptional", "Very Good", "Satisfactory"]
                    cpars = c7.selectbox("CPARS rating", cpars_opts, index=cpars_opts.index(pp_row["cpars_rating"]) if pp_row["cpars_rating"] in cpars_opts else 1)
                    tags = st.text_input("Capability tags", value=str(pp_row["capabilities_tags"]))
                    outcomes = st.text_area("Quantified outcomes & metrics", value=str(pp_row["quantified_outcomes"]), height=85)
                    ref = st.text_input("COR / reference contact", value=str(pp_row["reference_contact"]))
                    if st.form_submit_button("Save citation changes", type="primary", width="stretch", disabled=is_read_only_demo()):
                        if guard_writable("Updating past performance"):
                            if not cnum.strip() or not title.strip():
                                st.error("Contract number and project title are required.")
                            else:
                                db.update_past_performance(
                                    int(pp_row["id"]),
                                    {
                                        "contract_number": cnum.strip(),
                                        "project_title": title.strip(),
                                        "agency": agency.strip(),
                                        "role": role,
                                        "naics": naics.strip(),
                                        "contract_value": float(val_m) * 1e6,
                                        "period_of_performance": pop.strip(),
                                        "cpars_rating": cpars,
                                        "capabilities_tags": tags.strip(),
                                        "quantified_outcomes": outcomes.strip(),
                                        "reference_contact": ref.strip(),
                                    },
                                    workspace_id=ws_id,
                                )
                                clear_data_cache()
                                st.toast("Past performance citation updated.")
                                st.rerun()

            if not is_read_only_demo():
                st.divider()
                pp_map = {int(r["id"]): f"{r['contract_number']} — {r['project_title']}" for _, r in show_pp.iterrows()}
                mc1, mc2, mc3 = st.columns([3, 1, 1], vertical_alignment="bottom")
                chosen_pp_id = mc1.selectbox(
                    "Manage citation",
                    options=list(pp_map.keys()),
                    format_func=lambda pid: pp_map[pid],
                    key=f"manage_pp_sel_{ws_id}",
                )
                if mc2.button("Edit", icon=":material/edit:", type="secondary", width="stretch", key=f"edit_pp_btn_{ws_id}"):
                    sel_row = show_pp.loc[show_pp["id"] == int(chosen_pp_id)].iloc[0].to_dict()
                    edit_pp_dialog(sel_row)
                if mc3.button(
                    "Delete",
                    icon=":material/delete:",
                    type="secondary",
                    width="stretch",
                    disabled=not auth.can_delete_records(),
                    key=f"del_pp_btn_{ws_id}",
                ):
                    if guard_writable("Deleting past performance") and auth.can_delete_records():
                        db.delete_past_performance(int(chosen_pp_id), workspace_id=ws_id)
                        clear_data_cache()
                        st.toast("Past performance citation deleted.")
                        st.rerun()
