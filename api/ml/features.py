"""
Feature engineering for inference.

This module mirrors Fotmob/DataPlayer/build_training_dataset.py sections 6-10 so
that the feature dict handed to the trained models matches the training schema
exactly. Input is a flat dict of *raw* player stats (the `before_*` columns from
fotmob_cleaned_for_training.csv) plus a flat dict of team metrics.

The output is a single dict keyed by the full ~71 feature names:
    - context features        (input_*, *_encoded)
    - player features         (before_*_per90, feat_*)
    - team features           (team_*, incl. engineered)
    - interaction features    (interaction_*)
"""
from __future__ import annotations

from typing import Any

import numpy as np

from api.core.positions import normalize_position as _norm_pos

# Thai League 1 reference rating (used for league-gap interaction feature).
THAI_LEAGUE_RATING = 67.18

# ------------------------------------------------------------------ #
# Column ordering — canonical "all features" list used in mock mode
# ------------------------------------------------------------------ #
# Keep this aligned with build_training_dataset.py.

CONTEXT_FEATURES = [
    "input_age_at_transfer",
    "age_at_transfer",  # training CSV variant (input_ prefix stripped)
    "input_old_league_rating",
    "input_old_league_tier",
    "input_old_league_global_rank",
    "position_encoded",
    "quota_encoded",
]

PLAYER_FEATURES = [
    "before_goals_per90", "before_assists_per90", "before_rating",
    "before_chances_created_per90", "before_shots_per90", "before_shots_on_target_per90",
    "before_touches_per90", "before_touches_in_opposition_box_per90",
    "before_dribbles_per90", "before_dribbles_success_rate",
    "before_accurate_passes_per90", "before_pass_accuracy",
    "before_accurate_long_balls_per90", "before_long_ball_accuracy",
    "before_cross_accuracy", "before_successful_crosses_per90",
    "before_tackles_per90", "before_interceptions_per90",
    "before_recoveries_per90", "before_defensive_actions_per90",
    "before_duels_won_per90", "before_aerials_won_per90",
    "before_fouls_committed_per90", "before_fouls_won_per90",
    "before_dispossessed_per90", "before_dribbled_past_per90",
    "before_clean_sheets_per90",
    "before_yellow_cards_per90", "before_red_cards_per90",
    "before_minutes", "before_matches",
    "feat_goal_contributions_per90", "feat_shot_accuracy",
    "feat_chance_creation_rate", "feat_dribble_efficiency",
    "feat_box_touch_rate", "feat_minutes_per_match",
    "feat_starts_ratio_before", "feat_defensive_per90", "feat_duels_won_per90",
    "feat_league_adj_productivity",
]

# team_* features produced by merging + engineering. The raw stat names:
TEAM_STAT_KEYS = [
    "goals_per_match", "goals_conceded_per_match", "average_possession",
    "big_chances", "big_chances_missed", "expected_goals", "xg_conceded",
    "xg_difference", "fotmob_rating", "accurate_passes_per_match",
    "accurate_crosses_per_match", "accurate_long_balls_per_match",
    "shots_on_target_per_match", "tackles_per_match", "interceptions_per_match",
    "clean_sheets",
    "corners", "fouls_per_match", "saves_per_match",
    "touches_in_opposition_box",
]
TEAM_ENGINEERED = [
    "team_goal_difference", "team_xg_overperformance",
    "team_big_chance_conversion", "team_defensive_strength",
]

INTERACTION_FEATURES = [
    "interaction_pass_fit", "interaction_creation_fit",
    "interaction_box_presence_fit", "interaction_goal_fit",
    "interaction_defensive_fit", "interaction_dribble_possession_fit",
    "interaction_league_gap",
]

ALL_FEATURES: list[str] = CONTEXT_FEATURES + PLAYER_FEATURES + [
    f"team_{k}" for k in TEAM_STAT_KEYS
] + TEAM_ENGINEERED + INTERACTION_FEATURES


