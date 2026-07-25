"""Separate EPL-only usage outlook backed by the final temporal models.

These values are kept out of Thai team compatibility.  They estimate league
usage share for a hypothetical move to the EPL and are not probabilities of
transfer success or team-specific tactical-fit scores.
"""
from __future__ import annotations

import json
import math
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from api.core.config import get_settings
from api.ml.attacker_profiles import primary_attacker_role


TARGETS = {
    "season_appearance_share": "Season Appearance Share",
    "season_minutes_share": "Season Minutes Share",
    "season_starts_share": "Season Starts Share",
}
EPL_DESTINATION_RATING = 87.90


def _model_root() -> Path:
    """Return the deployable EPL artifact directory from runtime settings."""
    return get_settings().epl_model_path


def _number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _safe_divide(numerator: Any, denominator: Any) -> float | None:
    top = _number(numerator)
    bottom = _number(denominator)
    if top is None or bottom is None or bottom == 0:
        return None
    return top / bottom


def _season_start_year(value: str) -> float | None:
    match = re.match(r"^(\d{4})", str(value or "").strip())
    return float(match.group(1)) if match else None


def _feature_values(player: dict[str, Any], target_season: str) -> dict[str, float | None]:
    role = primary_attacker_role(player)
    before_minutes = _number(player.get("before_minutes"))
    before_matches = _number(player.get("before_matches"))
    before_started = _number(player.get("before_started"))
    before_goals = _number(player.get("before_goals"))
    before_assists = _number(player.get("before_assists"))
    before_shots = _number(player.get("before_shots"))
    before_shots_on_target = _number(player.get("before_shots_on_target"))
    old_rating = _number(player.get("old_league_rating"))

    values: dict[str, float | None] = {
        "input_age_at_transfer": _number(player.get("age_at_transfer") or player.get("age")),
        "input_old_league_rating": old_rating,
        "input_old_league_tier": _number(player.get("old_league_tier")),
        "input_old_league_global_rank": _number(player.get("old_league_global_rank")),
        "destination_league_rating": EPL_DESTINATION_RATING,
        "feat_league_strength_gap": old_rating - EPL_DESTINATION_RATING if old_rating is not None else None,
        "feat_league_strength_gap_abs": abs(old_rating - EPL_DESTINATION_RATING) if old_rating is not None else None,
        "season_start_year": _season_start_year(target_season),
        "role_is_striker": float(role in {"ST", "SS"}),
        "role_is_attacking_midfielder": float(role == "AM"),
        "role_is_winger": float(role in {"LW", "RW"}),
        "feat_before_starts_ratio": _safe_divide(before_started, before_matches),
        "feat_before_minutes_ratio": _safe_divide(before_minutes, before_matches * 90.0 if before_matches is not None else None),
        "feat_before_goal_contributions_per90": _safe_divide(
            (before_goals + before_assists) if before_goals is not None and before_assists is not None else None,
            before_minutes / 90.0 if before_minutes is not None else None,
        ),
        "feat_before_shot_accuracy": _safe_divide(before_shots_on_target, before_shots),
    }
    for key, value in player.items():
        if key.startswith("before_") and key not in values:
            values[key] = _number(value)
    return values


