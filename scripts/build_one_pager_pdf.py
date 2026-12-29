#!/usr/bin/env python3
"""Render Golden Hour Bid's Executive One-Pager as a print-ready 1-page PDF."""

from __future__ import annotations

from pathlib import Path

from pypdf import PdfReader
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def build_one_pager_pdf(out_path: Path) -> Path:
    navy = colors.HexColor("#0B1220")
    slate = colors.HexColor("#1E293B")
    gold = colors.HexColor("#B45309")
    amber = colors.HexColor("#F59E0B")
    cream = colors.HexColor("#FFFBEB")
    soft_bg = colors.HexColor("#F8FAFC")
    border = colors.HexColor("#CBD5E1")

    doc = SimpleDocTemplate(
        str(out_path),
        pagesize=letter,
        leftMargin=0.52 * inch,
        rightMargin=0.52 * inch,
        topMargin=0.45 * inch,
        bottomMargin=0.45 * inch,
        title="Golden Hour Bid — Executive One-Pager",
        author="Golden Hour Studio",
    )

    styles = getSampleStyleSheet()
    h_kicker = ParagraphStyle("Kicker", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=7.5, textColor=amber, leading=10)
    h_title = ParagraphStyle("Title", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=19, textColor=colors.white, leading=22, spaceAfter=2)
    h_sub = ParagraphStyle("Sub", parent=styles["Normal"], fontName="Helvetica", fontSize=9.3, textColor=colors.HexColor("#E2E8F0"), leading=12.5)
    sec_h = ParagraphStyle("SecH", parent=styles["Heading2"], fontName="Helvetica-Bold", fontSize=10.8, textColor=gold, spaceBefore=8, spaceAfter=4, leading=13.5)
    body = ParagraphStyle("Body", parent=styles["Normal"], fontName="Helvetica", fontSize=8.5, textColor=slate, leading=11.8, spaceAfter=2)
    cell_b = ParagraphStyle("CellB", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=8.2, textColor=navy, leading=10.8)
    cell = ParagraphStyle("Cell", parent=styles["Normal"], fontName="Helvetica", fontSize=8.1, textColor=slate, leading=10.8)
    cell_c = ParagraphStyle("CellC", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=8.2, textColor=navy, leading=10.8, alignment=1)
    quote_st = ParagraphStyle("Quote", parent=styles["Normal"], fontName="Helvetica-BoldOblique", fontSize=9.2, textColor=navy, leading=12.5)
    cta_st = ParagraphStyle("CTA", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=9.0, textColor=colors.white, leading=12.5, alignment=1)

    story = []

    hero_tbl = Table(
        [
            [Paragraph("GOLDEN HOUR STUDIO  •  FEDERAL GOVCON COMMAND CENTER", h_kicker)],
            [Paragraph("Golden Hour Bid", h_title)],
            [Paragraph("Sovereign Federal GovCon Capture, Deterministic RFP Shredding &amp; Shipley Red-Team Proposal Platform", h_sub)],
        ],
        colWidths=[7.46 * inch],
    )
    hero_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), navy),
                ("TOPPADDING", (0, 0), (-1, 0), 10),
                ("BOTTOMPADDING", (0, -1), (-1, -1), 11),
                ("TOPPADDING", (0, 1), (-1, -1), 1),
                ("BOTTOMPADDING", (0, 0), (-1, 1), 1),
                ("LEFTPADDING", (0, 0), (-1, -1), 14),
                ("RIGHTPADDING", (0, 0), (-1, -1), 14),
                ("LINEBELOW", (0, -1), (-1, -1), 2.5, amber),
            ]
        )
    )
    story.append(hero_tbl)
    story.append(Spacer(1, 8))

    callout = Table(
        [[Paragraph("Win federal contracts before the RFP drops — at 75% less cost than fragmented legacy GovCon tools.", quote_st)]],
        colWidths=[7.46 * inch],
    )
    callout.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), cream),
                ("LINEBEFORE", (0, 0), (0, -1), 3.5, gold),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ]
        )
    )
    story.append(callout)

    story.append(Paragraph("The Problem Every Small &amp; Mid-Tier GovCon Prime Faces", sec_h))
    story.append(
        Paragraph(
            "Small business primes (8(a), SDVOSB, HUBZone, WOSB, and emerging integrators) are forced to stitch together "
            "<b>$45,000–$95,000+/year</b> in disconnected subscriptions: legacy alert databases, brittle spreadsheets for "
            "Bid/No-Bid gates and Fringe/Overhead/G&amp;A wrap rates, days of manual Section C/L/M RFP shredding, legal delays on "
            "routine Mutual NDAs and FAR 52.219-14 Teaming Agreements, and generic AI chats that risk leaking proprietary bid strategy.",
            body,
        )
    )

    story.append(Paragraph("The Golden Hour Bid Solution (All in One Isolated Workspace)", sec_h))
    th_style = ParagraphStyle("TH", parent=cell_b, textColor=colors.white)
    modules = [
        [Paragraph("<b>Module</b>", th_style), Paragraph("<b>What Your Team Gets on Day One</b>", th_style)],
        [
            Paragraph("1. Golden Hour Radar", cell_b),
            Paragraph(
                "Live <b>SAM.gov</b> &amp; <b>USASpending.gov</b> early-capture sync for Sources Sought, RFIs, and expiring recompetes — with <b>48h/24h .ics deadline alerts</b> and automated Slack/SMTP Capture Digests.",
                cell,
            ),
        ],
        [
            Paragraph("2. Bid/No-Bid &amp; PTW", cell_b),
            Paragraph(
                "Weighted 8-factor PWin scorecard, incumbent spend analytics, GSA CALC+ benchmarks, DCAA-style <b>Fringe/Overhead/G&amp;A wrap-rate BOE builder</b>, and 1-click <b>Executive Capture Gate Brief PDFs</b>.",
                cell,
            ),
        ],
        [
            Paragraph("3. RFP Shredder + OCR", cell_b),
            Paragraph(
                "Shreds native &amp; <b>scanned PDF/DOCX solicitations</b> into Section C, L, and M compliance matrices with <b>exact [Page N] &amp; clause citations</b>, amendment diffs, CO Q&amp;A tracking, and FAR/DFARS risk flags.",
                cell,
            ),
        ],
        [
            Paragraph("4. Teaming &amp; FAR Hub", cell_b),
            Paragraph(
                "Matches 8(a)/SDVOSB/HUBZone/WOSB partners against set-aside &amp; clearance gaps, validates the <b>FAR 52.219-14 50% rule</b>, and exports editable <b>.docx Mutual NDAs &amp; Teaming Agreements</b>.",
                cell,
            ),
        ],
        [
            Paragraph("5. Proposal &amp; Red-Team", cell_b),
            Paragraph(
                "Links CPARS past performance &amp; win themes, grades drafts against <b>Shipley &amp; Section M rubrics</b>, and exports <b>editable .docx volumes</b>, 1-page Capability Statements, and watermarked PDFs.",
                cell,
            ),
        ],
        [
            Paragraph("6. Sovereign Governance", cell_b),
            Paragraph(
                "Strict per-workspace tenant isolation, 4-role PBKDF2 RBAC (Admin, Capture, Writer, Reviewer), <b>SHA-256 hash-chained audit logs</b>, Non-CUI guardrails, and a <b>Zero-Training AI Guarantee</b>.",
                cell,
            ),
        ],
    ]
    mod_tbl = Table(modules, colWidths=[1.62 * inch, 5.84 * inch])
    mod_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), navy),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, soft_bg]),
                ("GRID", (0, 0), (-1, -1), 0.45, border),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 4.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(mod_tbl)

    story.append(Paragraph("Transparent Pricing (No Multi-Year Lock-In)", sec_h))
    pth_c = ParagraphStyle("PTHC", parent=cell_c, textColor=colors.white)
    pricing = [
        [Paragraph("<b>Plan</b>", th_style), Paragraph("<b>Price</b>", pth_c), Paragraph("<b>Seats</b>", pth_c), Paragraph("<b>Ideal For</b>", th_style)],
        [
            Paragraph("7-Day Capture Trial", cell_b),
            Paragraph("$0", cell_c),
            Paragraph("Up to 3", cell_c),
            Paragraph("Immediate isolated evaluation with 10 pre-loaded sample GovCon bids (15 AI actions/day).", cell),
        ],
        [
            Paragraph("Capture Growth (Most Popular)", cell_b),
            Paragraph("$1,495 / mo", cell_c),
            Paragraph("Up to 5", cell_c),
            Paragraph("Small business primes &amp; capture teams bidding $1M–$50M federal contracts (150 AI actions/day).", cell),
        ],
        [
            Paragraph("Enterprise Command", cell_b),
            Paragraph("$2,995 / mo", cell_c),
            Paragraph("Up to 25", cell_c),
            Paragraph("Multi-team GovCon primes, capture consultancies &amp; fractional BD firms (500 AI actions/day).", cell),
        ],
    ]
    pr_tbl = Table(pricing, colWidths=[1.92 * inch, 0.96 * inch, 0.72 * inch, 3.86 * inch])
    pr_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), gold),
                ("BACKGROUND", (0, 2), (-1, 2), cream),
                ("GRID", (0, 0), (-1, -1), 0.45, border),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 4.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(pr_tbl)
    story.append(Spacer(1, 6))

    roi_html = (
        "<b>Simple ROI Math</b><br/>"
        "• <b>1 saved capture cycle</b> (40+ hrs of shredding, teaming math &amp; Red-Team prep) pays for <b>3–4 months</b> immediately.<br/>"
        "• <b>1 single $2M federal award</b> delivers a <b>100x+ return</b> on an annual Capture Growth seat."
    )
    sec_html = (
        "<b>Security &amp; Data Ownership Commitments</b><br/>"
        "• <b>100% Tenant Isolation:</b> RFPs, wrap rates, CPARS &amp; teaming terms stay isolated to your workspace.<br/>"
        "• <b>Zero Model Training:</b> Prompts/excerpts are never used for foundation-model training (Non-CUI guardrails).<br/>"
        "• <b>Tamper-Evident &amp; Portable:</b> SHA-256 hash-chained audit logs, JSON backup/restore &amp; 1-click purge."
    )
    two_col = Table([[Paragraph(roi_html, cell), Paragraph(sec_html, cell)]], colWidths=[3.30 * inch, 4.16 * inch])
    two_col.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), soft_bg),
                ("BOX", (0, 0), (0, 0), 0.5, border),
                ("BOX", (1, 0), (1, 0), 0.5, border),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    story.append(two_col)
    story.append(Spacer(1, 8))

    cta_tbl = Table(
        [[Paragraph("Start your isolated 7-day workspace today — or activate Capture Growth with a 7-day Stripe free trial ($0 due today).", cta_st)]],
        colWidths=[7.46 * inch],
    )
    cta_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), navy),
                ("TOPPADDING", (0, 0), (-1, -1), 7.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7.5),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ]
        )
    )
    story.append(cta_tbl)

    doc.build(story)
    return out_path


if __name__ == "__main__":
    dest = Path(__file__).resolve().parent.parent / "marketing" / "Golden_Hour_Bid_One_Pager.pdf"
    build_one_pager_pdf(dest)
    reader = PdfReader(str(dest))
    print(f"PDF_OK: {dest} | pages={len(reader.pages)} | bytes={dest.stat().st_size}")
