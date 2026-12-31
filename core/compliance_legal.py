"""GovCon B2B Terms of Service, Non-CUI Acceptable Use, Liability Cap, Privacy, Zero-Training AI & SLA."""

from __future__ import annotations

import os
from datetime import date

CURRENT_TERMS_VERSION = "2026.02"

PROVIDER_LEGAL_NAME = os.environ.get("GHB_PROVIDER_LEGAL_NAME", "Golden Hour Bid LLC").strip() or "Golden Hour Bid LLC"
GOVERNING_STATE = os.environ.get("GHB_GOVERNING_STATE", "Delaware").strip() or "Delaware"
SUPPORT_EMAIL = os.environ.get("GHB_SUPPORT_EMAIL", "legal@goldenhourbid.com").strip() or "legal@goldenhourbid.com"

RETENTION_OPTIONS_DAYS: dict[str, int] = {
    "90 days (Strict Short-Cycle Hygiene)": 90,
    "180 days (Standard Capture Cycle)": 180,
    "365 days (Annual GovCon Audit)": 365,
    "730 days (Multi-Year Recompete Archive)": 730,
}

TRUST_SUMMARY_SECTIONS: dict[str, str] = {
    "1. Data Ownership & Multi-Tenant Sovereignty": (
        "Customer retains 100% exclusive ownership and intellectual property rights over all uploaded RFPs, "
        "PWS documents, indirect wrap rates, Basis of Estimate (BOE) pricing tables, CPARS past performance, "
        "teaming terms, and generated proposal narratives. Golden Hour Bid never claims license rights to "
        "customer bid data and enforces strict logical isolation by `workspace_id` on every database query, "
        "export, and asset file."
    ),
    "2. Zero-Training AI & Prompt Isolation Posture": (
        "Optional Gemini AI features (Proposal Enhancement, Scanned-PDF Vision OCR, Red-Team Critique, and "
        "Ask Visk Help) execute via billed/paid Google Cloud API endpoints using header authentication "
        "(`x-goog-api-key`), under which Google contractually does not train foundation models on customer prompts. "
        "Prompts are never combined across workspaces, and Ask Visk Help has zero database access. Core PDF/DOCX "
        "shredding, BOE math, and Shipley scoring run 100% deterministically offline — workspaces may opt out of "
        "external AI completely by leaving `GEMINI_API_KEY` unset."
    ),
    "3. Decision-Support & Template Disclaimer (Not Legal or Accounting Advice)": (
        "Golden Hour Bid provides software decision-support workflows and editable starting templates — including "
        "Mutual NDAs, Teaming Agreements, FAR 52.219-14 workshare checks, compliance matrices, wrap-rate BOE "
        "schedules, Contracting Officer Q&As, Capability Statements, and AI-assisted proposal drafts. Nothing in "
        "the Service constitutes legal advice, DCAA accounting certification, or a guarantee of contract award "
        "or responsiveness. Customer's Capture Lead, Pricing Manager, and Legal Counsel are solely responsible "
        "for reviewing, verifying, and approving all legal templates, pricing math, and proposal submissions."
    ),
    "4. Non-CUI, Non-Classified & Non-ITAR Acceptable Use & Automated Guardrail": (
        "The standard multi-tenant Golden Hour Bid cloud service is scoped for publicly available solicitations "
        "(SAM.gov, USASpending, GSA CALC+) and non-regulated commercial/civilian capture operations, and includes "
        "an automated pre-upload scanner that blocks documents bearing explicit CUI, FOUO, Classified, or ITAR "
        "markings. Unless Customer executes a dedicated single-tenant enclave Master Subscription Agreement (MSA), "
        "Customer agrees NOT to upload Classified information, Controlled Unclassified Information (CUI), Covered "
        "Defense Information (CDI) subject to DFARS 252.204-7012 / CMMC Level 2, or ITAR/EAR export-controlled "
        "technical data into the standard cloud service."
    ),
    "5. Subscription Billing, 7-Day Trial & Auto-Renewal (ROSCA Disclosure)": (
        "First-time paid subscriptions initiated via Stripe Checkout include a 7-day free trial ($0 due today) "
        "with a valid payment method on file. Unless canceled before the 7-day trial ends, the subscription "
        "automatically renews monthly at the selected tier rate (Capture Growth: $1,495/month for up to 5 seats; "
        "Enterprise Command: $2,995/month for up to 25 seats). Customers may cancel or manage payment methods "
        "at any time in one click via the Stripe Customer Portal inside Company Profile -> Subscription & Billing. "
        "Canceled, expired, or past-due workspaces lock operational capture tools while preserving full JSON "
        "data backup access."
    ),
    "6. Limitation of Liability & Third-Party Federal APIs": (
        f"TO THE MAXIMUM EXTENT PERMITTED BY LAW, {PROVIDER_LEGAL_NAME.upper()} SHALL NOT BE LIABLE FOR ANY "
        "INDIRECT, INCIDENTAL, SPECIAL, CONSEQUENTIAL, OR PUNITIVE DAMAGES — INCLUDING LOST PROFITS, LOST "
        "FEDERAL CONTRACT AWARDS, MISSED SOLICITATION DEADLINES, OR DISQUALIFIED PROPOSALS — ARISING FROM USE "
        "OF THE SERVICE OR THIRD-PARTY GOVERNMENT APIS (SAM.GOV, USASPENDING.GOV, GSA CALC+). TOTAL AGGREGATE "
        "LIABILITY FOR ALL CLAIMS SHALL NOT EXCEED THE SUBSCRIPTION FEES ACTUALLY PAID BY CUSTOMER TO "
        f"{PROVIDER_LEGAL_NAME.upper()} DURING THE THREE (3) MONTHS IMMEDIATELY PRECEDING THE CLAIM."
    ),
    "7. Security Controls, Integrity Digests, SLA & Right-to-Delete": (
        "Golden Hour Bid enforces fail-closed production authentication, salted PBKDF2-HMAC-SHA256 password "
        "hashing (260,000 iterations), 4-role RBAC (Admin, Capture Manager, Proposal Writer, Reviewer), "
        "brute-force throttling, server-verified `Final Ready` watermarking, SHA-256 export integrity digests, "
        "and a hash-chained workspace audit log (for internal audit verification; not a PKI digital signature). "
        "Target availability is 99.9% monthly uptime. Workspace Admins configure retention (90–730 days), "
        "download complete JSON backups anytime, and may execute an immediate self-serve permanent workspace purge."
    ),
}