@lru_cache(maxsize=4)
def _load_target(target: str) -> tuple[Any, dict[str, Any], list[str]]:
    target_dir = _model_root() / target
    model_path = target_dir / "model.joblib"
    metadata_path = target_dir / "metadata.json"
    features_path = target_dir / "features.txt"
    if not model_path.exists() or not metadata_path.exists() or not features_path.exists():
        raise FileNotFoundError(f"EPL model artifact is incomplete for target '{target}'")
    model = joblib.load(model_path)
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    features = [line.strip() for line in features_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return model, metadata, features


def epl_model_status() -> dict[str, Any]:
    target_status = {}
    model_root = _model_root()
    for target, label in TARGETS.items():
        target_dir = model_root / target
        complete = all((target_dir / filename).exists() for filename in ("model.joblib", "metadata.json", "features.txt"))
        loadable = False
        if complete:
            try:
                _load_target(target)
                loadable = True
            except Exception:
                loadable = False
        target_status[target] = {
            "label": label,
            "available": complete and loadable,
            "files_complete": complete,
            "loadable": loadable,
        }
    return {
        "available": all(row["available"] for row in target_status.values()),
        "scope": "hypothetical EPL destination; league-level, not club-specific",
        "model_family": "RandomForest",
        "target_season_default": "2026-2027",
        "targets": target_status,
        "artifact_root": get_settings().epl_model_dir,
    }


def predict_epl_outlook(player: dict[str, Any], target_season: str = "2026-2027") -> dict[str, Any]:
    role = primary_attacker_role(player)
    if role is None:
        raise ValueError("EPL outlook is available only for ST/CF/SS/AMF/LW/RW attackers")
    if not re.match(r"^\d{4}-\d{4}$", target_season):
        raise ValueError("target_season must use YYYY-YYYY format")

    values = _feature_values(player, target_season)
    predictions: list[dict[str, Any]] = []
    all_missing: set[str] = set()
    coverage_values: list[float] = []

    for target, label in TARGETS.items():
        model, metadata, features = _load_target(target)
        row = pd.DataFrame([{feature: values.get(feature) for feature in features}], columns=features)
        missing = [feature for feature in features if row.at[0, feature] is None or pd.isna(row.at[0, feature])]
        coverage = (len(features) - len(missing)) / len(features) if features else 0.0
        raw_prediction = float(model.predict(row)[0])
        prediction = float(np.clip(raw_prediction, 0.0, 1.0))
        validation = metadata.get("temporal_validation_epl_holdout") or {}
        predictions.append(
            {
                "target": target,
                "label": label,
                "predicted_share": round(prediction, 4),
                "predicted_percent": round(prediction * 100.0, 1),
                "feature_set": metadata.get("feature_set"),
                "feature_count": len(features),
                "feature_coverage": round(coverage * 100.0, 1),
                "missing_imputed_features": missing,
                "temporal_epl_validation": {
                    "holdout_season": validation.get("holdout_season"),
                    "rows": validation.get("eval_rows"),
                    "r2": validation.get("test_r2"),
                    "mae": validation.get("test_mae"),
                    "rmse": validation.get("test_rmse"),
                    "spearman": validation.get("test_spearman"),
                },
            }
        )
        all_missing.update(missing)
        coverage_values.append(coverage)

    overall_coverage = float(np.mean(coverage_values)) if coverage_values else 0.0
    warnings = [
        "Experimental league-usage estimate; not a probability of transfer success.",
        "The model does not use a specific EPL club, formation, manager, injury, or squad-depth context.",
        "Predictions are clipped to the valid share range 0-100%.",
    ]
    if overall_coverage < 0.80:
        warnings.append("Low input feature coverage: median imputation has a large influence on this result.")
    if _season_start_year(target_season) and _season_start_year(target_season) > 2025:
        warnings.append("Target season is one step beyond the latest 2025-2026 training season.")

    return {
        "player_id": player.get("id"),
        "player_name": player.get("name") or player.get("player_name"),
        "role": role,
        "destination_scope": "English Premier League",
        "target_season": target_season,
        "status": "usable_with_caution" if overall_coverage >= 0.80 else "low_feature_coverage",
        "overall_feature_coverage": round(overall_coverage * 100.0, 1),
        "missing_features": sorted(all_missing),
        "predictions": predictions,
        "warnings": warnings,
        "methodology": {
            "training_scope": "EPL + Thai transfer events",
            "model": "RandomForest",
            "selection": "player-grouped inner CV on pre-holdout seasons",
            "temporal_test": "2025-2026 EPL subset evaluated once",
            "refit": "all valid seasons after temporal model selection",
            "team_specific": False,
        },
    }
