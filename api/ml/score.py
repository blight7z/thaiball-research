"""
Overall Adaptation Score (0-100).

A weighted blend of the three model predictions plus a tactical-fit term
derived from the player-vs-team style axes. Weights reflect the thesis scoring
philosophy: on-pitch output matters most, but playing-time confidence and
tactical alignment are meaningful modifiers.

Inputs are the *raw* predictions (minutes_ratio, starts_ratio in [0,1],
goal_contributions_per90 ~ [0, 1.2]) and a tactical fit score in [0,100].
"""
from __future__ import annotations

import numpy as np

# Weights (sum to 1.0)
W_GC = 0.36   # goal contributions per 90 (main attacking-output signal)
W_MIN = 0.22  # minutes ratio (trust from the coach)
W_START = 0.18  # starts ratio (importance in the XI)
W_FIT = 0.24  # tactical fit (style alignment)

# Reasonable scale ceilings for normalizing the raw predictions to [0,100].
GC_CEILING = 0.8  # ~0.8 G+A per 90 is elite for Thai League attackers


def overall_score(
    minutes_ratio: float,
    starts_ratio: float,
    goal_contributions_per90: float,
    tactical_fit: float,
) -> float:
    gc_norm = max(0.0, min(100.0, (goal_contributions_per90 / GC_CEILING) * 100.0))
    min_norm = max(0.0, min(100.0, minutes_ratio * 100.0))
    start_norm = max(0.0, min(100.0, starts_ratio * 100.0))
    fit = max(0.0, min(100.0, tactical_fit))

    score = (
        W_GC * gc_norm
        + W_MIN * min_norm
        + W_START * start_norm
        + W_FIT * fit
    )
    # Light quadratic ease so very-high output isn't linearly over-credited.
    score = score * (1.0 - 0.10 * (1.0 - score / 100.0))
    return float(np.clip(round(score, 1), 0.0, 100.0))


def score_band(score: float) -> str:
    """Human-readable verdict band matching the dashboard color logic."""
    if score >= 75:
        return "high"
    if score >= 55:
        return "medium"
    return "low"
