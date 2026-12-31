"""Real PDF/text RFP Shredder with upload guardrails, scanned-PDF detection, and deterministic citations."""

from __future__ import annotations

import io
import os
import re
import zipfile
from typing import Any
from xml.etree import ElementTree as ET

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


_RESTRICTED_MARKING_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("CUI banner marking", re.compile(r"\b(?:CONTROLLED\s+UNCLASSIFIED\s+INFORMATION|CUI\s*//)\b", re.IGNORECASE)),
    ("CUI dissemination control (SP-CTI / EXPT / NOFORN)", re.compile(r"//\s*(?:SP-CTI|SP-EXPT|EXPT|NOFORN|REL\s+TO)\b", re.IGNORECASE)),
    ("FOUO / Official Use Only marking", re.compile(r"\b(?:FOR\s+OFFICIAL\s+USE\s+ONLY|(?:\b|\()FOUO(?:\b|\)))\b", re.IGNORECASE)),
    ("Classified marking (SECRET / TOP SECRET)", re.compile(r"\b(?:TOP\s+SECRET\s*//|SECRET\s*//|CONFIDENTIAL\s*//NOFORN|TS\s*//\s*SCI)\b", re.IGNORECASE)),
    ("Restricted DoD Distribution Statement (B–F)", re.compile(r"\bDISTRIBUTION\s+STATEMENT\s+[B-F]\b", re.IGNORECASE)),
    ("ITAR / Export-Controlled technical data marking", re.compile(r"\b(?:ITAR\s+CONTROLLED|EXPORT[\s-]CONTROLLED\s+TECHNICAL\s+DATA|WARNING[\s:-]+THIS\s+DOCUMENT\s+CONTAINS\s+TECHNICAL\s+DATA\s+WHOSE\s+EXPORT\s+IS\s+RESTRICTED)\b", re.IGNORECASE)),
]


def detect_restricted_govcon_markings(raw_text: str) -> list[str]:
    """Fail-closed scanner for explicit CUI, FOUO, Classified, or ITAR markings (allows normal public FAR/DFARS clause text)."""
    text = str(raw_text or "")
    if not text.strip():
        return []
    hits: list[str] = []
    for label, pat in _RESTRICTED_MARKING_PATTERNS:
        if pat.search(text):
            hits.append(label)
    return hits


