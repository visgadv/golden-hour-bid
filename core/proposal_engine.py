"""Past Performance matching, compliance-linked proposal drafting, and print-clean ReportLab PDFs."""

from __future__ import annotations

import hashlib
import io
import re
from datetime import date
from typing import Any

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def _strip_decorative_chrome(text: str) -> str:
    """Strip HTML tags, Streamlit material tokens, emojis, and markdown symbols for clean federal PDFs."""
    cleaned = re.sub(r"<[^>]+>", "", str(text or ""))
    cleaned = re.sub(r":material/[a-z0-9_]+:", "", cleaned)
    cleaned = re.sub(r":(green|orange|red|blue|violet|gray)-badge\[([^\]]+)\]", r"\2", cleaned)
    # Remove non-BMP decorative emojis while keeping standard punctuation/Latin characters
    cleaned = "".join(ch for ch in cleaned if ord(ch) <= 0xFFFF)
    cleaned = cleaned.replace("**", "").replace("__", "").replace("`", "")
    return cleaned.strip()


def rank_past_performance(pp_df: pd.DataFrame, opp: dict[str, Any]) -> pd.DataFrame:
    """Rank Past Performance citations by relevance to the selected federal opportunity."""
    if pp_df.empty:
        return pp_df

    opp_text = f"{opp.get('title', '')} {opp.get('description', '')} {opp.get('agency', '')} {opp.get('sub_agency', '')}".lower()
    opp_naics = str(opp.get("naics", ""))
    opp_val = float(opp.get("estimated_value", 10000000.0))

    scores = []
    reasons = []
    for _, r in pp_df.iterrows():
        score = 30.0
        why = []
        if str(r["agency"]).lower() == str(opp.get("agency", "")).lower():
            score += 30.0
            why.append("Same Agency")
        if str(r["naics"]) == opp_naics:
            score += 18.0
            why.append(f"Exact NAICS {opp_naics}")
        if str(r["role"]).lower() == "prime":
            score += 8.0
            why.append("Prime Experience")

        tags = [t.strip().lower() for t in str(r["capabilities_tags"]).split(",") if t.strip()]
        hits = [t for t in tags if t in opp_text]
        if hits:
            score += min(20.0, len(hits) * 6.5)
            why.append(f"{len(hits)} capability match(es)")

        ratio = float(r["contract_value"]) / max(1.0, opp_val)
        if 0.35 <= ratio <= 2.0:
            score += 8.0
            why.append("Comparable Scale")

        if str(r["cpars_rating"]).lower() == "exceptional":
            score += 6.0

        scores.append(round(min(99.0, score), 1))
        reasons.append(" · ".join(why) if why else "General Federal Delivery")

    out = pp_df.copy()
    out["relevance_score"] = scores
    out["match_basis"] = reasons
    return out.sort_values("relevance_score", ascending=False).reset_index(drop=True)


def generate_win_themes(
    company: dict[str, Any], opp: dict[str, Any], top_pp: pd.DataFrame
) -> list[str]:
    """Generate Feature -> Benefit -> Proof win themes tailored to the opportunity."""
    themes = [
        (
            f"Golden-Hour Mission Alignment: {company.get('company_name')} brings {company.get('certifications')} "
            f"eligibility and {company.get('clearance_level')} clearance readiness directly supporting {opp.get('sub_agency') or opp.get('agency')}."
        ),
        (
            f"Incumbent Risk Mitigation: Directly addresses transition vulnerability ({opp.get('incumbent_vulnerability', 'delivery bottlenecks')}) "
            "with automated cATO governance and zero-downtime cutover playbooks."
        ),
    ]
    if not top_pp.empty:
        best = top_pp.iloc[0]
        themes.append(
            f"Verified Proof ({best['cpars_rating']} CPARS): Under {best['contract_number']} ({best['agency']}), "
            f"delivered measurable outcomes — {best['quantified_outcomes']}"
        )
    return themes


