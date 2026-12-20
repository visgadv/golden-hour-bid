"""Bid/No-Bid PWin scoring engine, Golden Hour urgency model, and Price-to-Win wrap calculator."""

from __future__ import annotations

from typing import Any

import pandas as pd

SCORECARD_WEIGHTS: dict[str, float] = {
    "customer_intimacy": 0.18,
    "technical_fit": 0.16,
    "past_performance": 0.16,
    "incumbent_vulnerability": 0.12,
    "set_aside_advantage": 0.14,
    "price_competitiveness": 0.10,
    "teaming_readiness": 0.08,
    "proposal_bandwidth": 0.06,
}

SCORECARD_LABELS: dict[str, tuple[str, str]] = {
    "customer_intimacy": (
        "Customer intimacy & shaping",
        "Have you spoken with the program office, attended industry day, or influenced the RFI/PWS?",
    ),
    "technical_fit": (
        "Technical capability fit",
        "How closely do your core technical capabilities and clearances match the scope?",
    ),
    "past_performance": (
        "Past performance & CPARS relevance",
        "Do you have recent, same-agency, similar-scale contracts with Very Good/Exceptional CPARS?",
    ),
    "incumbent_vulnerability": (
        "Incumbent vulnerability",
        "Is the incumbent aging out of small business, missing SLAs, or facing ceiling exhaustion?",
    ),
    "set_aside_advantage": (
        "Set-aside & vehicle advantage",
        "Do you hold the required socioeconomic status (8(a), SDVOSB, HUBZone, WOSB) and vehicle?",
    ),
    "price_competitiveness": (
        "Price-to-Win competitiveness",
        "Can your loaded wrap rates beat the incumbent and stay inside the expected IGCE band?",
    ),
    "teaming_readiness": (
        "Teaming & clearance readiness",
        "Are required subcontractors/JV partners under executed NDA and Teaming Agreement?",
    ),
    "proposal_bandwidth": (
        "Capture & proposal bandwidth",
        "Do you have dedicated proposal writers, SMEs, and reviewers before the deadline?",
    ),
}


def compute_pwin(scores: dict[str, int]) -> tuple[float, str]:
    """Compute weighted probability of win (0-100%) and gate recommendation."""
    weighted_sum = 0.0
    for key, weight in SCORECARD_WEIGHTS.items():
        val = max(1, min(5, int(scores.get(key, 3))))
        # Map 1..5 to 10..95 scale so realistic PWin stays grounded
        normalized = 10.0 + (val - 1) * 21.25
        weighted_sum += normalized * weight

    pwin = round(weighted_sum, 1)
    if pwin >= 74.0:
        rec = "Strong Go"
    elif pwin >= 60.0:
        rec = "Go (With Teaming)"
    elif pwin >= 45.0:
        rec = "Conditional Go"
    else:
        rec = "No-Bid"
    return pwin, rec


def compute_golden_hour_urgency(notice_type: str, days_left: int, set_aside: str, company_certs: str) -> dict[str, Any]:
    """Score how critical the Golden Hour capture window is for an opportunity."""
    score = 50
    if notice_type in {"Sources Sought", "RFI"}:
        score += 25  # Highest leverage shaping window
    elif notice_type == "Pre-Solicitation":
        score += 18
    elif notice_type == "Recompete Radar":
        score += 12
    else:
        score += 8

    if days_left <= 10:
        score += 18
        urgency_label = "Critical (<10d)"
    elif days_left <= 21:
        score += 12
        urgency_label = "Prime Window"
    elif days_left <= 45:
        score += 6
        urgency_label = "Shaping Active"
    else:
        urgency_label = "Early Radar"

    certs_lower = company_certs.lower()
    sa_lower = set_aside.lower()
    if any(tag in sa_lower and tag in certs_lower for tag in ["sdvosb", "8(a)", "hubzone", "wosb"]):
        score += 10
    elif "total small business" in sa_lower and "small business" in certs_lower:
        score += 6

    score = min(100, score)
    return {"urgency_score": score, "urgency_label": urgency_label}


def calculate_wrap_multiplier(
    fringe_rate: float, overhead_rate: float, ga_rate: float, fee_rate: float
) -> float:
    """Standard GovCon compounding wrap multiplier: (1 + Fringe) * (1 + OH) * (1 + G&A) * (1 + Fee)."""
    return (1.0 + fringe_rate) * (1.0 + overhead_rate) * (1.0 + ga_rate) * (1.0 + fee_rate)


def build_pricing_summary(
    lines_df: pd.DataFrame,
    fringe_rate: float,
    overhead_rate: float,
    ga_rate: float,
    fee_rate: float,
    period_years: int = 5,
    escalation_rate: float = 0.03,
) -> tuple[pd.DataFrame, dict[str, float]]:
    """Compute loaded hourly rates, annual labor cost, and multi-year escalated total price."""
    wrap = calculate_wrap_multiplier(fringe_rate, overhead_rate, ga_rate, fee_rate)
    df = lines_df.copy()
    if df.empty:
        return df, {
            "wrap_multiplier": wrap,
            "annual_total": 0.0,
            "multi_year_total": 0.0,
            "prime_share_pct": 0.0,
            "total_fte": 0.0,
        }

    df["fte"] = pd.to_numeric(df["fte"], errors="coerce").fillna(0.0)
    df["annual_hours"] = pd.to_numeric(df["annual_hours"], errors="coerce").fillna(1920)
    df["base_hourly_rate"] = pd.to_numeric(df["base_hourly_rate"], errors="coerce").fillna(0.0)
    df["loaded_hourly_rate"] = (df["base_hourly_rate"] * wrap).round(2)
    df["annual_cost"] = (df["fte"] * df["annual_hours"] * df["loaded_hourly_rate"]).round(2)

    annual_total = float(df["annual_cost"].sum())
    multi_year_total = sum(annual_total * ((1.0 + escalation_rate) ** yr) for yr in range(period_years))

    prime_cost = float(df.loc[df["role_owner"].str.lower() == "prime", "annual_cost"].sum())
    prime_share_pct = (prime_cost / annual_total * 100.0) if annual_total > 0 else 0.0

    return df, {
        "wrap_multiplier": round(wrap, 3),
        "annual_total": round(annual_total, 2),
        "multi_year_total": round(multi_year_total, 2),
        "prime_share_pct": round(prime_share_pct, 1),
        "total_fte": round(float(df["fte"].sum()), 1),
    }
