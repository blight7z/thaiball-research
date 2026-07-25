"""
Load trained model artifacts from disk.

The training pipeline (Fotmob/DataPlayer/train_models_colab.py, Cell 14) produces
five .joblib files. The user drops them into api/models/:

    model_goal_contributions_per90.joblib   (or _catboost.joblib / _xgboost.joblib)
    model_minutes_ratio.joblib
    model_starts_ratio.joblib
    imputer.joblib                          (SimpleImputer fitted on all features)
    selected_features.joblib                (list[str] of 25 selected feature names)

If any artifact is missing we transparently fall back to a MockPredictor so the
whole UI remains reviewable. Every mock response is clearly logged.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Protocol

import numpy as np
import joblib

from api.core.config import get_settings

logger = logging.getLogger("api.models")

# Canonical label keys used throughout the app
LABELS = ("goal_contributions_per90", "minutes_ratio", "starts_ratio")


class Predictor(Protocol):
    def predict(self, X: np.ndarray) -> np.ndarray: ...  # noqa: E704
    def feature_importance(self) -> dict[str, float]: ...  # noqa: E704


@dataclass
class MockPredictor:
    """Deterministic stand-in used when no trained model is present on disk.

    Produces plausible, stable values so the frontend is fully clickable. The
    value is derived from the mean of the input row so different players yield
    different (but reproducible) predictions.
    """

    label: str
    base: float  # plausible mean for the label

    def predict(self, X: np.ndarray) -> np.ndarray:
        n = X.shape[0]
        # Mean of each row drives a small, stable perturbation around the base.
        row_means = np.nanmean(X, axis=1) if X.size else np.zeros(n)
        # Normalize row mean into [0,1] via a sigmoid-ish transform.
        w = 1.0 / (1.0 + np.exp(-np.clip((row_means - np.nanmean(row_means)) / 10, -3, 3)))
        return self.base * (0.8 + 0.4 * w)

    def feature_importance(self) -> dict[str, float]:
        # Synthetic, stable importances for the demo.
        return {}


@dataclass
class ModelBundle:
    """Holds the three label models + shared imputer/feature-list."""

    models: dict[str, Predictor]
    imputer: Any
    feature_names: list[str]
    is_mock: bool

    @property
    def ready(self) -> bool:
        return not self.is_mock


def _find_model_file(model_dir, label: str) -> Path | None:  # type: ignore[name-defined]
    from pathlib import Path

    # Accept any of the naming variants the Colab script may produce.
    candidates = [
        f"model_{label}.joblib",
        f"model_{label}_catboost.joblib",
        f"model_{label}_xgboost.joblib",
        f"model_{label}_randomforest.joblib",
        # Also accept .pkl (alternative serialization format)
        f"model_{label}.pkl",
        f"model_{label}_catboost.pkl",
        f"model_{label}_xgboost.pkl",
        f"model_{label}_randomforest.pkl",
    ]
    for name in candidates:
        p = model_dir / name
        if p.exists():
            return p
    return None


@lru_cache
def load_bundle() -> ModelBundle:
    s = get_settings()
    model_dir = s.model_path
    model_dir.mkdir(parents=True, exist_ok=True)

    imputer_path = model_dir / "imputer.joblib"
    features_path = model_dir / "selected_features.joblib"

    have_imputer = imputer_path.exists()
    have_features = features_path.exists()

    loaded: dict[str, Predictor] = {}
    missing: list[str] = []
    for label in LABELS:
        mp = _find_model_file(model_dir, label)
        if mp is None:
            missing.append(label)
            continue
        try:
            loaded[label] = joblib.load(mp)
            logger.info("Loaded model '%s' from %s", label, mp.name)
        except Exception as e:  # pragma: no cover - defensive
            logger.warning("Failed to load %s (%s); using mock", label, e)
            missing.append(label)

    all_present = not missing and have_imputer and have_features
    if all_present:
        try:
            imputer = joblib.load(imputer_path)
            feats = list(joblib.load(features_path))
            logger.info("All real models loaded (%d features selected).", len(feats))
            return ModelBundle(models=loaded, imputer=imputer, feature_names=feats, is_mock=False)
        except Exception as e:  # pragma: no cover - defensive
            logger.warning("Could not load imputer/features (%s); falling back to mock.", e)

    # ---- Mock fallback ----
    logger.warning(
        "Model artifacts missing (%s). Running in MOCK mode. "
        "Drop the .joblib files into %s for real predictions.",
        ", ".join(missing) if missing else "imputer/features",
        model_dir,
    )
    mock_bases = {
        "goal_contributions_per90": 0.42,
        "minutes_ratio": 0.74,
        "starts_ratio": 0.69,
    }
    mock_models = {
        label: MockPredictor(label=label, base=mock_bases[label])
        for label in LABELS
    }
    # In mock mode the imputer/feature list are stubbed; features.py provides a
    # canonical full ordering, and predict.py selects a sensible default subset.
    from sklearn.impute import SimpleImputer  # local import to avoid hard dep at import time

    return ModelBundle(
        models=mock_models,
        imputer=SimpleImputer(strategy="median"),
        feature_names=[],  # filled lazily by predict.py from features.ALL_FEATURES
        is_mock=True,
    )


def reset_bundle_cache() -> None:
    """Test helper: force the next load_bundle() call to re-read disk."""
    load_bundle.cache_clear()