def extract_text_from_upload(file_bytes: bytes, filename: str) -> dict[str, Any]:
    """Safely extract text with size/page guardrails and scanned/image-only PDF diagnostics."""
    size_bytes = len(file_bytes)
    ext = os.path.splitext(filename.lower())[1]

    if ext not in {".pdf", ".docx", ".txt"}:
        return {
            "text": "",
            "error": f"Unsupported file type '{ext}'. Upload a .pdf, .docx, or .txt solicitation.",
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
        restricted = detect_restricted_govcon_markings(decoded)
        if restricted:
            return {
                "text": "",
                "error": (
                    f"Upload blocked by Non-CUI Guardrail: detected {', '.join(restricted)}. "
                    "Do not upload CUI, FOUO, Classified, or ITAR-marked technical packages into the standard multi-tenant cloud tier."
                ),
                "page_count": 0,
                "text_pages": 0,
                "empty_pages": [],
                "is_scanned_warning": False,
                "truncated_pages": 0,
                "size_bytes": size_bytes,
            }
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

    if ext == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(file_bytes)) as zf:
                if "word/document.xml" not in zf.namelist():
                    return {
                        "text": "",
                        "error": "Invalid .docx package (missing word/document.xml).",
                        "page_count": 0,
                        "text_pages": 0,
                        "empty_pages": [],
                        "is_scanned_warning": False,
                        "truncated_pages": 0,
                        "size_bytes": size_bytes,
                    }
                info = zf.getinfo("word/document.xml")
                if info.file_size > 25 * 1024 * 1024:
                    return {
                        "text": "",
                        "error": "Expanded Word XML exceeds 25 MB safety limit.",
                        "page_count": 0,
                        "text_pages": 0,
                        "empty_pages": [],
                        "is_scanned_warning": False,
                        "truncated_pages": 0,
                        "size_bytes": size_bytes,
                    }
                xml_bytes = zf.read("word/document.xml")
            root = ET.fromstring(xml_bytes)
            w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
            extracted_lines: list[str] = []
            # Walk body elements preserving paragraphs and table rows cleanly
            body = root.find(f"{w_ns}body")
            if body is not None:
                for child in body:
                    if child.tag == f"{w_ns}p":
                        p_txt = "".join(t.text or "" for t in child.iter(f"{w_ns}t")).strip()
                        if p_txt:
                            extracted_lines.append(p_txt)
                    elif child.tag == f"{w_ns}tbl":
                        for tr in child.findall(f"{w_ns}tr"):
                            cells = [
                                "".join(t.text or "" for t in tc.iter(f"{w_ns}t")).strip()
                                for tc in tr.findall(f"{w_ns}tc")
                            ]
                            row_line = " | ".join(c for c in cells if c)
                            if row_line:
                                extracted_lines.append(row_line)
            # Chunk into synthetic pages (~40 lines/page) for deterministic citations
            if not extracted_lines:
                return {
                    "text": "",
                    "error": "Uploaded .docx file contains no readable text.",
                    "page_count": 0,
                    "text_pages": 0,
                    "empty_pages": [],
                    "is_scanned_warning": False,
                    "truncated_pages": 0,
                    "size_bytes": size_bytes,
                }
            joined_docx = "\n".join(extracted_lines)
            restricted = detect_restricted_govcon_markings(joined_docx)
            if restricted:
                return {
                    "text": "",
                    "error": (
                        f"Upload blocked by Non-CUI Guardrail: detected {', '.join(restricted)}. "
                        "Do not upload CUI, FOUO, Classified, or ITAR-marked documents into the standard multi-tenant cloud tier."
                    ),
                    "page_count": 0,
                    "text_pages": 0,
                    "empty_pages": [],
                    "is_scanned_warning": False,
                    "truncated_pages": 0,
                    "size_bytes": size_bytes,
                }
            chunk_size = 40
            blocks = []
            for p_idx in range(0, len(extracted_lines), chunk_size):
                p_num = (p_idx // chunk_size) + 1
                blocks.append(f"--- SECTION CHUNK {p_num} ---\n" + "\n".join(extracted_lines[p_idx : p_idx + chunk_size]))
            return {
                "text": "\n".join(blocks),
                "error": None,
                "page_count": len(blocks),
                "text_pages": len(blocks),
                "empty_pages": [],
                "is_scanned_warning": False,
                "truncated_pages": 0,
                "size_bytes": size_bytes,
            }
        except (zipfile.BadZipFile, ET.ParseError, KeyError) as exc:
            return {
                "text": "",
                "error": f"Could not parse .docx archive ({exc}). Save as modern .docx or PDF and retry.",
                "page_count": 0,
                "text_pages": 0,
                "empty_pages": [],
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
    restricted = detect_restricted_govcon_markings(full_text)
    if restricted:
        return {
            "text": "",
            "error": (
                f"Upload blocked by Non-CUI Guardrail: detected {', '.join(restricted)}. "
                "Do not upload CUI, FOUO, Classified, or ITAR-marked PDFs into the standard multi-tenant cloud tier."
            ),
            "page_count": 0,
            "text_pages": 0,
            "empty_pages": [],
            "is_scanned_warning": False,
            "truncated_pages": 0,
            "size_bytes": size_bytes,
        }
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
    loc_prefix = "Page"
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
        page_marker = re.match(r"^---\s*(PAGE|SECTION CHUNK)\s+(\d+)\s*---$", line, re.I)
        if page_marker:
            loc_prefix = "Chunk" if page_marker.group(1).upper() == "SECTION CHUNK" else "Page"
            current_page = int(page_marker.group(2))
            continue

        loc_tag = f"Chunk {current_page} (est.)" if loc_prefix == "Chunk" else f"Page {current_page}"

        # Detect FAR / DFARS clauses on this exact page/line for deterministic audit trail
        for clause_code, (title, risk, guidance) in FAR_RISK_LIBRARY.items():
            if clause_code in line and clause_code not in seen_clauses:
                seen_clauses.add(clause_code)
                prefix = "DFARS" if clause_code.startswith("252.") else "FAR"
                citation = f"{loc_tag} · Line {line_idx} · {prefix} {clause_code}"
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
            citation = f"{loc_tag} · Section {req_id}"
        else:
            prefix_letter = {"Section L": "L", "Section M": "M", "Section C / PWS": "C"}.get(current_section, "R")
            req_id = f"{prefix_letter}.REQ-{req_counter:02d}"
            req_counter += 1
            clean_text = line
            citation = f"{loc_tag} · Line {line_idx} ({current_section})"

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


def generate_co_questions_from_requirements(
    compliance_df: pd.DataFrame,
    opp_title: str = "",
    notice_id: str = "",
) -> pd.DataFrame:
    """Deterministically generate formal Contracting Officer (CO) Q&As from shredded compliance items."""
    columns = ["q_num", "rfp_section", "source_citation", "rfp_excerpt", "question_text", "shaping_goal"]
    if compliance_df is None or compliance_df.empty:
        return pd.DataFrame(columns=columns)

    qa_rows: list[dict[str, str]] = []
    q_idx = 1

    rules: list[tuple[str, str, str]] = [
        (
            r"clearance|ts/sci|secret|facility clearance|fcl|dd\s*254",
            "Will the Government accept active facility/personnel clearances held by a Prime or JV/Subcontractor team member at proposal submission, or must all proposed key personnel hold active clearances on Day 1 of award?",
            "Broaden eligibility & protect teaming clearance posture",
        ),
        (
            r"page\s*limit|pages|font|times new roman|calibri",
            "Please confirm whether cover pages, tables of contents, compliance matrices, resumes, and past performance questionnaires are excluded from the stated Volume page limit.",
            "Maximize technical content space & prevent accidental non-compliance",
        ),
        (
            r"transition|day\s*1|within\s+\d+\s+calendar\s+days|surge",
            "Can the Government clarify the incumbent transition-in duration and confirm whether Government Furnished Equipment (GFE) and network credentials will be provisioned prior to full SLA enforcement?",
            "De-risk Day-1 SLA liability & level playing field vs. incumbent",
        ),
        (
            r"52\.219-14|limitations on subcontracting|set-aside|similarly situated",
            "Please confirm that work performed by certified Similarly Situated Entities (SSEs) counts toward the Prime Contractor's 50% performance threshold under FAR 52.219-14.",
            "Validate teaming workshare flexibility under SBA SSE rules",
        ),
        (
            r"past performance|cpars|recency|similar scope",
            "Will the Government allow small business offerors to submit relevant past performance performed as a major subcontractor or by proposed key teaming partners/JV members?",
            "Unlock teaming past-performance credit for small prime",
        ),
        (
            r"fedramp|cmmc|nist|800-171|252\.204-7012|ato|cato",
            "Please clarify whether compliance with cited cybersecurity/FedRAMP controls is evaluated as a pass/fail gate at proposal submission or verified during post-award transition prior to Authority to Operate (ATO).",
            "Clarify cyber compliance gate timing & reduce bid risk",
        ),
        (
            r"tbd|to be determined|as directed|as required|estimated|approximately",
            "Could the Government provide historical workload volumes or baseline staffing/ticket counts so offerors can develop realistic, apples-to-apples Firm-Fixed-Price / Labor-Hour estimates?",
            "Force incumbent-known workload data into public Q&A record",
        ),
    ]

    used_rules: set[int] = set()
    for _, row in compliance_df.iterrows():
        req_text = str(row.get("requirement_text") or "").strip()
        sec = str(row.get("section") or "Section C / PWS").strip()
        cit = str(row.get("source_citation") or row.get("req_id") or "").strip()
        if not req_text:
            continue
        for r_idx, (pattern, q_template, goal) in enumerate(rules):
            if r_idx in used_rules:
                continue
            if re.search(pattern, req_text, re.IGNORECASE):
                used_rules.add(r_idx)
                qa_rows.append(
                    {
                        "q_num": f"Q-{q_idx:02d}",
                        "rfp_section": sec,
                        "source_citation": cit,
                        "rfp_excerpt": req_text[:180] + ("..." if len(req_text) > 180 else ""),
                        "question_text": q_template,
                        "shaping_goal": goal,
                    }
                )
                q_idx += 1
                break

    # Ensure at least 2 high-value general capture shaping questions if matrix was sparse
    if len(qa_rows) < 2:
        qa_rows.append(
            {
                "q_num": f"Q-{q_idx:02d}",
                "rfp_section": "Section L / General",
                "source_citation": notice_id or "Solicitation",
                "rfp_excerpt": f"General acquisition clarity for {opp_title[:120] or 'target solicitation'}",
                "question_text": "Can the Government confirm the anticipated contract award date, period of performance start date, and whether an incumbent currently performs this requirement?",
                "shaping_goal": "Confirm timeline & incumbent status on the public record",
            }
        )

    return pd.DataFrame(qa_rows, columns=columns)


def diff_solicitation_amendments(base_text: str, amendment_text: str) -> dict[str, Any]:
    """Deterministically compare a Base RFP against an Amendment (0001/0002) for requirement & clause deltas."""
    base_res = shred_rfp_text(base_text or "")
    amend_res = shred_rfp_text(amendment_text or "")

    def _norm(s: str) -> str:
        return re.sub(r"\s+", " ", s.strip().lower())

    base_reqs = {
        _norm(str(r["requirement_text"])): dict(r)
        for _, r in base_res["matrix_df"].iterrows()
    } if not base_res["matrix_df"].empty else {}
    amend_reqs = {
        _norm(str(r["requirement_text"])): dict(r)
        for _, r in amend_res["matrix_df"].iterrows()
    } if not amend_res["matrix_df"].empty else {}

    added_reqs = [v for k, v in amend_reqs.items() if k not in base_reqs]
    removed_reqs = [v for k, v in base_reqs.items() if k not in amend_reqs]

    base_clauses = set(base_res["clauses_df"]["clause"].tolist()) if not base_res["clauses_df"].empty else set()
    amend_clauses = set(amend_res["clauses_df"]["clause"].tolist()) if not amend_res["clauses_df"].empty else set()

    added_clauses = sorted(amend_clauses - base_clauses)
    removed_clauses = sorted(base_clauses - amend_clauses)

    # Detect page-limit or date changes explicitly
    date_pat = re.compile(
        r"\b(?:\d{4}-\d{2}-\d{2}|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2},?\s+\d{4})\b",
        re.IGNORECASE,
    )
    base_dates = sorted(set(date_pat.findall(base_text or "")))
    amend_dates = sorted(set(date_pat.findall(amendment_text or "")))
    added_dates = [d for d in amend_dates if d not in base_dates]
    removed_dates = [d for d in base_dates if d not in amend_dates]

    return {
        "added_reqs_df": pd.DataFrame(added_reqs),
        "removed_reqs_df": pd.DataFrame(removed_reqs),
        "added_clauses": added_clauses,
        "removed_clauses": removed_clauses,
        "added_dates": added_dates,
        "removed_dates": removed_dates,
        "base_page_limits": base_res["page_limits"],
        "amend_page_limits": amend_res["page_limits"],
        "base_count": len(base_reqs),
        "amend_count": len(amend_reqs),
    }
