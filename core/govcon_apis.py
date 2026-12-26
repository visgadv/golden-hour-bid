"""Live federal GovCon API connectors for SAM.gov Opportunities and USASpending.gov Awards."""

from __future__ import annotations

from datetime import date, timedelta
import re
from typing import Any

import requests

SAM_OPPS_URL = "https://api.sam.gov/opportunities/v2/search"
USASPENDING_SEARCH_URL = "https://api.usaspending.gov/api/v2/search/spending_by_award/"
GSA_CALC_RATES_URL = "https://api.gsa.gov/acquisition/calc/v3/api/ceilingrates/"

NOTICE_TYPE_MAP = {
    "r": "Sources Sought",
    "p": "Pre-Solicitation",
    "k": "RFP / Solicitation",
    "o": "RFP / Solicitation",
    "s": "RFI",
}


def _redact_secret(text: str, secret: str) -> str:
    """Scrub API keys and api_key query parameters from error messages before returning to UI."""
    cleaned = re.sub(r"(api_key=)[^&\s'\"]+", r"\1[REDACTED]", str(text), flags=re.IGNORECASE)
    if secret:
        cleaned = cleaned.replace(secret, "[REDACTED]")
    return cleaned


def _parse_sam_estimated_value(item: dict[str, Any]) -> float:
    """Extract estimated/award dollar value from SAM.gov payload when present."""
    award = item.get("award") if isinstance(item.get("award"), dict) else {}
    for candidate in (
        award.get("amount"),
        item.get("estimatedValue"),
        item.get("baseAndAllOptionsValue"),
    ):
        if candidate is None or str(candidate).strip() == "":
            continue
        try:
            val = float(str(candidate).replace("$", "").replace(",", "").strip())
            if val > 0:
                return val
        except ValueError:
            continue
    return 0.0


def fetch_sam_opportunities(
    api_key: str,
    naics_code: str = "541512",
    days_back: int = 30,
    limit: int = 10,
) -> tuple[list[dict[str, Any]], str | None]:
    """Query live SAM.gov Opportunities v2 API for Sources Sought, RFIs, and RFPs."""
    clean_key = api_key.strip()
    if not clean_key:
        return [], "Provide a free SAM.gov Public API key (from sam.gov -> Account Details) to sync live notices."

    today = date.today()
    posted_from = (today - timedelta(days=days_back)).strftime("%m/%d/%Y")
    posted_to = today.strftime("%m/%d/%Y")

    params = {
        "api_key": clean_key,
        "postedFrom": posted_from,
        "postedTo": posted_to,
        "ncode": naics_code.strip(),
        "ptype": "r,p,o,k,s",
        "limit": limit,
    }
    try:
        resp = requests.get(SAM_OPPS_URL, params=params, timeout=15)
        if resp.status_code in {401, 403}:
            return [], "SAM.gov rejected the API key (HTTP 401/403). Verify the key in Account Details on sam.gov."
        resp.raise_for_status()
        payload = resp.json()
    except requests.HTTPError as exc:
        code = exc.response.status_code if exc.response is not None else "unknown"
        return [], f"SAM.gov API returned HTTP {code}. Please retry shortly."
    except requests.RequestException as exc:
        return [], f"Unable to reach SAM.gov API right now ({type(exc).__name__}): {_redact_secret(str(exc), clean_key)}"

    results: list[dict[str, Any]] = []
    for item in payload.get("opportunitiesData", []):
        raw_deadline = str(item.get("responseDeadLine") or "")[:10]
        try:
            dl_date = date.fromisoformat(raw_deadline) if raw_deadline else today + timedelta(days=21)
        except ValueError:
            dl_date = today + timedelta(days=21)
        days_left = max(1, (dl_date - today).days)
        ntype = NOTICE_TYPE_MAP.get(str(item.get("type", "")).lower(), "Sources Sought")
        results.append(
            {
                "notice_id": str(item.get("solicitationNumber") or item.get("noticeId") or f"SAM-{len(results)+1}"),
                "title": str(item.get("title") or "Untitled Federal Opportunity"),
                "agency": str(item.get("fullParentPathName", "Federal Agency").split(".")[0]),
                "sub_agency": str(item.get("fullParentPathName", ""))[:90],
                "notice_type": ntype,
                "set_aside": str(item.get("typeOfSetAsideDescription") or "Unrestricted"),
                "naics": str(item.get("naicsCode") or naics_code),
                "estimated_value": _parse_sam_estimated_value(item),
                "response_deadline": dl_date.isoformat(),
                "posted_date": str(item.get("postedDate") or today.isoformat())[:10],
                "golden_hour_days_left": days_left,
                "golden_hour_stage": "Prime Golden Hour" if ntype in {"Sources Sought", "RFI"} else "Active RFP",
                "description": str(item.get("description") or "Live notice imported from SAM.gov."),
                "source": "Live SAM.gov API",
                "sam_url": str(item.get("uiLink") or "https://sam.gov"),
            }
        )
    return results, None


