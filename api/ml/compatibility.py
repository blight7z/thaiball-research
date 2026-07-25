"""
Team Compatibility Engine
=========================

The current public scorer uses the position-aware attacker profile in
``attacker_profiles.py``.  It compares ST/SS/AM/LW/RW percentiles with team
demands from the same league-season and reports confidence separately.

The older 13-to-10 relevance-matrix helpers remain in this module only for
backwards compatibility and historical comparison; nationality/culture is not
used by the current score.
"""
from __future__ import annotations

import logging
from typing import Any

import numpy as np

from api import data
from api.ml.attacker_profiles import compute_attacker_team_fit
from api.ml.squad_context import build_squad_context
from api.ml.style import _clip_scale, _f

logger = logging.getLogger("api.compatibility")

# ---------------------------------------------------------------------------
# Player Style Dimensions (13)
# ---------------------------------------------------------------------------
PLAYER_DIM_NAMES: list[str] = [
    "Finishing",
    "Shooting",
    "Creativity",
    "Passing",
    "Progression",
    "Dribbling",
    "Crossing",
    "Box Presence",
    "Pressing",
    "Defensive Work Rate",
    "Aerial",
    "Physicality",
    "Possession",
]

# ---------------------------------------------------------------------------
# Team Style Dimensions (10)
# ---------------------------------------------------------------------------
TEAM_DIM_NAMES: list[str] = [
    "Possession Style",
    "Direct Play",
    "Wing Play",
    "Attacking Intensity",
    "Chance Creation",
    "Finishing Quality",
    "Pressing Intensity",
    "Defensive Solidity",
    "Set Piece Threat",
    "Box Occupation",
]

# ---------------------------------------------------------------------------
# Relevance Matrix R  (10 team dims × 13 player dims)
# Each row describes how much each player dimension contributes to that team dim.
# Rows must sum to 1.0.
# Columns: [Finishing, Shooting, Creativity, Passing, Progression, Dribbling,
#            Crossing, BoxPresence, Pressing, DefWorkRate, Aerial, Physicality, Possession]
# ---------------------------------------------------------------------------
RELEVANCE_MATRIX: np.ndarray = np.array(
    [
        # Possession Style
        [0.00, 0.00, 0.10, 0.35, 0.20, 0.05, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.30],
        # Direct Play
        [0.05, 0.05, 0.00, 0.15, 0.10, 0.00, 0.10, 0.10, 0.00, 0.05, 0.25, 0.15, 0.00],
        # Wing Play
        [0.00, 0.00, 0.15, 0.10, 0.10, 0.20, 0.35, 0.00, 0.00, 0.00, 0.00, 0.00, 0.10],
        # Attacking Intensity
        [0.20, 0.20, 0.15, 0.05, 0.10, 0.10, 0.00, 0.15, 0.05, 0.00, 0.00, 0.00, 0.00],
        # Chance Creation
        [0.05, 0.05, 0.35, 0.15, 0.10, 0.10, 0.15, 0.00, 0.00, 0.00, 0.00, 0.00, 0.05],
        # Finishing Quality
        [0.45, 0.20, 0.05, 0.00, 0.00, 0.00, 0.00, 0.25, 0.00, 0.00, 0.05, 0.00, 0.00],
        # Pressing Intensity
        [0.00, 0.00, 0.00, 0.00, 0.05, 0.00, 0.00, 0.00, 0.45, 0.25, 0.00, 0.20, 0.05],
        # Defensive Solidity
        [0.00, 0.00, 0.00, 0.05, 0.00, 0.00, 0.00, 0.00, 0.15, 0.40, 0.15, 0.15, 0.10],
        # Set Piece Threat
        [0.10, 0.05, 0.05, 0.05, 0.00, 0.00, 0.15, 0.10, 0.00, 0.00, 0.40, 0.10, 0.00],
        # Box Occupation
        [0.20, 0.15, 0.05, 0.00, 0.05, 0.10, 0.00, 0.35, 0.05, 0.00, 0.05, 0.00, 0.00],
    ],
    dtype=float,
)


# ---------------------------------------------------------------------------
# ASEAN / cultural groups for adaptation score
# ---------------------------------------------------------------------------
_ASEAN = {"Thailand", "Cambodia", "Laos", "Myanmar", "Vietnam", "Philippines",
           "Malaysia", "Indonesia", "Singapore", "Brunei", "Timor-Leste"}
