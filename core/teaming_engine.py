"""Small business teaming partner matcher and FAR 52.219-14 Limitations on Subcontracting engine."""

from __future__ import annotations

from typing import Any

import pandas as pd

CLEARANCE_RANK = {
    "None": 0,
    "Public Trust": 1,
    "Secret": 2,
    "Top Secret": 3,
    "Top Secret / SCI": 4,
}


def detect_opportunity_gaps(company: dict[str, Any], opp: dict[str, Any]) -> list[dict[str, str]]:
    """Identify set-aside, clearance, and NAICS gaps between your company and a target opportunity."""
    gaps: list[dict[str, str]] = []
    comp_certs = company.get("certifications", "").lower()
    opp_sa = opp.get("set_aside", "Unrestricted")

    # 1. Set-aside check
    sa_lower = opp_sa.lower()
    if "8(a)" in sa_lower and "8(a)" not in comp_certs:
        gaps.append(
            {
                "gap_type": "Socioeconomic Set-Aside",
                "severity": "Blocking (Prime)",
                "detail": "Opportunity is 8(a) set-aside. You need an 8(a) Prime or SBA Mentor-Protégé JV partner.",
            }
        )
    elif "hubzone" in sa_lower and "hubzone" not in comp_certs:
        gaps.append(
            {
                "gap_type": "Socioeconomic Set-Aside",
                "severity": "Blocking (Prime)",
                "detail": "Opportunity is HUBZone set-aside. Team as subcontractor under a certified HUBZone Prime.",
            }
        )
    elif "wosb" in sa_lower and "wosb" not in comp_certs:
        gaps.append(
            {
                "gap_type": "Socioeconomic Set-Aside",
                "severity": "Blocking (Prime)",
                "detail": "Opportunity is WOSB set-aside. Team under an SBA-certified WOSB Prime.",
            }
        )
    elif "sdvosb" in sa_lower and "sdvosb" not in comp_certs:
        gaps.append(
            {
                "gap_type": "Socioeconomic Set-Aside",
                "severity": "Blocking (Prime)",
                "detail": "Opportunity is SDVOSB set-aside. Partner with an SBA VetCert SDVOSB Prime.",
            }
        )

    # 2. Facility clearance check
    comp_clr = CLEARANCE_RANK.get(company.get("clearance_level", "Public Trust"), 1)
    opp_clr = CLEARANCE_RANK.get(opp.get("clearance_required", "Public Trust"), 1)
    if comp_clr < opp_clr:
        gaps.append(
            {
                "gap_type": "Security Clearance",
                "severity": "High Risk",
                "detail": (
                    f"Requires {opp['clearance_required']} FCL, while your profile lists "
                    f"{company.get('clearance_level', 'Public Trust')}. Add a cleared teaming partner."
                ),
            }
        )

    # 3. NAICS check
    all_naics = f"{company.get('primary_naics', '')},{company.get('secondary_naics', '')}"
    if opp.get("naics", "") not in all_naics:
        gaps.append(
            {
                "gap_type": "NAICS Alignment",
                "severity": "Moderate",
                "detail": f"Target NAICS {opp.get('naics')} is not listed in your SAM.gov profile.",
            }
        )

    return gaps


def rank_teaming_partners(
    partners_df: pd.DataFrame, company: dict[str, Any], opp: dict[str, Any]
) -> pd.DataFrame:
    """Score every teaming partner by how effectively they close gaps and strengthen win probability."""
    if partners_df.empty:
        return partners_df

    opp_sa = opp.get("set_aside", "").lower()
    opp_naics = str(opp.get("naics", ""))
    opp_agency = str(opp.get("agency", "")).lower()
    opp_sub = str(opp.get("sub_agency", "")).lower()
    opp_clr_rank = CLEARANCE_RANK.get(opp.get("clearance_required", "Public Trust"), 1)
    comp_certs = company.get("certifications", "").lower()

    scores = []
    reasons = []
    for _, p in partners_df.iterrows():
        score = 35.0
        why = []

        p_certs = str(p["certifications"]).lower()
        p_clr_rank = CLEARANCE_RANK.get(str(p["clearance_level"]), 1)
        p_naics = f"{p['primary_naics']},{p['secondary_naics']}"
        p_agencies = str(p["agency_experience"]).lower()

        # Closes socioeconomic gap or is Similarly Situated Entity (SSE)
        for cert_key in ["8(a)", "sdvosb", "hubzone", "wosb"]:
            if cert_key in opp_sa and cert_key in p_certs:
                if cert_key not in comp_certs:
                    score += 25.0
                    why.append(f"Closes {cert_key.upper()} Prime gap")
                else:
                    score += 18.0
                    why.append(f"Similarly Situated {cert_key.upper()} (FAR 52.219-14)")

        if "unrestricted" in opp_sa and "large" in p_certs:
            score += 18.0
            why.append("Tier-1 Large Prime vehicle access")

        # Clearance match / gap closure
        if p_clr_rank >= opp_clr_rank:
            score += 15.0
            if opp_clr_rank >= 3:
                why.append(f"Brings {p['clearance_level']} FCL")

        # NAICS match
        if opp_naics in p_naics:
            score += 12.0
            why.append(f"NAICS {opp_naics}")

        # Agency past performance
        agency_tokens = [tok for tok in ["veterans", "va ", "homeland", "cisa", "air force", "disa", "cms", "gsa", "nasa", "usda", "fbi"] if tok in opp_agency or tok in opp_sub]
        if any(tok.strip() in p_agencies for tok in agency_tokens):
            score += 14.0
            why.append("Same-agency past perf")

        # CPARS boost
        score += (float(p["cpars_avg"]) - 4.0) * 8.0

        scores.append(round(min(99.0, max(20.0, score)), 1))
        reasons.append(" · ".join(why) if why else "General capability support")

    ranked = partners_df.copy()
    ranked["match_score"] = scores
    ranked["why_match"] = reasons
    return ranked.sort_values("match_score", ascending=False).reset_index(drop=True)


