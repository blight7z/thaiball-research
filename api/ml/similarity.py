"""
Player-to-player similarity.

Generalizes the cosine-similarity logic that previously lived inline in
`recommend.py`. Two notions of similarity:

  1. **Style similarity** — cosine over the 6 style axes (Passing, Chance
     Creation, Dribbling, Box Presence, Defensive, Finishing). Fast, coarse,
     mirrors the radar chart.

  2. **Profile similarity** — cosine over a richer normalized stat vector split
     into 7 attribute groups (Finishing, Passing, Dribbling, Chance Creation,
     Box Presence, Defensive, Ball Progression). Used for the detailed
     "Similarity Score breakdown" in candidate-vs-current compare.

`similar_players()` ranks the pool against a target player by style similarity.
"""
from __future__ import annotations

from typing import Any

import numpy as np

from api import data
from api.ml.style import AXES, player_style_axes

# --------------------------------------------------------------------------- #
# Profile attribute groups — richer than the 6 style axes.
# Each group maps to a list of player stat keys whose mean (after min-max
# normalization to the pool) forms that group's contribution to the vector.
# --------------------------------------------------------------------------- #
PROFILE_GROUPS: dict[str, list[str]] = {
    "Finishing": [
        "before_goals_per90",
        "before_goal_involvement",
        "before_shots_on_target_per90",
    ],
    "Passing": [
        "before_accurate_passes_per90",
        "before_pass_accuracy",
        "before_accurate_long_balls_per90",
    ],
    "Dribbling": [
        "before_dribbles_per90",
        "before_dribbles_success_rate",
    ],
    "Chance Creation": [
        "before_chances_created_per90",
        "before_assists_per90",
        "before_successful_crosses_per90",
    ],
    "Box Presence": [
        "before_touches_in_opposition_box_per90",
        "before_touches_per90",
    ],
    "Defensive Contribution": [
        "before_recoveries_per90",
        "before_tackles_per90",
        "before_interceptions_per90",
    ],
    "Ball Progression": [
        "before_chances_created_per90",
        "before_accurate_long_balls_per90",
        "before_successful_crosses_per90",
        "before_dribbles_per90",
    ],
}


# --------------------------------------------------------------------------- #
# Style-axis cosine (reuse recommend.py's logic, but centralized)
# --------------------------------------------------------------------------- #
def style_vector(player_or_axes: dict[str, Any]) -> np.ndarray:
    """6-axis style vector. Accepts either a raw player dict or prebuilt axes."""
    if "Passing" in player_or_axes or "Finishing" in player_or_axes:
        axes = player_or_axes
    else:
        axes = player_style_axes(player_or_axes)
    return np.array([float(axes.get(k, 0.0)) for k in AXES], dtype=float)


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    """Cosine similarity in [0, 1]; returns 0.0 if either vector is zero."""
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    if na == 0 or nb == 0:
        return 0.0
    return float(np.dot(a, b) / (na * nb))


def style_similarity(player_a: dict[str, Any], player_b: dict[str, Any]) -> float:
    """0-100 style similarity from the 6 style axes."""
    va = style_vector(player_a)
    vb = style_vector(player_b)
    return round(cosine_similarity(va, vb) * 100.0, 1)


# --------------------------------------------------------------------------- #
# Profile similarity (richer, grouped)
# --------------------------------------------------------------------------- #
def _group_value(player: dict[str, Any], group: str) -> float:
    """Mean of the group's stat values (NaN-safe)."""
    vals = []
    for k in PROFILE_GROUPS[group]:
        v = player.get(k)
        if v is None:
            continue
        try:
            fv = float(v)
            if not np.isnan(fv):
                vals.append(fv)
        except (TypeError, ValueError):
            continue
    return float(np.mean(vals)) if vals else 0.0


def _profile_vector(player: dict[str, Any]) -> np.ndarray:
    """Vector of the 7 group means."""
    return np.array([_group_value(player, g) for g in PROFILE_GROUPS], dtype=float)


def profile_similarity(
    player_a: dict[str, Any], player_b: dict[str, Any]
) -> dict[str, Any]:
    """Detailed similarity with overall score + per-group breakdown.

    Each group score is 100 - (normalized distance), so higher = more similar.
    Returns: {"overall": float(0-100), "groups": {group: score(0-100)}}.
    """
    vecs_a = _profile_vector(player_a)
    vecs_b = _profile_vector(player_b)
    groups = list(PROFILE_GROUPS.keys())

    # Per-group similarity: invert relative difference.
    group_scores: dict[str, float] = {}
    for i, g in enumerate(groups):
        a, b = float(vecs_a[i]), float(vecs_b[i])
        if a == 0 and b == 0:
            score = 100.0  # both zero → same (trivially similar)
        else:
            denom = max(abs(a), abs(b))
            rel_diff = abs(a - b) / denom if denom > 0 else 0.0
            score = max(0.0, 100.0 - rel_diff * 100.0)
        group_scores[g] = round(score, 1)

    # Overall: cosine of the full vectors, scaled to 0-100.
    overall = round(cosine_similarity(vecs_a, vecs_b) * 100.0, 1)
    return {"overall": overall, "groups": group_scores}


# --------------------------------------------------------------------------- #
# Pool ranking
# --------------------------------------------------------------------------- #
def similar_players(
    player_id: str, *, top_k: int = 5, exclude_self: bool = True
) -> list[dict[str, Any]]:
    """Rank the pool by style similarity to `player_id`.

    Returns list of dicts: {rank, id, name, position, nationality,
    similarity_score (0-100)} sorted descending, truncated to top_k.
    """
    target = data.get_player(player_id)
    if not target:
        return []
    target_vec = style_vector(target)

    rows: list[dict[str, Any]] = []
    for p in data.players():
        if exclude_self and p.get("id") == player_id:
            continue
        sim = cosine_similarity(target_vec, style_vector(p))
        rows.append({
            "id": p.get("id"),
            "name": p.get("name", "?"),
            "position": p.get("position"),
            "nationality": p.get("nationality"),
            "age": p.get("age"),
            "similarity_score": round(sim * 100.0, 1),
        })

    rows.sort(key=lambda r: r["similarity_score"], reverse=True)
    out = []
    for i, r in enumerate(rows[:top_k], start=1):
        r["rank"] = i
        out.append(r)
    return out
