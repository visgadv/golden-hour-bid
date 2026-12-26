"""Zero-dependency OOXML Microsoft Word (.docx) generator for Proposals, NDAs, and Teaming Agreements."""

from __future__ import annotations

import hashlib
import io
import re
import zipfile
from datetime import date
from typing import Any
from xml.sax.saxutils import escape as xml_escape

import pandas as pd


def _clean(text: Any) -> str:
    """Strip markdown/HTML/Streamlit chrome for crisp Word documents."""
    s = re.sub(r"<[^>]+>", "", str(text or ""))
    s = re.sub(r":material/[a-z0-9_]+:", "", s)
    s = re.sub(r":(green|orange|red|blue|violet|gray)-badge\[([^\]]+)\]", r"\2", s)
    s = "".join(ch for ch in s if ord(ch) <= 0xFFFF)
    return s.replace("**", "").replace("__", "").replace("`", "").strip()


def _x(text: Any) -> str:
    return xml_escape(_clean(text))


def _p(
    text: str,
    *,
    bold: bool = False,
    italic: bool = False,
    size_half_pt: int = 21,
    color_hex: str = "1C1830",
    space_before: int = 40,
    space_after: int = 100,
    align: str = "left",
    shading_hex: str | None = None,
    border_left_hex: str | None = None,
) -> str:
    ppr_parts = [
        f'<w:spacing w:before="{space_before}" w:after="{space_after}"/>',
        f'<w:jc w:val="{align}"/>',
    ]
    if shading_hex:
        ppr_parts.append(f'<w:shd w:val="clear" w:color="auto" w:fill="{shading_hex}"/>')
    if border_left_hex:
        ppr_parts.append(
            f'<w:pBdr><w:left w:val="single" w:sz="18" w:space="8" w:color="{border_left_hex}"/></w:pBdr>'
        )
    rpr_parts = [
        '<w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/>',
        f'<w:sz w:val="{size_half_pt}"/>',
        f'<w:szCs w:val="{size_half_pt}"/>',
        f'<w:color w:val="{color_hex}"/>',
    ]
    if bold:
        rpr_parts.append("<w:b/>")
    if italic:
        rpr_parts.append("<w:i/>")
    return (
        f"<w:p><w:pPr>{''.join(ppr_parts)}</w:pPr>"
        f"<w:r><w:rPr>{''.join(rpr_parts)}</w:rPr>"
        f'<w:t xml:space="preserve">{_x(text)}</w:t></w:r></w:p>'
    )


def _h1(text: str) -> str:
    return _p(text, bold=True, size_half_pt=32, color_hex="15132B", space_before=60, space_after=80)


def _h2(text: str) -> str:
    return _p(text, bold=True, size_half_pt=24, color_hex="8A6414", space_before=180, space_after=80)


def _h3(text: str) -> str:
    return _p(text, bold=True, size_half_pt=22, color_hex="2A2248", space_before=120, space_after=60)


def _table(headers: list[str], rows: list[list[str]]) -> str:
    tbl_pr = (
        "<w:tblPr>"
        '<w:tblW w:w="9360" w:type="dxa"/>'
        "<w:tblBorders>"
        '<w:top w:val="single" w:sz="6" w:space="0" w:color="C9962F"/>'
        '<w:bottom w:val="single" w:sz="6" w:space="0" w:color="C9962F"/>'
        '<w:left w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:right w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:insideV w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        "</w:tblBorders>"
        '<w:tblCellMar><w:top w:w="70" w:type="dxa"/><w:bottom w:w="70" w:type="dxa"/>'
        '<w:left w:w="100" w:type="dxa"/><w:right w:w="100" w:type="dxa"/></w:tblCellMar>'
        "</w:tblPr>"
    )
    col_count = max(1, len(headers))
    col_w = 9360 // col_count
    grid = "<w:tblGrid>" + "".join(f'<w:gridCol w:w="{col_w}"/>' for _ in range(col_count)) + "</w:tblGrid>"

    def _cell(val: str, *, header: bool = False) -> str:
        shd = '<w:shd w:val="clear" w:color="auto" w:fill="15132B"/>' if header else ""
        color = "F6EEDC" if header else "1C1830"
        return (
            f'<w:tc><w:tcPr><w:tcW w:w="{col_w}" w:type="dxa"/>{shd}</w:tcPr>'
            + _p(val, bold=header, size_half_pt=18, color_hex=color, space_before=20, space_after=20)
            + "</w:tc>"
        )

    tr_xml = ["<w:tr>" + "".join(_cell(h, header=True) for h in headers) + "</w:tr>"]
    for r in rows:
        padded = list(r[:col_count]) + [""] * max(0, col_count - len(r))
        tr_xml.append("<w:tr>" + "".join(_cell(c, header=False) for c in padded) + "</w:tr>")
    return f"<w:tbl>{tbl_pr}{grid}{''.join(tr_xml)}</w:tbl>"