def generate_section_draft(
    section_type: str,
    company: dict[str, Any],
    opp: dict[str, Any],
    top_pp: pd.DataFrame,
    compliance_df: pd.DataFrame,
    win_themes: list[str],
) -> str:
    """Draft a compliance-linked federal proposal or Sources Sought section in Markdown."""
    pp_bullets = []
    for _, r in top_pp.head(2).iterrows():
        pp_bullets.append(
            f"- **{r['project_title']} (`{r['contract_number']}` | {r['agency']} | ${r['contract_value']/1e6:.1f}M | {r['cpars_rating']} CPARS):** "
            f"{r['quantified_outcomes']}"
        )
    pp_block = "\n".join(pp_bullets) if pp_bullets else "- Add past performance citations in the Vault to auto-populate proof points."

    req_bullets = []
    if not compliance_df.empty:
        for _, r in compliance_df.head(5).iterrows():
            cite = f" [{r['source_citation']}]" if "source_citation" in r and str(r["source_citation"]).strip() else ""
            req_bullets.append(f"- **[{r['req_id']}] ({r['section']}{cite}):** {r['requirement_text']}")
    req_block = "\n".join(req_bullets) if req_bullets else "- Run the RFP Shredder to automatically trace mandatory Section C/L/M requirements here."

    themes_block = "\n".join(f"- {t}" for t in win_themes)

    if section_type == "Sources Sought / RFI Capability Response":
        return (
            f"# Capability Statement & Sources Sought Response\n\n"
            f"**Solicitation / Notice:** `{opp['notice_id']}` — {opp['title']}  \n"
            f"**Agency:** {opp['agency']} ({opp['sub_agency']})  \n"
            f"**Submitted By:** {company['company_name']} | UEI: `{company['uei']}` | CAGE: `{company['cage_code']}`  \n"
            f"**Socioeconomic Status:** {company['certifications']} | **Primary NAICS:** `{company['primary_naics']}` | **Vehicles:** {company['gsa_schedules']}\n\n"
            f"## 1. Executive Capability Overview\n"
            f"{company['capabilities_summary']}\n\n"
            f"## 2. Strategic Win Themes & Differentiators\n"
            f"{themes_block}\n\n"
            f"## 3. Relevant Federal Past Performance\n"
            f"{pp_block}\n\n"
            f"## 4. Acquisition Strategy & Shaping Recommendations\n"
            f"Based on proven small business capability in NAICS `{opp['naics']}`, **{company['company_name']}** "
            f"respectfully recommends releasing this requirement as a **{opp['set_aside']}** set-aside under **{opp['contract_vehicle']}**. "
            f"We further recommend structuring a 30-day transition-in CLIN and evaluating technical capability via an agile demonstration.\n"
        )

    return (
        f"# {section_type}\n\n"
        f"**Opportunity:** `{opp['notice_id']}` — {opp['title']} ({opp['agency']})  \n"
        f"**Offeror:** {company['company_name']} ({company['certifications']}) | Clearance: {company['clearance_level']}\n\n"
        f"## 1. Win Themes Mapped to Section M Evaluators\n"
        f"{themes_block}\n\n"
        f"## 2. Technical & Management Execution Approach\n"
        f"{company['company_name']} applies a repeatable, low-risk execution framework tailored to {opp['sub_agency'] or opp['agency']}. "
        f"Our differentiators directly eliminate delivery friction: {company['differentiators']}\n\n"
        f"### Compliance Traceability Matrix Highlights\n"
        f"{req_block}\n\n"
        f"## 3. Proven Federal Past Performance Proof\n"
        f"{pp_block}\n\n"
        f"## 4. Risk Mitigation & Quality Assurance\n"
        f"Every deliverable undergoes automated compliance gating, continuous security monitoring, and monthly executive CPARS alignment reviews "
        f"with the Contracting Officer's Representative (COR).\n"
    )


def compute_content_sha256(content: str | bytes) -> str:
    """Return deterministic SHA-256 hex digest for proposal narrative or export bytes."""
    raw = content.encode("utf-8") if isinstance(content, str) else content
    return hashlib.sha256(raw).hexdigest()