# ------------------------------------------------------------------ #
# Position / quota encodings (must match clean_for_training.py)
# ------------------------------------------------------------------ #
POSITION_MAP = {
    # canonical short codes -> integer codes (must match clean_for_training.py)
    "ST": 0, "SS": 1, "AM": 2, "LW": 3, "RW": 4,
    # legacy full names (kept for backward compat with old artifacts)
    "Centre-Forward": 0, "Second Striker": 1, "Attacking Midfield": 2,
    "Left Winger": 3, "Right Winger": 4,
    "AMF": 2, "CF": 0,
}
QUOTA_MAP = {"thai": 0, "asean": 1, "foreign": 2}


def _f(value: Any, default: float = float("nan")) -> float:
    """Coerce a possibly-missing stat into a float (NaN if absent/blank)."""
    if value is None:
        return default
    try:
        if isinstance(value, str) and value.strip() == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _safe_div(a: float, b: float) -> float:
    if b in (0.0, float("nan")) or np.isnan(b) or b == 0:
        return float("nan")
    return a / b


# ------------------------------------------------------------------ #
# Main builder
# ------------------------------------------------------------------ #
def build_features(
    player: dict[str, Any],
    team: dict[str, Any],
    *,
    feature_order: list[str] | None = None,
) -> dict[str, float]:
    """Build the full feature dict for one (player, team) pair.

    Args:
        player: raw player stats dict (keys are `before_*` and `input_*`).
        team:   raw team metrics dict (keys are the TEAM_STAT_KEYS names).
        feature_order: optional explicit ordering; defaults to ALL_FEATURES.

    Returns:
        dict mapping every feature name in `feature_order` to a float (NaN if
        unavailable). This dict is then turned into a 1-row DataFrame and fed
        through the imputer + selected-feature subset.
    """
    g = _f  # alias for readability
    feats: dict[str, float] = {}

    # ---------- Context ----------
    feats["input_age_at_transfer"] = g(player.get("age"), g(player.get("input_age_at_transfer")))
    # Some training CSVs store this as `age_at_transfer` (input_ stripped).
    feats["age_at_transfer"] = feats["input_age_at_transfer"]
    feats["input_old_league_rating"] = g(player.get("old_league_rating"), g(player.get("input_old_league_rating")))
    feats["input_old_league_tier"] = g(player.get("old_league_tier"), g(player.get("input_old_league_tier")))
    feats["input_old_league_global_rank"] = g(player.get("old_league_global_rank"), g(player.get("input_old_league_global_rank")))
    feats["position_encoded"] = float(
        POSITION_MAP.get(
            _norm_pos(player.get("position") or player.get("input_position")),
            POSITION_MAP.get(
                str(player.get("position", "")).upper(), 2),
        )
    )
    feats["quota_encoded"] = float(
        QUOTA_MAP.get(
            str(
                player.get("quota_status")
                or player.get("quota")
                or player.get("input_quota_status")
                or ""
            ).lower(),
            2,
        )
    )

    # ---------- Player raw per-90 (taken directly from input) ----------
    for col in PLAYER_FEATURES:
        if col.startswith("feat_"):
            continue  # engineered below
        feats[col] = g(player.get(col))

    # ---------- Player engineered (feat_*) ----------
    before_goals = g(player.get("before_goals_per90"), g(player.get("before_goals")))
    before_assists = g(player.get("before_assists_per90"), g(player.get("before_assists")))
    before_min90 = g(player.get("before_minutes")) / 90.0
    feats["feat_goal_contributions_per90"] = (
        before_goals + before_assists
        if not np.isnan(before_goals) and not np.isnan(before_assists) and before_min90 and not np.isnan(before_min90)
        else g(player.get("before_goals_per90", 0.0)) + g(player.get("before_assists_per90", 0.0))
    )

    sot = g(player.get("before_shots_on_target_per90"), g(player.get("before_shots_on_target")))
    shots = g(player.get("before_shots_per90"), g(player.get("before_shots")))
    feats["feat_shot_accuracy"] = _safe_div(sot, shots)

    cc = g(player.get("before_chances_created_per90"), g(player.get("before_chances_created")))
    touches = g(player.get("before_touches_per90"), g(player.get("before_touches")))
    feats["feat_chance_creation_rate"] = _safe_div(cc, touches)

    drib = g(player.get("before_dribbles_per90"), g(player.get("before_dribbles")))
    drib_rate = g(player.get("before_dribbles_success_rate"), 100.0)
    feats["feat_dribble_efficiency"] = _safe_div(drib * drib_rate / 100.0, touches)

    box = g(player.get("before_touches_in_opposition_box_per90"), g(player.get("before_touches_in_opposition_box")))
    feats["feat_box_touch_rate"] = _safe_div(box, touches)

    feats["feat_minutes_per_match"] = _safe_div(
        g(player.get("before_minutes")),
        g(player.get("before_matches")),
    )
    feats["feat_starts_ratio_before"] = _safe_div(
        g(player.get("before_started")),
        g(player.get("before_matches")),
    )
    feats["feat_defensive_per90"] = g(player.get("before_defensive_actions_per90"))
    feats["feat_duels_won_per90"] = g(player.get("before_duels_won_per90"))
    old_tier = feats["input_old_league_tier"]
    feats["feat_league_adj_productivity"] = _safe_div(
        feats["feat_goal_contributions_per90"],
        old_tier,
    )

    # ---------- Team raw + engineered ----------
    for k in TEAM_STAT_KEYS:
        feats[f"team_{k}"] = g(team.get(k))

    goals_pm = g(team.get("goals_per_match"))
    conc_pm = g(team.get("goals_conceded_per_match"))
    xg = g(team.get("expected_goals"))
    bc = g(team.get("big_chances"))
    bcm = g(team.get("big_chances_missed"))
    feats["team_goal_difference"] = (goals_pm - conc_pm) if not (np.isnan(goals_pm) or np.isnan(conc_pm)) else float("nan")
    feats["team_xg_overperformance"] = (goals_pm - xg) if not (np.isnan(goals_pm) or np.isnan(xg)) else float("nan")
    feats["team_big_chance_conversion"] = _safe_div(bc - bcm, bc)
    feats["team_defensive_strength"] = _safe_div(1.0, conc_pm)

    # ---------- Interaction ----------
    pass_acc = g(player.get("before_pass_accuracy"))
    poss = g(team.get("average_possession"))
    feats["interaction_pass_fit"] = abs(pass_acc - poss) if not (np.isnan(pass_acc) or np.isnan(poss)) else float("nan")

    cc_p = g(player.get("before_chances_created_per90"))
    feats["interaction_creation_fit"] = _safe_div(cc_p, bc)

    box_p = g(player.get("before_touches_in_opposition_box_per90"))
    t_box = g(team.get("touches_in_opposition_box"))
    feats["interaction_box_presence_fit"] = _safe_div(box_p, t_box)

    goals_p = g(player.get("before_goals_per90"))
    feats["interaction_goal_fit"] = _safe_div(goals_p, goals_pm)

    tack_p = g(player.get("before_tackles_per90"))
    t_tack = g(team.get("tackles_per_match"))
    feats["interaction_defensive_fit"] = _safe_div(tack_p, t_tack)

    feats["interaction_dribble_possession_fit"] = (
        drib * poss / 100.0 if not (np.isnan(drib) or np.isnan(poss)) else float("nan")
    )

    old_rating = g(player.get("old_league_rating"))
    feats["interaction_league_gap"] = (
        old_rating - THAI_LEAGUE_RATING if not np.isnan(old_rating) else float("nan")
    )

    # ---------- Order output ----------
    order = feature_order or ALL_FEATURES
    return {name: feats.get(name, float("nan")) for name in order}
