"""Transparent recruitment-value screening for attacking players.

This module deliberately does *not* predict transfer profit or affordability.
It combines the existing tactical evidence with a player's estimated market
value and an age-only development-runway proxy.  Every input and weight is
returned to the caller so the result can be audited in the UI and research
report.
"""
from __future__ import annotations

import math
from typing import Any, Iterable

from api.ml.attacker_profiles import primary_attacker_role


METHODOLOGY_VERSION = "recruitment-value-screening-v1"
LIMITATIONS = [
    "Estimated market value is a dated snapshot, not an asking price or transfer fee.",
    "Club budget, wages, bonuses, agent fees, injuries, and player willingness are unavailable.",
    "Development runway is based on age within the same-role cohort, not predicted potential.",
    "The screening score is a decision-support index, not financial ROI, profit, or success probability.",
]


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _positive_number(value: Any) -> float | None:
    number = _number(value)
    return number if number is not None and number > 0.0 else None


def _clamp(value: float) -> float:
    return max(0.0, min(100.0, float(value)))


def _midrank_percentile(value: float, values: Iterable[float]) -> float | None:
    """Return a tie-safe percentile where the middle observation is 50."""
    clean = [float(item) for item in values if math.isfinite(float(item))]
    if not clean:
        return None
    below = sum(item < value for item in clean)
    equal = sum(item == value for item in clean)
    percentile = 100.0 * (below + 0.5 * equal) / len(clean)
    return round(_clamp(percentile), 1)


def _role_cohort(
    player: dict[str, Any],
    players: Iterable[dict[str, Any]],
) -> tuple[str | None, list[dict[str, Any]]]:
    role = primary_attacker_role(player)
    if role is None:
        return None, []
    cohort = [row for row in players if primary_attacker_role(row) == role]
    return role, cohort


def _price_band(percentile: float | None) -> tuple[str | None, str | None]:
    if percentile is None:
        return None, None
    if percentile <= 25.0:
        return "budget", "Lower-priced"
    if percentile <= 65.0:
        return "mid_market", "Mid-market"
    if percentile <= 85.0:
        return "premium", "Premium"
    return "top_market", "Top-market"


def _runway_band(score: float | None) -> tuple[str | None, str | None]:
    if score is None:
        return None, None
    if score >= 75.0:
        return "long", "Long runway"
    if score >= 45.0:
        return "medium", "Medium runway"
    return "limited", "Limited runway"


def market_value_context(
    player: dict[str, Any],
    players: Iterable[dict[str, Any]],
) -> dict[str, Any]:
    """Place market value and age inside the player's primary-role cohort."""
    player_pool = list(players)
    role, cohort = _role_cohort(player, player_pool)
    market_value = _positive_number(player.get("market_value_eur"))
    age = _positive_number(player.get("age_at_transfer") or player.get("age"))

    market_values = [
        value
        for row in cohort
        if (value := _positive_number(row.get("market_value_eur"))) is not None
    ]
    ages = [
        value
        for row in cohort
        if (value := _positive_number(row.get("age_at_transfer") or row.get("age"))) is not None
    ]

    market_percentile = (
        _midrank_percentile(market_value, market_values)
        if market_value is not None
        else None
    )
    age_percentile = _midrank_percentile(age, ages) if age is not None else None
    relative_cost_score = (
        round(_clamp(100.0 - market_percentile), 1)
        if market_percentile is not None
        else None
    )
    development_runway_score = (
        round(_clamp(100.0 - age_percentile), 1)
        if age_percentile is not None
        else None
    )
    price_band, price_band_label = _price_band(market_percentile)
    runway_band, runway_band_label = _runway_band(development_runway_score)

    return {
        "role": role,
        "market_value_eur": market_value,
        "market_value_text": player.get("market_value_text"),
        "market_value_date": player.get("market_value_date"),
        "contract_end": player.get("contract_end"),
        "market_value_percentile": market_percentile,
        "relative_cost_score": relative_cost_score,
        "price_band": price_band,
        "price_band_label": price_band_label,
        "market_value_cohort_size": len(market_values),
        "age": age,
        "age_percentile": age_percentile,
        "development_runway_score": development_runway_score,
        "development_outlook": runway_band,
        "development_outlook_label": runway_band_label,
        "age_cohort_size": len(ages),
        "comparison_basis": "same primary attacking role in the current player pool",
    }


def _verdict(
    *,
    screening_score: float,
    tactical_fit: float,
    relative_cost: float,
    confidence: float,
) -> tuple[str, str]:
    if confidence < 50.0:
        return "insufficient_evidence", "Needs more evidence"
    if tactical_fit < 48.0:
        return "low_fit", "Low tactical fit"
    if relative_cost <= 10.0:
        return "premium_review", "Top-market — budget check"
    if screening_score >= 70.0 and tactical_fit >= 60.0:
        return "promising", "Promising value"
    if tactical_fit >= 68.0 and relative_cost < 35.0:
        return "premium_review", "Strong fit, premium price"
    if screening_score >= 58.0:
        return "balanced", "Worth further scouting"
    if relative_cost < 30.0:
        return "premium_review", "Premium price — review cost"
    return "compare_alternatives", "Compare alternatives"


