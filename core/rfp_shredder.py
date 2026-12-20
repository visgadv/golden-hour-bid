"""Real PDF/text RFP Shredder with upload guardrails, scanned-PDF detection, and deterministic citations."""

from __future__ import annotations

import io
import os
import re
from typing import Any

import pandas as pd
from pypdf import PdfReader

MAX_UPLOAD_MB = int(os.environ.get("GHB_MAX_UPLOAD_MB", "15"))
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024
MAX_PDF_PAGES = int(os.environ.get("GHB_MAX_PDF_PAGES", "250"))

FAR_RISK_LIBRARY: dict[str, tuple[str, str, str]] = {
    "52.219-14": (
        "Limitations on Subcontracting",
        "High",
        "Small business prime (plus similarly situated entities) must perform >= 50% of service cost.",
    ),
    "252.204-7012": (
        "DFARS Safeguarding CDI & Cyber Incident Reporting",
        "High",
        "Requires NIST SP 800-171 compliance, SPRS score submission, and 72-hour cyber incident reporting.",
    ),
    "252.204-7021": (
        "CMMC Level Certification Requirement",
        "High",
        "Verify CMMC Level 2 assessment status before award; flow down required to subcontractors.",
    ),
    "52.204-21": (
        "Basic Safeguarding of Covered Contractor Info Systems",
        "Medium",
        "Mandates 15 baseline cybersecurity controls across any system handling Federal Contract Information.",
    ),
    "52.222-41": (
        "Service Contract Labor Standards (SCA)",
        "High",
        "Wage Determination floors apply to covered labor categories; verify Health & Welfare fringe rates.",
    ),
    "52.209-5": (
        "Responsibility Matters / Debarment Certification",
        "Medium",
        "Ensure SAM.gov Reps & Certs are current with zero delinquent tax or judgment flags.",
    ),
    "52.215-2": (
        "Audit and Records — Negotiation",
        "Medium",
        "DCAA audit readiness required for cost-reimbursement or certified cost/pricing data CLINs.",
    ),
    "52.217-8": (
        "Option to Extend Services (6-Month Bridge)",
        "Medium",
        "Include pricing check for 6-month option extension in price realism model.",
    ),
    "52.239-1": (
        "Privacy or Security Safeguards",
        "High",
        "Strict FedRAMP/FISMA enclave controls and ATO boundaries required prior to processing PII/PHI.",
    ),
}

