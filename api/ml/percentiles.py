"""
Percentile rankings over the player pool.

Computes how each player's key metrics compare to the rest of the Thai League
pool (152 players). Used by:
  - Compare Players (percentile bars)
  - Player detail (strengths vs. league)

Distribution is built once from `data.players()` and cached at module level.
Call `reset_cache()` to rebuild (e.g. after rebuilding players.json).
"""
from __future__ import annotations

from typing import Any

import numpy as np

from api import data

# The canonical set of metrics ranked against the pool. These cover the key
# dimensions surfaced in compare/scouting UIs: goals, assists, shot quality,
# dribbling, chance creation, box presence, passing, defensive work.
KEY_METRICS: list[str] = [
    "before_goals_per90",
    "before_assists_per90",
    "before_goal_involvement",
    "before_shots_on_target_per90",
    "before_dribbles_per90",
    "before_dribbles_success_rate",
    "before_chances_created_per90",
    "before_touches_in_opposition_box_per90",
    "before_accurate_passes_per90",
    "before_pass_accuracy",
    "before_accurate_long_balls_per90",
    "before_successful_crosses_per90",
    "before_cross_accuracy",
    "before_recoveries_per90",
    "before_tackles_per90",
    "before_interceptions_per90",
    "before_fouls_won_per90",
    "before_aerials_won_per90",
]

# Friendly labels for display
METRIC_LABELS: dict[str, str] = {
    "before_goals_per90": "Goals per 90",
    "before_assists_per90": "Assists per 90",
    "before_goal_involvement": "Goal Involvement per 90",
    "before_shots_on_target_per90": "Shots on Target per 90",
    "before_dribbles_per90": "Dribbles per 90",
    "before_dribbles_success_rate": "Dribble Success %",
    "before_chances_created_per90": "Chances Created per 90",
    "before_touches_in_opposition_box_per90": "Box Touches per 90",
    "before_accurate_passes_per90": "Passes per 90",
    "before_pass_accuracy": "Pass Accuracy %",
    "before_accurate_long_balls_per90": "Long Balls per 90",
    "before_successful_crosses_per90": "Crosses per 90",
    "before_cross_accuracy": "Cross Accuracy %",
    "before_recoveries_per90": "Recoveries per 90",
    "before_tackles_per90": "Tackles per 90",
    "before_interceptions_per90": "Interceptions per 90",
    "before_fouls_won_per90": "Fouls Won per 90",
    "before_aerials_won_per90": "Aerials Won per 90",
}

# --------------------------------------------------------------------------- #
# Internal: build sorted value arrays per metric from the pool
# --------------------------------------------------------------------------- #
_sorted_values: dict[str, np.ndarray] | None = None


def _build() -> dict[str, np.ndarray]:
    global _sorted_values
    if _sorted_values is not None:
        return _sorted_values
    result: dict[str, np.ndarray] = {}
    for metric in KEY_METRICS:
        vals = []
        for p in data.players():
            v = p.get(metric)
            if v is None:
                continue
            try:
                fv = float(v)
                if not np.isnan(fv):
                    vals.append(fv)
            except (TypeError, ValueError):
                continue
        result[metric] = np.sort(vals) if vals else np.array([])
    _sorted_values = result
    return result


def reset_cache() -> None:
    """Rebuild the percentile distribution on next access."""
    global _sorted_values
    _sorted_values = None


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #
def percentile(metric: str, value: float | None) -> float:
    """Percentile rank (0-100) of `value` within the pool for `metric`.

    Uses linear interpolation between sorted ranks. Returns 0.0 for unknown
    metrics or null values.
    """
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return 0.0
    arr = _build().get(metric)
    if arr is None or len(arr) == 0:
        return 0.0
    try:
        v = float(value)
    except (TypeError, ValueError):
        return 0.0
    if np.isnan(v):
        return 0.0
    # Count how many pool values are strictly below, then interpolate.
    n = len(arr)
    # rank: position where v would insert (0..n)
    idx = int(np.searchsorted(arr, v, side="left"))
    if idx == 0:
        # v below or equal to minimum
        if n > 0 and arr[0] == v:
            return 0.0 + (0.5) / n * 100  # exactly the min
        return 0.0
    if idx >= n:
        return 100.0
    # Interpolate between arr[idx-1] and arr[idx]
    lo, hi = float(arr[idx - 1]), float(arr[idx])
    if hi == lo:
        frac = 0.0
    else:
        frac = (v - lo) / (hi - lo)
    # Percentile: (idx-1 + frac) / (n-1) * 100
    rank_pos = (idx - 1) + frac
    if n == 1:
        return 100.0 if v >= arr[0] else 0.0
    return round(rank_pos / (n - 1) * 100.0, 1)


def player_percentiles(player: dict[str, Any]) -> dict[str, float]:
    """All KEY_METRICS → percentile (0-100) for one player."""
    return {m: percentile(m, player.get(m)) for m in KEY_METRICS}


def league_distribution() -> dict[str, dict[str, float]]:
    """Quartile summary of the pool per metric: p25, p50, p75, mean."""
    out: dict[str, dict[str, float]] = {}
    dist = _build()
    for metric, arr in dist.items():
        if len(arr) == 0:
            out[metric] = {"p25": 0.0, "p50": 0.0, "p75": 0.0, "mean": 0.0, "n": 0}
            continue
        out[metric] = {
            "p25": round(float(np.percentile(arr, 25)), 3),
            "p50": round(float(np.percentile(arr, 50)), 3),
            "p75": round(float(np.percentile(arr, 75)), 3),
            "mean": round(float(arr.mean()), 3),
            "n": int(len(arr)),
        }
    return out
