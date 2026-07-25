"""
Style axes for the player-vs-team radar chart.

Each axis is a 0-100 normalized blend of raw per-90 stats. The same axes are
computed for both the player (from `before_*` stats) and the team (from team
metrics) so they can be overlaid on a single Recharts RadarChart.
"""
from __future__ import annotations

from typing import Any

import numpy as np

AXES = ["Passing", "Chance Creation", "Dribbling", "Box Presence", "Defensive Contribution", "Finishing"]


def _f(v: Any, default: float = 0.0) -> float:
    if v is None:
        return default
    try:
        if isinstance(v, str) and v.strip() == "":
            return default
        x = float(v)
        return default if np.isnan(x) else x
    except (TypeError, ValueError):
        return default


def _clip_scale(value: float, lo: float, hi: float) -> float:
    """Map `value` from [lo, hi] into [0, 100], clamped."""
    if hi <= lo:
        return 0.0
    pct = (value - lo) / (hi - lo)
    return max(0.0, min(100.0, pct * 100.0))


def player_style_axes(player: dict[str, Any]) -> dict[str, float]:
    g = _f
    return {
        # Passing: pass accuracy %, scaled across a realistic band.
        "Passing": _clip_scale(g(player.get("before_pass_accuracy"), 70), 55, 92),
        # Chance creation: per-90 chances created.
        "Chance Creation": _clip_scale(g(player.get("before_chances_created_per90"), 1.0), 0.2, 4.0),
        # Dribbling: success rate weighted by volume.
        "Dribbling": _clip_scale(
            g(player.get("before_dribbles_success_rate"), 50)
            * min(1.0, g(player.get("before_dribbles_per90"), 1) / 3.0),
            10, 95,
        ),
        # Box presence: touches in opposition box per 90.
        "Box Presence": _clip_scale(g(player.get("before_touches_in_opposition_box_per90"), 2.0), 0.3, 8.0),
        # Defensive contribution: tackles + interceptions + recoveries per 90.
        "Defensive Contribution": _clip_scale(
            g(player.get("before_tackles_per90"), 0.3)
            + g(player.get("before_interceptions_per90"), 0.3)
            + g(player.get("before_recoveries_per90"), 1.0),
            0.5, 9.0,
        ),
        # Finishing: goals per 90.
        "Finishing": _clip_scale(g(player.get("before_goals_per90"), 0.2), 0.0, 1.0),
    }


def team_style_axes(team: dict[str, Any]) -> dict[str, float]:
    g = _f
    # Big-chance conversion proxies finishing style at the team level.
    bc = g(team.get("big_chances"), 30)
    bcm = g(team.get("big_chances_missed"), 10)
    big_chance_conv = ((bc - bcm) / bc * 100.0) if bc > 0 else 40.0

    return {
        "Passing": _clip_scale(g(team.get("average_possession"), 50), 38, 65),
        "Chance Creation": _clip_scale(g(team.get("big_chances"), 25), 5, 70),
        "Dribbling": _clip_scale(
            g(team.get("accurate_crosses_per_match"), 5) * 6
            + g(team.get("shots_on_target_per_match"), 5) * 2,
            10, 95,
        ),
        "Box Presence": _clip_scale(g(team.get("touches_in_opposition_box"), 400) / 12.0, 5, 100),
        "Defensive Contribution": _clip_scale(
            g(team.get("tackles_per_match"), 12) + g(team.get("interceptions_per_match"), 10),
            12, 35,
        ),
        "Finishing": _clip_scale(big_chance_conv, 25, 75),
    }


def tactical_fit_cosine(player_axes: dict[str, float], team_axes: dict[str, float]) -> float:
    """Cosine similarity of two style vectors, returned as a 0-100 score."""
    keys = AXES
    a = np.array([player_axes.get(k, 0.0) for k in keys], dtype=float)
    b = np.array([team_axes.get(k, 0.0) for k in keys], dtype=float)
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    if na == 0 or nb == 0:
        return 50.0
    sim = float(np.dot(a, b) / (na * nb))
    return max(0.0, min(100.0, sim * 100.0))
