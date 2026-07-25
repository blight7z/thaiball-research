"""
Prediction engine: features -> impute -> select -> predict + SHAP contributions.
"""
from __future__ import annotations

import logging
from typing import Any

import numpy as np
import pandas as pd

from api.core.model_loader import LABELS, load_bundle
from api.ml import features as F
from api.ml.score import overall_score, score_band
from api.ml.style import (
    player_style_axes,
    team_style_axes,
    tactical_fit_cosine,
)

logger = logging.getLogger("api.predict")

TOP_CONTRIBUTIONS = 8

POSITION_LABELS = {
    "ST": "Centre-Forward",
    "CF": "Centre-Forward",
    "SS": "Second Striker",
    "AM": "Attacking Midfield",
    "AMF": "Attacking Midfield",
    "LW": "Left Winger",
    "RW": "Right Winger",
}
POSITION_CODES = {
    "Centre-Forward": "0",
    "Second Striker": "1",
    "Attacking Midfield": "2",
    "Left Winger": "3",
    "Right Winger": "4",
}
QUOTA_CODES = {"thai": "0", "asean": "1", "foreign": "2"}


def _humanize(name: str) -> str:
    """Turn a feature key into a readable label for the contributions chart."""
    n = name
    if n.startswith("before_"):
        n = n.replace("before_", "").replace("_per90", "")
    elif n.startswith("team_"):
        n = "Team " + n.replace("team_", "").replace("_per_match", "").replace("_", " ")
    elif n.startswith("interaction_"):
        n = n.replace("interaction_", "").replace("_fit", "").replace("_", " ").title()
        n = "Fit: " + n
    elif n.startswith("feat_"):
        n = n.replace("feat_", "").replace("_", " ").title()
    return n.replace("_", " ").title()


def _selected_feature_list() -> list[str]:
    """The 25 feature names the models expect. Real if available, else a default."""
    bundle = load_bundle()
    if bundle.feature_names:
        return bundle.feature_names
    # Sensible default subset (the top-25 the Colab script typically selects).
    return [
        "before_touches_per90", "feat_box_touch_rate", "feat_shot_accuracy",
        "before_dribbles_success_rate", "before_accurate_passes_per90",
        "before_chances_created_per90", "interaction_creation_fit",
        "before_shots_on_target_per90", "interaction_goal_fit",
        "interaction_defensive_fit", "interaction_league_gap",
        "team_big_chance_conversion", "team_average_possession",
        "team_goals_per_match", "team_fotmob_rating",
        "before_recoveries_per90", "before_touches_in_opposition_box_per90",
        "feat_starts_ratio_before", "feat_dribble_efficiency",
        "feat_chance_creation_rate", "before_fouls_won_per90",
        "before_dribbles_per90", "feat_minutes_per_match",
        "quota_encoded", "position_encoded",
    ]


def _global_importance(model: Any) -> dict[str, float]:
    """Best-effort global feature importance for any model type."""
    try:
        if hasattr(model, "get_feature_importance"):
            imp = model.get_feature_importance()
        elif hasattr(model, "feature_importances_"):
            imp = model.feature_importances_
        else:
            return {}
        imp = np.asarray(imp, dtype=float)
        total = imp.sum()
        if total <= 0:
            return {}
        return {str(i): float(v / total) for i, v in enumerate(imp)}
    except Exception:  # pragma: no cover
        return {}


