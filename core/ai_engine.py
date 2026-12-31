"""Workspace-isolated Gemini AI helpers for Ask Visk Help, Proposal Drafting, and Scanned-PDF OCR."""

from __future__ import annotations

import base64
import os
import re
from typing import Any

import pandas as pd
import requests
import streamlit as st

DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"
MAX_OCR_PDF_BYTES = 15 * 1024 * 1024  # Matches GHB 15 MB upload guardrail


def _redact_secret(text: str, secret: str) -> str:
    cleaned = re.sub(r"(key=)[^&\s'\"]+", r"\1[REDACTED]", str(text), flags=re.IGNORECASE)
    if secret:
        cleaned = cleaned.replace(secret, "[REDACTED]")
    return cleaned


def get_gemini_config() -> dict[str, str] | None:
    """Resolve optional GEMINI_API_KEY from environment or st.secrets without raising."""
    api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not api_key:
        try:
            if "GEMINI_API_KEY" in st.secrets and str(st.secrets["GEMINI_API_KEY"]).strip():
                api_key = str(st.secrets["GEMINI_API_KEY"]).strip()
            else:
                for sec in ("ai", "gemini"):
                    if sec in st.secrets:
                        sec_obj = st.secrets[sec]
                        for cand in ("GEMINI_API_KEY", "gemini_api_key", "api_key"):
                            if cand in sec_obj and str(sec_obj[cand]).strip():
                                api_key = str(sec_obj[cand]).strip()
                                break
                    if api_key:
                        break
        except Exception:
            api_key = ""

    if not api_key:
        return None

    model = (os.environ.get("GHB_GEMINI_MODEL") or os.environ.get("GHI_GEMINI_MODEL") or DEFAULT_GEMINI_MODEL).strip()
    return {"api_key": api_key, "model": model or DEFAULT_GEMINI_MODEL}


def _enforce_workspace_ai_quota(feature_name: str = "gemini") -> str | None:
    """Enforce per-workspace daily Gemini AI usage caps to protect SaaS margins."""
    try:
        from core import billing, db

        ws_id = str(st.session_state.get("workspace_id") or "default").strip() or "default"
        if ws_id == "default":
            return None
        limit = billing.get_workspace_ai_daily_limit(ws_id)
        allowed, used, cap = db.check_and_record_ai_usage(ws_id, feature_name, daily_limit=limit)
        if not allowed:
            return (
                f"Daily AI quota reached ({used}/{cap} calls today on your current plan). "
                "Upgrade in Company Profile → Subscription & Billing for higher daily AI limits, "
                "or use Golden Hour Bid's offline deterministic shredder and Shipley scorer."
            )
    except Exception:
        return None
    return None


def _call_gemini_rest(
    *,
    system_prompt: str,
    user_parts: list[dict[str, Any]],
    api_key: str,
    model: str,
    temperature: float = 0.25,
    max_output_tokens: int = 1600,
    timeout: int = 45,
    feature_name: str = "gemini",
) -> tuple[str | None, str | None]:
    """Call Gemini generateContent REST API using x-goog-api-key header (never in URL)."""
    quota_err = _enforce_workspace_ai_quota(feature_name)
    if quota_err:
        return None, quota_err

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": user_parts}],
        "generationConfig": {
            "temperature": temperature,
            "maxOutputTokens": max_output_tokens,
        },
    }
    try:
        resp = requests.post(
            url,
            headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
            json=payload,
            timeout=timeout,
        )
        if resp.status_code in {401, 403}:
            return None, "Gemini rejected the configured GEMINI_API_KEY (HTTP 401/403). Verify the key in Railway Variables."
        if resp.status_code == 404:
            return None, f"Gemini model '{model}' was not found. Set GHB_GEMINI_MODEL to an active model."
        resp.raise_for_status()
        data = resp.json()
    except requests.HTTPError as exc:
        code = exc.response.status_code if exc.response is not None else "unknown"
        return None, f"Gemini API returned HTTP {code}. Please retry shortly."
    except requests.RequestException as exc:
        return None, f"Unable to reach Gemini API ({type(exc).__name__}): {_redact_secret(str(exc), api_key)}"
    except ValueError:
        return None, "Gemini API returned an invalid JSON response."

    candidates = data.get("candidates") or []
    parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
    text = "".join(str(p.get("text") or "") for p in parts).strip()
    if not text:
        return None, "Gemini returned an empty response. Try rephrasing or retrying."
    return text, None


