"""GovCon Terms of Service, Privacy, Zero-Training AI Guarantee, SLA, and Data Retention documentation."""

from __future__ import annotations

from datetime import date

CURRENT_TERMS_VERSION = "2026.01"

RETENTION_OPTIONS_DAYS: dict[str, int] = {
    "90 days (Strict CUI/Short Cycle)": 90,
    "180 days (Standard Capture Cycle)": 180,
    "365 days (Annual GovCon Audit)": 365,
    "730 days (Multi-Year Recompete Archive)": 730,
}

TRUST_SUMMARY_SECTIONS: dict[str, str] = {
    "Data Ownership & Sovereignty": (
        "Customer retains 100% exclusive ownership and intellectual property rights over all uploaded RFPs, "
        "PWS documents, indirect wrap rates, Basis of Estimate (BOE) pricing tables, CPARS past performance, "
        "teaming terms, and generated proposal narratives. Golden Hour Bid never claims license rights to "
        "customer bid data and enforces hard logical isolation by `workspace_id` on every database query, "
        "export, and asset file."
    ),
    "Zero-Training AI & Prompt Isolation Guarantee": (
        "Optional Gemini AI features (Proposal Enhancement, Scanned-PDF Vision OCR, Red-Team Critique, and "
        "Ask Visk Help) execute exclusively via paid/API key endpoints using header authentication (`x-goog-api-key`). "
        "Customer prompts and uploaded documents are NEVER used to train foundation models and NEVER combine data "
        "across workspaces. Ask Visk Help has zero database access. Workspaces may opt out of AI completely by "
        "leaving `GEMINI_API_KEY` unset or using deterministic offline workflows."
    ),
    "Security Controls & Deterministic Audit Trail": (
        "Golden Hour Bid enforces fail-closed production authentication, salted PBKDF2-HMAC-SHA256 user password "
        "hashing (260,000 iterations), Role-Based Access Control (Admin, Capture Manager, Proposal Writer, Reviewer), "
        "brute-force login throttling, server-verified `Final Ready` document watermarking, SHA-256 export digests, "
        "and a tamper-evident SHA-256 hash-chained audit log per workspace."
    ),
    "Service Level Agreement (SLA) & Continuity": (
        "Target platform availability is 99.9% monthly uptime on persistent volume storage (SQLite WAL) or managed "
        "PostgreSQL for Enterprise Command tiers. Customers may export a complete, portable, workspace-isolated JSON "
        "backup at any time with zero lock-in."
    ),
    "Data Retention & Self-Serve Deletion": (
        "Workspace Administrators configure their retention horizon (90–730 days) directly in Company Profile and "
        "may execute an immediate, self-serve full workspace data purge (removing all opportunities, pricing, "
        "compliance matrices, partners, CPARS citations, drafts, and uploaded avatar assets) while preserving a "
        "cryptographic deletion certificate in the audit log."
    ),
}


def build_trust_and_dpa_markdown(workspace_id: str, company_name: str, retention_days: int) -> bytes:
    """Export a clean GovCon Security, Privacy, Zero-Training AI & SLA Trust Brief (.md) for client procurement."""
    lines = [
        "# Golden Hour Bid — GovCon Trust, Privacy, SLA & Data Retention Brief",
        f"**Prepared for:** {company_name} (`workspace_id: {workspace_id}`)  ",
        f"**Terms Version:** `{CURRENT_TERMS_VERSION}` | **Configured Retention:** `{retention_days} days` | **Date:** `{date.today().isoformat()}`",
        "",
        "---",
        "",
    ]
    for idx, (title, body) in enumerate(TRUST_SUMMARY_SECTIONS.items(), 1):
        lines.extend([f"## {idx}. {title}", body, ""])

    lines.extend(
        [
            "---",
            "*Note: This brief summarizes operational security and data handling controls built into Golden Hour Bid. "
            "Enterprise customers requiring custom Flow-Down Clauses, BAA, or CMMC Level 2 / FedRAMP enclave deployment "
            "may request a countersigned Master Subscription Agreement (MSA).*",
        ]
    )
    return "\n".join(lines).encode("utf-8")