def _shap_contributions(model: Any, row: np.ndarray, selected: list[str]) -> list[dict[str, Any]]:
    """Return [{feature, label, value}] sorted by absolute SHAP value.

    Prefers SHAP (CatBoost) computed on the single row. Falls back to a
    global-importance * row-sign proxy if SHAP is unavailable or errors.
    """
    contribs: list[dict[str, Any]] = []
    try:
        if hasattr(model, "get_feature_importance") and selected:
            from catboost import Pool  # local import; only needed for real models

            pool = Pool(row.reshape(1, -1), feature_names=list(selected))
            sv = model.get_feature_importance(type="ShapValues", data=pool)
            sv = np.asarray(sv)
            # CatBoost ShapValues for a regressor: shape (1, n_features+1)
            # where the last column is the expected value (base).
            vals = sv[0, :-1] if sv.ndim == 2 and sv.shape[1] == len(selected) + 1 else sv[0]
            vals = vals[: len(selected)]
            order = np.argsort(-np.abs(vals))[:TOP_CONTRIBUTIONS]
            for idx in order:
                contribs.append({
                    "feature": selected[idx],
                    "label": _humanize(selected[idx]),
                    "value": float(vals[idx]),
                })
            return contribs
    except Exception as e:  # pragma: no cover - SHAP path is best-effort
        logger.debug("SHAP unavailable, falling back to importance proxy: %s", e)

    # Fallback: global importance weighted by the sign of the (imputed) row value.
    imp = _global_importance(model)
    if imp and len(row) == len(selected):
        signed = []
        for i, name in enumerate(selected):
            base = imp.get(str(i), 0.0)
            v = float(row[i]) if i < len(row) else 0.0
            signed.append((name, base * np.sign(v) if v != 0 else base))
        signed.sort(key=lambda x: -abs(x[1]))
        for name, v in signed[:TOP_CONTRIBUTIONS]:
            contribs.append({"feature": name, "label": _humanize(name), "value": float(v)})
    return contribs


def _build_row_for_model(
    model: Any,
    player: dict[str, Any],
    team: dict[str, Any],
    full_numeric: dict[str, float],
) -> tuple["pd.DataFrame", list[str]]:
    """Build a 1-row DataFrame matching the exact feature schema of `model`.

    For each feature the model expects we look it up in this priority order:
      1. full_numeric  — the engineered numeric features from build_features()
      2. player dict   — raw player fields (for categorical like input_nationality)
      3. team dict     — raw team fields
      4. Derived extras (feat_age_vs_peak, interaction_gi_fit, input_age_at_transfer.1)
      5. NaN / empty string fallback
    """
    import math

    if not hasattr(model, "feature_names_"):
        # Non-CatBoost model — return numeric-only fallback
        return pd.DataFrame([full_numeric]), []

    feat_names: list[str] = list(model.feature_names_)

    # Categorical feature indices → names
    try:
        cat_idx = model.get_cat_feature_indices()
        cat_names: set[str] = {feat_names[i] for i in cat_idx}
    except Exception:
        cat_names = set()

    # --- Extra derived features not in build_features() ---
    age = _to_float_safe(_first_present(player.get("age"), player.get("age_at_transfer")), 25.0)
    peak_age = 27.0
    feat_age_vs_peak = abs(age - peak_age)

    gc_per90 = (
        _to_float_safe(player.get("before_goals_per90"), 0.0)
        + _to_float_safe(player.get("before_assists_per90"), 0.0)
    )
    league_gap = _to_float_safe(player.get("old_league_rating"), 67.18) - 67.18
    # interaction_gi_fit: goal involvement vs team attacking output
    goals_pm = _to_float_safe(team.get("goals_per_match"), 1.2)
    interaction_gi_fit = gc_per90 / goals_pm if goals_pm > 0 else 0.0

    old_league_rating = _to_float_safe(player.get("old_league_rating"), 67.18)
    old_league_tier = _to_float_safe(player.get("old_league_tier"), 2.0)
    old_league_global_rank = _to_float_safe(player.get("old_league_global_rank"), 50.0)
    age_at_transfer = _to_float_safe(
        _first_present(player.get("age_at_transfer"), player.get("age")),
        25.0,
    )

    extras_numeric: dict[str, float] = {
        "feat_age_vs_peak": feat_age_vs_peak,
        "interaction_gi_fit": interaction_gi_fit,
        "feat_goal_contributions_per90": gc_per90,
        "interaction_league_gap": league_gap,
        "interaction_league_gap_sq": league_gap ** 2,
        "input_old_league_rating": old_league_rating,
        "input_old_league_tier": old_league_tier,
        "input_old_league_global_rank": old_league_global_rank,
        "input_age_at_transfer": age_at_transfer,
        "input_age_at_transfer.1": age_at_transfer,  # duplicate column in training data
    }

    # Categorical values (raw strings)
    raw_position = str(player.get("position_code") or player.get("position") or "AM")
    canonical_position = POSITION_LABELS.get(raw_position.upper(), raw_position)
    quota = str(player.get("quota_status") or player.get("quota") or "foreign").lower()
    cat_values: dict[str, str] = {
        "input_quota_status": quota,
        "input_nationality": str(player.get("nationality") or "Unknown"),
        "input_position": canonical_position,
        "input_old_league": str(player.get("old_league") or "Unknown"),
        "quota_encoded": QUOTA_CODES.get(quota, "2"),
        "position_encoded": POSITION_CODES.get(canonical_position, "2"),
    }

    row: dict[str, Any] = {}
    for feat in feat_names:
        if feat in cat_names:
            row[feat] = cat_values.get(feat, "Unknown")
        else:
            # Numeric lookup chain
            val = _first_present(
                full_numeric.get(feat),
                extras_numeric.get(feat),
                _to_float_safe(player.get(feat), None),
                _to_float_safe(team.get(feat), None),
            )
            row[feat] = val if val is not None and not (isinstance(val, float) and math.isnan(val)) else np.nan

    df = pd.DataFrame([row], columns=feat_names)
    return df, list(cat_names)


