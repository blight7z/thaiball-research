"""Live inference for the learned Core23 attacker-similarity model.

The deployed model is a logistic pair classifier trained on absolute
differences between role/league/season-normalized Core23 player vectors.  The
score is a learned similarity index; it is not a probability of transfer
success, tactical fit, or financial return.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import json
import math
from pathlib import Path
import re
from typing import Any, Iterable

import numpy as np

from api.core.config import get_settings
from api.ml.attacker_profiles import primary_attacker_role


MODEL_FILENAME = "model_learned_similarity_v3.json"
METHODOLOGY_VERSION = "attacker-similarity-v3"
MIN_COHORT_SIZE = 8
MIN_AVAILABLE_FEATURES = 19


# model column, live players.json column, human label, higher is better
FEATURE_SPECS: tuple[tuple[str, str, str, bool], ...] = (
    ("norm_goals_per90", "before_goals_per90", "Goals / 90", True),
    ("norm_assists_per90", "before_assists_per90", "Assists / 90", True),
    ("norm_shots_per90", "before_shots_per90", "Shots / 90", True),
    (
        "norm_shots_on_target_per90",
        "before_shots_on_target_per90",
        "Shots on target / 90",
        True,
    ),
    (
        "norm_chances_created_per90",
        "before_chances_created_per90",
        "Chances created / 90",
        True,
    ),
    (
        "norm_successful_passes_per90",
        "before_accurate_passes_per90",
        "Accurate passes / 90",
        True,
    ),
    ("norm_successful_passes_pct", "before_pass_accuracy", "Pass accuracy", True),
    (
        "norm_accurate_long_balls_per90",
        "before_accurate_long_balls_per90",
        "Accurate long balls / 90",
        True,
    ),
    (
        "norm_accurate_long_balls_pct",
        "before_long_ball_accuracy",
        "Long-ball accuracy",
        True,
    ),
    (
        "norm_successful_dribbles_per90",
        "before_dribbles_per90",
        "Successful dribbles / 90",
        True,
    ),
    (
        "norm_successful_dribbles_pct",
        "before_dribbles_success_rate",
        "Dribble success",
        True,
    ),
    ("norm_duels_won_per90", "before_duels_won_per90", "Duels won / 90", True),
    ("norm_duels_won_pct", "before_duels_won_pct", "Duel win rate", True),
    (
        "norm_aerial_duels_won_per90",
        "before_aerials_won_per90",
        "Aerial duels won / 90",
        True,
    ),
    (
        "norm_aerial_duels_won_pct",
        "before_aerials_won_pct",
        "Aerial duel win rate",
        True,
    ),
    ("norm_touches_per90", "before_touches_per90", "Touches / 90", True),
    (
        "norm_touches_in_opposition_box_per90",
        "before_touches_in_opposition_box_per90",
        "Opposition-box touches / 90",
        True,
    ),
    (
        "norm_dispossessed_per90",
        "before_dispossessed_per90",
        "Ball retention",
        False,
    ),
    ("norm_fouls_won_per90", "before_fouls_won_per90", "Fouls won / 90", True),
    (
        "norm_defensive_contributions_per90",
        "before_defensive_actions_per90",
        "Defensive actions / 90",
        True,
    ),
    ("norm_tackles_per90", "before_tackles_per90", "Tackles / 90", True),
    (
        "norm_interceptions_per90",
        "before_interceptions_per90",
        "Interceptions / 90",
        True,
    ),
    ("norm_recoveries_per90", "before_recoveries_per90", "Recoveries / 90", True),
)

FEATURE_COLUMNS = tuple(spec[0] for spec in FEATURE_SPECS)
FEATURE_LABELS = {spec[0]: spec[2] for spec in FEATURE_SPECS}


ROLE_COMPATIBILITY = {
    ("ST", "ST"): 1.00,
    ("AM", "AM"): 1.00,
    ("LW", "LW"): 1.00,
    ("RW", "RW"): 1.00,
    ("ST", "AM"): 0.55,
    ("ST", "LW"): 0.60,
    ("ST", "RW"): 0.60,
    ("AM", "LW"): 0.80,
    ("AM", "RW"): 0.80,
    ("LW", "RW"): 0.90,
}


@dataclass(frozen=True)
class LearnedSimilarityModel:
    feature_columns: tuple[str, ...]
    scaler_mean: np.ndarray
    scaler_scale: np.ndarray
    coefficients: np.ndarray
    intercept: float
    metadata: dict[str, Any]

    def predict_index(self, differences: np.ndarray) -> np.ndarray:
        values = np.asarray(differences, dtype=float)
        scaled = (values - self.scaler_mean) / self.scaler_scale
        logits = scaled @ self.coefficients + self.intercept
        logits = np.clip(logits, -40.0, 40.0)
        return 1.0 / (1.0 + np.exp(-logits))


def _number(value: Any) -> float | None:
    try:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        output = float(value)
        return output if math.isfinite(output) else None
    except (TypeError, ValueError):
        return None


def _start_year(value: Any) -> int:
    match = re.search(r"(?:19|20)\d{2}", str(value or ""))
    return int(match.group(0)) if match else 0


def _league_for_stats(player: dict[str, Any]) -> str:
    # before_* features describe the old/source club. For current league
    # snapshots old_league and new_league are normally identical; Thai transfer
    # candidates can correctly retain the competition where their stats arose.
    value = player.get("old_league") or player.get("new_league") or "unknown"
    return re.sub(r"\s+", " ", str(value).strip().casefold()) or "unknown"


def _role_match(role_a: str, role_b: str) -> float:
    if (role_a, role_b) in ROLE_COMPATIBILITY:
        return ROLE_COMPATIBILITY[(role_a, role_b)]
    return ROLE_COMPATIBILITY.get((role_b, role_a), 0.0)


def _model_path() -> Path:
    return get_settings().model_path / MODEL_FILENAME


@lru_cache(maxsize=4)
def _load_model_cached(path_string: str, modified_ns: int) -> LearnedSimilarityModel | None:
    del modified_ns
    path = Path(path_string)
    if not path.exists():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    columns = tuple(str(value) for value in payload.get("feature_columns", []))
    if columns != FEATURE_COLUMNS:
        raise ValueError("Learned-similarity model feature schema does not match live Core23 schema")
    arrays = {
        "scaler_mean": np.asarray(payload.get("scaler_mean", []), dtype=float),
        "scaler_scale": np.asarray(payload.get("scaler_scale", []), dtype=float),
        "coefficients": np.asarray(payload.get("coefficients", []), dtype=float),
    }
    if any(len(values) != len(FEATURE_COLUMNS) for values in arrays.values()):
        raise ValueError("Learned-similarity model has an invalid parameter vector length")
    if np.any(arrays["scaler_scale"] <= 0) or not all(
        np.isfinite(values).all() for values in arrays.values()
    ):
        raise ValueError("Learned-similarity model contains invalid numeric parameters")
    return LearnedSimilarityModel(
        feature_columns=columns,
        scaler_mean=arrays["scaler_mean"],
        scaler_scale=arrays["scaler_scale"],
        coefficients=arrays["coefficients"],
        intercept=float(payload["intercept"]),
        metadata=payload,
    )


def load_model() -> LearnedSimilarityModel | None:
    path = _model_path()
    return _load_model_cached(str(path), path.stat().st_mtime_ns if path.exists() else 0)


def model_status() -> dict[str, Any]:
    try:
        model = load_model()
    except Exception as exc:
        return {
            "available": False,
            "version": METHODOLOGY_VERSION,
            "model_type": "logistic_regression_pair_classifier",
            "error": str(exc),
        }
    if model is None:
        return {
            "available": False,
            "version": METHODOLOGY_VERSION,
            "model_type": "logistic_regression_pair_classifier",
            "error": f"model artifact not found: {_model_path()}",
        }
    return {
        "available": True,
        "version": str(model.metadata.get("methodology_version") or METHODOLOGY_VERSION),
        "model_type": str(model.metadata.get("model_type") or "logistic_regression_pair_classifier"),
        "features": len(model.feature_columns),
        "training_examples": int(model.metadata.get("training_examples") or 0),
        "offline_validation": model.metadata.get("offline_validation", {}),
        "limitations": model.metadata.get("limitations", []),
    }


def _percentiles(values: np.ndarray, distribution: np.ndarray) -> np.ndarray:
    result = np.full(len(values), np.nan, dtype=float)
    valid = np.isfinite(values)
    sorted_values = np.sort(distribution[np.isfinite(distribution)])
    count = len(sorted_values)
    if count == 0:
        return result
    if count == 1 or math.isclose(float(sorted_values[0]), float(sorted_values[-1])):
        result[valid] = 50.0
        return result
    target = values[valid]
    left = np.searchsorted(sorted_values, target, side="left")
    right = np.searchsorted(sorted_values, target, side="right")
    mid_zero_based_rank = left + (right - left - 1) / 2.0
    result[valid] = mid_zero_based_rank / (count - 1.0) * 100.0
    return np.clip(result, 0.0, 100.0)


def build_live_profiles(players: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    rows = list(players)
    if not rows:
        return {}
    roles = [primary_attacker_role(player) or "" for player in rows]
    years = [_start_year(player.get("season")) for player in rows]
    leagues = [_league_for_stats(player) for player in rows]
    player_ids = [str(player.get("id") or "") for player in rows]
    minutes = np.asarray([_number(player.get("before_minutes")) or 0.0 for player in rows], dtype=float)
    reliability = np.minimum(1.0, np.sqrt(np.clip(minutes, 0.0, None) / 900.0))

    raw = np.full((len(rows), len(FEATURE_SPECS)), np.nan, dtype=float)
    for feature_index, (_, source_column, _, _) in enumerate(FEATURE_SPECS):
        raw[:, feature_index] = [
            value if (value := _number(player.get(source_column))) is not None else np.nan
            for player in rows
        ]

    league_groups: dict[tuple[str, int, str], list[int]] = {}
    global_groups: dict[tuple[int, str], list[int]] = {}
    for index, (league, year, role) in enumerate(zip(leagues, years, roles)):
        if not player_ids[index] or not role or not year:
            continue
        league_groups.setdefault((league, year, role), []).append(index)
        global_groups.setdefault((year, role), []).append(index)

    selected_groups: dict[tuple[str, tuple[Any, ...]], list[int]] = {}
    row_group_keys: list[tuple[str, tuple[Any, ...]] | None] = [None] * len(rows)
    for index, (league, year, role) in enumerate(zip(leagues, years, roles)):
        league_key = (league, year, role)
        global_key = (year, role)
        if len(league_groups.get(league_key, [])) >= MIN_COHORT_SIZE:
            selected_key: tuple[str, tuple[Any, ...]] = ("league_season_role", league_key)
            members = league_groups[league_key]
        else:
            selected_key = ("global_season_role", global_key)
            members = global_groups.get(global_key, [])
        row_group_keys[index] = selected_key
        selected_groups.setdefault(selected_key, members)

    normalized = np.zeros_like(raw)
    for selected_key, member_indices in selected_groups.items():
        if not member_indices:
            continue
        member_array = np.asarray(member_indices, dtype=int)
        scope, key = selected_key
        global_indices = np.asarray(global_groups.get((key[-2], key[-1]), []), dtype=int)
        for feature_index, (_, _, _, higher_is_better) in enumerate(FEATURE_SPECS):
            distribution = raw[member_array, feature_index]
            if scope == "league_season_role" and int(np.isfinite(distribution).sum()) < MIN_COHORT_SIZE:
                distribution = raw[global_indices, feature_index]
            percentile = _percentiles(raw[member_array, feature_index], distribution)
            if not higher_is_better:
                percentile = 100.0 - percentile
            valid = np.isfinite(percentile)
            normalized[member_array[valid], feature_index] = (
                reliability[member_array[valid]] * (percentile[valid] - 50.0) / 50.0
            )

    profiles: dict[str, dict[str, Any]] = {}
    for index, player_id in enumerate(player_ids):
        if not player_id:
            continue
        available_features = int(np.isfinite(raw[index]).sum())
        coverage = available_features / len(FEATURE_SPECS)
        group_key = row_group_keys[index]
        group_members = selected_groups.get(group_key, []) if group_key is not None else []
        profiles[player_id] = {
            "vector": normalized[index],
            "available_features": available_features,
            "feature_coverage": coverage,
            "eligible": bool(
                roles[index]
                and years[index]
                and available_features >= MIN_AVAILABLE_FEATURES
            ),
            "role": roles[index],
            "start_year": years[index],
            "stats_league": leagues[index],
            "normalization_scope": group_key[0] if group_key else "unavailable",
            "normalization_cohort_size": len(group_members),
            "minute_reliability": float(reliability[index]),
            "data_confidence": float(
                np.clip(100.0 * (0.65 * reliability[index] + 0.35 * coverage), 0.0, 100.0)
            ),
        }
    return profiles


@lru_cache(maxsize=4)
def live_profiles(players_version: int) -> dict[str, dict[str, Any]]:
    del players_version
    from api import data

    return build_live_profiles(data.players())


def score_pair(
    reference: dict[str, Any],
    candidate: dict[str, Any],
) -> dict[str, Any] | None:
    model = load_model()
    if model is None or not reference.get("eligible") or not candidate.get("eligible"):
        return None
    differences = np.abs(
        np.asarray(reference["vector"], dtype=float)
        - np.asarray(candidate["vector"], dtype=float)
    )
    raw_index = float(model.predict_index(differences.reshape(1, -1))[0])
    role_match = _role_match(str(reference.get("role") or ""), str(candidate.get("role") or ""))
    adjusted_index = raw_index * (0.85 + 0.15 * role_match)
    comparison_confidence = math.sqrt(
        max(0.0, float(reference.get("data_confidence") or 0.0) / 100.0)
        * max(0.0, float(candidate.get("data_confidence") or 0.0) / 100.0)
    )

    feature_rows = []
    for feature_index, feature_name in enumerate(FEATURE_COLUMNS):
        similarity = float(np.clip(1.0 - differences[feature_index] / 2.0, 0.0, 1.0))
        learned_weight = float(max(0.0, -model.coefficients[feature_index]))
        feature_rows.append(
            {
                "feature": feature_name,
                "label": FEATURE_LABELS[feature_name],
                "similarity": similarity * 100.0,
                "learned_weight": learned_weight,
            }
        )
    similar_features = sorted(
        feature_rows,
        key=lambda row: (row["similarity"] * (1.0 + row["learned_weight"]), row["learned_weight"]),
        reverse=True,
    )[:5]
    different_features = sorted(
        feature_rows,
        key=lambda row: ((100.0 - row["similarity"]) * (1.0 + row["learned_weight"])),
        reverse=True,
    )[:5]
    return {
        "similarity_score": round(float(np.clip(adjusted_index * 100.0, 0.0, 100.0)), 1),
        "raw_model_score": round(float(np.clip(raw_index * 100.0, 0.0, 100.0)), 1),
        "comparison_confidence": round(comparison_confidence * 100.0, 1),
        "role_match": round(role_match * 100.0, 1),
        "feature_coverage": round(
            min(float(reference["feature_coverage"]), float(candidate["feature_coverage"])) * 100.0,
            1,
        ),
        "similar_features": [row["label"] for row in similar_features],
        "different_features": [row["label"] for row in different_features],
        "normalization": "league-season-role percentile with season-role fallback and minute shrinkage",
    }


def reset_cache() -> None:
    _load_model_cached.cache_clear()
    live_profiles.cache_clear()