def _assemble_docx(
    body_blocks: list[str],
    *,
    header_text: str,
    footer_text: str,
    title: str,
) -> bytes:
    """Package valid OOXML Word document bytes in memory."""
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '<Override PartName="/word/header1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>'
        '<Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>'
        '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
        "</Types>"
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
        "</Relationships>"
    )
    doc_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" Target="header1.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer1.xml"/>'
        "</Relationships>"
    )
    header_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:hdr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        + _p(header_text, bold=True, size_half_pt=16, color_hex="8A6414", space_before=0, space_after=40, align="right")
        + "</w:hdr>"
    )
    footer_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:ftr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        + _p(footer_text, italic=True, size_half_pt=15, color_hex="5E5670", space_before=40, space_after=0, align="left")
        + "</w:ftr>"
    )
    core_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f"<dc:title>{_x(title)}</dc:title>"
        "<dc:creator>Golden Hour Bid</dc:creator>"
        "</cp:coreProperties>"
    )
    sect_pr = (
        "<w:sectPr>"
        '<w:headerReference w:type="default" r:id="rId1"/>'
        '<w:footerReference w:type="default" r:id="rId2"/>'
        '<w:pgSz w:w="12240" w:h="15840"/>'
        '<w:pgMar w:top="1080" w:right="1080" w:bottom="1080" w:left="1080" w:header="540" w:footer="540"/>'
        "</w:sectPr>"
    )
    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f"<w:body>{''.join(body_blocks)}{sect_pr}</w:body></w:document>"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("word/_rels/document.xml.rels", doc_rels)
        zf.writestr("word/header1.xml", header_xml)
        zf.writestr("word/footer1.xml", footer_xml)
        zf.writestr("word/document.xml", document_xml)
        zf.writestr("docProps/core.xml", core_xml)
    return buf.getvalue()