def _to_float_safe(v: Any, default: Any) -> Any:
    """Coerce to float, return default on failure."""
    if v is None:
        return default
    try:
        f = float(v)
        return default if np.isnan(f) else f
    except (TypeError, ValueError):
        return default


def _first_present(*values: Any) -> Any:
    """Return the first non-missing value while preserving valid numeric zeroes."""
    for value in values:
        if value is None:
            continue
        if isinstance(value, float) and np.isnan(value):
            continue
        return value
    return None


def _predict_with_catboost(model: Any, df: pd.DataFrame, cat_names: list[str]) -> float:
    """Run CatBoost prediction, handling both Pool-based and direct array paths."""
    try:
        from catboost import Pool
        pool = Pool(df, cat_features=cat_names if cat_names else None)
        return float(model.predict(pool)[0])
    except Exception:
        # Fallback: fill NaN with median and predict numerically
        num_df = df.copy()
        for col in num_df.columns:
            if col in cat_names:
                num_df[col] = num_df[col].fillna("Unknown")
            else:
                try:
                    num_df[col] = pd.to_numeric(num_df[col], errors="coerce").fillna(0.0)
                except Exception:
                    num_df[col] = 0.0
        try:
            from catboost import Pool
            pool2 = Pool(num_df, cat_features=cat_names if cat_names else None)
            return float(model.predict(pool2)[0])
        except Exception as e2:
            logger.warning("CatBoost prediction failed: %s", e2)
            return float("nan")


