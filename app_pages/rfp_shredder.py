"""RFP Shredder & Compliance Matrix — PDF Guardrails, Scanned-PDF Fallback, and Deterministic Citations."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from core import ai_engine, db
from core.docx_export import build_co_questions_docx_bytes
from core.rfp_shredder import (
    MAX_PDF_PAGES,
    MAX_UPLOAD_MB,
    SAMPLE_RFPS,
    diff_solicitation_amendments,
    extract_text_from_upload,
    generate_co_questions_from_requirements,
    shred_rfp_text,
)
from core.ui_helpers import (
    active_workspace_id,
    cached_company_profile,
    card_header,
    guard_writable,
    is_read_only_demo,
    opportunity_selector,
)

ws_id = active_workspace_id()
opp = opportunity_selector("shredder", label="Link compliance matrix to opportunity")
if opp is None:
    st.stop()

opp_id = int(opp["id"])
st.caption(
    f"Shred PDF or text solicitations for `{opp['notice_id']}` ({opp['agency']}) with "
    f"{MAX_UPLOAD_MB} MB / {MAX_PDF_PAGES}-page guardrails, scanned-PDF detection, and auditable page/clause citations."
)

# Studio Flywheel: Automatically surface Golden Hour Shield when DoD / CMMC / DFARS 252.204-7012/7021 is detected
_opp_blob = f"{opp.get('agency', '')} {opp.get('title', '')} {opp.get('description', '')}".lower()
if any(k in _opp_blob for k in ("cmmc", "800-171", "252.204-7012", "252.204-7021", "sprs", "department of defense", "army", "navy", "air force", "space force", "dod")):
    c_sh1, c_sh2 = st.columns([3.2, 1.3], vertical_alignment="center")
    c_sh1.info(
        "Defense / DFARS 252.204-7012 / CMMC 2.0 scope detected on this solicitation. Verify your live NIST SP 800-171 SPRS score (-203 to +110) and 32 CFR § 170.21 conditional gate before bid submission.",
        title="CMMC 2.0 / SPRS Prerequisite Detected",
    )
    c_sh2.link_button(
        "Open Golden Hour Shield",
        url="https://shield.goldenhourstudios.app",
        icon=":material/shield:",
        type="secondary",
        width="stretch",
    )

# --- Ingestion & Shredding Panel ---
with st.container(border=True):
    card_header(
        "Solicitation ingestion & instant shredder",
        f"Guardrails active: max {MAX_UPLOAD_MB} MB per upload, max {MAX_PDF_PAGES} PDF pages, automatic scanned-page detection.",
    )
    ingest_mode = st.segmented_control(
        "Input source",
        ["Load sample federal RFP", "Upload PDF, DOCX, or TXT", "Paste solicitation text"],
        default="Load sample federal RFP",
        selection_mode="single",
        key="shredder_ingest_mode",
        label_visibility="collapsed",
    )

    raw_text = ""
    if ingest_mode == "Load sample federal RFP":
        sample_name = st.selectbox(
            "Sample solicitation",
            list(SAMPLE_RFPS.keys()),
            key="shredder_sample_select",
        )
        raw_text = SAMPLE_RFPS[sample_name]
        with st.expander("Preview sample solicitation text", expanded=False):
            st.code(raw_text.strip(), language="text")
    elif ingest_mode == "Upload PDF, DOCX, or TXT":
        uploaded = st.file_uploader(
            f"Upload RFP, PWS, or RFI document (PDF, DOCX, or TXT, max {MAX_UPLOAD_MB} MB)",
            type=["pdf", "docx", "txt"],
            key="shredder_file_uploader",
        )
        if uploaded is not None:
            file_bytes = uploaded.getvalue()
            report = extract_text_from_upload(file_bytes, uploaded.name)
            ocr_cache_key = f"rfp_ocr_{ws_id}_{opp_id}_{uploaded.name}_{len(file_bytes)}"
            if report["error"]:
                st.error(report["error"], title="Upload blocked by guardrail")
            else:
                raw_text = report["text"]
                size_kb = report["size_bytes"] / 1024.0
                st.caption(
                    f"Parsed `{uploaded.name}` ({size_kb:,.0f} KB) · "
                    f"**{report['page_count']} pages** ({report['text_pages']} with selectable text, "
                    f"{len(report['empty_pages'])} empty/scanned)."
                )
                if report["truncated_pages"] > 0:
                    st.warning(
                        f"Scanned first {MAX_PDF_PAGES} pages ({report['truncated_pages']} trailing pages skipped by worker guardrail). "
                        "Upload Sections C, L, M, and I separately for full-book coverage.",
                        title="Page cap reached",
                    )
                if report["is_scanned_warning"]:
                    sample_empty = ", ".join(str(p) for p in report["empty_pages"][:12])
                    more = " ..." if len(report["empty_pages"]) > 12 else ""
                    if ocr_cache_key in st.session_state:
                        raw_text = str(st.session_state[ocr_cache_key])
                        st.success(
                            f"Loaded Gemini Vision OCR transcript for `{uploaded.name}` ({len(raw_text):,} chars). Ready to shred below.",
                            title="Vision OCR complete",
                        )
                    elif report["text_pages"] == 0:
                        st.error(
                            f"No selectable text was found across all {report['page_count']} pages. "
                            "This solicitation appears to be a scanned/image-only PDF. Run Gemini Vision OCR below "
                            "or switch to 'Paste solicitation text' to shred Section C/L/M requirements.",
                            title="Scanned / image-only PDF detected",
                        )
                        raw_text = ""
                    else:
                        st.warning(
                            f"{len(report['empty_pages'])} of {report['page_count']} pages had little or no extractable text "
                            f"(pages: {sample_empty}{more}). Run Gemini Vision OCR below to capture scanned pages.",
                            title="Partial scanned-PDF warning",
                        )

                    gemini_cfg = ai_engine.get_gemini_config()
                    if gemini_cfg is None:
                        st.info(
                            "Set `GEMINI_API_KEY` in Railway Variables to enable one-click Vision OCR for scanned PDFs.",
                            title="Vision OCR available with Gemini",
                        )
                    elif st.button(
                        "Run Gemini Vision OCR on scanned PDF",
                        type="secondary",
                        icon=":material/document_scanner:",
                        disabled=is_read_only_demo(),
                        key=f"ocr_btn_{opp_id}",
                    ):
                        if guard_writable("Running Vision OCR"):
                            with st.spinner(f"Transcribing scanned PDF '{uploaded.name}' with Gemini Vision OCR..."):
                                ocr_text, ocr_err = ai_engine.ocr_scanned_pdf_with_gemini(
                                    file_bytes, uploaded.name, gemini_cfg=gemini_cfg
                                )
                            if ocr_err:
                                st.error(ocr_err, title="Vision OCR failed")
                            elif ocr_text:
                                st.session_state[ocr_cache_key] = ocr_text
                                db.log_audit_event(
                                    ws_id,
                                    "rfp_ocr_extracted",
                                    "rfp_upload",
                                    f"{opp_id}:{uploaded.name}",
                                    artifact_bytes=file_bytes,
                                    metadata={"filename": uploaded.name, "extracted_chars": len(ocr_text)},
                                )
                                st.rerun()
    else:
        raw_text = st.text_area(
            "Paste Section C / L / M / I text",
            height=180,
            placeholder="Paste RFP requirements, Section L instructions, Section M criteria, or FAR/DFARS clauses...",
            key="shredder_paste_area",
        )

    with st.container(horizontal=True, vertical_alignment="center"):
        run_shred = st.button(
            "Shred solicitation & overwrite matrix",
            type="primary",
            icon=":material/document_scanner:",
            disabled=not raw_text.strip() or is_read_only_demo(),
            key="shred_run_btn",
        )
        append_shred = st.button(
            "Shred & append to existing matrix",
            type="secondary",
            icon=":material/add:",
            disabled=not raw_text.strip() or is_read_only_demo(),
            key="shred_append_btn",
        )

    if (run_shred or append_shred) and guard_writable("Shredding into compliance matrix"):
        result = shred_rfp_text(raw_text)
        st.session_state[f"shred_meta_{opp_id}"] = {
            "eval_method": result["eval_method"],
            "page_limits": result["page_limits"],
            "clearance_hits": result["clearance_hits"],
            "clauses_df": result["clauses_df"],
        }
        new_matrix = result["matrix_df"]
        if new_matrix.empty:
            st.warning(
                "No mandatory requirements ('shall', 'must', 'required') were detected in the supplied text.",
                title="No requirements parsed",
            )
        else:
            if append_shred:
                existing_df = db.load_compliance_df(opp_id, workspace_id=ws_id)
                combined = pd.concat([existing_df, new_matrix], ignore_index=True).drop_duplicates(
                    subset=["req_id", "requirement_text"]
                )
                db.replace_compliance_items(opp_id, combined, workspace_id=ws_id)
                st.success(
                    f"Appended {len(new_matrix)} shredded items with deterministic citations ({result['high_risk_count']} high-risk).",
                    title="Shred complete",
                )
            else:
                db.replace_compliance_items(opp_id, new_matrix, workspace_id=ws_id)
                st.success(
                    f"Shredded {len(new_matrix)} compliance items with page/clause citations ({result['high_risk_count']} high-risk).",
                    title="Shred complete",
                )

# --- Latest Shred Diagnostic Signals ---
shred_meta = st.session_state.get(f"shred_meta_{opp_id}")
if shred_meta:
    with st.container(border=True):
        card_header("Automated solicitation diagnostics", "Extracted evaluation basis, page caps, and auditable clause alerts")
        d1, d2, d3 = st.columns(3)
        d1.metric("Evaluation method", shred_meta["eval_method"], border=True, height="stretch")
        limits_str = ", ".join(shred_meta["page_limits"][:3]) if shred_meta["page_limits"] else "Check Section L"
        d2.metric("Detected page limits", limits_str, border=True, height="stretch")
        clr_str = ", ".join(shred_meta["clearance_hits"][:3]) if shred_meta["clearance_hits"] else "None flagged"
        d3.metric("Security / clearance flags", clr_str, border=True, height="stretch")

        clauses_df = shred_meta["clauses_df"]
        if isinstance(clauses_df, pd.DataFrame) and not clauses_df.empty:
            st.markdown("**Detected FAR / DFARS high-impact clauses**")
            st.dataframe(
                clauses_df,
                column_config={
                    "clause": "Clause",
                    "title": "Title",
                    "risk_level": "Risk",
                    "source_citation": "Source citation",
                    "guidance": st.column_config.TextColumn("Compliance impact", width="large"),
                },
                hide_index=True,
                alt="Detected FAR and DFARS clauses with deterministic page citations and compliance guidance",
            )

# --- Persistent Editable Compliance Matrix ---
matrix_df = db.load_compliance_df(opp_id, workspace_id=ws_id)

if matrix_df.empty:
    st.info(
        "No compliance items saved for this opportunity yet. Click 'Shred solicitation' above to generate an auditable matrix.",
        title="Compliance matrix ready",
    )
else:
    total_reqs = len(matrix_df)
    done_reqs = int(matrix_df["status"].isin(["Compliant", "Red Team"]).sum())
    high_risk = int((matrix_df["risk_level"] == "High").sum())
    far_count = int((matrix_df["section"] == "FAR / DFARS Clause").sum())

    with st.grid(4, gap="medium"):
        st.metric("Total requirements", str(total_reqs), f"{int(done_reqs / max(1, total_reqs) * 100)}% compliant/Red Team", border=True, height="stretch")
        st.metric("High-risk items", str(high_risk), "Needs executive review", delta_color="inverse" if high_risk else "normal", border=True, height="stretch")
        st.metric("FAR / DFARS clauses", str(far_count), "Contractual flow-downs", border=True, height="stretch")
        st.metric("Open items", str(total_reqs - done_reqs), "Remaining before submission", border=True, height="stretch")

    col_table, col_chart = st.columns([3, 1])
    with col_table:
        with st.container(border=True):
            controls = card_header(
                "Live compliance traceability matrix",
                "Every extracted 'shall' includes a deterministic source citation for proposal auditing.",
            )
            def _export_matrix_csv() -> bytes:
                data = matrix_df.to_csv(index=False).encode("utf-8")
                db.log_audit_event(
                    ws_id,
                    "export_csv",
                    "compliance_matrix",
                    str(opp_id),
                    artifact_bytes=data,
                    metadata={"notice_id": opp["notice_id"], "row_count": len(matrix_df)},
                )
                return data

            controls.download_button(
                "Export CSV",
                data=_export_matrix_csv,
                file_name=f"{opp['notice_id']}_compliance_matrix.csv",
                mime="text/csv",
                icon=":material/download:",
                key=f"export_csv_{opp_id}",
            )

            edited_matrix = st.data_editor(
                matrix_df,
                key=f"compliance_editor_{opp_id}",
                num_rows="dynamic",
                disabled=is_read_only_demo(),
                column_config={
                    "req_id": st.column_config.TextColumn("Ref ID", width="small"),
                    "section": st.column_config.SelectboxColumn(
                        "Section",
                        options=["Section C / PWS", "Section L", "Section M", "FAR / DFARS Clause"],
                    ),
                    "category": st.column_config.TextColumn("Category"),
                    "requirement_text": st.column_config.TextColumn("Requirement", width="large"),
                    "source_citation": st.column_config.TextColumn("Audit citation", width="medium"),
                    "volume": st.column_config.SelectboxColumn(
                        "Volume",
                        options=["Vol I - Technical", "Vol II - Past Perf", "Vol III - Price/Admin", "All Volumes"],
                    ),
                    "owner": st.column_config.TextColumn("Owner"),
                    "status": st.column_config.SelectboxColumn(
                        "Status",
                        options=["Not Started", "Drafting", "Pink Team", "Red Team", "Compliant"],
                    ),
                    "risk_level": st.column_config.SelectboxColumn("Risk", options=["Low", "Medium", "High"]),
                    "compliance_notes": st.column_config.TextColumn("Compliance proof / notes", width="medium"),
                },
                hide_index=True,
                alt="Editable RFP compliance traceability matrix with deterministic page and clause citations",
            )
            if st.button(
                "Save compliance matrix",
                type="primary",
                icon=":material/save:",
                key=f"save_matrix_{opp_id}",
                disabled=is_read_only_demo(),
            ):
                if guard_writable("Saving compliance matrix"):
                    db.replace_compliance_items(opp_id, edited_matrix, workspace_id=ws_id)
                    st.toast("Compliance matrix saved.")

    with col_chart:
        with st.container(border=True):
            card_header("Color-team readiness", "Count by review status")
            status_counts = (
                matrix_df.groupby("status", as_index=False)
                .size()
                .rename(columns={"size": "count"})
            )
            st.echarts_chart(
                {
                    "tooltip": {"trigger": "item"},
                    "dataset": {"source": status_counts},
                    "series": [
                        {
                            "type": "pie",
                            "radius": ["45%", "75%"],
                            "encode": {"itemName": "status", "value": "count"},
                            "label": {"formatter": "{b}: {c}"},
                        }
                    ],
                },
                height=340,
                alt="Donut chart showing compliance requirements broken down by proposal review status",
            )

# --- Tactical Capture Tools: Contracting Officer Q&A Builder & Amendment Diff ---
st.space("small")
tactical_tabs = st.tabs(["Contracting Officer Q&A Builder", "Solicitation Amendment Diff (0001 / 0002)"])

with tactical_tabs[0]:
    with st.container(border=True):
        company_prof = cached_company_profile(ws_id)
        qa_key = f"co_qa_df_{ws_id}_{opp_id}"
        qa_ctrl = card_header(
            "Formal Contracting Officer (CO) Q&A Submittal Builder",
            "Auto-detects ambiguous requirements, clearance gates, and page-limit traps so you can shape the solicitation before Q&A closes.",
        )
        if st.button(
            "Auto-generate CO questions from matrix",
            type="primary",
            icon=":material/quiz:",
            key=f"gen_co_qa_{opp_id}",
            disabled=matrix_df.empty,
        ):
            st.session_state[qa_key] = generate_co_questions_from_requirements(
                matrix_df, opp_title=str(opp.get("title", "")), notice_id=str(opp.get("notice_id", ""))
            )
            st.toast("Generated formal Contracting Officer Q&A list.")

        if qa_key not in st.session_state:
            st.session_state[qa_key] = generate_co_questions_from_requirements(
                matrix_df, opp_title=str(opp.get("title", "")), notice_id=str(opp.get("notice_id", ""))
            )

        qa_df_current = st.session_state[qa_key]
        edited_qa = st.data_editor(
            qa_df_current,
            key=f"co_qa_editor_{opp_id}",
            num_rows="dynamic",
            disabled=is_read_only_demo(),
            column_config={
                "q_num": st.column_config.TextColumn("Q#", width="small"),
                "rfp_section": st.column_config.TextColumn("RFP Section", width="small"),
                "source_citation": st.column_config.TextColumn("Ref / Page", width="small"),
                "rfp_excerpt": st.column_config.TextColumn("Solicitation Excerpt", width="medium"),
                "question_text": st.column_config.TextColumn("Formal Question to CO", width="large"),
                "shaping_goal": st.column_config.TextColumn("Capture Shaping Goal", width="medium"),
            },
            hide_index=True,
            alt="Editable Contracting Officer solicitation Q&A submittal table",
        )

        def _export_qa_csv() -> bytes:
            data = edited_qa.to_csv(index=False).encode("utf-8")
            db.log_audit_event(
                ws_id,
                "export_co_qa_csv",
                "compliance_matrix",
                str(opp_id),
                artifact_bytes=data,
                metadata={"notice_id": opp["notice_id"], "questions": len(edited_qa)},
            )
            return data

        def _export_qa_docx() -> bytes:
            audit_rec = db.log_audit_event(
                ws_id,
                "export_co_qa_docx",
                "compliance_matrix",
                str(opp_id),
                metadata={"notice_id": opp["notice_id"], "questions": len(edited_qa)},
            )
            return build_co_questions_docx_bytes(
                company_prof,
                opp,
                edited_qa,
                workspace_id=ws_id,
                audit_id=audit_rec["audit_id"],
            )

        with st.container(horizontal=True):
            st.download_button(
                "Export Formal Q&A (.docx)",
                data=_export_qa_docx,
                file_name=f"{opp['notice_id']}_CO_Questions.docx",
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                icon=":material/article:",
                key=f"dl_qa_docx_{opp_id}",
            )
            st.download_button(
                "Export Q&A Sheet (.csv)",
                data=_export_qa_csv,
                file_name=f"{opp['notice_id']}_CO_Questions.csv",
                mime="text/csv",
                icon=":material/download:",
                key=f"dl_qa_csv_{opp_id}",
            )

with tactical_tabs[1]:
    with st.container(border=True):
        card_header(
            "Solicitation Amendment Diff Engine",
            "Compare Base RFP against Amendment 0001 / 0002 to catch added requirements, removed clauses, and shifted deadlines instantly.",
        )
        dc1, dc2 = st.columns(2)
        base_up = dc1.file_uploader("Upload Base RFP (PDF/DOCX/TXT)", type=["pdf", "docx", "txt"], key=f"diff_base_up_{opp_id}")
        amend_up = dc2.file_uploader("Upload Amendment (PDF/DOCX/TXT)", type=["pdf", "docx", "txt"], key=f"diff_amend_up_{opp_id}")
        base_txt_in = dc1.text_area("Or paste Base RFP text", height=130, key=f"diff_base_txt_{opp_id}")
        amend_txt_in = dc2.text_area("Or paste Amendment text", height=130, key=f"diff_amend_txt_{opp_id}")

        if st.button("Compare Base vs. Amendment", type="primary", icon=":material/difference:", key=f"run_diff_{opp_id}"):
            b_text = extract_text_from_upload(base_up.getvalue(), base_up.name)["text"] if base_up else base_txt_in
            a_text = extract_text_from_upload(amend_up.getvalue(), amend_up.name)["text"] if amend_up else amend_txt_in
            if not b_text.strip() or not a_text.strip():
                st.warning("Supply both Base RFP text/file and Amendment text/file to run a diff.", title="Inputs required")
            else:
                st.session_state[f"amend_diff_res_{ws_id}_{opp_id}"] = diff_solicitation_amendments(b_text, a_text)

        diff_res = st.session_state.get(f"amend_diff_res_{ws_id}_{opp_id}")
        if diff_res:
            dm1, dm2, dm3, dm4 = st.columns(4)
            dm1.metric("Added Requirements", str(len(diff_res["added_reqs_df"])), f"Total now: {diff_res['amend_count']}", border=True, height="stretch")
            dm2.metric("Removed Requirements", str(len(diff_res["removed_reqs_df"])), f"Base had: {diff_res['base_count']}", border=True, height="stretch")
            dm3.metric("New FAR/DFARS Clauses", str(len(diff_res["added_clauses"])), ", ".join(diff_res["added_clauses"][:2]) or "None", border=True, height="stretch")
            dm4.metric("New Dates Detected", str(len(diff_res["added_dates"])), ", ".join(diff_res["added_dates"][:2]) or "None", border=True, height="stretch")

            if not diff_res["added_reqs_df"].empty:
                st.markdown("**Added Mandatory Requirements in Amendment**")
                st.dataframe(
                    diff_res["added_reqs_df"][["req_id", "section", "risk_level", "requirement_text", "source_citation"]],
                    hide_index=True,
                    alt="New mandatory requirements added in the solicitation amendment",
                )
            if not diff_res["removed_reqs_df"].empty:
                st.markdown("**Removed / Modified Requirements from Base RFP**")
                st.dataframe(
                    diff_res["removed_reqs_df"][["req_id", "section", "risk_level", "requirement_text"]],
                    hide_index=True,
                    alt="Base RFP requirements removed or rewritten in the solicitation amendment",
                )