def fetch_usaspending_expiring_contracts(
    naics_code: str = "541512", limit: int = 8
) -> tuple[list[dict[str, Any]], str | None]:
    """Query public USASpending.gov API (no key required) for expiring contracts to fuel Recompete Radar."""
    today = date.today()
    window_start = (today - timedelta(days=365 * 4)).isoformat()
    window_end = (today + timedelta(days=365)).isoformat()

    body = {
        "fields": [
            "Award ID",
            "Recipient Name",
            "Award Amount",
            "Awarding Agency",
            "Awarding Sub Agency",
            "End Date",
            "Description",
        ],
        "filters": {
            "award_type_codes": ["A", "B", "C", "D"],
            "naics_codes": [naics_code.strip()],
            "time_period": [{"start_date": window_start, "end_date": window_end}],
        },
        "limit": limit,
        "page": 1,
        "sort": "Award Amount",
        "order": "desc",
    }
    try:
        resp = requests.post(USASPENDING_SEARCH_URL, json=body, timeout=15)
        resp.raise_for_status()
        payload = resp.json()
    except requests.RequestException as exc:
        return [], f"Unable to reach USASpending.gov API right now: {exc}"

    results: list[dict[str, Any]] = []
    for row in payload.get("results", []):
        award_id = str(row.get("Award ID") or f"USA-{len(results)+1}")
        amount = float(row.get("Award Amount") or 5000000.0)
        end_date_str = str(row.get("End Date") or (today + timedelta(days=180)).isoformat())[:10]
        results.append(
            {
                "notice_id": f"REC-{award_id}",
                "title": f"Recompete Target: {str(row.get('Description') or award_id)[:85]}",
                "agency": str(row.get("Awarding Agency") or "Federal Agency"),
                "sub_agency": str(row.get("Awarding Sub Agency") or ""),
                "notice_type": "Recompete Radar",
                "set_aside": "Total Small Business",
                "naics": naics_code.strip(),
                "estimated_value": max(1000000.0, amount),
                "response_deadline": (today + timedelta(days=60)).isoformat(),
                "golden_hour_days_left": 60,
                "golden_hour_stage": "Early Capture",
                "incumbent_name": str(row.get("Recipient Name") or "Incumbent"),
                "incumbent_contract_id": award_id,
                "incumbent_expiration": end_date_str,
                "incumbent_ceiling": amount,
                "incumbent_obligated": round(amount * 0.85, 2),
                "incumbent_vulnerability": "Imported from live USASpending expiring award radar — qualify recompete window.",
                "description": str(row.get("Description") or "Expiring federal award discovered via USASpending.gov."),
                "source": "Live USASpending.gov",
                "sam_url": "https://www.usaspending.gov",
            }
        )
    return results, None


def _percentile(sorted_vals: list[float], pct: float) -> float:
    """Compute linear-interpolated percentile from a non-empty sorted list of floats."""
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    pos = (len(sorted_vals) - 1) * pct
    lo = int(pos)
    hi = min(len(sorted_vals) - 1, lo + 1)
    frac = pos - lo
    return float(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac)