def build_proposal_docx_bytes(
    company: dict[str, Any],
    opp: dict[str, Any],
    top_pp: pd.DataFrame,
    compliance_df: pd.DataFrame,
    win_themes: list[str],
    draft_markdown: str,
    *,
    section_name: str = "Proposal Narrative",
    workspace_id: str = "default",
    draft_status: str = "Pink Team",
    approved_verified: bool = False,
    audit_id: str = "",
) -> bytes:
    """Build a boardroom-ready Microsoft Word (.docx) proposal package with watermark & SHA-256 stamp."""
    is_approved = bool(approved_verified) and str(draft_status).strip().lower() in {"final ready", "approved"}
    status_tag = "APPROVED / FINAL" if is_approved else f"DRAFT — UNAPPROVED ({draft_status.upper()})"
    sol_id = _clean(opp.get("notice_id", "UNSPECIFIED"))
    digest = hashlib.sha256(
        f"{workspace_id}|{sol_id}|{draft_status}|{int(is_approved)}|{draft_markdown}".encode("utf-8")
    ).hexdigest()[:16]

    blocks: list[str] = []
    if not is_approved:
        blocks.append(
            _p(
                f"WATERMARK NOTICE: {status_tag} — NOT CLEARED FOR EXTERNAL SUBMISSION UNTIL SAVED AS FINAL READY",
                bold=True,
                size_half_pt=18,
                color_hex="B4232A",
                shading_hex="FBF6EA",
                border_left_hex="B4232A",
                space_before=0,
                space_after=140,
            )
        )

    blocks.append(_h1(f"{company.get('company_name', 'Golden Hour Bid')} — {section_name}"))
    blocks.append(
        _p(
            f"Solicitation: {sol_id}  |  Agency: {opp.get('agency', '')} ({opp.get('sub_agency', '')})  |  "
            f"Set-Aside: {opp.get('set_aside', '')}  |  Deadline: {opp.get('response_deadline', '')}",
            italic=True,
            size_half_pt=19,
            color_hex="5E5670",
            space_after=140,
        )
    )

    blocks.append(
        _table(
            ["Offeror Profile", "Details", "Contracting Credentials", "Details"],
            [
                ["UEI / CAGE", f"{company.get('uei', '')} / {company.get('cage_code', '')}", "Socioeconomic", str(company.get("certifications", ""))],
                ["Primary NAICS", str(company.get("primary_naics", "")), "Facility Clearance", str(company.get("clearance_level", ""))],
                ["Contract Vehicles", str(company.get("gsa_schedules", "")), "Workspace / Status", f"{workspace_id} · {status_tag}"],
            ],
        )
    )

    if win_themes:
        blocks.append(_h2("Strategic Win Themes (Feature → Benefit → Proof)"))
        for theme in win_themes:
            blocks.append(
                _p(
                    f"• {theme}",
                    size_half_pt=20,
                    shading_hex="FBF6EA",
                    border_left_hex="C9962F",
                    space_before=40,
                    space_after=60,
                )
            )

    blocks.append(_h2("Proposal Narrative"))
    for raw_line in draft_markdown.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("# "):
            continue
        if line.startswith("## "):
            blocks.append(_h2(line.lstrip("# ").strip()))
        elif line.startswith("### "):
            blocks.append(_h3(line.lstrip("# ").strip()))
        elif line.startswith(("- ", "* ")):
            blocks.append(_p(f"• {line[2:].strip()}", space_before=20, space_after=60))
        else:
            blocks.append(_p(line, space_before=30, space_after=90))

    if not compliance_df.empty:
        blocks.append(_h2("Compliance Traceability Matrix Snapshot"))
        comp_rows = [
            [
                str(r.get("req_id", "")),
                str(r.get("section", "")),
                str(r.get("source_citation", "")),
                str(r.get("status", "")),
                str(r.get("requirement_text", ""))[:180],
            ]
            for _, r in compliance_df.head(15).iterrows()
        ]
        blocks.append(_table(["Ref ID", "Section", "Audit Citation", "Status", "Requirement"], comp_rows))

    if not top_pp.empty:
        blocks.append(_h2("Matched Federal Past Performance & CPARS Proof"))
        pp_rows = [
            [
                str(r.get("contract_number", "")),
                str(r.get("agency", "")),
                f"${float(r.get('contract_value', 0))/1e6:.1f}M",
                str(r.get("cpars_rating", "")),
                str(r.get("quantified_outcomes", ""))[:180],
            ]
            for _, r in top_pp.head(4).iterrows()
        ]
        blocks.append(_table(["Contract #", "Agency", "Value", "CPARS", "Quantified Outcomes"], pp_rows))

    audit_suffix = f" | Audit: {audit_id}" if audit_id else ""
    return _assemble_docx(
        blocks,
        header_text=f"{status_tag}  |  Solicitation: {sol_id}  |  Workspace: {workspace_id}",
        footer_text=f"Golden Hour Bid  |  SHA-256: {digest}{audit_suffix}  |  Generated {date.today().isoformat()}",
        title=f"{sol_id} — {section_name}",
    )