SAMPLE_RFPS: dict[str, str] = {
    "VA Zero-Trust & Claims AI RFP (Sample)": """--- PAGE 1 ---
SOLICITATION NUMBER: 36C10B26R0882
DEPARTMENT OF VETERANS AFFAIRS — OFFICE OF INFORMATION AND TECHNOLOGY

SECTION C — PERFORMANCE WORK STATEMENT (PWS)
C.1 Scope: The Contractor shall deliver an enterprise Zero-Trust cloud modernization and AI-assisted claims intake platform operating inside VA Enterprise Cloud (VAEC).
C.2.1 Mandatory Accuracy: The Contractor shall achieve at least 98.5% structured field extraction accuracy on handwritten and scanned VA Form 21-526EZ claim packets.
C.2.2 Security Enclave: All application workloads and model inference pipelines shall operate exclusively within a FedRAMP High authorized cloud boundary and comply with FAR 52.239-1 and VA Handbook 6500.
C.2.3 Continuous ATO: The Contractor shall provide automated compliance artifacts supporting continuous Authority to Operate (cATO) within 60 calendar days of task order award.
--- PAGE 2 ---
C.3.1 Accessibility: All adjudicator review dashboards must conform to Revised Section 508 (WCAG 2.1 Level AA) standards and include a completed VPAT.
C.3.2 Service Levels: The platform shall maintain 99.95% monthly availability with automated failover across two US government cloud regions.
C.4.1 Transition-In: The Contractor shall complete knowledge transfer and full operational readiness within 30 calendar days without disrupting veteran benefits adjudication.

SECTION I — CONTRACT CLAUSES
FAR 52.219-14 Limitations on Subcontracting (SDVOSB Set-Aside): At least 50 percent of the cost of contract performance incurred for personnel shall be expended for employees of the concern or similarly situated entities.
FAR 52.204-21 Basic Safeguarding of Covered Contractor Information Systems.
FAR 52.217-8 Option to Extend Services.
--- PAGE 3 ---
SECTION L — INSTRUCTIONS TO OFFERORS
L.1 Submission Deadline: Proposals shall be submitted electronically via SAM.gov no later than 2:00 PM ET on the closing date. Late proposals will not be evaluated.
L.2 Volume Structure & Page Limits: Volume I (Technical & Management Approach) shall not exceed 25 pages in 11-point Arial or Calibri with 1-inch margins. Volume II (Past Performance) shall not exceed 10 pages covering up to three (3) recent contracts within 5 years. Volume III (Price) has no page limit and must be submitted in unlocked Excel format.
L.3 Key Personnel: Offerors must submit resumes and signed Letters of Commitment for the Program Manager and Lead Zero-Trust Cloud Architect.

SECTION M — EVALUATION FACTORS FOR AWARD
M.1 Basis for Award: Award will be made on a Best Value Tradeoff basis in accordance with FAR Part 15.
M.2 Relative Order of Importance: Factor 1 (Technical Approach) is significantly more important than Factor 2 (Past Performance). Factor 1 and Factor 2, when combined, are significantly more important than Factor 3 (Price).
M.3 Price Realism: The Government will evaluate price reasonableness and realism against the Independent Government Cost Estimate (IGCE).
""",
    "DoD Tactical Edge AI & DevSecOps RFP (Sample)": """--- PAGE 1 ---
SOLICITATION NUMBER: FA8770-26-R-0402
DEPARTMENT OF THE AIR FORCE — AFLCMC

SECTION C — STATEMENT OF OBJECTIVES / PWS
C.1 Objective: The Contractor shall engineer and operate a Platform One compatible DevSecOps pipeline and tactical edge predictive maintenance machine learning capability for avionics telemetry.
C.2.1 Container Hardening: All deployed microservices must utilize Iron Bank approved hardened container images with zero critical or high STIG/CVE vulnerabilities.
C.2.2 Clearance Requirement: Contractor personnel accessing classified telemetry repositories shall possess an active DoD Secret clearance on Day 1 of performance; the Prime Contractor must maintain a Secret Facility Clearance (FCL).
C.2.3 Edge Latency: Predictive anomaly inference at flightline edge nodes shall execute in under 150 milliseconds without external WAN connectivity.
--- PAGE 2 ---
SECTION I — DFARS & FAR CLAUSES
DFARS 252.204-7012 Safeguarding Covered Defense Information and Cyber Incident Reporting applies in full; Offeror shall have a current NIST SP 800-171 assessment posted in SPRS.
DFARS 252.204-7021 Cybersecurity Maturity Model Certification (CMMC) Level 2 certification is required prior to contract award.
FAR 52.219-14 Limitations on Subcontracting applies under 8(a) competitive set-aside rules.

SECTION L — PROPOSAL INSTRUCTIONS
L.1 Page Limits: Volume I (Technical Solution) shall not exceed 20 pages. Volume II (Small Business & Management Plan) shall not exceed 12 pages.
L.2 Live Demo: Top-ranked Offerors in the competitive range will be invited to a 45-minute technical demonstration of containerized ML deployment.

SECTION M — EVALUATION CRITERIA
M.1 Evaluation Approach: Best Value Tradeoff. Technical Merit and Cyber Readiness (Pass/Fail DFARS 252.204-7012 gate) are the paramount factors.
""",
    "DHS CISA Automated Threat Hunt RFI/RFP (Sample)": """--- PAGE 1 ---
SOLICITATION NUMBER: 70RCSA26R00000088
DEPARTMENT OF HOMELAND SECURITY — CISA

SECTION C — PERFORMANCE WORK STATEMENT
C.1 Scope: The Contractor shall deliver 24x7x365 automated cyber threat hunting, SIEM/SOAR telemetry normalization, and surge incident response across Federal Civilian Executive Branch (FCEB) agencies.
C.2.1 Detection Velocity: Automated playbooks shall triage critical IOCs and enrich alerts within 15 minutes of ingestion across up to 2 billion daily telemetry events.
C.2.2 Facility Clearance: The Contractor must hold an active Top Secret Facility Clearance (FCL) with SCI eligibility at time of proposal submission.
C.2.3 Zero-Trust Telemetry: All sensor feeds shall adhere to CISA Zero Trust Maturity Model v2.0 and OMB Memorandum M-21-31 logging tier EL3.
--- PAGE 2 ---
SECTION I — CLAUSES
FAR 52.222-41 Service Contract Labor Standards applies to SOC Analyst Tier 1 and Tier 2 labor categories.
FAR 52.219-14 Limitations on Subcontracting applies for Total Small Business set-aside.

SECTION L — INSTRUCTIONS
L.1 Formatting: Proposals shall use 12-point Times New Roman or 11-point Calibri, single-spaced. Technical Volume limited to 30 pages.
L.2 Staffing Plan: Offerors shall detail clearance retention rates and surge onboarding timelines within 14 calendar days of a declared cyber incident.

SECTION M — EVALUATION FACTORS
M.1 Award Basis: Best Value Tradeoff considering Technical & Cyber Capability (50%), Past Performance & Clearance Readiness (30%), and Price (20%).
""",
}