def fetch_gsa_calc_labor_rates(
    query: str,
    *,
    min_experience: int = 0,
    education: str = "Any",
    business_size: str = "Any",
    limit: int = 40,
) -> tuple[dict[str, float], list[dict[str, Any]], str | None]:
    """Query the free public GSA CALC+ v3 API for real awarded GSA MAS hourly labor ceiling rates."""
    clean_q = (query or "").strip()
    if not clean_q:
        return {}, [], "Enter a labor category (e.g., 'Cloud Architect', 'Cybersecurity Analyst') to benchmark."

    params: dict[str, Any] = {
        "search": clean_q,
        "page_size": max(10, min(100, int(limit))),
    }
    if min_experience > 0:
        params["experience_range"] = f"{int(min_experience)},45"
    edu_map = {
        "Bachelors": "BA",
        "Masters": "MA",
        "Doctorate": "PHD",
        "Associates": "AA",
        "High School": "HS",
    }
    if education in edu_map:
        params["education"] = edu_map[education]
    if business_size == "Small Business":
        params["business_size"] = "s"
    elif business_size == "Other Than Small":
        params["business_size"] = "o"

    try:
        resp = requests.get(GSA_CALC_RATES_URL, params=params, timeout=15)
        resp.raise_for_status()
        payload = resp.json()
    except requests.HTTPError as exc:
        code = exc.response.status_code if exc.response is not None else "unknown"
        return {}, [], f"GSA CALC+ API returned HTTP {code}. Please retry shortly."
    except requests.RequestException as exc:
        return {}, [], f"Unable to reach GSA CALC+ API right now ({type(exc).__name__})."

    # CALC+ v3 returns either hits.hits (OpenSearch envelope) or results list
    raw_items: list[dict[str, Any]] = []
    if isinstance(payload, dict):
        if isinstance(payload.get("hits"), dict) and isinstance(payload["hits"].get("hits"), list):
            for hit in payload["hits"]["hits"]:
                src = hit.get("_source") if isinstance(hit, dict) else None
                if isinstance(src, dict):
                    raw_items.append(src)
        elif isinstance(payload.get("results"), list):
            raw_items = [r for r in payload["results"] if isinstance(r, dict)]

    rows: list[dict[str, Any]] = []
    prices: list[float] = []
    for item in raw_items:
        raw_price = (
            item.get("current_price")
            or item.get("hourly_rate_year1")
            or item.get("next_year_price")
            or item.get("second_year_price")
        )
        try:
            price = float(str(raw_price).replace("$", "").replace(",", "").strip())
        except (TypeError, ValueError):
            continue
        if price <= 0:
            continue
        prices.append(price)
        rows.append(
            {
                "labor_category": str(item.get("labor_category") or clean_q),
                "vendor_name": str(item.get("vendor_name") or "GSA MAS Vendor"),
                "current_price": round(price, 2),
                "min_years_experience": int(item.get("min_years_experience") or 0),
                "education_level": str(item.get("education_level") or "—"),
                "business_size": "Small" if str(item.get("business_size") or "").lower().startswith("s") else "Other",
                "schedule": str(item.get("schedule") or "MAS"),
                "contract_number": str(item.get("idv_piid") or ""),
            }
        )

    if not prices:
        return {}, [], f"No awarded GSA CALC+ ceiling rates matched '{clean_q}'. Try a broader LCAT title."

    prices_sorted = sorted(prices)
    summary = {
        "count": float(len(prices_sorted)),
        "min_rate": round(prices_sorted[0], 2),
        "p25_rate": round(_percentile(prices_sorted, 0.25), 2),
        "median_rate": round(_percentile(prices_sorted, 0.50), 2),
        "mean_rate": round(sum(prices_sorted) / len(prices_sorted), 2),
        "p75_rate": round(_percentile(prices_sorted, 0.75), 2),
        "max_rate": round(prices_sorted[-1], 2),
    }
    rows.sort(key=lambda r: r["current_price"])
    return summary, rows, None