_EAST_ASIAN = {"Japan", "South Korea", "China", "Hong Kong", "Taiwan",
               "North Korea", "Mongolia"}
_AFRICAN = {"Nigeria", "Ghana", "Senegal", "Cameroon", "Ivory Coast",
            "Egypt", "Morocco", "South Africa", "Kenya", "Ethiopia",
            "Uganda", "Tanzania", "Zambia", "Zimbabwe", "Mozambique",
            "Rwanda", "Congo", "Mali", "Burkina Faso", "Guinea",
            "Liberia", "Sierra Leone", "Gambia", "Tunisia", "Algeria"}

_THAI_ASIAN_LEAGUES = {"Thai League", "Thai League 1", "Thai League 2"}

# ---------------------------------------------------------------------------
# Helper — safe per90 key lookup
# ---------------------------------------------------------------------------
def _p(player: dict[str, Any], key: str, default: float = 0.0) -> float:
    """Get a player before_* stat safely."""
    return _f(player.get(f"before_{key}"), default)


# ---------------------------------------------------------------------------
# 1. Player Style Vector
# ---------------------------------------------------------------------------
def compute_player_style_vector(player: dict[str, Any]) -> np.ndarray:
    """
    Build the 13-dim Player Style Vector from before_* per90 stats.

    Each dimension is a weighted blend of normalized stats in [0, 1].
    Returns np.ndarray of shape (13,).
    """
    # _clip_scale returns 0-100; divide by 100 to get [0, 1] for vector math
    def cs(v: float, lo: float, hi: float) -> float:
        return _clip_scale(v, lo, hi) / 100.0

    # — stat values (per90 where appropriate, raw% for accuracy stats) —
    goals        = cs(_p(player, "goals_per90"),                      0.0,  1.0)
    xg           = cs(_p(player, "xg_per90"),                         0.0,  0.9)
    sot          = cs(_p(player, "shots_on_target_per90"),             0.0,  3.0)
    xgot         = cs(_p(player, "xgot_per90"),                       0.0,  0.8)
    pen_g        = cs(_p(player, "penalty_goals_per90"),               0.0,  0.3)

    shots        = cs(_p(player, "shots_per90"),                       0.0,  5.0)
    xg_np        = cs(_p(player, "xg_excl_penalty_per90"),             0.0,  0.8)

    xa           = cs(_p(player, "xa_per90"),                          0.0,  0.5)
    chances      = cs(_p(player, "chances_created_per90"),             0.0,  4.0)
    big_c        = cs(_p(player, "big_chances_created_per90"),         0.0,  1.5)
    assists      = cs(_p(player, "assists_per90"),                     0.0,  0.5)

    acc_passes   = cs(_p(player, "accurate_passes_per90"),             10.0, 80.0)
    pass_acc     = cs(_p(player, "pass_accuracy"),                     50.0, 95.0)
    long_balls   = cs(_p(player, "accurate_long_balls_per90"),         0.0,  8.0)
    lb_acc       = cs(_p(player, "long_ball_accuracy"),                20.0, 80.0)

    touches      = cs(_p(player, "touches_per90"),                     20.0, 100.0)
    dribbles     = cs(_p(player, "dribbles_per90"),                    0.0,  5.0)
    drib_sr      = cs(_p(player, "dribbles_success_rate"),             20.0, 80.0)
    fouls_won    = cs(_p(player, "fouls_won_per90"),                   0.0,  4.0)
    # dispossessed is inverted: lower = better ball retention
    dispossessed = 1.0 - cs(_p(player, "dispossessed_per90"),          0.0,  4.0)

    crosses      = cs(_p(player, "successful_crosses_per90"),          0.0,  3.0)
    cross_acc    = cs(_p(player, "cross_accuracy"),                    10.0, 60.0)

    box_touches  = cs(_p(player, "touches_in_opposition_box_per90"),   0.0,  8.0)
    headed_shots = cs(_p(player, "headed_shots_per90"),                0.0,  1.5)

    poss_3rd     = cs(_p(player, "possession_won_final_3rd_per90"),    0.0,  2.0)
    recoveries   = cs(_p(player, "recoveries_per90"),                  0.0,  8.0)
    tackles      = cs(_p(player, "tackles_per90"),                     0.0,  5.0)

    def_actions  = cs(_p(player, "defensive_actions_per90"),           0.0, 10.0)
    intercepts   = cs(_p(player, "interceptions_per90"),               0.0,  3.0)
    blocks       = cs(_p(player, "blocked_scoring_attempt_per90"),     0.0,  1.0)
    clearances   = cs(_p(player, "clearances_per90"),                  0.0,  6.0)

    aerials      = cs(_p(player, "aerials_won_per90"),                 0.0,  5.0)
    duels_won    = cs(_p(player, "duels_won_per90"),                   0.0, 10.0)
    fouls_comm   = cs(_p(player, "fouls_committed_per90"),             0.0,  4.0)

    dims = np.array([
        # 0 Finishing
        0.30*goals + 0.25*xg + 0.20*sot + 0.15*xgot + 0.10*pen_g,
        # 1 Shooting
        0.40*shots + 0.30*sot + 0.30*xg_np,
        # 2 Creativity
        0.30*xa + 0.25*chances + 0.25*big_c + 0.20*assists,
        # 3 Passing
        0.35*acc_passes + 0.30*pass_acc + 0.20*long_balls + 0.15*lb_acc,
        # 4 Progression
        0.30*touches + 0.25*acc_passes + 0.25*dribbles + 0.20*long_balls,
        # 5 Dribbling
        0.35*dribbles + 0.30*drib_sr + 0.20*fouls_won + 0.15*dispossessed,
        # 6 Crossing
        0.50*crosses + 0.50*cross_acc,
        # 7 Box Presence
        0.45*box_touches + 0.30*xg + 0.25*headed_shots,
        # 8 Pressing
        0.40*poss_3rd + 0.30*recoveries + 0.30*tackles,
        # 9 Defensive Work Rate
        0.30*def_actions + 0.20*tackles + 0.20*intercepts + 0.15*blocks + 0.15*clearances,
        # 10 Aerial
        0.50*aerials + 0.30*headed_shots + 0.20*clearances,
        # 11 Physicality
        0.35*duels_won + 0.25*aerials + 0.20*fouls_comm + 0.20*fouls_won,
        # 12 Possession
        0.30*touches + 0.30*acc_passes + 0.25*pass_acc + 0.15*drib_sr,
    ], dtype=float)

    return np.clip(dims, 0.0, 1.0)