def build_value_screening(
    player: dict[str, Any],
    players: Iterable[dict[str, Any]],
    *,
    team: dict[str, Any] | None = None,
    fit_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build an explainable, non-ML recruitment-value screening payload."""
    context = market_value_context(player, players)
    base: dict[str, Any] = {
        **context,
        "status": "team_required",
        "screening_score": None,
        "sporting_case_score": None,
        "team_fit_score": None,
        "tactical_fit_score": None,
        "role_quality_score": None,
        "data_confidence": None,
        "verdict": "team_required",
        "verdict_label": "Select a target team",
        "reasons": [
            "Choose a target team to combine tactical fit with price and age context."
        ],
        "methodology": {
            "version": METHODOLOGY_VERSION,
            "score_type": "transparent decision-support index, not financial ROI or probability",
            "sporting_case_weights": {
                "tactical_fit": 0.70,
                "role_quality": 0.20,
                "development_runway_age_proxy": 0.10,
            },
            "screening_weights": {
                "sporting_case": 0.70,
                "relative_cost_within_role_cohort": 0.30,
            },
            "confidence_included_in_score": False,
            "ranking_effect": "does not change similar-player ranking",
        },
        "limitations": LIMITATIONS,
    }

    if team is None:
        return base
    if fit_result is None:
        base.update({
            "status": "missing_fit_evidence",
            "verdict": "insufficient_data",
            "verdict_label": "Fit evidence unavailable",
            "reasons": [
                "A full value judgement is withheld because tactical evidence is incomplete."
            ],
        })
        return base

    components = fit_result.get("components") or {}
    team_fit = _number(fit_result.get("compatibility_score"))
    tactical_fit = _number(components.get("tactical_fit"))
    role_quality = _number(components.get("quality_score"))
    confidence = _number(components.get("data_confidence"))
    relative_cost = context["relative_cost_score"]
    runway = context["development_runway_score"]

    base.update({
        "team_fit_score": round(_clamp(team_fit), 1) if team_fit is not None else None,
        "tactical_fit_score": round(_clamp(tactical_fit), 1) if tactical_fit is not None else None,
        "role_quality_score": round(_clamp(role_quality), 1) if role_quality is not None else None,
        "data_confidence": round(_clamp(confidence), 1) if confidence is not None else None,
    })

    if context["market_value_eur"] is None or relative_cost is None:
        base.update({
            "status": "missing_market_value",
            "verdict": "insufficient_data",
            "verdict_label": "Market value unavailable",
            "reasons": [
                "A team-value judgement is withheld because estimated market value is unavailable."
            ],
        })
        return base

    if runway is None:
        base.update({
            "status": "missing_age",
            "verdict": "insufficient_data",
            "verdict_label": "Age evidence unavailable",
            "reasons": [
                "A full value judgement is withheld because the age-runway input is unavailable."
            ],
        })
        return base

    if tactical_fit is None or role_quality is None:
        base.update({
            "status": "missing_fit_evidence",
            "verdict": "insufficient_data",
            "verdict_label": "Fit evidence unavailable",
            "reasons": [
                "A full value judgement is withheld because tactical evidence is incomplete."
            ],
        })
        return base

    confidence_value = _clamp(confidence if confidence is not None else 0.0)
    sporting_case = (
        0.70 * _clamp(tactical_fit)
        + 0.20 * _clamp(role_quality)
        + 0.10 * runway
    )
    screening_score = 0.70 * sporting_case + 0.30 * relative_cost
    verdict, verdict_label = _verdict(
        screening_score=screening_score,
        tactical_fit=_clamp(tactical_fit),
        relative_cost=relative_cost,
        confidence=confidence_value,
    )

    price_label = context["price_band_label"] or "Unknown price band"
    runway_label = context["development_outlook_label"] or "Unknown runway"
    team_name = team.get("name") or team.get("team_name") or "the selected team"
    base.update({
        "status": "available",
        "screening_score": round(_clamp(screening_score), 1),
        "sporting_case_score": round(_clamp(sporting_case), 1),
        "verdict": verdict,
        "verdict_label": verdict_label,
        "reasons": [
            f"Tactical fit is {_clamp(tactical_fit):.0f}/100 for {team_name}.",
            (
                f"{price_label} estimate: {context['market_value_percentile']:.0f}th "
                f"percentile among {context['role'] or 'attacking-role'} peers."
            ),
            f"{runway_label} from age-only cohort position; this is not a potential forecast.",
        ],
    })
    return base