# ---------------------------------------------------------------------------
# 1. Sidebar Ask Visk Help Assistant (Static Context ONLY — Zero DB Access)
# ---------------------------------------------------------------------------

VISK_HELP_SYSTEM_PROMPT = (
    "You are Visk, the concise in-app GovCon Help Assistant for Golden Hour Bid (GHB), a multi-tenant "
    "federal government contracting capture and proposal platform. Answer ONLY how-to and workflow questions "
    "using the product documentation below. Keep answers brief (2-5 sentences or short numbered steps) so they "
    "read cleanly in a narrow sidebar.\n\n"
    "STRICT SECURITY & PRIVACY RULES:\n"
    "- You have ZERO access to SQLite databases, workspace records, bids, pricing rates, or other tenants.\n"
    "- Never fabricate database records or pretend to read the user's pipeline.\n"
    "- Every workspace is strictly isolated by workspace_id and protected by per-workspace access keys.\n\n"
    "GOLDEN HOUR BID MODULES (6 PAGES):\n"
    "1. Golden Hour Radar: Track early-stage Sources Sought, RFIs, Pre-Solicitations, Recompetes, and Active RFPs. "
    "Click Inspect on any row to open the Capture Brief drawer (edit fields, update capture status, delete test bids, "
    "or download 48h/24h VALARM .ics reminders). Use Live sync to pull expiring USASpending.gov awards (no key) or "
    "SAM.gov notices (requires SAM_API_KEY). Export filtered pipeline CSV/.ics, and preview or send Slack/SMTP/.eml "
    "Capture Alert Digests.\n"
    "2. Bid / No-Bid & Pricing: Score 8 weighted capture factors (1-5) to compute PWin and Go/No-Bid verdict, "
    "export a boardroom Executive Gate Brief PDF, inspect incumbent ceiling burn rate and agency small-business spend "
    "trends, and model compounding GovCon indirect wrap rates (Fringe, Overhead, G&A, Fee) and BOE staffing against IGCE.\n"
    "3. RFP Shredder & Compliance: Upload PDF/TXT solicitations (max 15 MB / 250 pages) or paste text to extract "
    "mandatory 'shall/must/required' items with deterministic [Page N] and FAR/DFARS clause citations. For scanned "
    "image-only PDFs, click 'Run Gemini Vision OCR' (when GEMINI_API_KEY is set) to extract text before shredding. "
    "Edit the compliance traceability matrix and export CSV.\n"
    "4. Teaming & Set-Aside Hub: Automatically detects 8(a)/SDVOSB/HUBZone/WOSB, clearance, and NAICS gaps, ranks "
    "teaming partners by complementarity, tracks NDA/TA milestones, runs live FAR 52.219-14 (50% Limitations on "
    "Subcontracting + Similarly Situated Entity) compliance checks, and exports pre-filled Mutual NDA & Teaming "
    "Agreement Term Sheet Word (.docx) templates.\n"
    "5. Proposal Studio & Vault: Match CPARS past performance citations, build Feature-Benefit-Proof win themes, "
    "draft or AI-enhance compliance-linked sections, run the Shipley Red-Team & Section M Grader (offline coverage + "
    "optional Gemini SSEB critique), and export ReportLab PDFs, Microsoft Word (.docx), and Markdown. Exports keep "
    "a DRAFT watermark until explicitly saved in SQLite as 'Final Ready', with embedded SHA-256 digests and Audit IDs.\n"
    "6. Company Profile & APIs: Configure UEI, CAGE, NAICS, clearances, default wrap rates, custom Visk avatar, "
    "SAM.gov API key, workspace switching, starter sample pipeline seeding, one-click workspace JSON backup, "
    "and SQLite WAL / hash-chained audit trail verification."
)


def ask_visk_help(question: str, gemini_cfg: dict[str, str] | None = None) -> tuple[str | None, str | None]:
    """Answer a product how-to question using ONLY static GHB docs + the user question (zero DB access)."""
    clean_q = (question or "").strip()
    if not clean_q:
        return None, "Please enter a question."
    cfg = gemini_cfg or get_gemini_config()
    if not cfg:
        return None, "GEMINI_API_KEY is not configured."

    return _call_gemini_rest(
        system_prompt=VISK_HELP_SYSTEM_PROMPT,
        user_parts=[{"text": clean_q[:800]}],
        api_key=cfg["api_key"],
        model=cfg["model"],
        temperature=0.2,
        max_output_tokens=450,
        timeout=30,
    )