# ---------------------------------------------------------------------------
# 2. Team Style Vector
# ---------------------------------------------------------------------------
def compute_team_style_vector(team: dict[str, Any]) -> np.ndarray:
    """
    Build the 10-dim Team Style Vector from team aggregate stats (per-match).

    Returns np.ndarray of shape (10,).
    """
    # _clip_scale returns 0-100; divide by 100 to get [0, 1] for vector math
    def cs(v: float, lo: float, hi: float) -> float:
        return _clip_scale(v, lo, hi) / 100.0

    def _t(key: str, default: float = 0.0) -> float:
        return _f(team.get(key), default)

    mp = max(1.0, _t("matches_played", 30.0))

    possession    = _t("average_possession", 50.0)
    acc_passes    = _t("accurate_passes_per_match", 300.0)
    fouls         = _t("fouls_per_match", 12.0)
    long_balls    = _t("accurate_long_balls_per_match", 25.0)
    clearances    = _t("clearances_per_match", 18.0)
    crosses       = _t("accurate_crosses_per_match", 5.0)
    corners       = _t("corners", 150.0)
    shots_ot      = _t("shots_on_target_per_match", 5.0)
    box_touches   = _t("touches_in_opposition_box", 600.0) / mp
    big_chances   = _t("big_chances", 35.0)
    xg            = _t("expected_goals", 45.0)
    set_piece_g   = _t("set_piece_goals", 10.0)
    goals_scored  = _t("goals_per_match", 1.5)
    big_ch_missed = _t("big_chances_missed", 10.0)
    poss_3rd      = _t("possession_won_final_3rd_per_match", 2.5)
    tackles       = _t("tackles_per_match", 12.0)
    interceptions = _t("interceptions_per_match", 7.0)
    goals_conc    = _t("goals_conceded_per_match", 1.5)
    clean_sheets  = _t("clean_sheets", 8.0)
    xg_conceded   = _t("xg_conceded", 38.0)
    saves         = _t("saves_per_match", 3.5)

    # Finishing quality: ratio of big chances missed (inverted)
    bc_miss_ratio = (big_ch_missed / big_chances) if big_chances > 0 else 0.5
    bc_miss_ratio = float(np.clip(bc_miss_ratio, 0.0, 1.0))

    dims = np.array([
        # 0 Possession Style
        (0.40 * cs(possession, 38, 65)
         + 0.35 * cs(acc_passes, 180, 460)
         + 0.25 * (1.0 - cs(fouls, 9, 16))),
        # 1 Direct Play
        (0.45 * cs(long_balls, 18, 36)
         + 0.30 * (1.0 - cs(possession, 38, 65))
         + 0.25 * cs(clearances, 9, 26)),
        # 2 Wing Play
        (0.55 * cs(crosses, 3, 8)
         + 0.45 * cs(corners, 100, 230)),
        # 3 Attacking Intensity
        (0.30 * cs(shots_ot, 2.5, 9)
         + 0.30 * cs(box_touches, 25, 80)
         + 0.25 * cs(big_chances, 10, 70)
         + 0.15 * cs(corners, 100, 230)),
        # 4 Chance Creation
        (0.35 * cs(big_chances, 10, 70)
         + 0.35 * cs(xg, 20, 80)
         + 0.15 * cs(crosses, 3, 8)
         + 0.15 * cs(set_piece_g, 3, 22)),
        # 5 Finishing Quality
        (0.40 * cs(goals_scored, 0.5, 3.5)
         + 0.30 * (1.0 - bc_miss_ratio)
         + 0.30 * cs(xg, 20, 80)),
        # 6 Pressing Intensity
        (0.40 * cs(poss_3rd, 1.2, 4.5)
         + 0.30 * cs(tackles, 9, 15)
         + 0.30 * cs(interceptions, 5, 10)),
        # 7 Defensive Solidity
        (0.30 * (1.0 - cs(goals_conc, 0.5, 2.5))
         + 0.25 * cs(clean_sheets / mp, 0, 0.5)
         + 0.25 * (1.0 - cs(xg_conceded, 20, 55))
         + 0.20 * cs(saves, 1.5, 5.5)),
        # 8 Set Piece Threat
        (0.50 * cs(set_piece_g, 3, 22)
         + 0.30 * cs(corners, 100, 230)
         + 0.20 * cs(crosses, 3, 8)),
        # 9 Box Occupation
        (0.50 * cs(box_touches, 25, 80)
         + 0.30 * cs(big_chances, 10, 70)
         + 0.20 * cs(shots_ot, 2.5, 9)),
    ], dtype=float)

    return np.clip(dims, 0.0, 1.0)