def build_teaming_doc_docx_bytes(
    doc_type: str,
    company: dict[str, Any],
    partner: dict[str, Any],
    opp: dict[str, Any],
    *,
    user_role: str = "Prime",
    workshare_pct: float = 25.0,
    far_summary: str = "",
    workspace_id: str = "default",
    audit_id: str = "",
) -> bytes:
    """Generate a ready-to-review Mutual NDA or FAR 52.219-14 Teaming Agreement Term Sheet (.docx)."""
    sol_id = _clean(opp.get("notice_id", "UNSPECIFIED"))
    is_nda = doc_type.lower() == "nda"
    title = "Mutual Non-Disclosure Agreement (GovCon Capture)" if is_nda else "Teaming Agreement Term Sheet (FAR 52.219-14)"
    self_share = max(0.0, round(100.0 - float(workshare_pct), 1))
    prime_name = company.get("company_name", "Prime Offeror") if user_role == "Prime" else partner.get("company_name", "Prime Partner")
    sub_name = partner.get("company_name", "Subcontractor") if user_role == "Prime" else company.get("company_name", "Subcontractor")

    blocks: list[str] = [
        _p(
            "DRAFT LEGAL TEMPLATE — REVIEW WITH GOVCON COUNSEL BEFORE EXECUTION",
            bold=True,
            size_half_pt=18,
            color_hex="8A4B00",
            shading_hex="FBF6EA",
            border_left_hex="C9962F",
            space_after=140,
        ),
        _h1(title),
        _p(
            f"Prepared {date.today().isoformat()} for Solicitation {sol_id} ({opp.get('agency', '')} — {opp.get('title', '')})",
            italic=True,
            color_hex="5E5670",
        ),
        _table(
            ["Party", "Legal Entity", "UEI", "Certifications", "Clearance"],
            [
                [
                    f"Party A ({user_role})",
                    str(company.get("company_name", "")),
                    str(company.get("uei", "")),
                    str(company.get("certifications", "")),
                    str(company.get("clearance_level", "")),
                ],
                [
                    "Party B (Teaming Partner)",
                    str(partner.get("company_name", "")),
                    str(partner.get("uei", "")),
                    str(partner.get("certifications", "")),
                    str(partner.get("clearance_level", "")),
                ],
            ],
        ),
    ]

    if is_nda:
        blocks.extend(
            [
                _h2("1. Purpose & Target Solicitation"),
                _p(
                    f"The Parties intend to exchange proprietary capture intelligence, indirect wrap rates, "
                    f"past performance narratives, and technical solutions solely to evaluate and pursue "
                    f"Solicitation {sol_id} ({opp.get('title', '')}) issued by {opp.get('agency', '')}."
                ),
                _h2("2. Proprietary Information & Marking"),
                _p(
                    "All pricing models, BOE labor rates, customer call notes, compliance matrices, and draft "
                    "proposal volumes disclosed by either Party shall be treated as strictly confidential and "
                    "protected under the same standard of care used for each Party's own proprietary bid data."
                ),
                _h2("3. Non-Circumvention & Term"),
                _p(
                    "Confidentiality obligations remain in effect for three (3) years from the Effective Date. "
                    "Neither Party may solicit the other Party's key personnel named in the proposal for 12 months "
                    "following proposal submission without prior written consent."
                ),
            ]
        )
    else:
        blocks.extend(
            [
                _h2("1. Prime / Subcontractor Roles & Exclusivity"),
                _p(
                    f"{prime_name} shall serve as Prime Contractor and {sub_name} shall serve as Teaming "
                    f"Subcontractor on an exclusive basis for Solicitation {sol_id} ({opp.get('agency', '')})."
                ),
                _h2("2. Workshare Split & FAR 52.219-14 Limitations on Subcontracting"),
                _p(
                    f"Target Workshare Allocation: {company.get('company_name', 'Party A')} ({self_share:.1f}%) / "
                    f"{partner.get('company_name', 'Party B')} ({float(workshare_pct):.1f}%). "
                    f"Set-Aside Category: {opp.get('set_aside', 'Unrestricted')}."
                ),
                _p(
                    far_summary or "Both Parties certify compliance with FAR 52.219-14 and applicable SBA Similarly Situated Entity (SSE) rules.",
                    shading_hex="FBF6EA",
                    border_left_hex="0B6E5E",
                ),
                _h2("3. Proposal Support & Subcontract Award Commitment"),
                _p(
                    "Upon Prime contract award, the Prime Contractor agrees to negotiate in good faith and award "
                    "a subcontract covering the agreed Statement of Work CLINs, subject to Government consent "
                    "and applicable FAR/DFARS flow-down clauses."
                ),
            ]
        )

    blocks.extend(
        [
            _h2("Execution Signatures"),
            _table(
                ["Authorized Signatory", "Party A", "Party B"],
                [
                    ["Company", str(company.get("company_name", "")), str(partner.get("company_name", ""))],
                    ["Name & Title", "___________________________", "___________________________"],
                    ["Signature & Date", "___________________________", "___________________________"],
                ],
            ),
        ]
    )

    digest = hashlib.sha256(
        f"{workspace_id}|{doc_type}|{sol_id}|{partner.get('company_name', '')}|{workshare_pct}".encode("utf-8")
    ).hexdigest()[:16]
    audit_suffix = f" | Audit: {audit_id}" if audit_id else ""
    return _assemble_docx(
        blocks,
        header_text=f"DRAFT TEMPLATE  |  {sol_id}  |  Workspace: {workspace_id}",
        footer_text=f"Golden Hour Bid  |  SHA-256: {digest}{audit_suffix}  |  Generated {date.today().isoformat()}",
        title=f"{sol_id} — {title}",
    )


