"""Position-aware similar-player retrieval for attacking players.

Learned Similarity V3 is the primary ranking engine. The eight-axis V2.1
profile remains available for the radar/explanation UI and as a safe fallback
when the learned artifact or enough Core23 inputs are unavailable.
"""
from __future__ import annotations

import logging
import math
from functools import lru_cache
from typing import Any

from api import data
from api.ml.attacker_profiles import (
    ATTACKER_AXES,
    build_attacker_profile,
    build_attacker_profiles,
    compute_attacker_team_fit,
    primary_attacker_role,
    profile_similarity,
    role_compatibility,
)
from api.ml.learned_similarity import (
    METHODOLOGY_VERSION as LEARNED_SIMILARITY_VERSION,
    live_profiles as learned_live_profiles,
    model_status as learned_model_status,
    score_pair as learned_score_pair,
)
from api.ml.value_screening import METHODOLOGY_VERSION, build_value_screening

logger = logging.getLogger("api.similar_compat")

EUR_TO_THB = 38.0
BUDGET_FX_NOTE = (
    "Fixed research-prototype display rate; estimated market values are dated "
    "snapshots, not asking prices or total transfer costs."
)


def _budget_ceiling(
    max_market_value: float | None,
    budget_currency: str,
) -> tuple[float | None, str]:
    currency = str(budget_currency or "EUR").strip().upper()
    if currency not in {"EUR", "THB"}:
        raise ValueError("budget_currency must be EUR or THB")
    if max_market_value is None:
        return None, currency
    amount = float(max_market_value)
    if not math.isfinite(amount) or amount <= 0.0:
        raise ValueError("max_market_value must be a positive finite number")
    return (amount if currency == "EUR" else amount / EUR_TO_THB), currency


def _market_value_eur(row: dict[str, Any]) -> float | None:
    try:
        value = float(row.get("market_value_eur"))
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) and value > 0.0 else None


@lru_cache(maxsize=12)
def _profiles_for_role(players_version: int, reference_role: str) -> dict[str, dict[str, Any]]:
    """Precompute profiles once per data version/role instead of per request."""
    del players_version  # used only to invalidate the cache when JSON changes
    return build_attacker_profiles(
        data.players(),
        reference_role=reference_role,
    )