# ---------------------------------------------------------------------------
# 2. Scanned-PDF Vision OCR Fallback for RFP Shredder
# ---------------------------------------------------------------------------


def ocr_scanned_pdf_with_gemini(
    file_bytes: bytes,
    filename: str,
    gemini_cfg: dict[str, str] | None = None,
) -> tuple[str | None, str | None]:
    """Extract selectable solicitation text with [Page N] markers from a scanned PDF via Gemini Vision."""
    if not file_bytes:
        return None, "Uploaded PDF is empty."
    if len(file_bytes) > MAX_OCR_PDF_BYTES:
        return None, f"PDF exceeds {MAX_OCR_PDF_BYTES // (1024 * 1024)} MB OCR guardrail."

    cfg = gemini_cfg or get_gemini_config()
    if not cfg:
        return None, "Set GEMINI_API_KEY in Railway Variables to enable Vision OCR for scanned PDFs."

    b64_pdf = base64.b64encode(file_bytes).decode("ascii")
    system_prompt = (
        "You are a federal government contracting OCR engine. Transcribe the attached scanned RFP/PWS/RFI PDF "
        "accurately verbatim into plain text. Insert '--- PAGE N ---' before each page (starting at PAGE 1). "
        "Preserve all Section C, L, M, and I headings, requirement IDs, 'shall/must/required' obligations, "
        "page limits, clearance requirements, and FAR/DFARS clause numbers exactly as printed. Do not summarize."
    )
    user_parts = [
        {"text": f"Transcribe all solicitation text from scanned PDF '{filename}' preserving page headers and exact FAR/DFARS clauses."},
        {"inline_data": {"mime_type": "application/pdf", "data": b64_pdf}},
    ]
    return _call_gemini_rest(
        system_prompt=system_prompt,
        user_parts=user_parts,
        api_key=cfg["api_key"],
        model=cfg["model"],
        temperature=0.0,
        max_output_tokens=8192,
        timeout=90,
    )


# ---------------------------------------------------------------------------
# 3. AI-Assisted Proposal Section Drafting (Scoped Strictly to Active Inputs)
# ---------------------------------------------------------------------------


def enhance_proposal_draft_with_gemini(
    section_name: str,
    company: dict[str, Any],
    opp: dict[str, Any],
    top_pp: pd.DataFrame,
    compliance_df: pd.DataFrame,
    win_themes: list[str],
    current_draft: str,
    focus_instruction: str = "",
    gemini_cfg: dict[str, str] | None = None,
) -> tuple[str | None, str | None]:
    """Draft or polish a federal GovCon proposal section using only the active workspace's selected inputs."""
    cfg = gemini_cfg or get_gemini_config()
    if not cfg:
        return None, "Set GEMINI_API_KEY in Railway Variables to enable AI-assisted proposal drafting."

    pp_lines = []
    if not top_pp.empty:
        for _, r in top_pp.head(3).iterrows():
            pp_lines.append(
                f"- {r['contract_number']} | {r['project_title']} | {r['agency']} | "
                f"${float(r['contract_value'])/1e6:.1f}M | CPARS: {r['cpars_rating']} | {r['quantified_outcomes']}"
            )
    pp_summary = "\n".join(pp_lines) or "None provided."

    req_lines = []
    if not compliance_df.empty:
        for _, r in compliance_df.head(12).iterrows():
            cite = str(r.get("source_citation") or "").strip()
            req_lines.append(
                f"- [{r['req_id']}] ({r['section']}{f' | {cite}' if cite else ''}): {r['requirement_text']}"
            )
    req_summary = "\n".join(req_lines) or "No shredded compliance items yet."

    themes_summary = "\n".join(f"- {t}" for t in win_themes[:6]) or "Use company differentiators."

    system_prompt = (
        "You are a senior Shipley-certified Federal GovCon Proposal Director writing crisp, compliant, evaluator-ready "
        "proposal Markdown. Ground every claim strictly in the provided company profile, opportunity metadata, "
        "past performance citations, and compliance requirements. NEVER invent fake contract numbers, clearances, "
        "or metrics not supplied in the prompt. Cite compliance ref IDs (e.g. [REQ-01]) naturally inline. "
        "Output clean Markdown with ## / ### headings and bullet points—no decorative emojis or HTML."
    )
    user_prompt = (
        f"SECTION TO DRAFT / POLISH: {section_name}\n\n"
        f"OFFEROR PROFILE:\n"
        f"- Company: {company.get('company_name')} (UEI: {company.get('uei')}, CAGE: {company.get('cage_code')})\n"
        f"- Certifications: {company.get('certifications')} | Clearance: {company.get('clearance_level')}\n"
        f"- Primary NAICS: {company.get('primary_naics')} | Vehicles: {company.get('gsa_schedules')}\n"
        f"- Capabilities: {company.get('capabilities_summary')}\n"
        f"- Differentiators: {company.get('differentiators')}\n\n"
        f"TARGET OPPORTUNITY:\n"
        f"- Notice ID: {opp.get('notice_id')} | Title: {opp.get('title')}\n"
        f"- Agency: {opp.get('agency')} ({opp.get('sub_agency')}) | Stage: {opp.get('notice_type')}\n"
        f"- Set-Aside: {opp.get('set_aside')} | NAICS: {opp.get('naics')} | Vehicle: {opp.get('contract_vehicle')}\n"
        f"- Incumbent Vulnerability: {opp.get('incumbent_vulnerability')}\n"
        f"- Scope Summary: {opp.get('description')}\n\n"
        f"WIN THEMES:\n{themes_summary}\n\n"
        f"VERIFIED PAST PERFORMANCE:\n{pp_summary}\n\n"
        f"MANDATORY COMPLIANCE REQUIREMENTS:\n{req_summary}\n\n"
        f"CURRENT DRAFT TO IMPROVE:\n{current_draft[:4500]}\n\n"
        f"ADDITIONAL CAPTURE DIRECTOR GUIDANCE:\n{focus_instruction.strip() or 'Strengthen evaluator alignment, quantify proof points, and tie directly to compliance ref IDs.'}"
    )

    return _call_gemini_rest(
        system_prompt=system_prompt,
        user_parts=[{"text": user_prompt}],
        api_key=cfg["api_key"],
        model=cfg["model"],
        temperature=0.3,
        max_output_tokens=2200,
        timeout=60,
    )