def build_co_questions_docx_bytes(
    company: dict[str, Any],
    opp: dict[str, Any],
    qa_df: pd.DataFrame,
    *,
    workspace_id: str = "default",
    audit_id: str = "",
) -> bytes:
    """Export a formal Contracting Officer (CO) Solicitation Q&A submittal as editable Word (.docx)."""
    sol_id = str(opp.get("notice_id") or "SOLICITATION")
    blocks = [
        _h1(f"Solicitation Questions & Clarifications — {sol_id}"),
        _p(
            f"Submitted by: {company.get('company_name', 'Offeror')} (UEI: {company.get('uei', 'N/A')})  |  "
            f"Agency: {opp.get('agency', '')}  |  Date: {date.today().isoformat()}",
            italic=True,
            color_hex="5E5670",
        ),
        _p(
            f"Subject: Formal Industry Questions for {opp.get('title', 'Federal Solicitation')} ({sol_id}). "
            "Offeror respectfully submits the following questions for Contracting Officer clarification.",
            shading_hex="FBF6EA",
            border_left_hex="C9962F",
            space_after=140,
        ),
    ]

    rows: list[list[str]] = []
    if qa_df is not None and not qa_df.empty:
        for _, r in qa_df.iterrows():
            rows.append(
                [
                    str(r.get("q_num", "")),
                    f"{r.get('rfp_section', '')} ({r.get('source_citation', '')})",
                    str(r.get("rfp_excerpt", ""))[:160],
                    str(r.get("question_text", "")),
                ]
            )
    else:
        rows.append(["Q-01", "General", "N/A", "No questions entered."])

    blocks.append(_table(["Q#", "RFP Reference", "Solicitation Excerpt", "Question to Contracting Officer"], rows))

    digest = hashlib.sha256(f"{workspace_id}|{sol_id}|{len(rows)}".encode("utf-8")).hexdigest()[:16]
    audit_suffix = f" | Audit: {audit_id}" if audit_id else ""
    return _assemble_docx(
        blocks,
        header_text=f"SOLICITATION Q&A SUBMITTAL  |  {sol_id}  |  {company.get('company_name', '')}",
        footer_text=f"Golden Hour Bid  |  SHA-256: {digest}{audit_suffix}  |  Generated {date.today().isoformat()}",
        title=f"{sol_id} — Contracting Officer Q&A Submittal",
    )