# ---------------------------------------------------------------------------
# 3. Position-specific weight vector (10,) for team dimensions
# ---------------------------------------------------------------------------
_POS_WEIGHTS: dict[str, np.ndarray] = {}


def _position_weights(position: str | None) -> np.ndarray:
    """
    Return a (10,) weight vector biasing which team dimensions matter most
    for a given player position. Vector is normalized to sum = 1.

    Team dim indices:
      0=Possession Style, 1=Direct Play, 2=Wing Play, 3=Attacking Intensity,
      4=Chance Creation, 5=Finishing Quality, 6=Pressing Intensity,
      7=Defensive Solidity, 8=Set Piece Threat, 9=Box Occupation
    """
    uniform = np.ones(10, dtype=float) / 10.0

    if not position:
        return uniform

    pos = position.lower()

    # Forward / striker
    if any(k in pos for k in ("striker", "centre-forward", "forward", " st", "-st",
                               "second striker", "cf")):
        w = np.array([0.05, 0.05, 0.05, 0.15, 0.10, 0.25, 0.05, 0.05, 0.10, 0.15], dtype=float)

    # Winger
    elif any(k in pos for k in ("winger", "wing", "right winger", "left winger",
                                 " rw", " lw", "-rw", "-lw")):
        w = np.array([0.05, 0.05, 0.25, 0.15, 0.20, 0.05, 0.10, 0.05, 0.05, 0.05], dtype=float)

    # Attacking / central midfielder
    elif any(k in pos for k in ("attacking mid", "cam", "am ", "trequartista",
                                 "shadow striker", "number 10")):
        w = np.array([0.10, 0.05, 0.10, 0.10, 0.25, 0.10, 0.10, 0.05, 0.05, 0.10], dtype=float)

    # Central midfielder
    elif any(k in pos for k in ("central mid", " cm", "-cm", "box-to-box",
                                 "central midfield")):
        w = np.array([0.15, 0.05, 0.05, 0.05, 0.15, 0.05, 0.20, 0.10, 0.05, 0.15], dtype=float)

    # Defensive / holding midfielder
    elif any(k in pos for k in ("defensive mid", "holding", "cdm", "dm ",
                                 "-dm", "anchor")):
        w = np.array([0.10, 0.05, 0.05, 0.05, 0.10, 0.05, 0.25, 0.20, 0.05, 0.10], dtype=float)

    # Full-back / wing-back
    elif any(k in pos for k in ("back", "fullback", "wingback", "rb", "lb",
                                 "right back", "left back", "wing back")):
        w = np.array([0.05, 0.05, 0.20, 0.05, 0.10, 0.05, 0.15, 0.20, 0.05, 0.10], dtype=float)

    # Centre-back / defender
    elif any(k in pos for k in ("centre-back", "center-back", "cb ", "-cb",
                                 "central defender", "defender")):
        w = np.array([0.05, 0.15, 0.05, 0.05, 0.05, 0.05, 0.15, 0.25, 0.15, 0.05], dtype=float)

    else:
        return uniform

    total = w.sum()
    return w / total if total > 0 else uniform


