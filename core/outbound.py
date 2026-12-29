"""Founder-only GovCon Outbound CRM, SAM.gov Entity Enricher, Daily Queue, and 1-Click Email/LinkedIn Engine."""

from __future__ import annotations

import csv
import os
from datetime import date, timedelta
from email.message import EmailMessage
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pandas as pd
import requests

from core import alerts, db

PROSPECTS_CSV_PATH = Path(__file__).resolve().parent.parent / "marketing" / "govcon_prospects_100.csv"
SAM_ENTITY_API_URL = "https://api.sam.gov/entity-information/v3/entities"

OUTREACH_STATUSES = [
    "Not Contacted",
    "LI Invite Sent",
    "DM Sent",
    "Email 1 Sent",
    "Follow-Up Sent",
    "Replied",
    "Demo Booked",
    "Customer",
    "Do Not Contact",
]

CLOSED_STATUSES = {"Replied", "Demo Booked", "Customer", "Do Not Contact"}

REPLY_BANK: dict[str, str] = {
    "\"Send me more info\"": (
        "Happy to! Here’s our 1-page overview + live Read-Only Demo Sandbox (no login needed): {app_url}\n\n"
        "If you have a public RFI or RFP on your desk in NAICS {naics}, send me the solicitation number "
        "and I’ll send back a free shredded [Page N] compliance matrix + FAR risk flags today."
    ),
    "\"We already use GovWin / Bloomberg Gov\"": (
        "Totally makes sense — keep it if your team loves it for early intel. GovWin stops at discovery, "
        "whereas Golden Hour Bid handles everything after: GSA CALC+ wrap-rate BOE math, deterministic [Page N] "
        "RFP shredding, FAR 52.219-14 50% teaming docs (.docx NDAs/TAs), and Shipley Red-Team grading.\n\n"
        "Happy to show a 5-min side-by-side on a live {naics} bid this week — Tue or Thu morning work?"
    ),
    "\"What's the pricing?\"": (
        "Super straightforward with zero multi-year lock-in:\n"
        "• 7-Day Capture Trial: $0 (up to 3 seats, instant isolated workspace)\n"
        "• Capture Growth: $1,495/mo (up to 5 seats, 7-day Stripe free trial)\n"
        "• Enterprise Command: $2,995/mo (up to 25 seats, multi-team RBAC)\n\n"
        "You can test it live here: {app_url}"
    ),
    "\"Is our RFP data safe / does AI train on it?\"": (
        "Great question — zero model training, strict per-workspace isolation, PII/CUI redaction before any AI call, "
        "explicit Non-CUI guardrails, and deterministic offline RFP shredding if you prefer zero external AI calls.\n\n"
        "You can also download our GovCon Trust & DPA Summary directly inside the workspace: {app_url}"
    ),
    "\"Sure, let's chat\"": (
        "Awesome — looking forward to it! Does tomorrow at 10:30 AM ET or 2:00 PM ET work for a quick 10-minute walkthrough? "
        "If you want to send over a live public solicitation number in NAICS {naics}, I’ll run it live on the call."
    ),
}


def get_daily_email_cap() -> int:
    try:
        return max(1, int(os.environ.get("GHB_DAILY_EMAIL_CAP", "25")))
    except ValueError:
        return 25