def build_watermarked_markdown(
    draft_markdown: str,
    *,
    workspace_id: str,
    solicitation_id: str,
    draft_status: str = "Pink Team",
    approved_verified: bool = False,
    audit_id: str = "",
) -> bytes:
    """Wrap exported Markdown with deterministic classification/watermark header and SHA-256 digest."""
    is_approved = bool(approved_verified) and str(draft_status).strip().lower() in {"final ready", "approved"}
    status_tag = "APPROVED / FINAL" if is_approved else f"DRAFT — UNAPPROVED ({draft_status.upper()})"
    content_sha = compute_content_sha256(draft_markdown)
    audit_line = f"<!-- Audit-ID: {audit_id} -->\n" if audit_id else ""
    header = (
        f"<!-- Golden Hour Bid Document Stamp -->\n"
        f"<!-- Status: {status_tag} -->\n"
        f"<!-- Workspace: {workspace_id} | Solicitation: {solicitation_id} -->\n"
        f"<!-- Content-SHA256: {content_sha} -->\n"
        f"{audit_line}\n"
        f"> **DOCUMENT STATUS: {status_tag}** · Workspace `{workspace_id}` · Solicitation `{solicitation_id}` · Digest `{content_sha[:16]}`\n\n"
    )
    return (header + draft_markdown).encode("utf-8")