# ---------------------------------------------------------------------------
# 4. Style Similarity (Hybrid Cosine + Euclidean)
# ---------------------------------------------------------------------------
def compute_style_similarity(
    p_vec: np.ndarray,
    t_vec: np.ndarray,
    pos_weights: np.ndarray,
) -> float:
    """
    Compute style similarity between player vector (13-dim) and team vector (10-dim).

    Steps:
      1. Project player into team space: p_proj = R @ p_vec  (shape 10)
      2. Apply position weights to both
      3. Compute 60% weighted cosine + 40% normalised euclidean
    Returns: float in [0, 100]
    """
    p_proj = RELEVANCE_MATRIX @ p_vec  # (10,)

    # Apply position weights
    pw = pos_weights
    p_w = p_proj * pw
    t_w = t_vec * pw

    # --- Cosine similarity (shape / direction match) ---
    na = np.linalg.norm(p_w)
    nb = np.linalg.norm(t_w)
    if na < 1e-9 or nb < 1e-9:
        cosine_sim = 0.5
    else:
        cosine_sim = float(np.clip(np.dot(p_w, t_w) / (na * nb), 0.0, 1.0))

    # --- Normalised Euclidean (magnitude/distance penalty) ---
    # Max possible distance when one vec is 0 and other is 1 everywhere = sqrt(10)
    euc = float(np.linalg.norm(p_proj - t_vec)) / np.sqrt(10.0)
    euc_sim = 1.0 - float(np.clip(euc, 0.0, 1.0))

    # --- Mean absolute error penalty ---
    # Penalises cases where player is consistently below team requirements
    mae = float(np.mean(np.abs(p_proj - t_vec)))
    mae_sim = 1.0 - float(np.clip(mae / 0.5, 0.0, 1.0))  # 0.5 = half-scale gap = 0

    # Blend: 40% shape, 30% distance, 30% magnitude gap
    hybrid = 0.40 * cosine_sim + 0.30 * euc_sim + 0.30 * mae_sim
    return float(np.clip(hybrid * 100.0, 0.0, 100.0))