def evaluate_far_52_219_14(
    opp_set_aside: str,
    company_certs: str,
    deals_df: pd.DataFrame,
    user_role: str = "Prime",
) -> dict[str, Any]:
    """Check FAR 52.219-14 (50% Limitations on Subcontracting) including Similarly Situated Entities."""
    partner_share = float(deals_df["workshare_pct"].sum()) if not deals_df.empty else 0.0
    self_share = max(0.0, round(100.0 - partner_share, 1))

    sa_lower = opp_set_aside.lower()
    is_small_set_aside = any(
        tag in sa_lower for tag in ["sdvosb", "8(a)", "hubzone", "wosb", "total small business"]
    )

    if not is_small_set_aside:
        return {
            "applicable": False,
            "compliant": True,
            "self_share": self_share,
            "sse_share": self_share,
            "non_sse_share": partner_share,
            "summary": "Unrestricted solicitation — FAR 52.219-14 small business 50% rule does not restrict workshare (check Large Prime subcontracting plan goals instead).",
        }

    if user_role != "Prime":
        compliant = self_share <= 49.0
        return {
            "applicable": True,
            "compliant": compliant,
            "self_share": self_share,
            "sse_share": partner_share,
            "non_sse_share": self_share,
            "summary": (
                f"As Subcontractor on a {opp_set_aside} bid, your share ({self_share:.1f}%) "
                + ("fits safely under the 49% cap." if compliant else "exceeds 49% — verify you qualify as a Similarly Situated Entity (SSE) or rebalance.")
            ),
        }

    # User is Prime: count self + Similarly Situated Entities (same socioeconomic set-aside cert)
    sse_partner_share = 0.0
    if not deals_df.empty:
        for _, row in deals_df.iterrows():
            p_certs = str(row.get("certifications", "")).lower()
            is_sse = False
            if "sdvosb" in sa_lower and "sdvosb" in p_certs:
                is_sse = True
            elif "8(a)" in sa_lower and "8(a)" in p_certs:
                is_sse = True
            elif "hubzone" in sa_lower and "hubzone" in p_certs:
                is_sse = True
            elif "wosb" in sa_lower and "wosb" in p_certs:
                is_sse = True
            elif "total small business" in sa_lower and "large" not in p_certs:
                is_sse = True
            if is_sse:
                sse_partner_share += float(row["workshare_pct"])

    total_qualifying_share = round(self_share + sse_partner_share, 1)
    non_sse_share = round(max(0.0, 100.0 - total_qualifying_share), 1)
    compliant = total_qualifying_share >= 50.0 and partner_share <= 100.0

    if partner_share > 100.0:
        summary = f"Total partner workshare ({partner_share:.1f}%) exceeds 100%. Reduce partner allocations."
        compliant = False
    elif compliant:
        summary = (
            f"Compliant with FAR 52.219-14: Prime ({self_share:.1f}%) + Similarly Situated Entities "
            f"({sse_partner_share:.1f}%) = {total_qualifying_share:.1f}% (>= 50% required)."
        )
    else:
        summary = (
            f"Non-compliant with FAR 52.219-14: Qualifying share is only {total_qualifying_share:.1f}% "
            f"(below 50% floor). Reduce non-SSE subcontracting ({non_sse_share:.1f}%) or swap in an SSE partner."
        )

    return {
        "applicable": True,
        "compliant": compliant,
        "self_share": self_share,
        "sse_share": total_qualifying_share,
        "non_sse_share": non_sse_share,
        "summary": summary,
    }