def build_similarity_report(
    player_id: str,
    *,
    top_k: int = 5,
    team_id: str | None = None,
    max_market_value: float | None = None,
    budget_currency: str = "EUR",
    exclude_self: bool = True,
) -> dict[str, Any] | None:
    """Return target profile, ranked neighbours, and scoring metadata."""
    ceiling_eur, normalized_currency = _budget_ceiling(
        max_market_value,
        budget_currency,
    )
    target = data.get_player(player_id)
    if not target:
        return None

    pool = data.players()
    teams = data.teams()
    target_role = primary_attacker_role(target)
    if target_role is None:
        return {
            "target": {
                "id": player_id,
                "name": target.get("name", "Unknown"),
                "role": None,
                "style_percentiles": {},
                "data_confidence": 0.0,
                "minutes": target.get("before_minutes"),
                "market_value_eur": target.get("market_value_eur"),
                "market_value_text": target.get("market_value_text"),
                "market_value_date": target.get("market_value_date"),
            },
            "axes": ATTACKER_AXES,
            "results": [],
            "methodology": {
                "version": LEARNED_SIMILARITY_VERSION,
                "primary_engine": "learned_logistic_pair_model",
                "warning": "Target is outside the supported ST/SS/AM/LW/RW roles",
            },
        }

    profiles = _profiles_for_role(data.players_version(), target_role)
    target_profile = profiles.get(str(player_id))
    if target_profile is None:
        target_profile = build_attacker_profile(target, pool, reference_role=target_role)
    learned_status = learned_model_status()
    learned_profiles = learned_live_profiles(data.players_version())
    learned_target = learned_profiles.get(str(player_id))
    learned_target_ready = bool(
        learned_status.get("available")
        and learned_target
        and learned_target.get("eligible")
    )
    fallback_reason: str | None = None
    if not learned_status.get("available"):
        fallback_reason = str(learned_status.get("error") or "V3 model unavailable")
    elif not learned_target or not learned_target.get("eligible"):
        fallback_reason = "Target has fewer than 19 usable Core23 features"
    team = data.get_team(team_id) if team_id else None
    rows: list[dict[str, Any]] = []
    candidate_fallback_count = 0

    for candidate in pool:
        candidate_id = str(candidate.get("id", ""))
        if exclude_self and candidate_id == str(player_id):
            continue

        candidate_role = primary_attacker_role(candidate)
        role_match = role_compatibility(target_role, candidate_role)
        if role_match < 0.60:
            continue

        candidate_profile = profiles.get(candidate_id)
        if candidate_profile is None:
            candidate_profile = build_attacker_profile(
                candidate,
                pool,
                reference_role=target_role,
            )
        score = profile_similarity(target_profile, candidate_profile, target_role)
        learned_candidate = learned_profiles.get(candidate_id)
        learned_score = (
            learned_score_pair(learned_target, learned_candidate)
            if learned_target_ready and learned_target and learned_candidate
            else None
        )
        if learned_score is None:
            candidate_fallback_count += 1
            primary_similarity = score["similarity_score"]
            raw_primary_similarity = score["raw_similarity_score"]
            comparison_confidence = score["comparison_confidence"]
            primary_role_match = score["role_match"]
            similar_features: list[str] | None = None
            different_features: list[str] | None = None
            scoring_method = "v2.1-fallback"
            engine_priority = 0
            feature_coverage = None
        else:
            primary_similarity = learned_score["similarity_score"]
            raw_primary_similarity = learned_score["raw_model_score"]
            comparison_confidence = learned_score["comparison_confidence"]
            primary_role_match = learned_score["role_match"]
            similar_features = learned_score["similar_features"]
            different_features = learned_score["different_features"]
            scoring_method = "learned-v3"
            engine_priority = 1
            feature_coverage = learned_score["feature_coverage"]

        differences = {
            axis: abs(target_profile["axes"][axis] - candidate_profile["axes"][axis])
            for axis in ATTACKER_AXES
        }
        similar_in = [
            axis for axis, _ in sorted(differences.items(), key=lambda item: item[1])[:4]
        ]
        different_in = [
            axis for axis, gap in sorted(differences.items(), key=lambda item: item[1], reverse=True)
            if gap >= 15.0
        ][:3]

        rows.append({
            "id": candidate_id,
            "name": candidate.get("name", "Unknown"),
            "position": candidate.get("position"),
            "role": candidate_role,
            "nationality": candidate.get("nationality"),
            "age": candidate.get("age"),
            "current_team": candidate.get("new_team") or candidate.get("old_club"),
            "market_value_eur": candidate.get("market_value_eur"),
            "market_value_text": candidate.get("market_value_text"),
            "market_value_date": candidate.get("market_value_date"),
            "contract_end": candidate.get("contract_end"),
            "minutes": candidate_profile["minutes"],
            "data_confidence": round(
                float(learned_candidate["data_confidence"]), 1
            ) if learned_score is not None and learned_candidate else candidate_profile["data_confidence"],
            "style_percentiles": candidate_profile["axes"],
            "raw_style_percentiles": candidate_profile["raw_axes"],
            "similar_in": similar_in,
            "different_in": different_in,
            "team_fit_score": None,
            # Backwards-compatible name used by the existing card.
            "adaptation_score": None,
            "value_assessment": None,
            "similarity_score": primary_similarity,
            "raw_similarity_score": raw_primary_similarity,
            "comparison_confidence": comparison_confidence,
            "role_match": primary_role_match,
            # Keep the former diagnostics for backwards-compatible UI/API
            # consumers. They explain the radar, but no longer determine rank.
            "distance_similarity": score["distance_similarity"],
            "shape_similarity": score["shape_similarity"],
            "v2_1_similarity_score": score["similarity_score"],
            "learned_model_score": learned_score["raw_model_score"] if learned_score else None,
            "model_feature_coverage": feature_coverage,
            "scoring_method": scoring_method,
            "learned_similar_features": similar_features or [],
            "learned_different_features": different_features or [],
            "_engine_priority": engine_priority,
        })

    candidate_pool_size = len(rows)
    missing_market_value_count = 0
    over_budget_count = 0
    if ceiling_eur is not None:
        affordable_rows: list[dict[str, Any]] = []
        for row in rows:
            market_value = _market_value_eur(row)
            if market_value is None:
                missing_market_value_count += 1
                continue
            if market_value > ceiling_eur:
                over_budget_count += 1
                continue
            affordable_rows.append(row)
        rows = affordable_rows

    rows.sort(
        key=lambda row: (
            row["_engine_priority"],
            row["similarity_score"],
            row["comparison_confidence"],
        ),
        reverse=True,
    )
    results = rows[: max(1, min(int(top_k), 30))]
    for rank, row in enumerate(results, start=1):
        row.pop("_engine_priority", None)
        row["rank"] = rank
        candidate = data.get_player(row["id"])
        if candidate is None:
            continue
        if team is not None:
            try:
                fit_result = compute_attacker_team_fit(candidate, team, pool, teams)
                team_fit_score = fit_result["compatibility_score"]
                row["team_fit_score"] = team_fit_score
                row["adaptation_score"] = team_fit_score
                row["value_assessment"] = build_value_screening(
                    candidate,
                    pool,
                    team=team,
                    fit_result=fit_result,
                )
            except Exception as exc:  # one candidate must not break the report
                logger.warning("Team fit failed for similar player %s: %s", row["id"], exc)
                row["value_assessment"] = build_value_screening(
                    candidate,
                    pool,
                    team=team,
                    fit_result=None,
                )
        else:
            row["value_assessment"] = build_value_screening(candidate, pool)

    budget_input_amount = float(max_market_value) if max_market_value is not None else None
    budget_filter = {
        "active": ceiling_eur is not None,
        "input_amount": budget_input_amount,
        "input_currency": normalized_currency if ceiling_eur is not None else None,
        "max_market_value_eur": round(ceiling_eur, 2) if ceiling_eur is not None else None,
        "max_market_value_thb": round(ceiling_eur * EUR_TO_THB, 2) if ceiling_eur is not None else None,
        "eur_to_thb": EUR_TO_THB,
        "candidate_pool_size": candidate_pool_size,
        "eligible_candidate_count": len(rows),
        "excluded_over_budget_count": over_budget_count,
        "excluded_missing_value_count": missing_market_value_count,
        "unknown_values_included": False,
        "note": BUDGET_FX_NOTE,
    }

    return {
        "target": {
            "id": str(target.get("id", player_id)),
            "name": target_profile["name"],
            "position": target.get("position"),
            "role": target_role,
            "minutes": target_profile["minutes"],
            "data_confidence": target_profile["data_confidence"],
            "style_percentiles": target_profile["axes"],
            "raw_style_percentiles": target_profile["raw_axes"],
            "cohort_size": target_profile["cohort_size"],
            "market_value_eur": target.get("market_value_eur"),
            "market_value_text": target.get("market_value_text"),
            "market_value_date": target.get("market_value_date"),
            "contract_end": target.get("contract_end"),
            "learned_feature_coverage": (
                round(float(learned_target["feature_coverage"]) * 100.0, 1)
                if learned_target else None
            ),
            "learned_normalization_scope": (
                learned_target.get("normalization_scope") if learned_target else None
            ),
        },
        "axes": ATTACKER_AXES,
        "results": results,
        "budget_filter": budget_filter,
        "methodology": {
            "version": LEARNED_SIMILARITY_VERSION,
            "primary_engine": "logistic_regression_pair_classifier",
            "score_type": "learned Core23 similarity index, not a transfer-success probability",
            "learned_model_active": learned_target_ready,
            "model_features": int(learned_status.get("features") or 23),
            "pair_transform": "absolute Core23 percentile differences",
            "normalization": "league-season-role percentile with season-role fallback and minute shrinkage",
            "training_positive": "same player observed in the immediately following season",
            "training_negative": "deterministic exact-role proxy player from the same target season",
            "training_examples": int(learned_status.get("training_examples") or 0),
            "offline_validation": learned_status.get("offline_validation", {}),
            "fallback_engine": "attacker-similarity-v2.1",
            "fallback_active": not learned_target_ready,
            "fallback_reason": fallback_reason,
            "candidate_fallback_count": candidate_fallback_count,
            "v2_1_radar_only_when_v3_available": True,
            "low_minutes_shrunk_to_median": True,
            "progression_is_proxy": True,
            "position_cohort": target_role,
            "value_screening_version": METHODOLOGY_VERSION,
            "value_screening_changes_similarity_ranking": False,
            "budget_filter_changes_similarity_score": False,
        },
    }


def find_similar_players(
    player_id: str,
    *,
    top_k: int = 5,
    team_id: str | None = None,
    max_market_value: float | None = None,
    budget_currency: str = "EUR",
    exclude_self: bool = True,
) -> list[dict[str, Any]]:
    """Backwards-compatible list response used by the original endpoint."""
    report = build_similarity_report(
        player_id,
        top_k=top_k,
        team_id=team_id,
        max_market_value=max_market_value,
        budget_currency=budget_currency,
        exclude_self=exclude_self,
    )
    return [] if report is None else report["results"]
