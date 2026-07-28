"""Current attacking-role depth context for a player-team comparison.

This module deliberately keeps squad opportunity outside Tactical Requirement Fit V3.1
headline.  ``players.json`` is an observed attacking-player dataset, not an
official registration list, so its output is useful scouting context but not a
complete depth chart.
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from typing import Any, Iterable

import numpy as np

from api.ml.attacker_profiles import (
    ATTACKER_AXES,
    ROLE_AXIS_WEIGHTS,
    build_attacker_profiles,
    primary_attacker_role,
    role_compatibility,
)


def _normalise_name(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or "").strip().lower())
    text = "".join(character for character in text if not unicodedata.combining(character))
    text = re.sub(r"\b(fc|afc|cf|club|football)\b", " ", text)
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def _quality_for_role(profile: dict[str, Any], role: str) -> float:
    weights = ROLE_AXIS_WEIGHTS.get(role, ROLE_AXIS_WEIGHTS["AM"])
    return float(sum(float(profile["axes"][axis]) * weights[axis] for axis in ATTACKER_AXES))


@lru_cache(maxsize=20)
def _cached_profiles(players_version: int, role: str) -> dict[str, dict[str, Any]]:
    # Local import avoids coupling this pure helper to the data store at module load.
    from api import data

    return build_attacker_profiles(data.players(), reference_role=role)


def build_squad_context(
    player: dict[str, Any],
    team: dict[str, Any],
    players: Iterable[dict[str, Any]],
    *,
    players_version: int | None = None,
) -> dict[str, Any]:
    """Return role depth and opportunity context without changing the V3 score."""
    pool = list(players)
    role = primary_attacker_role(player) or "AM"
    team_key = _normalise_name(team.get("name"))
    candidate_id = str(player.get("id") or "")
    candidate_at_team = _normalise_name(player.get("new_team")) == team_key

    observed_attackers = [
        row
        for row in pool
        if _normalise_name(row.get("new_team")) == team_key
        and primary_attacker_role(row) is not None
    ]
    profiles = (
        _cached_profiles(players_version, role)
        if players_version is not None
        else build_attacker_profiles(pool, reference_role=role)
    )

    role_rows: list[dict[str, Any]] = []
    for row in observed_attackers:
        row_id = str(row.get("id") or "")
        row_role = primary_attacker_role(row)
        if row_id == candidate_id or role_compatibility(role, row_role) < 0.72:
            continue
        profile = profiles.get(row_id)
        if not profile:
            continue
        role_rows.append(
            {
                "player_id": row_id,
                "player_name": row.get("name") or row.get("player_name") or row_id,
                "role": row_role,
                "role_compatibility": round(role_compatibility(role, row_role) * 100.0, 1),
                "role_quality": round(_quality_for_role(profile, role), 1),
                "before_minutes": round(float(profile.get("minutes") or 0.0), 0),
                "data_confidence": round(float(profile.get("data_confidence") or 0.0), 1),
            }
        )
    role_rows.sort(key=lambda row: (row["role_quality"], row["before_minutes"]), reverse=True)

    candidate_profile = profiles.get(candidate_id)
    if candidate_profile is None:
        # The public API normally scores players from this same pool, but keep
        # the helper usable for an external candidate contract as well.
        candidate_profiles = build_attacker_profiles([*pool, player], reference_role=role)
        candidate_profile = candidate_profiles.get(candidate_id)
    candidate_quality = (
        _quality_for_role(candidate_profile, role)
        if candidate_profile is not None
        else 50.0
    )

    qualities = [float(row["role_quality"]) for row in role_rows]
    depth = len(role_rows)
    median_quality = float(np.median(qualities)) if qualities else None
    best_quality = max(qualities) if qualities else None
    reliable_depth = sum(float(row["before_minutes"]) >= 450.0 for row in role_rows)

    if reliable_depth == 0:
        depth_status = "thin"
        depth_label = "No established comparable attacker observed"
        base_opportunity = 88.0
    elif reliable_depth == 1:
        depth_status = "thin"
        depth_label = "Limited established depth"
        base_opportunity = 74.0
    elif reliable_depth == 2:
        depth_status = "balanced"
        depth_label = "Balanced role depth"
        base_opportunity = 58.0
    else:
        depth_status = "crowded"
        depth_label = "Strong competition for this role"
        base_opportunity = 40.0

    quality_adjustment = 0.0
    if median_quality is not None:
        quality_adjustment = float(np.clip(0.45 * (candidate_quality - median_quality), -15.0, 15.0))
    opportunity_score = float(np.clip(base_opportunity + quality_adjustment, 0.0, 100.0))

    return {
        "candidate_role": role,
        "candidate_already_observed_at_team": candidate_at_team,
        "observed_attackers_total": len(observed_attackers),
        "comparable_role_players": depth,
        "reliable_comparable_role_players": reliable_depth,
        "depth_status": depth_status,
        "depth_label": depth_label,
        "candidate_role_quality": round(candidate_quality, 1),
        "current_role_median_quality": round(median_quality, 1) if median_quality is not None else None,
        "current_role_best_quality": round(best_quality, 1) if best_quality is not None else None,
        "candidate_vs_median": round(candidate_quality - median_quality, 1) if median_quality is not None else None,
        "squad_opportunity_score": round(opportunity_score, 1),
        "role_players": role_rows[:6],
        "included_in_compatibility_score": False,
        "coverage_note": (
            "Derived from attackers observed in players.json; this is not an official or complete registered squad."
        ),
        "context_availability": {
            "observed_attacking_depth": True,
            "official_full_squad": False,
            "formation_history": False,
            "manager_style_history": False,
            "injury_availability": False,
        },
    }