# ---------------------------------------------------------------------------
# 4. Shipley Deterministic + AI Red-Team Proposal Evaluator
# ---------------------------------------------------------------------------

_SHIPLEY_WEAK_BUZZWORDS = [
    "world-class",
    "best-in-class",
    "synergy",
    "seamless",
    "cutting-edge",
    "state-of-the-art",
    "strive to",
    "try to",
    "hope to",
    "various",
    "etc.",
]


def evaluate_draft_red_team_deterministic(
    draft_markdown: str,
    compliance_df: pd.DataFrame,
    top_pp: pd.DataFrame,
) -> dict[str, Any]:
    """Run an instant, deterministic Shipley Red-Team coverage & quality audit (works offline without API keys)."""
    text = str(draft_markdown or "")
    text_lower = text.lower()
    words = re.findall(r"\b\w+\b", text)
    word_count = len(words)

    # 1. Mandatory compliance coverage check
    total_reqs = len(compliance_df)
    addressed_ids: list[str] = []
    missing_rows: list[dict[str, str]] = []
    if not compliance_df.empty:
        for _, r in compliance_df.iterrows():
            req_id = str(r.get("req_id") or "").strip()
            req_txt = str(r.get("requirement_text") or "")
            # Check explicit ref ID or strong keyword overlap (>= 3 distinctive 5+ char words)
            sig_terms = [
                w
                for w in set(re.findall(r"[a-z0-9\-]{5,}", req_txt.lower()))
                if w not in {"shall", "contractor", "government", "provide", "ensure", "within", "required", "must"}
            ]
            term_hits = sum(1 for t in sig_terms if t in text_lower)
            if (req_id and req_id.lower() in text_lower) or (sig_terms and term_hits >= min(3, len(sig_terms))):
                addressed_ids.append(req_id)
            else:
                missing_rows.append(
                    {
                        "req_id": req_id,
                        "section": str(r.get("section") or ""),
                        "risk_level": str(r.get("risk_level") or "Medium"),
                        "source_citation": str(r.get("source_citation") or ""),
                        "requirement_text": req_txt[:160],
                    }
                )

    compliance_pct = (len(addressed_ids) / total_reqs * 100.0) if total_reqs > 0 else 100.0

    # 2. Quantified proof & CPARS citation check
    quant_matches = re.findall(r"(\d+(?:\.\d+)?%|\$\d+(?:\.\d+)?[MBK]?|\b\d+\s*(?:days?|months?|hours?|minutes?|SLAs?|applications?))", text, flags=re.IGNORECASE)
    pp_cited = 0
    if not top_pp.empty:
        for _, r in top_pp.head(3).iterrows():
            cnum = str(r.get("contract_number") or "").strip().lower()
            if cnum and cnum in text_lower:
                pp_cited += 1

    # 3. Buzzword / weak-language flags
    buzz_hits = [bw for bw in _SHIPLEY_WEAK_BUZZWORDS if bw in text_lower]

    # Weighted 0-100 Shipley Readiness Score
    score = 0.0
    score += min(45.0, compliance_pct * 0.45)
    score += min(20.0, len(quant_matches) * 4.0)
    score += min(20.0, pp_cited * 10.0) if not top_pp.empty else 15.0
    score += 15.0 if word_count >= 180 else (word_count / 180.0) * 15.0
    score -= min(15.0, len(buzz_hits) * 3.0)
    readiness = round(max(0.0, min(100.0, score)), 1)

    if readiness >= 85.0 and not any(m["risk_level"] == "High" for m in missing_rows):
        adjectival = "Outstanding"
    elif readiness >= 72.0:
        adjectival = "Good"
    elif readiness >= 58.0:
        adjectival = "Acceptable"
    elif readiness >= 42.0:
        adjectival = "Marginal"
    else:
        adjectival = "Unacceptable"

    return {
        "readiness_score": readiness,
        "adjectival_rating": adjectival,
        "word_count": word_count,
        "total_reqs": total_reqs,
        "addressed_count": len(addressed_ids),
        "compliance_pct": round(compliance_pct, 1),
        "quantified_proof_count": len(quant_matches),
        "pp_cited_count": pp_cited,
        "buzzword_hits": buzz_hits,
        "missing_requirements": missing_rows,
    }


