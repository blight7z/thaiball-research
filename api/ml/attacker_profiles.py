"""Position-aware attacker profiles for similarity and team-fit scoring.

The profile is intentionally percentile based.  Raw football metrics have very
different units, so comparing or averaging the raw values (passes, percentages,
goals, and touches) produces misleading similarities.  Every metric is ranked
inside a compatible attacking-role cohort before it is blended into an axis.

Low-minute samples are shrunk towards the cohort median (50th percentile) and
the amount of usable evidence is returned separately as ``data_confidence``.
The headline score is therefore an interpretable tactical scouting index, not
a transfer-success probability.  Role quality and evidence reliability are
reported separately so that strong individual quality cannot mask a tactical
requirement shortfall.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
import math
from typing import Any, Callable, Iterable

import numpy as np


ATTACKER_AXES: list[str] = [
    "Finishing",
    "Shooting",
    "Creativity",
    "Passing",
    "Progression",
    "Dribbling",
    "Box Presence",
    "Pressing",
]


@dataclass(frozen=True)
class MetricSpec:
    key: str
    weight: float
    higher_is_better: bool = True


AXIS_METRICS: dict[str, tuple[MetricSpec, ...]] = {
    "Finishing": (
        MetricSpec("before_goals_per90", 0.30),
        MetricSpec("before_xg_per90", 0.25),
        MetricSpec("before_xgot_per90", 0.15),
        MetricSpec("before_shots_on_target_per90", 0.15),
        MetricSpec("before_npxg_per90", 0.15),
    ),
    "Shooting": (
        MetricSpec("before_shots_per90", 0.35),
        MetricSpec("before_shots_on_target_per90", 0.25),
        MetricSpec("before_npxg_per90", 0.25),
        MetricSpec("before_xgot_per90", 0.15),
    ),
    "Creativity": (
        MetricSpec("before_xa_per90", 0.35),
        MetricSpec("before_chances_created_per90", 0.30),
        MetricSpec("before_big_chances_created_per90", 0.20),
        MetricSpec("before_assists_per90", 0.15),
    ),
    "Passing": (
        MetricSpec("before_accurate_passes_per90", 0.35),
        MetricSpec("before_pass_accuracy", 0.30),
        MetricSpec("before_accurate_long_balls_per90", 0.20),
        MetricSpec("before_long_ball_accuracy", 0.15),
    ),
    # FotMob data in this project does not contain progressive passes/carries.
    # This is therefore a transparent progression proxy, not the real event-data
    # definition used by StatsBomb/Opta.
    "Progression": (
        MetricSpec("before_dribbles_per90", 0.30),
        MetricSpec("before_successful_crosses_per90", 0.25),
        MetricSpec("before_accurate_long_balls_per90", 0.20),
        MetricSpec("before_fouls_won_per90", 0.15),
        MetricSpec("before_touches_per90", 0.10),
    ),
    "Dribbling": (
        MetricSpec("before_dribbles_per90", 0.45),
        MetricSpec("before_dribbles_success_rate", 0.30),
        MetricSpec("before_fouls_won_per90", 0.15),
        MetricSpec("before_dispossessed_per90", 0.10, higher_is_better=False),
    ),
    "Box Presence": (
        MetricSpec("before_touches_in_opposition_box_per90", 0.40),
        MetricSpec("before_npxg_per90", 0.25),
        MetricSpec("before_headed_shots_per90", 0.20),
        MetricSpec("before_aerials_won_per90", 0.15),
    ),
    "Pressing": (
        MetricSpec("before_recoveries_per90", 0.35),
        MetricSpec("before_defensive_actions_per90", 0.25),
        MetricSpec("before_tackles_per90", 0.20),
        MetricSpec("before_interceptions_per90", 0.10),
        MetricSpec("before_duels_won_per90", 0.10),
    ),
}


ROLE_AXIS_WEIGHTS: dict[str, dict[str, float]] = {
    "ST": {
        "Finishing": 0.22, "Shooting": 0.17, "Creativity": 0.06,
        "Passing": 0.05, "Progression": 0.05, "Dribbling": 0.06,
        "Box Presence": 0.25, "Pressing": 0.14,
    },
    "SS": {
        "Finishing": 0.15, "Shooting": 0.12, "Creativity": 0.18,
        "Passing": 0.10, "Progression": 0.12, "Dribbling": 0.12,
        "Box Presence": 0.11, "Pressing": 0.10,
    },
    "AM": {
        "Finishing": 0.08, "Shooting": 0.06, "Creativity": 0.27,
        "Passing": 0.18, "Progression": 0.15, "Dribbling": 0.10,
        "Box Presence": 0.06, "Pressing": 0.10,
    },
    "LW": {
        "Finishing": 0.10, "Shooting": 0.10, "Creativity": 0.19,
        "Passing": 0.11, "Progression": 0.20, "Dribbling": 0.18,
        "Box Presence": 0.05, "Pressing": 0.07,
    },
    "RW": {
        "Finishing": 0.10, "Shooting": 0.10, "Creativity": 0.19,
        "Passing": 0.11, "Progression": 0.20, "Dribbling": 0.18,
        "Box Presence": 0.05, "Pressing": 0.07,
    },
}


ROLE_COMPATIBILITY: dict[str, dict[str, float]] = {
    "ST": {"ST": 1.00, "SS": 0.90, "AM": 0.55, "LW": 0.60, "RW": 0.60},
    "SS": {"ST": 0.90, "SS": 1.00, "AM": 0.85, "LW": 0.72, "RW": 0.72},
    "AM": {"ST": 0.55, "SS": 0.85, "AM": 1.00, "LW": 0.80, "RW": 0.80},
    "LW": {"ST": 0.60, "SS": 0.72, "AM": 0.80, "LW": 1.00, "RW": 0.90},
    "RW": {"ST": 0.60, "SS": 0.72, "AM": 0.80, "LW": 0.90, "RW": 1.00},
}


def _number(value: Any) -> float | None:
    try:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        out = float(value)
        return None if not math.isfinite(out) else out
    except (TypeError, ValueError):
        return None


def _role_from_label(label: str) -> str | None:
    value = label.strip().lower().replace("_", " ").replace("-", " ")
    if not value:
        return None
    if any(token in value for token in ("right winger", "right wing", " rw")) or value == "rw":
        return "RW"
    if any(token in value for token in ("left winger", "left wing", " lw")) or value == "lw":
        return "LW"
    if any(token in value for token in ("attacking midfielder", "attacking midfield", "number 10", " amf", " cam")) or value in {"am", "amf", "cam"}:
        return "AM"
    if any(token in value for token in ("second striker", "shadow striker")) or value == "ss":
        return "SS"
    if any(token in value for token in ("striker", "centre forward", "center forward", "centre forward", " cf")) or value in {"st", "cf"}:
        return "ST"
    if "right midfielder" in value or "right midfield" in value or value == "rm":
        return "RW"
    if "left midfielder" in value or "left midfield" in value or value == "lm":
        return "LW"
    return None


def attacker_roles(player: dict[str, Any]) -> list[str]:
    """Return canonical attacking roles in preference order."""
    labels: list[str] = []
    primary_label = str(player.get("position") or "").strip()
    if primary_label:
        labels.append(primary_label)
    all_positions = str(player.get("all_positions") or "")
    labels.extend(part.strip() for part in all_positions.split(",") if part.strip())

    roles: list[str] = []
    for label in labels:
        role = _role_from_label(label)
        if role and role not in roles:
            roles.append(role)

    # Generic source labels are common in the current pool.  Only use these
    # fallbacks if no more specific position was available.
    if not roles:
        generic = primary_label.lower()
        if "forward" in generic:
            roles.append("ST")
        elif "midfield" in generic:
            roles.append("AM")
    return roles


def primary_attacker_role(player: dict[str, Any]) -> str | None:
    roles = attacker_roles(player)
    return roles[0] if roles else None


def role_compatibility(reference_role: str | None, candidate_role: str | None) -> float:
    if not reference_role or not candidate_role:
        return 0.0
    return ROLE_COMPATIBILITY.get(reference_role, {}).get(candidate_role, 0.0)


def _eligible_attackers(pool: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    return [player for player in pool if primary_attacker_role(player) is not None]


def _cohort(pool: Iterable[dict[str, Any]], reference_role: str) -> list[dict[str, Any]]:
    attackers = _eligible_attackers(pool)
    compatible = [
        player for player in attackers
        if role_compatibility(reference_role, primary_attacker_role(player)) >= 0.72
    ]
    # Small cohorts make percentile ranks unstable; use the full attacker pool.
    return compatible if len(compatible) >= 25 else attackers


def _midrank_percentile(value: float, values: list[float]) -> float:
    """Empirical percentile with ties placed at their mid-rank."""
    if not values:
        return 50.0
    arr = np.asarray(values, dtype=float)
    below = float(np.sum(arr < value))
    equal = float(np.sum(np.isclose(arr, value, rtol=1e-9, atol=1e-12)))
    return float(np.clip((below + 0.5 * equal) / len(arr) * 100.0, 0.0, 100.0))


def _sorted_midrank_percentile(value: float, values: list[float]) -> float:
    """Mid-rank percentile for an already-sorted distribution.

    Player profiles evaluate every metric for every player.  Re-scanning the
    full cohort for each value makes that operation quadratic once the live
    pool grows to thousands of players.  Binary search keeps the exact same
    percentile interpretation while making cached profile/RAG retrieval fast.
    """
    if not values:
        return 50.0
    tolerance = 1e-9 + abs(value) * 1e-9
    below = bisect_left(values, value - tolerance)
    at_or_below = bisect_right(values, value + tolerance)
    equal = at_or_below - below
    return float(np.clip((below + 0.5 * equal) / len(values) * 100.0, 0.0, 100.0))


def _metric_percentile(
    player: dict[str, Any],
    spec: MetricSpec,
    cohort_values: dict[str, list[float]],
    attacker_values: dict[str, list[float]],
) -> float | None:
    value = _number(player.get(spec.key))
    if value is None:
        return None
    values = cohort_values.get(spec.key, [])
    if len(values) < 15:
        values = attacker_values.get(spec.key, [])
    if len(values) < 8:
        return None
    pct = _sorted_midrank_percentile(value, values)
    return pct if spec.higher_is_better else 100.0 - pct


def _profile_context(
    pool: Iterable[dict[str, Any]],
    reference_role: str,
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    dict[str, list[float]],
    dict[str, list[float]],
]:
    """Build reusable metric distributions for one comparison role."""
    attacker_pool = _eligible_attackers(pool)
    cohort = _cohort(attacker_pool, reference_role)
    metric_keys = {
        spec.key
        for specs in AXIS_METRICS.values()
        for spec in specs
    }
    cohort_values = {
        key: sorted([
            value
            for candidate in cohort
            if (value := _number(candidate.get(key))) is not None
        ])
        for key in metric_keys
    }
    attacker_values = {
        key: sorted([
            value
            for candidate in attacker_pool
            if (value := _number(candidate.get(key))) is not None
        ])
        for key in metric_keys
    }
    return attacker_pool, cohort, cohort_values, attacker_values


def _build_attacker_profile_from_context(
    player: dict[str, Any],
    *,
    role: str | None,
    comparison_role: str,
    cohort_size: int,
    cohort_values: dict[str, list[float]],
    attacker_values: dict[str, list[float]],
) -> dict[str, Any]:
    minutes = max(0.0, _number(player.get("before_minutes")) or 0.0)
    minute_reliability = min(1.0, math.sqrt(minutes / 900.0)) if minutes > 0 else 0.0

    raw_axes: dict[str, float] = {}
    axes: dict[str, float] = {}
    coverage_by_axis: dict[str, float] = {}
    metric_percentiles: dict[str, float] = {}

    for axis in ATTACKER_AXES:
        specs = AXIS_METRICS[axis]
        total_weight = sum(spec.weight for spec in specs)
        available_weight = 0.0
        weighted_score = 0.0
        for spec in specs:
            pct = _metric_percentile(player, spec, cohort_values, attacker_values)
            if pct is None:
                continue
            available_weight += spec.weight
            weighted_score += spec.weight * pct
            metric_percentiles[spec.key] = round(pct, 1)

        coverage = available_weight / total_weight if total_weight else 0.0
        raw_score = weighted_score / available_weight if available_weight else 50.0
        shrunk_score = 50.0 + minute_reliability * (raw_score - 50.0)
        raw_axes[axis] = round(float(np.clip(raw_score, 0.0, 100.0)), 1)
        axes[axis] = round(float(np.clip(shrunk_score, 0.0, 100.0)), 1)
        coverage_by_axis[axis] = round(coverage * 100.0, 1)

    mean_coverage = float(np.mean(list(coverage_by_axis.values()))) / 100.0
    data_confidence = 100.0 * (0.65 * minute_reliability + 0.35 * mean_coverage)

    return {
        "id": str(player.get("id", "")),
        "name": player.get("name") or player.get("player_name") or "Unknown",
        "role": role,
        "roles": attacker_roles(player),
        "minutes": round(minutes, 0),
        "cohort_size": cohort_size,
        "axes": axes,
        "raw_axes": raw_axes,
        "metric_percentiles": metric_percentiles,
        "coverage_by_axis": coverage_by_axis,
        "data_confidence": round(float(np.clip(data_confidence, 0.0, 100.0)), 1),
        "progression_is_proxy": True,
        "comparison_role": comparison_role,
    }


def build_attacker_profile(
    player: dict[str, Any],
    pool: Iterable[dict[str, Any]],
    *,
    reference_role: str | None = None,
) -> dict[str, Any]:
    """Build an eight-axis, role-aware percentile profile for one attacker."""
    role = primary_attacker_role(player)
    comparison_role = reference_role or role or "AM"
    _, cohort, cohort_values, attacker_values = _profile_context(pool, comparison_role)
    return _build_attacker_profile_from_context(
        player,
        role=role,
        comparison_role=comparison_role,
        cohort_size=len(cohort),
        cohort_values=cohort_values,
        attacker_values=attacker_values,
    )


def build_attacker_profiles(
    pool: Iterable[dict[str, Any]],
    *,
    reference_role: str,
) -> dict[str, dict[str, Any]]:
    """Build every profile while reusing one set of percentile distributions."""
    players = list(pool)
    _, cohort, cohort_values, attacker_values = _profile_context(players, reference_role)
    return {
        str(player.get("id", "")): _build_attacker_profile_from_context(
            player,
            role=primary_attacker_role(player),
            comparison_role=reference_role,
            cohort_size=len(cohort),
            cohort_values=cohort_values,
            attacker_values=attacker_values,
        )
        for player in players
        if str(player.get("id", ""))
    }


def profile_similarity(
    reference: dict[str, Any],
    candidate: dict[str, Any],
    reference_role: str,
) -> dict[str, float]:
    """Distance-led style similarity with centered shape and evidence shrinkage."""
    weights_map = ROLE_AXIS_WEIGHTS.get(reference_role, ROLE_AXIS_WEIGHTS["AM"])
    weights = np.asarray([weights_map[axis] for axis in ATTACKER_AXES], dtype=float)
    weights = weights / weights.sum()
    a = np.asarray([reference["axes"][axis] for axis in ATTACKER_AXES], dtype=float)
    b = np.asarray([candidate["axes"][axis] for axis in ATTACKER_AXES], dtype=float)

    weighted_rmse = float(np.sqrt(np.sum(weights * ((a - b) / 100.0) ** 2)))
    distance_similarity = float(np.clip(1.0 - weighted_rmse, 0.0, 1.0))

    a_centered = (a - 50.0) * np.sqrt(weights)
    b_centered = (b - 50.0) * np.sqrt(weights)
    denom = float(np.linalg.norm(a_centered) * np.linalg.norm(b_centered))
    if denom < 1e-9:
        shape_similarity = 0.5
    else:
        cosine = float(np.dot(a_centered, b_centered) / denom)
        shape_similarity = float(np.clip((cosine + 1.0) / 2.0, 0.0, 1.0))

    raw_similarity = 0.70 * distance_similarity + 0.30 * shape_similarity
    role_match = role_compatibility(reference_role, candidate.get("role"))
    raw_similarity *= 0.85 + 0.15 * role_match

    pair_confidence = math.sqrt(
        max(0.0, reference["data_confidence"] / 100.0)
        * max(0.0, candidate["data_confidence"] / 100.0)
    )
    # Uncertain comparisons move towards a neutral 50 instead of appearing as
    # a false high-confidence match.
    adjusted_similarity = pair_confidence * raw_similarity + (1.0 - pair_confidence) * 0.50

    return {
        "similarity_score": round(float(np.clip(adjusted_similarity * 100.0, 0.0, 100.0)), 1),
        "raw_similarity_score": round(float(np.clip(raw_similarity * 100.0, 0.0, 100.0)), 1),
        "distance_similarity": round(distance_similarity * 100.0, 1),
        "shape_similarity": round(shape_similarity * 100.0, 1),
        "role_match": round(role_match * 100.0, 1),
        "comparison_confidence": round(pair_confidence * 100.0, 1),
    }


def _team_record(team: dict[str, Any]) -> dict[str, float | None]:
    matches = max(1.0, _number(team.get("matches_played")) or 1.0)
    big_chances = _number(team.get("big_chances"))
    missed = _number(team.get("big_chances_missed"))
    possession = _number(team.get("average_possession"))
    tackles = _number(team.get("tackles_per_match"))
    interceptions = _number(team.get("interceptions_per_match"))
    out_of_possession_share = (
        max(0.25, 1.0 - possession / 100.0)
        if possession is not None
        else None
    )
    pressing_proxy = (
        (tackles + interceptions) / out_of_possession_share
        if tackles is not None and interceptions is not None and out_of_possession_share
        else None
    )
    return {
        "possession": possession,
        "passes": _number(team.get("accurate_passes_per_match")),
        "long_balls": _number(team.get("accurate_long_balls_per_match")),
        "crosses": _number(team.get("accurate_crosses_per_match")),
        "corners_pm": (_number(team.get("corners")) or 0.0) / matches,
        "big_chances_pm": (big_chances / matches) if big_chances is not None else None,
        "xg_pm": ((_number(team.get("expected_goals")) or 0.0) / matches),
        "shots_on_target_pm": _number(team.get("shots_on_target_per_match")),
        "goals_pm": _number(team.get("goals_per_match")),
        "miss_rate": (missed / big_chances) if missed is not None and big_chances and big_chances > 0 else None,
        "box_touches_pm": ((_number(team.get("touches_in_opposition_box")) or 0.0) / matches),
        "tackles_pm": tackles,
        "interceptions_pm": interceptions,
        # Raw defensive actions are biased down for dominant-possession teams.
        # This proxy scales them by time spent without the ball.
        "pressing_proxy": pressing_proxy,
    }


def _same_competition_teams(team: dict[str, Any], teams: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    league = str(team.get("league") or "").strip().lower()
    season = str(team.get("season") or "").strip().lower()
    same = [
        row for row in teams
        if (not league or str(row.get("league") or "").strip().lower() == league)
        and (not season or str(row.get("season") or "").strip().lower() == season)
    ]
    return same if len(same) >= 6 else list(teams)


def _team_percentiles(team: dict[str, Any], teams: Iterable[dict[str, Any]]) -> tuple[dict[str, float], float, int]:
    cohort = _same_competition_teams(team, teams)
    target = _team_record(team)
    records = [_team_record(row) for row in cohort]
    percentiles: dict[str, float] = {}
    available = 0
    for key, value in target.items():
        values = [float(row[key]) for row in records if row.get(key) is not None]
        if value is None or len(values) < 6:
            percentiles[key] = 50.0
            continue
        percentiles[key] = _midrank_percentile(float(value), values)
        available += 1
    coverage = available / max(1, len(target))
    return percentiles, coverage, len(cohort)


def _mean(values: Iterable[float]) -> float:
    vals = list(values)
    return float(np.mean(vals)) if vals else 50.0


def build_team_attacker_requirements(
    team: dict[str, Any],
    teams: Iterable[dict[str, Any]],
    role: str,
) -> dict[str, Any]:
    """Translate team style and league-relative gaps into attacker demands."""
    pct, coverage, cohort_size = _team_percentiles(team, teams)
    possession = _mean([pct["possession"], pct["passes"]]) / 100.0
    directness = _mean([pct["long_balls"], 100.0 - pct["possession"]]) / 100.0
    width = _mean([pct["crosses"], pct["corners_pm"]]) / 100.0
    creation = _mean([pct["big_chances_pm"], pct["xg_pm"], pct["shots_on_target_pm"]]) / 100.0
    pressing = pct["pressing_proxy"] / 100.0

    weights = dict(ROLE_AXIS_WEIGHTS.get(role, ROLE_AXIS_WEIGHTS["AM"]))

    def add(axis: str, amount: float) -> None:
        weights[axis] = weights.get(axis, 0.0) + amount

    add("Passing", 0.08 * possession)
    add("Creativity", 0.05 * possession)
    add("Dribbling", 0.04 * possession)
    add("Progression", 0.05 * possession)
    add("Shooting", 0.06 * directness)
    add("Box Presence", 0.07 * directness)
    add("Progression", 0.04 * directness)

    if role in {"ST", "SS"}:
        add("Box Presence", 0.07 * width)
        add("Finishing", 0.04 * width)
    else:
        add("Progression", 0.07 * width)
        add("Dribbling", 0.06 * width)
        add("Creativity", 0.04 * width)

    add("Finishing", 0.08 * creation)
    add("Box Presence", 0.05 * creation)
    add("Creativity", 0.09 * (1.0 - creation))
    add("Progression", 0.06 * (1.0 - creation))
    add("Pressing", 0.12 * pressing)

    total = sum(weights.values())
    demand_weights = {axis: weights[axis] / total for axis in ATTACKER_AXES}
    w_values = list(demand_weights.values())
    lo, hi = min(w_values), max(w_values)
    requirements = {
        axis: round(35.0 + 50.0 * ((demand_weights[axis] - lo) / (hi - lo if hi > lo else 1.0)), 1)
        for axis in ATTACKER_AXES
    }

    gap = lambda value: max(0.0, 50.0 - value)
    need_raw = {
        "Finishing": _mean([gap(pct["goals_pm"]), max(0.0, pct["miss_rate"] - 50.0)]),
        "Shooting": _mean([gap(pct["shots_on_target_pm"]), gap(pct["xg_pm"])]),
        "Creativity": _mean([gap(pct["big_chances_pm"]), gap(pct["xg_pm"])]),
        "Passing": _mean([gap(pct["passes"]), gap(pct["possession"])]),
        "Progression": _mean([gap(pct["box_touches_pm"]), gap(pct["crosses"])]),
        "Dribbling": _mean([gap(pct["crosses"]), gap(pct["box_touches_pm"])]),
        "Box Presence": _mean([gap(pct["box_touches_pm"]), gap(pct["shots_on_target_pm"])]),
        "Pressing": gap(pct["pressing_proxy"]),
    }
    need_total = sum(need_raw.values())
    if need_total < 10.0:
        # A dominant team can have no clear league-relative weakness.  In that
        # case, do not invent a uniform need that penalises irrelevant ST axes.
        need_weights = dict(demand_weights)
    else:
        gap_weights = {axis: need_raw[axis] / need_total for axis in ATTACKER_AXES}
        need_weights = {
            axis: 0.80 * gap_weights[axis] + 0.20 * demand_weights[axis]
            for axis in ATTACKER_AXES
        }

    return {
        "role": role,
        "requirements": requirements,
        "demand_weights": {axis: round(demand_weights[axis], 4) for axis in ATTACKER_AXES},
        "need_weights": {axis: round(need_weights[axis], 4) for axis in ATTACKER_AXES},
        "team_signals": {
            "Possession": round(possession * 100.0, 1),
            "Directness": round(directness * 100.0, 1),
            "Width": round(width * 100.0, 1),
            "Chance Creation": round(creation * 100.0, 1),
            "Pressing": round(pressing * 100.0, 1),
        },
        "team_metric_percentiles": {key: round(value, 1) for key, value in pct.items()},
        "data_confidence": round(coverage * 100.0, 1),
        "cohort_size": cohort_size,
    }


def score_attacker_team_fit(
    player: dict[str, Any],
    player_profile: dict[str, Any],
    team_profile: dict[str, Any],
) -> dict[str, Any]:
    """Score a player against precomputed player/team role profiles.

    Keeping the scoring step separate lets retrieval rank a large candidate
    pool without rebuilding identical percentile distributions for every row.
    """
    role = str(player_profile.get("comparison_role") or primary_attacker_role(player) or "AM")
    axes = player_profile["axes"]

    # Use the same player-vs-requirement gaps shown in the radar/table. A
    # surplus meets the requirement; a shortfall receives an explicit penalty.
    # This keeps the score and its visual explanation mathematically aligned.
    axis_fit: dict[str, float] = {}
    for axis in ATTACKER_AXES:
        shortfall = max(
            0.0,
            float(team_profile["requirements"][axis]) - float(axes[axis]),
        )
        axis_fit[axis] = float(np.clip(100.0 - 1.6 * shortfall, 0.0, 100.0))

    style_fit = sum(
        axis_fit[axis] * team_profile["demand_weights"][axis]
        for axis in ATTACKER_AXES
    )
    need_fit = sum(
        axis_fit[axis] * team_profile["need_weights"][axis]
        for axis in ATTACKER_AXES
    )
    tactical_fit = 0.70 * style_fit + 0.30 * need_fit

    role_weights = ROLE_AXIS_WEIGHTS.get(role, ROLE_AXIS_WEIGHTS["AM"])
    quality_score = sum(axes[axis] * role_weights[axis] for axis in ATTACKER_AXES)

    minutes = player_profile["minutes"]
    minutes_readiness = min(1.0, math.sqrt(float(minutes) / 900.0)) if minutes else 0.0
    age = _number(player.get("age_at_transfer") or player.get("age")) or 25.0
    if 20 <= age <= 29:
        age_readiness = 1.0
    elif 18 <= age < 20 or 29 < age <= 32:
        age_readiness = 0.80
    else:
        age_readiness = 0.60
    readiness_score = 100.0 * (0.75 * minutes_readiness + 0.25 * age_readiness)

    # Minutes and age indicate sample reliability, not injuries or match
    # fitness, so readiness is reported but excluded from the headline score.
    # Headline compatibility now means tactical alignment only.  Role quality
    # remains useful scouting context, but it must not change whether a player
    # meets the selected team's tactical requirements.
    compatibility_score = tactical_fit
    data_confidence = 0.80 * player_profile["data_confidence"] + 0.20 * team_profile["data_confidence"]

    dim_alignment: list[dict[str, Any]] = []
    for axis in ATTACKER_AXES:
        player_value = float(axes[axis])
        requirement = float(team_profile["requirements"][axis])
        gap_value = player_value - requirement
        match = "strong" if gap_value >= -8.0 else ("moderate" if gap_value >= -22.0 else "weak")
        dim_alignment.append({
            "dimension": axis,
            "player_projected": round(player_value, 1),
            "team_requirement": round(requirement, 1),
            "gap": round(gap_value, 1),
            "match": match,
            "importance": round(team_profile["demand_weights"][axis] * 100.0, 1),
            "requirement_fit": round(axis_fit[axis], 1),
        })

    ranked_axes = sorted(axes.items(), key=lambda item: item[1], reverse=True)
    strengths = [axis for axis, value in ranked_axes if value >= 60.0][:3]
    weak_by_gap = sorted(dim_alignment, key=lambda row: row["gap"])
    weaknesses = [row["dimension"] for row in weak_by_gap if row["gap"] < -12.0][:3]

    return {
        "compatibility_score": round(float(np.clip(compatibility_score, 0.0, 100.0)), 1),
        "components": {
            "tactical_fit": round(tactical_fit, 1),
            "style_fit": round(style_fit, 1),
            "team_need_fit": round(need_fit, 1),
            "quality_score": round(quality_score, 1),
            "readiness_score": round(readiness_score, 1),
            "data_confidence": round(data_confidence, 1),
        },
        "player_profile": player_profile,
        "team_profile": team_profile,
        "dim_alignment": dim_alignment,
        "strengths": strengths,
        "weaknesses": weaknesses,
        "methodology": {
            "version": "attacker-fit-v3.1-tactical-only",
            "headline_score": "tactical_requirement_fit",
            "score_type": "rule-based tactical scouting index, not a transfer-success probability",
            "score_weights": {
                "tactical_requirement_fit": 1.0,
                "role_quality": 0.0,
                "sample_reliability": 0.0,
                "data_confidence": 0.0,
            },
            "tactical_weights": {"role_style": 0.70, "team_need": 0.30},
            "requirement_shortfall_penalty": 1.6,
            "surplus_meets_requirement_without_penalty": True,
            "readiness_definition": "minutes and age sample reliability; not injury or fitness",
            "position_cohort": role,
            "progression_is_proxy": True,
        },
    }


def compute_attacker_team_fit(
    player: dict[str, Any],
    team: dict[str, Any],
    players: Iterable[dict[str, Any]],
    teams: Iterable[dict[str, Any]],
) -> dict[str, Any]:
    """Build role-aware profiles and return the explainable fit index."""
    role = primary_attacker_role(player) or "AM"
    player_profile = build_attacker_profile(player, players, reference_role=role)
    team_profile = build_team_attacker_requirements(team, teams, role)
    return score_attacker_team_fit(player, player_profile, team_profile)