def build_b2b_terms_markdown(
    *,
    provider_name: str = PROVIDER_LEGAL_NAME,
    governing_state: str = GOVERNING_STATE,
    support_email: str = SUPPORT_EMAIL,
) -> bytes:
    """Build complete B2B SaaS Terms of Service, Acceptable Use & Disclaimers document (.md)."""
    today_iso = date.today().isoformat()
    lines = [
        f"# {provider_name} — B2B Master Terms of Service, Acceptable Use & Disclaimers",
        f"**Effective Date:** `{today_iso}` | **Terms Version:** `{CURRENT_TERMS_VERSION}` | **Contact:** `{support_email}`",
        "",
        "> **Attorney-Review Notice:** Update `GHB_PROVIDER_LEGAL_NAME`, `GHB_GOVERNING_STATE`, and `GHB_SUPPORT_EMAIL` "
        "in Railway Variables to bind your exact LLC legal name and state of governing law after counsel review.",
        "",
        "---",
        "",
        "## 1. Acceptance & Commercial B2B Scope",
        f"These B2B Terms of Service (\"Terms\") govern access to the **Golden Hour Bid** software-as-a-service "
        f"platform (the \"Service\") provided by **{provider_name}** (\"Provider\") to the business entity "
        "creating or accessing a workspace (\"Customer\"). By creating a workspace, checking the acceptance box, "
        "or initiating a paid subscription, the individual accepting represents that they are authorized to bind "
        "Customer. The Service is offered strictly for commercial B2B use and not for personal/consumer use.",
        "",
        "## 2. Subscription Plans, 7-Day Auto-Billing Trial & Cancellation (ROSCA Notice)",
        "- **Self-Serve Evaluation & Paid Plans:** Provider offers a time-limited Capture Trial and paid monthly "
        "subscriptions (**Capture Growth** at **$1,495/month** for up to 5 active seats and **Enterprise Command** "
        "at **$2,995/month** for up to 25 active seats), subject to published seat limits and daily AI usage quotas.",
        "- **7-Day Free Trial & Automatic Renewal:** First-time Stripe Checkout subscriptions include a **7-day "
        "free trial ($0.00 due today)**. A valid payment method is required to start the Stripe trial. **Unless "
        "canceled prior to the end of the 7-day trial, Customer's payment method will be automatically charged "
        "the recurring monthly subscription fee on Day 8 and each monthly billing cycle thereafter.**",
        "- **Easy One-Click Cancellation:** Customer Admins may cancel renewal, update cards, or download invoices "
        "at any time via **Company Profile -> Subscription & Billing -> Manage Billing Portal** (powered by Stripe). "
        "Cancellation takes effect at the end of the current paid period; partial billing periods are non-refundable "
        "except where required by applicable law.",
        "- **Access Suspension & Data Access:** If a trial expires without upgrade or a subscription becomes "
        "`canceled`, `unpaid`, or `past_due`, operational capture and AI modules lock automatically, while "
        "Customer retains access to **Company Profile** to update payment or export a complete JSON backup.",
        "",
        "## 3. Customer Data Ownership & Zero-Training AI Guarantee",
        "- **100% Ownership:** Customer owns all right, title, and interest in all uploaded solicitations, wrap "
        "rates, BOE pricing tables, CPARS narratives, partner records, and generated drafts (\"Customer Data\").",
        "- **Multi-Tenant Isolation:** Provider maintains strict logical tenant isolation (`workspace_id`) across "
        "database queries, document exports, and uploaded assets.",
        "- **Zero Model Training:** Prompts and RFP excerpts sent to optional Gemini AI features are transmitted "
        "via API key endpoints and are **never used to train third-party or Provider foundation models**.",
        "",
        "## 4. Decision-Support & Template Disclaimer (No Legal, Accounting, or Award Guarantee)",
        "- **Not Legal or Accounting Counsel:** All compliance matrices, FAR/DFARS risk flags, FAR 52.219-14 "
        "workshare calculations, wrap-rate BOE models, Shipley Red-Team critiques, Capability Statements, Mutual "
        "NDAs (`.docx`), and Teaming Agreements (`.docx`) are automated **decision-support aids and draft templates**.",
        "- **Customer Verification Duty:** Customer is solely responsible for verifying statutory deadlines, "
        "solicitation amendments, pricing calculations, socioeconomic eligibility, and final proposal responsiveness "
        "with qualified Capture, Pricing, and Legal professionals prior to submission to any government agency.",
        "- **No Award Guarantee:** Provider makes no warranty that use of the Service will result in contract "
        "awards, favorable CPARS ratings, or protest immunity.",
        "",
        "## 5. Acceptable Use Policy — Non-CUI, Non-Classified & Non-ITAR Restriction",
        "- Customer agrees **NOT** to upload, store, or transmit through the standard multi-tenant cloud tier:",
        "  1. Classified national security information of any level;",
        "  2. Controlled Unclassified Information (CUI) or Covered Defense Information (CDI) governed by DFARS "
        "252.204-7012, NIST SP 800-171, or CMMC Level 2;",
        "  3. Export-controlled technical data subject to ITAR or EAR;",
        "  4. Protected Health Information (PHI) subject to HIPAA or personal financial/SSN data.",
        "- Customers requiring CUI/CMMC isolation must execute a dedicated single-tenant enclave MSA with Provider "
        "or use offline deterministic workflows on Customer-controlled infrastructure.",
        "",
        "## 6. Third-Party Federal Data Feeds (SAM.gov, USASpending, GSA CALC+)",
        "Live opportunity notices, expiring award records, and GSA MAS labor ceilings are retrieved from public "
        "federal government APIs (SAM.gov, USASpending.gov, GSA CALC+). Provider does not control and disclaims "
        "liability for outages, rate limits, omissions, or inaccuracies in third-party government data feeds.",
        "",
        "## 7. Disclaimer of Warranties",
        "EXCEPT AS EXPRESSLY STATED HEREIN, THE SERVICE IS PROVIDED \"AS IS\" AND \"AS AVAILABLE.\" PROVIDER "
        "DISCLAIMS ALL IMPLIED WARRANTIES, INCLUDING MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE, "
        "NON-INFRINGEMENT, AND UNINTERRUPTED OR ERROR-FREE OPERATION.",
        "",
        "## 8. Limitation of Liability",
        f"TO THE MAXIMUM EXTENT PERMITTED BY APPLICABLE LAW: (A) NEITHER {provider_name.upper()} NOR ITS OFFICERS, "
        "DIRECTORS, OR SUPPLIERS SHALL BE LIABLE FOR ANY INDIRECT, INCIDENTAL, SPECIAL, CONSEQUENTIAL, EXEMPLARY, "
        "OR PUNITIVE DAMAGES, INCLUDING LOSS OF PROFITS, LOSS OF REVENUE, LOST FEDERAL OR STATE CONTRACT AWARDS, "
        "MISSED PROPOSAL DEADLINES, OR BID DISQUALIFICATION, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGES; "
        f"AND (B) {provider_name.upper()}'S TOTAL CUMULATIVE LIABILITY FOR ALL CLAIMS ARISING OUT OF OR RELATING TO "
        "THE SERVICE OR THESE TERMS SHALL NOT EXCEED THE TOTAL SUBSCRIPTION FEES ACTUALLY PAID BY CUSTOMER TO "
        f"{provider_name.upper()} IN THE THREE (3) MONTHS IMMEDIATELY PRECEDING THE EVENT GIVING RISE TO LIABILITY.",
        "",
        "## 9. Customer Indemnification",
        f"Customer agrees to defend, indemnify, and hold harmless {provider_name} from any third-party or "
        "governmental claims, fines, or damages arising out of: (a) Customer's upload of prohibited Classified, "
        "CUI, ITAR, or third-party proprietary data; (b) Customer's final submitted proposals, pricing, or "
        "executed NDAs/Teaming Agreements; or (c) Customer's violation of applicable procurement law.",
        "",
        "## 10. Data Retention, Portability & Right-to-Delete",
        "Customer Admins control their retention window (90–730 days), may download a full workspace JSON backup "
        "at any time, and may trigger immediate permanent data deletion in **Company Profile -> GovCon Trust Center**.",
        "",
        "## 11. Governing Law & Dispute Resolution",
        f"These Terms are governed by the laws of the State of **{governing_state}**, without regard to conflict-"
        "of-law principles. Any dispute not resolved informally within thirty (30) days shall be brought exclusively "
        f"in the state or federal courts located in **{governing_state}**.",
        "",
        "---",
        f"*{provider_name} · Golden Hour Bid · Terms Version {CURRENT_TERMS_VERSION}*",
    ]
    return "\n".join(lines).encode("utf-8")