def run_ai_red_team_review(
    section_name: str,
    opp: dict[str, Any],
    compliance_df: pd.DataFrame,
    draft_markdown: str,
    det_report: dict[str, Any],
    gemini_cfg: dict[str, str] | None = None,
) -> tuple[str | None, str | None]:
    """Run a FAR Part 15 / Shipley Red-Team evaluator critique using Gemini (workspace-isolated)."""
    cfg = gemini_cfg or get_gemini_config()
    if not cfg:
        return None, "Set GEMINI_API_KEY in Railway Variables to run deep AI Red-Team evaluator commentary."

    missing_summary = "\n".join(
        f"- [{m['req_id']}] ({m['risk_level']} risk | {m['source_citation']}): {m['requirement_text']}"
        for m in det_report.get("missing_requirements", [])[:10]
    ) or "All tracked requirements appear referenced."

    system_prompt = (
        "You are a Federal Source Selection Evaluation Board (SSEB) Chair & Shipley Red-Team Lead scoring a "
        "proposal section under FAR Part 15. Be direct, specific, and evaluator-minded. Output clean Markdown with "
        "4 concise sections: (1) Adjectival Rating & Verdict, (2) Strengths evaluators will credit, "
        "(3) Weaknesses / Deficiencies (flag fatal compliance misses), and (4) Top 3 Concrete Rewrite Moves."
    )
    user_prompt = (
        f"SECTION: {section_name}\n"
        f"SOLICITATION: {opp.get('notice_id')} — {opp.get('title')} ({opp.get('agency')})\n"
        f"SET-ASIDE: {opp.get('set_aside')} | CLEARANCE: {opp.get('clearance_required')}\n"
        f"AUTOMATED PRE-CHECK: Readiness {det_report['readiness_score']}/100 ({det_report['adjectival_rating']}), "
        f"Compliance Coverage {det_report['addressed_count']}/{det_report['total_reqs']}, "
        f"Quantified Proof Points: {det_report['quantified_proof_count']}, "
        f"Weak Buzzwords: {', '.join(det_report['buzzword_hits']) or 'None'}\n\n"
        f"UNADDRESSED REQUIREMENTS FLAGGED:\n{missing_summary}\n\n"
        f"DRAFT UNDER REVIEW:\n{draft_markdown[:5000]}"
    )

    return _call_gemini_rest(
        system_prompt=system_prompt,
        user_parts=[{"text": user_prompt}],
        api_key=cfg["api_key"],
        model=cfg["model"],
        temperature=0.2,
        max_output_tokens=1400,
        timeout=50,
    )