def predict_player_team(player: dict[str, Any], team: dict[str, Any]) -> dict[str, Any]:
    """Run full inference for a (player, team) pair and assemble the API payload."""
    bundle = load_bundle()

    # 1. Build the full numeric feature dict (mirrors training feature engineering).
    full_numeric = F.build_features(player, team, feature_order=F.ALL_FEATURES)

    # 2. Predict each label using per-model feature schema.
    preds: dict[str, float] = {}
    model_rows: dict[str, Any] = {}  # store rows for SHAP later

    for label in LABELS:
        model = bundle.models.get(label)
        if model is None:
            preds[label] = float("nan")
            continue

        if bundle.is_mock:
            # Mock path — use shared imputed numeric array
            selected = _selected_feature_list()
            present = [c for c in selected if c in full_numeric]
            X_df = pd.DataFrame([[full_numeric.get(c, 0.0) for c in present]], columns=present).astype(float)
            X_arr = X_df.fillna(0.0).to_numpy()
            model_rows[label] = X_arr
            try:
                preds[label] = float(np.round(model.predict(X_arr)[0], 4))
            except Exception as e:
                logger.warning("Mock prediction failed for %s: %s", label, e)
                preds[label] = float("nan")
        else:
            # Real CatBoost path — build per-model feature row
            df, cat_names = _build_row_for_model(model, player, team, full_numeric)
            model_rows[label] = (df, cat_names)
            try:
                val = _predict_with_catboost(model, df, cat_names)
                preds[label] = float(np.round(val, 4))
                logger.debug("Predicted %s=%.4f", label, val)
            except Exception as e:
                logger.warning("Prediction failed for %s: %s", label, e)
                preds[label] = float("nan")

    def _to_float(v: Any, default: float) -> float:
        """Safe float coerce that treats NaN as missing and returns default."""
        try:
            f = float(v)
            return default if np.isnan(f) else f
        except (TypeError, ValueError):
            return default

    minutes_ratio = max(0.0, min(1.0, _to_float(preds.get("minutes_ratio"), 0.5)))
    starts_ratio  = max(0.0, min(1.0, _to_float(preds.get("starts_ratio"),  0.5)))

    gc_pred = preds.get("goal_contributions_per90")
    if gc_pred is None or (isinstance(gc_pred, float) and np.isnan(gc_pred)):
        # Model failed — use the player's own historical stats as a proxy
        g_per90 = _to_float(player.get("before_goals_per90"),   0.0)
        a_per90 = _to_float(player.get("before_assists_per90"), 0.0)
        gc = float(np.clip(g_per90 + a_per90, 0.0, 3.0))
    else:
        gc = float(np.clip(gc_pred, 0.0, 3.0))

    # 3. Style axes + tactical fit.
    p_axes = player_style_axes(player)
    t_axes = team_style_axes(team)
    fit = tactical_fit_cosine(p_axes, t_axes)

    # 4. Overall adaptation score.
    ovr = overall_score(minutes_ratio, starts_ratio, gc, fit)

    # 5. Feature contributions (SHAP from the gc model).
    selected = list(getattr(bundle.models.get("goal_contributions_per90"), "feature_names_", []))
    if not selected:
        selected = _selected_feature_list()
    contributions = []
    main_model = bundle.models.get("goal_contributions_per90")
    if main_model is not None and not bundle.is_mock:
        try:
            gc_df, gc_cats = _build_row_for_model(main_model, player, team, full_numeric)
            from catboost import Pool
            pool = Pool(gc_df, cat_features=gc_cats if gc_cats else None)
            sv = main_model.get_feature_importance(type="ShapValues", data=pool)
            sv = np.asarray(sv)
            vals = sv[0, :-1] if sv.ndim == 2 and sv.shape[1] == len(gc_df.columns) + 1 else sv[0]
            feat_names = list(gc_df.columns)
            order = np.argsort(-np.abs(vals))[:TOP_CONTRIBUTIONS]
            for idx in order:
                if idx < len(feat_names):
                    contributions.append({
                        "feature": feat_names[idx],
                        "label": _humanize(feat_names[idx]),
                        "value": float(vals[idx]),
                    })
        except Exception as e:
            logger.warning("SHAP failed: %s", e)
    elif bundle.is_mock and "goal_contributions_per90" in model_rows:
        try:
            X_arr = model_rows["goal_contributions_per90"]
            contributions = _shap_contributions(main_model, X_arr[0], selected)
        except Exception:
            pass

    return {
        "minutes_ratio": round(minutes_ratio, 4),
        "starts_ratio": round(starts_ratio, 4),
        "goal_contributions_per90": round(gc, 4),
        "overall_score": ovr,
        "score_band": score_band(ovr),
        "tactical_fit": round(fit, 1),
        "style_axes": {"player": p_axes, "team": t_axes},
        "feature_contributions": contributions,
        "selected_features": selected,
        "is_mock": bundle.is_mock,
    }
