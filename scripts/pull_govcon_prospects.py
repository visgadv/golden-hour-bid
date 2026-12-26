#!/usr/bin/env python3
"""Pull active small-business federal GovCon primes from the public USASpending.gov API.

Generates a clean, deduplicated CSV ready for Excel/Google Sheets & LinkedIn/email outreach,
complete with UEI, award totals, top agency, set-aside status, expiration window, and
1-click LinkedIn decision-maker search URLs.

Usage:
    python scripts/pull_govcon_prospects.py --limit 100 --out marketing/govcon_prospects_100.csv
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

import requests

USASPENDING_URL = "https://api.usaspending.gov/api/v2/search/spending_by_award/"

DEFAULT_NAICS = ["541512", "541519", "541511", "541330", "541611"]
SMALL_BIZ_SET_ASIDES = [
    "SBA",      # Total Small Business
    "8A",       # 8(a) Competed
    "8AN",      # 8(a) Sole Source
    "SDVOSBC",  # Service-Disabled Veteran-Owned Small Business
    "WOSB",     # Women-Owned Small Business
    "EDWOSB",   # Economically Disadvantaged WOSB
    "HZC",      # HUBZone Set-Aside
    "HZS",      # HUBZone Sole Source
]


def _norm_company(name: str) -> str:
    cleaned = re.sub(r"[^a-z0-9 ]+", " ", (name or "").lower())
    cleaned = re.sub(r"\b(inc|llc|corp|corporation|ltd|co|company|lp|llp|pllc)\b", "", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _linkedin_dm_search_url(company_name: str) -> str:
    q = f'"{company_name.strip()}" (CEO OR President OR Capture OR "Business Development" OR Proposal)'
    return f"https://www.linkedin.com/search/results/people/?keywords={quote_plus(q)}"


def _sam_entity_search_url(uei: str, company_name: str) -> str:
    term = uei.strip() or company_name.strip()
    return f"https://sam.gov/search/?index=ei&page=1&sort=-relevance&sfm%5Bstatus%5D%5Bis_active%5D=true&sfm%5BsimpleSearch%5D%5BkeywordRadio%5D=ALL&sfm%5BsimpleSearch%5D%5BkeywordTags%5D%5B0%5D%5Bvalue%5D={quote_plus(term)}"


def _format_company_name(name: str) -> str:
    raw = (name or "").strip()
    if not raw:
        return ""
    titled = raw.title() if raw.isupper() else raw
    for pat, repl in [
        (r"\bL\.?l\.?c\.?\b", "LLC"),
        (r"\bL\.?l\.?p\.?\b", "LLP"),
        (r"\bInc\.?\b", "Inc."),
        (r"\bCorp\.?\b", "Corp."),
        (r"\bIt\b", "IT"),
        (r"\bUs\b", "US"),
        (r"\bUsa\b", "USA"),
    ]:
        titled = re.sub(pat, repl, titled, flags=re.IGNORECASE)
    return re.sub(r"\.\.+", ".", titled).strip()


def _build_outreach_hook(rec: dict[str, Any]) -> str:
    agency = rec["top_agency"] or "federal"
    naics = rec["primary_naics"] or "IT/services"
    amt_m = rec["total_award_usd"] / 1_000_000.0
    exp_note = f" (recompete window {rec['next_expiration']})" if rec.get("next_expiration") else ""
    return (
        f"Saw {rec['company_name']}'s ${amt_m:.1f}M track record with {agency} in NAICS {naics}{exp_note}. "
        f"We built Golden Hour Bid to cut RFP shredding, FAR 52.219-14 teaming docs, and Shipley Red-Team prep "
        f"from days to minutes — happy to send a free shredded compliance matrix on an active {naics} bid?"
    )


def fetch_prospects(
    naics_codes: list[str],
    *,
    target_count: int = 100,
    min_award: float = 250_000.0,
    max_award: float = 25_000_000.0,
    lookback_days: int = 730,
) -> list[dict[str, Any]]:
    """Query USASpending.gov across small-business set-aside contracts per NAICS and aggregate unique primes."""
    today = date.today()
    start_date = (today - timedelta(days=lookback_days)).isoformat()
    end_date = today.isoformat()

    fields = [
        "Award ID",
        "Recipient Name",
        "Recipient UEI",
        "Award Amount",
        "Awarding Agency",
        "Awarding Sub Agency",
        "Start Date",
        "End Date",
        "Place of Performance City Code",
        "Place of Performance State Code",
        "Description",
    ]

    by_key: dict[str, dict[str, Any]] = {}
    session = requests.Session()
    session.headers.update({"User-Agent": "GoldenHourBid-Prospecting/1.0"})

    per_naics_goal = max(10, (target_count // max(1, len(naics_codes))) + 8)
    for naics_code in naics_codes:
        added_this_naics = 0
        for page in range(1, 4):
            if added_this_naics >= per_naics_goal:
                break
            payload = {
                "fields": fields,
                "filters": {
                    "award_type_codes": ["A", "B", "C", "D"],
                    "naics_codes": [naics_code],
                    "set_aside_type_codes": SMALL_BIZ_SET_ASIDES,
                    "award_amounts": [{"lower_bound": min_award, "upper_bound": max_award}],
                    "time_period": [{"start_date": start_date, "end_date": end_date}],
                },
                "limit": 100,
                "page": page,
                "sort": "Award Amount",
                "order": "desc",
            }
            resp = session.post(USASPENDING_URL, json=payload, timeout=25)
            resp.raise_for_status()
            data = resp.json()
            results = data.get("results") or []
            if not results:
                break

            for row in results:
                raw_name = str(row.get("Recipient Name") or "").strip()
                uei = str(row.get("Recipient UEI") or "").strip()
                if not raw_name:
                    continue
                key = uei or _norm_company(raw_name)
                if not key:
                    continue

                try:
                    amt = float(row.get("Award Amount") or 0.0)
                except (TypeError, ValueError):
                    amt = 0.0
                agency = str(row.get("Awarding Agency") or "").strip()
                sub_agency = str(row.get("Awarding Sub Agency") or "").strip()
                award_id = str(row.get("Award ID") or "").strip()
                end_dt = str(row.get("End Date") or "")[:10]
                city = str(row.get("Place of Performance City Code") or "").strip()
                state = str(row.get("Place of Performance State Code") or "").strip()
                desc = re.sub(r"\s+", " ", str(row.get("Description") or "")).strip()[:140]

                if key not in by_key:
                    by_key[key] = {
                        "company_name": _format_company_name(raw_name),
                        "uei": uei,
                        "total_award_usd": amt,
                        "award_count": 1,
                        "largest_award_usd": amt,
                        "top_agency": agency,
                        "top_sub_agency": sub_agency,
                        "primary_naics": naics_code,
                        "sample_award_id": award_id,
                        "next_expiration": end_dt,
                        "location": f"{city.title()}, {state}" if city and state else (state or ""),
                        "sample_scope": desc,
                        "agencies_seen": {agency} if agency else set(),
                    }
                    added_this_naics += 1
                else:
                    rec = by_key[key]
                    rec["total_award_usd"] += amt
                    rec["award_count"] += 1
                    if agency:
                        rec["agencies_seen"].add(agency)
                    if amt > rec["largest_award_usd"]:
                        rec["largest_award_usd"] = amt
                        rec["top_agency"] = agency or rec["top_agency"]
                        rec["top_sub_agency"] = sub_agency or rec["top_sub_agency"]
                        rec["primary_naics"] = naics_code
                        rec["sample_award_id"] = award_id or rec["sample_award_id"]
                        rec["sample_scope"] = desc or rec["sample_scope"]
                    if end_dt and (not rec["next_expiration"] or end_dt > rec["next_expiration"]):
                        rec["next_expiration"] = end_dt

            if not data.get("page_metadata", {}).get("hasNext"):
                break
            time.sleep(0.2)

    # Sort by sweet-spot total award volume (descending) and cap at target_count
    ranked = sorted(by_key.values(), key=lambda r: (r["award_count"] > 1, r["total_award_usd"]), reverse=True)[:target_count]

    out_rows: list[dict[str, Any]] = []
    for idx, rec in enumerate(ranked, start=1):
        out_rows.append(
            {
                "rank": idx,
                "company_name": rec["company_name"],
                "uei": rec["uei"],
                "award_count": rec["award_count"],
                "total_award_usd": round(rec["total_award_usd"], 2),
                "largest_award_usd": round(rec["largest_award_usd"], 2),
                "top_agency": rec["top_agency"],
                "top_sub_agency": rec["top_sub_agency"],
                "primary_naics": rec["primary_naics"],
                "next_expiration": rec["next_expiration"],
                "location": rec["location"],
                "sample_award_id": rec["sample_award_id"],
                "sample_scope": rec["sample_scope"],
                "linkedin_dm_search_url": _linkedin_dm_search_url(rec["company_name"]),
                "sam_entity_url": _sam_entity_search_url(rec["uei"], rec["company_name"]),
                "recommended_outreach_hook": _build_outreach_hook(rec),
                "outreach_status": "Not Contacted",
            }
        )
    return out_rows


def write_csv(rows: list[dict[str, Any]], out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        return
    fieldnames = list(rows[0].keys())
    with out_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description="Pull active small-business federal GovCon primes from USASpending.gov")
    parser.add_argument(
        "--naics",
        default=",".join(DEFAULT_NAICS),
        help=f"Comma-separated NAICS codes (default: {','.join(DEFAULT_NAICS)})",
    )
    parser.add_argument("--limit", type=int, default=100, help="Number of unique small business primes to export (default: 100)")
    parser.add_argument("--min-award", type=float, default=250_000.0, help="Min single award USD (default: 250000)")
    parser.add_argument("--max-award", type=float, default=25_000_000.0, help="Max single award USD (default: 25000000)")
    parser.add_argument(
        "--out",
        default=str(Path(__file__).resolve().parent.parent / "marketing" / "govcon_prospects_100.csv"),
        help="Output CSV path",
    )
    args = parser.parse_args()

    naics_list = [n.strip() for n in args.naics.split(",") if n.strip()]
    print(f"Querying USASpending.gov small-business awards for NAICS: {', '.join(naics_list)} ...")
    rows = fetch_prospects(
        naics_list,
        target_count=max(1, args.limit),
        min_award=args.min_award,
        max_award=args.max_award,
    )
    out_path = Path(args.out)
    write_csv(rows, out_path)
    print(f"Exported {len(rows)} unique small-business federal primes -> {out_path}")
    for r in rows[:10]:
        print(
            f"  #{r['rank']:02d} {r['company_name']} | UEI:{r['uei']} | "
            f"${r['total_award_usd']:,.0f} ({r['award_count']} awards) | {r['top_agency']} | NAICS {r['primary_naics']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