# ---------------------------------------------------------------------------
# 5. Quality Score
# ---------------------------------------------------------------------------
def compute_quality_score(player: dict[str, Any], _team: dict[str, Any]) -> float:
    """
    Estimates the player's performance quality relative to Thai League level.

    Components:
      40% — FotMob rating percentile in previous league
      30% — League strength ratio (old_league_rating / Thai League ~70)
      30% — Playing time (before_minutes / 2700 full-season)
    Returns: float in [0, 100]
    """
    rating_pct = float(np.clip(_f(player.get("before_rating_percentile"), 50.0), 0.0, 100.0))

    old_rating = _f(player.get("old_league_rating"), 65.0)
    league_ratio = float(np.clip(old_rating / 70.0, 0.0, 1.0))

    minutes = _f(player.get("before_minutes"), 900.0)
    minutes_score = float(np.clip(minutes / 2700.0, 0.0, 1.0))

    score = 0.40 * rating_pct + 0.30 * league_ratio * 100.0 + 0.30 * minutes_score * 100.0
    return float(np.clip(round(score, 1), 0.0, 100.0))


# ---------------------------------------------------------------------------
# 6. Adaptation Score
# ---------------------------------------------------------------------------
def compute_adaptation_score(player: dict[str, Any]) -> float:
    """
    Rule-based score estimating how easily the player will adapt to Thai League.

    Factors (weights sum to 1.0):
      0.20 — Age (peak 21-28)
      0.25 — League proximity (how far from Thai League level)
      0.20 — Cultural proximity (nationality)
      0.15 — Experience (matches played)
      0.10 — Transfer history (domestic vs international)
      0.10 — Quota status (Thai / foreign)
    Returns: float in [0, 100]
    """
    # --- Age ---
    age = _f(player.get("age_at_transfer") or player.get("age"), 25.0)
    if 21 <= age <= 28:
        age_f = 1.00
    elif 17 <= age < 21:
        age_f = 0.70
    elif 28 < age <= 31:
        age_f = 0.80
    elif 31 < age <= 33:
        age_f = 0.65
    else:
        age_f = 0.40

    # --- League proximity ---
    old_rating = _f(player.get("old_league_rating"), 65.0)
    if old_rating > 90:
        league_f = 0.70   # top Euro league — culture gap is large
    elif old_rating > 70:
        league_f = 0.85   # top Asian / mid Euro — stepping down
    elif old_rating >= 60:
        league_f = 0.95   # same tier as Thai League
    else:
        league_f = 0.75   # very weak league — quality uncertainty

    # --- Cultural proximity ---
    nat = str(player.get("nationality") or "").strip()
    if nat == "Thailand":
        cult_f = 1.00
    elif nat in _ASEAN:
        cult_f = 0.90
    elif nat in _EAST_ASIAN:
        cult_f = 0.75
    elif nat == "Brazil":
        cult_f = 0.65
    elif nat in _AFRICAN:
        cult_f = 0.55
    elif any(nat in grp for grp in [
        {"England", "Spain", "France", "Germany", "Italy", "Portugal",
         "Netherlands", "Belgium", "Croatia", "Serbia", "Sweden",
         "Norway", "Denmark", "Austria", "Switzerland", "Czech Republic",
         "Slovakia", "Poland", "Hungary", "Romania", "Bulgaria",
         "Greece", "Turkey", "Ukraine", "Russia"},
    ]):
        cult_f = 0.55
    else:
        cult_f = 0.60

    # --- Experience ---
    matches = _f(player.get("before_matches"), 10.0)
    exp_f = float(np.clip(matches / 30.0, 0.0, 1.0))

    # --- Transfer history (proxy: old league) ---
    old_league = str(player.get("old_league") or "").lower()
    if "thai" in old_league:
        transfer_f = 0.50   # domestic — no international experience
    elif any(k in old_league for k in ("j1", "j2", "k league", "chinese", "msl",
                                        "asean", "afc", "asian", "indonesia",
                                        "vietnam", "myanmar", "cambodia")):
        transfer_f = 0.75   # regional Asian move
    else:
        transfer_f = 1.00   # intercontinental

    # --- Quota ---
    quota = str(player.get("quota_status") or "").lower()
    quota_f = 1.00 if quota == "thai" else 0.75

    score = (
        0.20 * age_f
        + 0.25 * league_f
        + 0.20 * cult_f
        + 0.15 * exp_f
        + 0.10 * transfer_f
        + 0.10 * quota_f
    ) * 100.0

    return float(np.clip(round(score, 1), 0.0, 100.0))