def build_trust_and_dpa_markdown(workspace_id: str, company_name: str, retention_days: int) -> bytes:
    """Export a clean GovCon Security, Privacy, Zero-Training AI, SLA & B2B Terms Brief (.md) for client procurement."""
    lines = [
        "# Golden Hour Bid — GovCon Trust, Privacy, B2B Terms & DPA Brief",
        f"**Provider:** {PROVIDER_LEGAL_NAME} | **Prepared for:** {company_name} (`workspace_id: {workspace_id}`)  ",
        f"**Terms Version:** `{CURRENT_TERMS_VERSION}` | **Configured Retention:** `{retention_days} days` | **Date:** `{date.today().isoformat()}`",
        "",
        "---",
        "",
    ]
    for title, body in TRUST_SUMMARY_SECTIONS.items():
        lines.extend([f"## {title}", body, ""])

    lines.extend(
        [
            "---",
            "*Note: This brief summarizes operational security, non-CUI acceptable use, liability limitations, and data "
            "handling controls built into Golden Hour Bid. Enterprise customers requiring custom Flow-Down Clauses or "
            f"dedicated CMMC Level 2 / FedRAMP enclave deployment may contact {SUPPORT_EMAIL} for a countersigned MSA.*",
        ]
    )
    return "\n".join(lines).encode("utf-8")