def extract_text_from_upload(file_bytes: bytes, filename: str) -> dict[str, Any]:
    """Safely extract text with size/page guardrails and scanned/image-only PDF diagnostics."""
    size_bytes = len(file_bytes)
    ext = os.path.splitext(filename.lower())[1]

    if ext not in {".pdf", ".txt"}:
        return {
            "text": "",
            "error": f"Unsupported file type '{ext}'. Upload a .pdf or .txt solicitation.",
            "page_count": 0,
            "text_pages": 0,
            "empty_pages": [],
            "is_scanned_warning": False,
            "truncated_pages": 0,
            "size_bytes": size_bytes,
        }

    if size_bytes > MAX_UPLOAD_BYTES:
        return {
            "text": "",
            "error": (
                f"File size ({size_bytes / (1024 * 1024):.1f} MB) exceeds the {MAX_UPLOAD_MB} MB guardrail. "
                "Split out Sections C, L, M, and I or compress the PDF before uploading."
            ),
            "page_count": 0,
            "text_pages": 0,
            "empty_pages": [],
            "is_scanned_warning": False,
            "truncated_pages": 0,
            "size_bytes": size_bytes,
        }

    if ext == ".txt":
        decoded = file_bytes.decode("utf-8", errors="ignore")
        is_empty = len(decoded.strip()) < 20
        return {
            "text": f"--- PAGE 1 ---\n{decoded}" if decoded.strip() else "",
            "error": "Uploaded text file is empty." if is_empty else None,
            "page_count": 1,
            "text_pages": 0 if is_empty else 1,
            "empty_pages": [1] if is_empty else [],
            "is_scanned_warning": False,
            "truncated_pages": 0,
            "size_bytes": size_bytes,
        }

    # PDF parsing with strict page ceiling and scanned-page detection
    try:
        reader = PdfReader(io.BytesIO(file_bytes))
        if reader.is_encrypted:
            return {
                "text": "",
                "error": "This PDF is password-protected or encrypted. Export an unlocked copy before shredding.",
                "page_count": 0,
                "text_pages": 0,
                "empty_pages": [],
                "is_scanned_warning": False,
                "truncated_pages": 0,
                "size_bytes": size_bytes,
            }
    except Exception as exc:
        return {
            "text": "",
            "error": f"Could not parse PDF structure ({exc}). Try re-saving as PDF or pasting text directly.",
            "page_count": 0,
            "text_pages": 0,
            "empty_pages": [],
            "is_scanned_warning": False,
            "truncated_pages": 0,
            "size_bytes": size_bytes,
        }

    total_pages = len(reader.pages)
    pages_to_scan = min(total_pages, MAX_PDF_PAGES)
    truncated_pages = max(0, total_pages - pages_to_scan)

    page_blocks: list[str] = []
    empty_pages: list[int] = []
    text_pages = 0

    for idx in range(pages_to_scan):
        page_num = idx + 1
        try:
            txt = (reader.pages[idx].extract_text() or "").strip()
        except Exception:
            txt = ""
        if len(txt) < 35:
            empty_pages.append(page_num)
        else:
            text_pages += 1
        page_blocks.append(f"--- PAGE {page_num} ---\n{txt}")

    full_text = "\n".join(page_blocks).strip()
    scanned_ratio = (len(empty_pages) / pages_to_scan) if pages_to_scan > 0 else 1.0
    is_scanned_warning = text_pages == 0 or scanned_ratio >= 0.4

    return {
        "text": full_text,
        "error": None,
        "page_count": total_pages,
        "text_pages": text_pages,
        "empty_pages": empty_pages,
        "is_scanned_warning": is_scanned_warning,
        "truncated_pages": truncated_pages,
        "size_bytes": size_bytes,
    }