# ---------------------------------------------------------------------------
# 7. Legacy orchestrator retained for historical comparison
# ---------------------------------------------------------------------------
def _compute_compatibility_legacy(player: dict[str, Any], team: dict[str, Any]) -> dict[str, Any]:
    """
    Compute the full Team Compatibility analysis for a player-team pair.

    Returns a rich dict ready to be serialized as the API response.
    """
    try:
        p_vec = compute_player_style_vector(player)
        t_vec = compute_team_style_vector(team)
        pos_weights = _position_weights(player.get("position"))

        style_sim = compute_style_similarity(p_vec, t_vec, pos_weights)
        quality   = compute_quality_score(player, team)
        adapt     = compute_adaptation_score(player)

        final_score = 0.50 * style_sim + 0.30 * quality + 0.20 * adapt
        final_score = float(np.clip(round(final_score, 1), 0.0, 100.0))

        # Dimension-level alignment
        p_proj = RELEVANCE_MATRIX @ p_vec  # (10,)
        dim_alignment = []
        for i in range(10):
            gap = float(t_vec[i]) - float(p_proj[i])
            abs_gap = abs(gap)
            match = "strong" if abs_gap < 0.15 else ("moderate" if abs_gap < 0.30 else "weak")
            dim_alignment.append({
                "dimension":         TEAM_DIM_NAMES[i],
                "player_projected":  round(float(p_proj[i]) * 100, 1),
                "team_requirement":  round(float(t_vec[i]) * 100, 1),
                "gap":               round(gap * 100, 1),
                "match":             match,
            })

        # Player strengths / weaknesses — relative to own vector distribution
        dim_scores = [(PLAYER_DIM_NAMES[i], float(p_vec[i])) for i in range(13)]
        dim_scores_sorted = sorted(dim_scores, key=lambda x: x[1], reverse=True)
        vals = [v for _, v in dim_scores_sorted]
        # Threshold: top quartile = strength, bottom quartile = weakness
        hi_thresh = max(0.25, np.percentile(vals, 75))
        lo_thresh = min(0.50, np.percentile(vals, 30))
        strengths  = [d for d, v in dim_scores_sorted[:4]  if v >= hi_thresh][:3]
        weaknesses = [d for d, v in dim_scores_sorted[-4:] if v <= lo_thresh][:3]

        # Verdict
        if final_score >= 78:
            verdict = "High Tactical Alignment"
        elif final_score >= 62:
            verdict = "Good Tactical Alignment"
        elif final_score >= 48:
            verdict = "Moderate Tactical Alignment"
        else:
            verdict = "Low Tactical Alignment"

        return {
            "compatibility_score":  final_score,
            "verdict":              verdict,
            "components": {
                "style_similarity": round(style_sim, 1),
                "quality_score":    round(quality, 1),
                "adaptation_score": round(adapt, 1),
            },
            "player_style_vector": {
                PLAYER_DIM_NAMES[i]: round(float(p_vec[i]) * 100, 1) for i in range(13)
            },
            "team_style_vector": {
                TEAM_DIM_NAMES[i]: round(float(t_vec[i]) * 100, 1) for i in range(10)
            },
            "dim_alignment": dim_alignment,
            "strengths":    strengths,
            "weaknesses":   weaknesses,
        }

    except Exception as exc:
        logger.exception("compute_compatibility failed: %s", exc)
        return {
            "compatibility_score": 50.0,
            "verdict": "Moderate Tactical Alignment",
            "components": {"style_similarity": 50.0, "quality_score": 50.0, "adaptation_score": 50.0},
            "player_style_vector": {k: 50.0 for k in PLAYER_DIM_NAMES},
            "team_style_vector":   {k: 50.0 for k in TEAM_DIM_NAMES},
            "dim_alignment": [],
            "strengths": [],
            "weaknesses": [],
        }