def init_outbound_table() -> None:
    """Create the founder-only persistent outbound CRM table if it does not exist."""
    conn = db.get_connection()
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS founder_prospects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            rank INTEGER NOT NULL DEFAULT 999,
            company_name TEXT NOT NULL,
            uei TEXT UNIQUE NOT NULL,
            award_count INTEGER NOT NULL DEFAULT 0,
            total_award_usd REAL NOT NULL DEFAULT 0,
            largest_award_usd REAL NOT NULL DEFAULT 0,
            top_agency TEXT NOT NULL DEFAULT '',
            top_sub_agency TEXT NOT NULL DEFAULT '',
            primary_naics TEXT NOT NULL DEFAULT '',
            next_expiration TEXT NOT NULL DEFAULT '',
            location TEXT NOT NULL DEFAULT '',
            sample_award_id TEXT NOT NULL DEFAULT '',
            sample_scope TEXT NOT NULL DEFAULT '',
            linkedin_dm_search_url TEXT NOT NULL DEFAULT '',
            sam_entity_url TEXT NOT NULL DEFAULT '',
            recommended_outreach_hook TEXT NOT NULL DEFAULT '',
            outreach_status TEXT NOT NULL DEFAULT 'Not Contacted',
            contact_name TEXT NOT NULL DEFAULT '',
            contact_title TEXT NOT NULL DEFAULT '',
            contact_email TEXT NOT NULL DEFAULT '',
            contact_phone TEXT NOT NULL DEFAULT '',
            company_website TEXT NOT NULL DEFAULT '',
            certifications TEXT NOT NULL DEFAULT '',
            last_touch_date TEXT NOT NULL DEFAULT '',
            next_followup_date TEXT NOT NULL DEFAULT '',
            touch_count INTEGER NOT NULL DEFAULT 0,
            notes TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    conn.commit()
    conn.close()


def import_prospects_from_csv(csv_path: Path | None = None) -> int:
    """Import or refresh prospects from marketing/govcon_prospects_100.csv without overwriting CRM progress."""
    init_outbound_table()
    target = csv_path or PROSPECTS_CSV_PATH
    if not target.is_file():
        return 0

    conn = db.get_connection()
    imported = 0
    with target.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            uei = str(row.get("uei") or "").strip()
            name = str(row.get("company_name") or "").strip()
            if not uei or not name:
                continue
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO founder_prospects (
                    rank, company_name, uei, award_count, total_award_usd, largest_award_usd,
                    top_agency, top_sub_agency, primary_naics, next_expiration, location,
                    sample_award_id, sample_scope, linkedin_dm_search_url, sam_entity_url,
                    recommended_outreach_hook, outreach_status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(float(row.get("rank") or 999)),
                    name,
                    uei,
                    int(float(row.get("award_count") or 0)),
                    float(row.get("total_award_usd") or 0.0),
                    float(row.get("largest_award_usd") or 0.0),
                    str(row.get("top_agency") or ""),
                    str(row.get("top_sub_agency") or ""),
                    str(row.get("primary_naics") or ""),
                    str(row.get("next_expiration") or ""),
                    str(row.get("location") or ""),
                    str(row.get("sample_award_id") or ""),
                    str(row.get("sample_scope") or ""),
                    str(row.get("linkedin_dm_search_url") or ""),
                    str(row.get("sam_entity_url") or ""),
                    str(row.get("recommended_outreach_hook") or ""),
                    str(row.get("outreach_status") or "Not Contacted"),
                ),
            )
            if cur.rowcount > 0:
                imported += 1
    conn.commit()
    conn.close()
    return imported


def load_prospects_df(auto_seed: bool = True) -> pd.DataFrame:
    """Load all founder outbound prospects ordered by rank."""
    init_outbound_table()
    conn = db.get_connection()
    count = conn.execute("SELECT COUNT(*) FROM founder_prospects").fetchone()[0]
    conn.close()
    if count == 0 and auto_seed:
        import_prospects_from_csv()

    conn = db.get_connection()
    df = pd.read_sql_query(
        "SELECT * FROM founder_prospects ORDER BY rank ASC, total_award_usd DESC",
        conn,
    )
    conn.close()
    return df


def get_outbound_metrics(df: pd.DataFrame) -> dict[str, int]:
    """Compute daily cadence and funnel metrics for the Founder Outbound Console."""
    today_iso = date.today().isoformat()
    if df.empty:
        return {
            "total": 0,
            "not_contacted": 0,
            "in_sequence": 0,
            "due_followups": 0,
            "replied_or_booked": 0,
            "touched_today": 0,
            "emails_enriched": 0,
        }
    not_contacted = int((df["outreach_status"] == "Not Contacted").sum())
    in_seq = int(df["outreach_status"].isin(["LI Invite Sent", "DM Sent", "Email 1 Sent", "Follow-Up Sent"]).sum())
    replied = int(df["outreach_status"].isin(["Replied", "Demo Booked", "Customer"]).sum())
    due = int(
        (
            (df["next_followup_date"].fillna("") != "")
            & (df["next_followup_date"].fillna("") <= today_iso)
            & (~df["outreach_status"].isin(CLOSED_STATUSES))
        ).sum()
    )
    touched_today = int((df["last_touch_date"].fillna("") == today_iso).sum())
    enriched = int((df["contact_email"].fillna("").str.contains("@")).sum())
    return {
        "total": len(df),
        "not_contacted": not_contacted,
        "in_sequence": in_seq,
        "due_followups": due,
        "replied_or_booked": replied,
        "touched_today": touched_today,
        "emails_enriched": enriched,
    }