def build_capability_pdf_bytes(
    company: dict[str, Any],
    opp: dict[str, Any],
    top_pp: pd.DataFrame,
    draft_markdown: str,
    *,
    workspace_id: str = "default",
    draft_status: str = "Pink Team",
    approved_verified: bool = False,
    audit_id: str = "",
) -> bytes:
    """Render a print-clean federal PDF with workspace/solicitation footer, SHA-256 digest, and server-verified DRAFT watermark."""
    buf = io.BytesIO()
    solicitation_id = _strip_decorative_chrome(str(opp.get("notice_id", "UNSPECIFIED")))
    safe_workspace = _strip_decorative_chrome(workspace_id)
    # Fail-safe: watermark is removed ONLY when server-side persisted approval is verified
    is_approved = bool(approved_verified) and str(draft_status).strip().lower() in {"final ready", "approved"}
    content_sha = compute_content_sha256(
        f"{safe_workspace}|{solicitation_id}|{draft_status}|{int(is_approved)}|{draft_markdown}"
    )
    digest_short = content_sha[:16]
    audit_suffix = f" · Audit: {_strip_decorative_chrome(audit_id)}" if audit_id else ""

    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=0.65 * inch,
        rightMargin=0.65 * inch,
        topMargin=0.65 * inch,
        bottomMargin=0.72 * inch,
        title=f"{solicitation_id} — {company.get('company_name', 'Golden Hour Bid')}",
        subject=f"Workspace={safe_workspace};Status={'APPROVED' if is_approved else 'DRAFT'};SHA256={content_sha}",
    )

    def _draw_page_chrome(canvas: Any, _doc: Any) -> None:
        canvas.saveState()
        # Diagonal DRAFT watermark unless server-persisted Final Ready / Approved state is verified
        if not is_approved:
            canvas.setFont("Helvetica-Bold", 44)
            canvas.setFillColor(colors.Color(0.72, 0.25, 0.08, alpha=0.14))
            canvas.translate(letter[0] / 2.0, letter[1] / 2.0)
            canvas.rotate(38)
            wm_label = f"DRAFT — {draft_status.upper()}" if str(draft_status).strip().lower() not in {"final ready", "approved"} else "DRAFT — UNAPPROVED"
            canvas.drawCentredString(0, 0, wm_label)
            canvas.restoreState()
            canvas.saveState()

        # Crisp federal header rule & running footer with exact workspace_id, solicitation ID, and deterministic SHA-256 digest
        canvas.setStrokeColor(colors.HexColor("#CBD5E1"))
        canvas.setLineWidth(0.5)
        canvas.line(0.65 * inch, 0.54 * inch, letter[0] - 0.65 * inch, 0.54 * inch)
        canvas.setFont("Helvetica", 7.2)
        canvas.setFillColor(colors.HexColor("#475569"))
        status_tag = "APPROVED / FINAL" if is_approved else f"DRAFT ({draft_status})"
        canvas.drawString(
            0.65 * inch,
            0.38 * inch,
            f"Workspace: {safe_workspace} | Solicitation: {solicitation_id} | {status_tag} | SHA256: {digest_short}{audit_suffix}",
        )
        canvas.drawRightString(
            letter[0] - 0.65 * inch,
            0.38 * inch,
            f"Page {canvas.getPageNumber()} · {date.today().isoformat()}",
        )
        canvas.restoreState()

    styles = getSampleStyleSheet()
    amber = colors.HexColor("#9A3412")
    dark = colors.HexColor("#0F172A")
    muted = colors.HexColor("#475569")
    cream = colors.HexColor("#F8FAFC")

    title_style = ParagraphStyle(
        "GHTitle", parent=styles["Heading1"], fontSize=17, textColor=dark, spaceAfter=4
    )
    subtitle_style = ParagraphStyle(
        "GHSub", parent=styles["Normal"], fontSize=9, textColor=amber, spaceAfter=10
    )
    h2_style = ParagraphStyle(
        "GHH2", parent=styles["Heading2"], fontSize=11.5, textColor=amber, spaceBefore=10, spaceAfter=4
    )
    body_style = ParagraphStyle(
        "GHBody", parent=styles["Normal"], fontSize=9.5, leading=13.5, textColor=dark, spaceAfter=6
    )

    def _xml_safe(s: str) -> str:
        return _strip_decorative_chrome(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    story: list[Any] = [
        Paragraph(f"{_xml_safe(company.get('company_name', 'Golden Hour Bid'))} — Federal Capability Brief", title_style),
        Paragraph(
            f"Solicitation: {_xml_safe(solicitation_id)} · Agency: {_xml_safe(opp.get('agency', ''))} · "
            f"Workspace: {_xml_safe(safe_workspace)} · Review State: {_xml_safe(draft_status)}",
            subtitle_style,
        ),
    ]

    meta_table = Table(
        [
            ["UEI / CAGE", f"{_strip_decorative_chrome(company.get('uei', ''))} / {_strip_decorative_chrome(company.get('cage_code', ''))}", "Socioeconomic", _strip_decorative_chrome(company.get("certifications", ""))],
            ["Primary NAICS", _strip_decorative_chrome(company.get("primary_naics", "")), "Clearance", _strip_decorative_chrome(company.get("clearance_level", ""))],
            ["Vehicles", _strip_decorative_chrome(company.get("gsa_schedules", "")), "Workspace ID", safe_workspace],
        ],
        colWidths=[1.1 * inch, 2.35 * inch, 1.1 * inch, 2.65 * inch],
    )
    meta_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), cream),
                ("BACKGROUND", (2, 0), (2, -1), cream),
                ("TEXTCOLOR", (0, 0), (-1, -1), dark),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(meta_table)
    story.append(Spacer(1, 10))

    story.append(Paragraph("Target Solicitation Metadata", h2_style))
    story.append(
        Paragraph(
            f"<b>{_xml_safe(opp.get('title', ''))}</b> — Solicitation ID: {_xml_safe(solicitation_id)} | "
            f"Set-Aside: {_xml_safe(opp.get('set_aside', ''))} | Est. Ceiling: ${float(opp.get('estimated_value', 0))/1e6:.2f}M | "
            f"Deadline: {_xml_safe(opp.get('response_deadline', ''))}",
            body_style,
        )
    )

    story.append(Paragraph("Proposal / Capability Narrative", h2_style))
    for raw_line in draft_markdown.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("# "):
            continue
        if line.startswith("## ") or line.startswith("### "):
            story.append(Paragraph(_xml_safe(line.lstrip("# ").strip()), h2_style))
        else:
            story.append(Paragraph(_xml_safe(line), body_style))

    if not top_pp.empty:
        story.append(Paragraph("Matched Past Performance & CPARS", h2_style))
        pp_rows = [["Contract #", "Agency", "Value", "CPARS", "Key Outcome"]]
        for _, r in top_pp.head(3).iterrows():
            pp_rows.append(
                [
                    _strip_decorative_chrome(str(r["contract_number"])),
                    _strip_decorative_chrome(str(r["agency"]))[:24],
                    f"${float(r['contract_value'])/1e6:.1f}M",
                    _strip_decorative_chrome(str(r["cpars_rating"])),
                    Paragraph(
                        _xml_safe(str(r["quantified_outcomes"])[:170]),
                        ParagraphStyle("cell", fontSize=8, leading=10, textColor=muted),
                    ),
                ]
            )
        pp_table = Table(pp_rows, colWidths=[1.15 * inch, 1.45 * inch, 0.7 * inch, 0.85 * inch, 3.05 * inch])
        pp_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), dark),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("PADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(pp_table)

    doc.build(story, onFirstPage=_draw_page_chrome, onLaterPages=_draw_page_chrome)
    return buf.getvalue()