# ---------------------------------------------------------------------------
# 8. Position-aware attacker compatibility (current implementation)
# ---------------------------------------------------------------------------
def compute_compatibility(player: dict[str, Any], team: dict[str, Any]) -> dict[str, Any]:
    """Compute a role-aware scouting index for an attacker-team pair.

    The index uses player percentiles inside compatible attacking positions and
    compares them with team demands derived from clubs in the same league and
    season.  It deliberately excludes the legacy nationality/culture heuristic.
    """
    try:
        fit = compute_attacker_team_fit(player, team, data.players(), data.teams())
        final_score = fit["compatibility_score"]
        if final_score >= 78:
            verdict = "High Tactical Alignment"
        elif final_score >= 62:
            verdict = "Good Tactical Alignment"
        elif final_score >= 48:
            verdict = "Moderate Tactical Alignment"
        else:
            verdict = "Low Tactical Alignment"

        components = dict(fit["components"])
        # Backwards-compatible aliases for API clients that still use v1 keys.
        components["style_similarity"] = components["tactical_fit"]
        components["adaptation_score"] = final_score
        return {
            "compatibility_score": final_score,
            "verdict": verdict,
            "components": components,
            "player_style_vector": fit["player_profile"]["axes"],
            "team_style_vector": fit["team_profile"]["requirements"],
            "dim_alignment": fit["dim_alignment"],
            "strengths": fit["strengths"],
            "weaknesses": fit["weaknesses"],
            "player_profile": fit["player_profile"],
            "team_profile": fit["team_profile"],
            "squad_context": build_squad_context(
                player,
                team,
                data.players(),
                players_version=data.players_version(),
            ),
            "methodology": fit["methodology"],
        }
    except Exception as exc:
        logger.exception("compute_compatibility failed: %s", exc)
        # An invented fallback score would contaminate rankings and reports.
        raise


# ---------------------------------------------------------------------------
# 9. Team Needs Analysis
# ---------------------------------------------------------------------------
_NEEDS_RECS: dict[str, str] = {
    "Possession Style":    "Recruit a ball-playing midfielder or build-up defender",
    "Direct Play":         "Recruit a target striker or long-ball specialist defender",
    "Wing Play":           "Recruit a wide player with crossing and dribbling ability",
    "Attacking Intensity": "Recruit a dynamic forward or runner who attacks the box",
    "Chance Creation":     "Recruit a creative playmaker with high xA and key passes",
    "Finishing Quality":   "Recruit a clinical finisher — striker or attacking midfielder",
    "Pressing Intensity":  "Recruit a high-energy presser with strong work rate",
    "Defensive Solidity":  "Recruit a defensively disciplined player — CB or CDM",
    "Set Piece Threat":    "Recruit an aerial threat or dead-ball delivery specialist",
    "Box Occupation":      "Recruit a forward or midfielder who occupies the box",
}


def compute_team_needs(
    team: dict[str, Any], all_teams: list[dict[str, Any]]
) -> dict[str, Any]:
    """
    Detect where this team is below league average and generate recruitment recommendations.

    Compares the team's 10-dim style vector against the league average.
    Gaps > 0 mean the team is below average in that dimension.
    """
    t_vec = compute_team_style_vector(team)

    # League average
    team_vecs = [compute_team_style_vector(t) for t in all_teams if t]
    if team_vecs:
        league_avg = np.mean(np.stack(team_vecs), axis=0)
    else:
        league_avg = np.full(10, 0.5)

    needs = []
    strengths = []
    for i in range(10):
        gap = float(league_avg[i]) - float(t_vec[i])
        if gap > 0.05:
            severity = "high" if gap > 0.20 else ("medium" if gap > 0.10 else "low")
            needs.append({
                "dimension":   TEAM_DIM_NAMES[i],
                "gap":         round(gap * 100, 1),
                "severity":    severity,
                "team_value":  round(float(t_vec[i]) * 100, 1),
                "league_avg":  round(float(league_avg[i]) * 100, 1),
                "recommendation": _NEEDS_RECS.get(TEAM_DIM_NAMES[i], "Recruit a specialist player"),
            })
        elif gap < -0.05:
            strengths.append({
                "dimension":    TEAM_DIM_NAMES[i],
                "above_avg_by": round(abs(gap) * 100, 1),
            })

    needs.sort(key=lambda x: x["gap"], reverse=True)
    strengths.sort(key=lambda x: x["above_avg_by"], reverse=True)

    return {
        "team_style_vector": {TEAM_DIM_NAMES[i]: round(float(t_vec[i]) * 100, 1) for i in range(10)},
        "league_average":    {TEAM_DIM_NAMES[i]: round(float(league_avg[i]) * 100, 1) for i in range(10)},
        "needs":      needs,
        "strengths":  strengths,
    }