def get_daily_queue(df: pd.DataFrame, daily_limit: int = 12) -> pd.DataFrame:
    """Return Today's prioritized queue: due follow-ups first, then highest-ranked untouched primes."""
    if df.empty:
        return df
    today_iso = date.today().isoformat()
    due_mask = (
        (df["next_followup_date"].fillna("") != "")
        & (df["next_followup_date"].fillna("") <= today_iso)
        & (~df["outreach_status"].isin(CLOSED_STATUSES))
    )
    due_df = df[due_mask].copy()
    due_df["queue_reason"] = "Follow-Up Due"

    remaining_slots = max(0, daily_limit - len(due_df))
    fresh_df = df[df["outreach_status"] == "Not Contacted"].head(remaining_slots).copy()
    fresh_df["queue_reason"] = "New Prime"

    combined = pd.concat([due_df, fresh_df], ignore_index=True)
    return combined


def update_prospect_record(
    prospect_id: int,
    *,
    outreach_status: str | None = None,
    contact_name: str | None = None,
    contact_title: str | None = None,
    contact_email: str | None = None,
    contact_phone: str | None = None,
    company_website: str | None = None,
    certifications: str | None = None,
    notes: str | None = None,
    log_touch: bool = False,
    followup_days: int | None = None,
) -> None:
    """Update prospect CRM details and optionally stamp today's touch + next follow-up date."""
    init_outbound_table()
    conn = db.get_connection()
    row = conn.execute("SELECT * FROM founder_prospects WHERE id = ?", (prospect_id,)).fetchone()
    if not row:
        conn.close()
        return

    today = date.today()
    new_status = outreach_status if outreach_status is not None else row["outreach_status"]
    last_touch = today.isoformat() if log_touch else row["last_touch_date"]
    touch_count = int(row["touch_count"]) + (1 if log_touch else 0)

    if new_status in CLOSED_STATUSES:
        next_fu = ""
    elif followup_days is not None:
        next_fu = (today + timedelta(days=max(1, followup_days))).isoformat()
    else:
        next_fu = row["next_followup_date"]

    conn.execute(
        """
        UPDATE founder_prospects SET
            outreach_status = ?,
            contact_name = ?,
            contact_title = ?,
            contact_email = ?,
            contact_phone = ?,
            company_website = ?,
            certifications = ?,
            notes = ?,
            last_touch_date = ?,
            next_followup_date = ?,
            touch_count = ?,
            updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (
            new_status,
            contact_name if contact_name is not None else row["contact_name"],
            contact_title if contact_title is not None else row["contact_title"],
            contact_email if contact_email is not None else row["contact_email"],
            contact_phone if contact_phone is not None else row["contact_phone"],
            company_website if company_website is not None else row["company_website"],
            certifications if certifications is not None else row["certifications"],
            notes if notes is not None else row["notes"],
            last_touch,
            next_fu,
            touch_count,
            prospect_id,
        ),
    )
    conn.commit()
    conn.close()


def parse_sam_entity_payload(payload: dict[str, Any]) -> dict[str, str]:
    """Extract official POC, website, and socioeconomic certifications from SAM.gov Entity v3 JSON."""
    entities = payload.get("entityData") or []
    if not entities:
        return {}
    ent = entities[0]
    core = ent.get("coreData") or {}
    ent_info = core.get("entityInformation") or {}
    website = str(ent_info.get("entityURL") or "").strip()

    pocs = ent.get("pointsOfContact") or {}
    poc_obj = pocs.get("governmentBusinessPOC") or pocs.get("electronicBusinessPOC") or {}
    first = str(poc_obj.get("firstName") or "").strip()
    last = str(poc_obj.get("lastName") or "").strip()
    full_name = f"{first} {last}".strip()
    title = str(poc_obj.get("title") or "").strip()
    email = str(poc_obj.get("email") or "").strip()
    phone = str(poc_obj.get("usPhone") or poc_obj.get("nonUSPhone") or "").strip()

    # Extract SBA / socioeconomic badges if present
    assertions = ent.get("assertions") or {}
    sba_list = (assertions.get("goodsAndServices") or {}).get("businessTypeList") or []
    biz_types = (core.get("businessTypes") or {}).get("sbaBusinessTypeList") or []
    certs: list[str] = []
    for item in biz_types:
        desc = str(item.get("sbaBusinessTypeDesc") or "").strip()
        if desc and desc not in certs:
            certs.append(desc)
    if not certs and isinstance(sba_list, list):
        for item in sba_list[:3]:
            if isinstance(item, dict) and item.get("businessTypeDesc"):
                certs.append(str(item["businessTypeDesc"]))

    return {
        "contact_name": full_name,
        "contact_title": title,
        "contact_email": email,
        "contact_phone": phone,
        "company_website": website,
        "certifications": ", ".join(certs[:4]),
    }


def enrich_prospect_from_sam(prospect_id: int, uei: str, api_key: str) -> tuple[bool, str]:
    """Query SAM.gov Entity Management v3 API for a single UEI and save official POC & website."""
    key = (api_key or os.environ.get("SAM_API_KEY", "")).strip()
    if not key:
        return False, "Set SAM_API_KEY in Railway Variables or Company Profile to auto-enrich official SAM.gov POCs."

    try:
        resp = requests.get(
            SAM_ENTITY_API_URL,
            params={"ueiSAM": uei.strip(), "api_key": key},
            timeout=15,
        )
        if resp.status_code in {401, 403}:
            return False, "SAM.gov rejected the API key (HTTP 401/403). Verify SAM_API_KEY."
        resp.raise_for_status()
        parsed = parse_sam_entity_payload(resp.json())
    except requests.RequestException as exc:
        return False, f"SAM.gov lookup failed: {exc}"

    if not parsed or not any(parsed.values()):
        return False, f"No public Entity Management details returned for UEI {uei}."

    update_prospect_record(
        prospect_id,
        contact_name=parsed.get("contact_name") or None,
        contact_title=parsed.get("contact_title") or None,
        contact_email=parsed.get("contact_email") or None,
        contact_phone=parsed.get("contact_phone") or None,
        company_website=parsed.get("company_website") or None,
        certifications=parsed.get("certifications") or None,
    )
    found_parts = [k for k in ("contact_name", "contact_email", "company_website") if parsed.get(k)]
    return True, f"Enriched {', '.join(found_parts) or 'entity metadata'} from SAM.gov."


def enrich_batch_from_sam(df: pd.DataFrame, api_key: str, limit: int = 10) -> tuple[int, int, str]:
    """Enrich up to `limit` un-enriched prospects from SAM.gov Entity API."""
    key = (api_key or os.environ.get("SAM_API_KEY", "")).strip()
    if not key:
        return 0, 0, "SAM_API_KEY is required for batch enrichment."

    needs = df[(df["contact_name"].fillna("") == "") & (df["company_website"].fillna("") == "")].head(limit)
    if needs.empty:
        return 0, 0, "Top prospects are already enriched."

    ok_count = 0
    fail_count = 0
    last_err = ""
    for _, row in needs.iterrows():
        ok, msg = enrich_prospect_from_sam(int(row["id"]), str(row["uei"]), key)
        if ok:
            ok_count += 1
        else:
            fail_count += 1
            last_err = msg
            if "401/403" in msg:
                break
    summary = f"Enriched {ok_count} prime(s) from SAM.gov" + (f" ({fail_count} skipped: {last_err})" if fail_count else ".")
    return ok_count, fail_count, summary


def _short_agency(agency: str) -> str:
    return (
        str(agency or "federal agencies")
        .replace("Department of ", "")
        .replace("General Services Administration", "GSA")
        .strip()
    )


def _first_name(contact_name: str) -> str:
    parts = [p for p in str(contact_name or "").strip().split() if p]
    return parts[0].title() if parts else "there"


def generate_prospect_messages(
    prospect: dict[str, Any],
    *,
    sender_name: str = "Josh Visga",
    app_url: str = "",
) -> dict[str, Any]:
    """Generate zero-typing, personalized LinkedIn & email copy + mailto + .eml draft for a prospect."""
    company = str(prospect.get("company_name") or "your team").strip()
    short_co = company.replace(", LLC.", "").replace(", LLC", "").replace(" LLC.", "").replace(" LLC", "").replace(", Inc.", "").replace(" Inc.", "").strip()
    first = _first_name(str(prospect.get("contact_name") or ""))
    agency_short = _short_agency(str(prospect.get("top_agency") or "federal agencies"))
    naics = str(prospect.get("primary_naics") or "541512").strip()
    amt_m = float(prospect.get("total_award_usd") or 0.0) / 1e6
    exp = str(prospect.get("next_expiration") or "").strip()
    url_display = (app_url or os.environ.get("GHB_PUBLIC_URL", "").strip() or "https://goldenhourbid.com").rstrip("/")

    # LinkedIn invite note MUST stay <= 250 chars and contain ZERO URLs
    li_invite = (
        f"Hi {first} — saw {short_co}'s work with {agency_short} in NAICS {naics}. "
        f"Built Golden Hour Bid to cut RFP shredding, FAR 52.219-14 teaming docs & Red-Team prep from days to minutes. Happy to connect!"
    )
    if len(li_invite) > 248:
        li_invite = (
            f"Hi {first} — saw {short_co}'s federal work in NAICS {naics}. "
            "Built Golden Hour Bid to cut RFP shredding, FAR 52.219-14 teaming & Red-Team prep from days to minutes. Happy to connect!"
        )[:248]

    hook = str(prospect.get("recommended_outreach_hook") or "").strip()
    if not hook:
        hook = (
            f"Saw {short_co}'s ${amt_m:.1f}M track record with {agency_short} in NAICS {naics}. "
            "We built Golden Hour Bid to cut RFP shredding, FAR 52.219-14 teaming docs, and Shipley Red-Team prep from days to minutes — "
            f"happy to send a free shredded compliance matrix on an active {naics} bid?"
        )
    li_dm = f"Thanks for connecting, {first}!\n\n{hook}"

    exp_clause = f" (next recompete window {exp})" if exp else ""
    email_1_subject = f"Free shredded compliance matrix for {short_co} (NAICS {naics})"
    email_1_body = (
        f"Hi {first},\n\n"
        f"Saw {short_co}'s ${amt_m:.1f}M federal track record with {agency_short} in NAICS {naics}{exp_clause}.\n\n"
        "Most small & mid-tier primes I speak with are paying $45k–$95k/yr across disconnected legacy databases and spreadsheets—"
        "and still spending days manually shredding Section C/L/M matrices, modeling Fringe/Overhead/G&A wrap rates, and drafting NDAs/Teaming Agreements.\n\n"
        "We built Golden Hour Bid to put the entire capture-to-proposal workflow into one sovereign workspace:\n"
        "- Live SAM.gov & USASpending radar with 48h/24h .ics deadline alerts\n"
        "- Deterministic RFP Shredder (exact [Page N] & clause citations + Vision OCR for scanned PDFs)\n"
        "- GSA CALC+ benchmarks & indirect wrap-rate BOE math\n"
        "- FAR 52.219-14 50% workshare hub with 1-click .docx Mutual NDAs & Teaming Agreements\n"
        "- Shipley Red-Team & Section M grader (Zero-Training AI guarantee + Non-CUI guardrails)\n\n"
        f"If you have a live public RFI or RFP in NAICS {naics}, reply with the solicitation number and I'll send back a free shredded compliance matrix today—or test an isolated 7-day workspace here: {url_display}\n\n"
        f"Best,\n{sender_name}\nFounder, Golden Hour Bid | {url_display}\n\n"
        "—\nIf this isn't relevant to your capture team right now, just reply 'no thanks' and I won't follow up."
    )

    email_2_subject = f"Re: {email_1_subject}"
    email_2_body = (
        f"Hi {first},\n\n"
        f"Quick bump in case this got buried—happy to run a 5-minute live shred on any public {naics} solicitation on your desk "
        f"(or you can explore the no-login Read-Only Demo Sandbox anytime at {url_display}).\n\n"
        f"Worth a quick look before your next bid deadline?\n\n"
        f"Best,\n{sender_name}\nGolden Hour Bid\n\n"
        "—\nReply 'no thanks' anytime to opt out."
    )

    to_email = str(prospect.get("contact_email") or "").strip()
    mailto_url = (
        f"mailto:{quote(to_email)}?subject={quote(email_1_subject)}&body={quote(email_1_body)}"
        if to_email
        else f"mailto:?subject={quote(email_1_subject)}&body={quote(email_1_body)}"
    )

    return {
        "linkedin_invite": li_invite,
        "linkedin_invite_len": len(li_invite),
        "linkedin_dm": li_dm,
        "email_1_subject": email_1_subject,
        "email_1_body": email_1_body,
        "email_2_subject": email_2_subject,
        "email_2_body": email_2_body,
        "mailto_url": mailto_url,
        "eml_1_bytes": build_prospect_eml_bytes(to_email, email_1_subject, email_1_body),
        "eml_2_bytes": build_prospect_eml_bytes(to_email, email_2_subject, email_2_body),
    }


def build_prospect_eml_bytes(
    to_email: str,
    subject: str,
    body_text: str,
    from_email: str | None = None,
) -> bytes:
    """Create a downloadable RFC 5322 .eml draft ready to open in Apple Mail / Outlook / Thunderbird."""
    sender = (from_email or os.environ.get("SMTP_FROM") or os.environ.get("GHB_OWNER_EMAIL") or "founder@goldenhourbid.com").strip()
    msg = EmailMessage()
    msg["Subject"] = subject.strip()
    msg["From"] = sender
    msg["To"] = to_email.strip() or "recipient@example.com"
    msg["X-Unsent"] = "1"
    msg.set_content(body_text)
    return msg.as_bytes()


def send_prospect_email_smtp(
    prospect_id: int,
    *,
    to_email: str,
    subject: str,
    body_text: str,
    next_status: str = "Email 1 Sent",
    followup_days: int = 3,
) -> tuple[bool, str]:
    """Send a personalized prospect email via SMTP with Do-Not-Contact & daily cap guardrails."""
    init_outbound_table()
    conn = db.get_connection()
    row = conn.execute("SELECT outreach_status FROM founder_prospects WHERE id = ?", (prospect_id,)).fetchone()
    today_iso = date.today().isoformat()
    sent_today = conn.execute(
        "SELECT COUNT(*) FROM founder_prospects WHERE last_touch_date = ? AND outreach_status IN ('Email 1 Sent', 'Follow-Up Sent')",
        (today_iso,),
    ).fetchone()[0]
    conn.close()

    if not row:
        return False, "Prospect not found."
    if row["outreach_status"] == "Do Not Contact":
        return False, "Blocked: prospect is marked Do Not Contact."
    cap = get_daily_email_cap()
    if sent_today >= cap:
        return False, f"Daily SMTP send cap ({cap}/day) reached to protect domain deliverability. Try again tomorrow."

    ok, msg = alerts.send_transactional_email(to_email.strip(), subject, body_text)
    if not ok:
        return False, msg

    update_prospect_record(
        prospect_id,
        contact_email=to_email.strip(),
        outreach_status=next_status,
        log_touch=True,
        followup_days=followup_days,
    )
    return True, f"Email sent to {to_email.strip()} and logged as '{next_status}' (follow-up set +{followup_days}d)."