def shred_rfp_text(raw_text: str) -> dict[str, Any]:
    """Shred solicitation text into Section C/L/M items and FAR/DFARS risks with deterministic page/clause citations."""
    lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]

    current_section = "Section C / PWS"
    current_page = 1
    compliance_rows: list[dict[str, str]] = []
    detected_clauses: list[dict[str, str]] = []
    seen_clauses: set[str] = set()

    # Extract summary metadata
    page_limits = re.findall(
        r"(?:Volume\s+[IVX0-9A-Za-z\s\(\)&-]{1,40}?)?(?:not exceed|limited to)\s+(\d+\s+pages)",
        raw_text,
        flags=re.IGNORECASE,
    )
    eval_method = "Best Value Tradeoff" if re.search(r"best\s+value|tradeoff", raw_text, re.I) else (
        "LPTA (Lowest Price Technically Acceptable)" if re.search(r"lpta|lowest\s+price", raw_text, re.I) else "Not Explicitly Specified"
    )
    clearance_hits = sorted(
        set(re.findall(r"\b(Top Secret(?:\s*/\s*SCI)?|Secret|Public Trust|CMMC Level \d|FedRAMP High)\b", raw_text, re.I))
    )

    req_counter = 1
    for line_idx, line in enumerate(lines, start=1):
        page_marker = re.match(r"^---\s*PAGE\s+(\d+)\s*---$", line, re.I)
        if page_marker:
            current_page = int(page_marker.group(1))
            continue

        # Detect FAR / DFARS clauses on this exact page/line for deterministic audit trail
        for clause_code, (title, risk, guidance) in FAR_RISK_LIBRARY.items():
            if clause_code in line and clause_code not in seen_clauses:
                seen_clauses.add(clause_code)
                prefix = "DFARS" if clause_code.startswith("252.") else "FAR"
                citation = f"Page {current_page} · Line {line_idx} · {prefix} {clause_code}"
                detected_clauses.append(
                    {
                        "clause": f"{prefix} {clause_code}",
                        "title": title,
                        "risk_level": risk,
                        "source_citation": citation,
                        "guidance": guidance,
                    }
                )
                compliance_rows.append(
                    {
                        "req_id": f"{prefix} {clause_code}",
                        "section": "FAR / DFARS Clause",
                        "category": title,
                        "requirement_text": guidance,
                        "source_citation": citation,
                        "volume": "Vol III - Price/Admin",
                        "owner": "Contracts Manager",
                        "status": "Not Started",
                        "risk_level": risk,
                        "compliance_notes": f"Auto-flagged ({citation}).",
                    }
                )

        upper = line.upper()
        if re.match(r"^SECTION\s+L\b", upper) or "INSTRUCTIONS TO OFFERORS" in upper:
            current_section = "Section L"
            continue
        if re.match(r"^SECTION\s+M\b", upper) or "EVALUATION FACTORS" in upper or "EVALUATION CRITERIA" in upper:
            current_section = "Section M"
            continue
        if re.match(r"^SECTION\s+C\b", upper) or "PERFORMANCE WORK STATEMENT" in upper or "STATEMENT OF WORK" in upper:
            current_section = "Section C / PWS"
            continue
        if re.match(r"^SECTION\s+I\b", upper) or "CONTRACT CLAUSES" in upper:
            current_section = "Section I / Clauses"
            continue

        is_mandatory = bool(
            re.search(
                r"\b(shall|must|will be evaluated|required|not exceed|limited to|basis for award|order of importance|best value)\b",
                line,
                re.I,
            )
        )
        if not is_mandatory or len(line) < 28 or current_section == "Section I / Clauses":
            continue

        id_match = re.match(r"^([A-Z]\.\d+(?:\.\d+)?)\b[:\s-]*(.*)", line)
        if id_match:
            req_id = id_match.group(1)
            clean_text = id_match.group(2).strip() or line
            citation = f"Page {current_page} · Section {req_id}"
        else:
            prefix_letter = {"Section L": "L", "Section M": "M", "Section C / PWS": "C"}.get(current_section, "R")
            req_id = f"{prefix_letter}.REQ-{req_counter:02d}"
            req_counter += 1
            clean_text = line
            citation = f"Page {current_page} · Line {line_idx} ({current_section})"

        if current_section == "Section L":
            category = "Submission & Formatting"
            volume = "All Volumes" if "page" in clean_text.lower() else "Vol I - Technical"
            owner = "Proposal Manager"
            risk_level = "High" if re.search(r"page|late|commitment|deadline", clean_text, re.I) else "Medium"
        elif current_section == "Section M":
            category = "Evaluation Factor"
            volume = "Vol I - Technical"
            owner = "Capture Lead"
            risk_level = "High"
        else:
            if re.search(r"fedramp|security|cato|stig|clearance|zero-trust|nist|cmmc", clean_text, re.I):
                category = "Security & Compliance"
                owner = "Cloud / Cyber Architect"
                risk_level = "High"
            elif re.search(r"508|wcag|vpat|accessibility", clean_text, re.I):
                category = "Accessibility"
                owner = "UX Lead"
                risk_level = "Medium"
            elif re.search(r"transition|sla|availability|latency|accuracy|triage", clean_text, re.I):
                category = "SLA & Technical KPI"
                owner = "Technical Lead"
                risk_level = "High"
            else:
                category = "Mandatory Requirement"
                owner = "Technical Lead"
                risk_level = "Medium"
            volume = "Vol I - Technical"

        compliance_rows.append(
            {
                "req_id": req_id,
                "section": current_section,
                "category": category,
                "requirement_text": clean_text,
                "source_citation": citation,
                "volume": volume,
                "owner": owner,
                "status": "Not Started",
                "risk_level": risk_level,
                "compliance_notes": "",
            }
        )

    matrix_df = pd.DataFrame(compliance_rows)
    if not matrix_df.empty:
        matrix_df = matrix_df.drop_duplicates(subset=["req_id", "requirement_text"]).reset_index(drop=True)

    return {
        "matrix_df": matrix_df,
        "clauses_df": pd.DataFrame(detected_clauses),
        "eval_method": eval_method,
        "page_limits": page_limits,
        "clearance_hits": clearance_hits,
        "total_requirements": len(matrix_df),
        "high_risk_count": int((matrix_df["risk_level"] == "High").sum()) if not matrix_df.empty else 0,
    }
