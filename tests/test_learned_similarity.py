from __future__ import annotations

import unittest

import numpy as np

from api import data
from api.ml.learned_similarity import (
    FEATURE_SPECS,
    build_live_profiles,
    live_profiles,
    load_model,
    model_status,
    score_pair,
)


def _complete_player(player_id: str, value: float, *, dispossessed: float | None = None) -> dict:
    player = {
        "id": player_id,
        "name": player_id,
        "position": "Striker",
        "season": "2025-2026",
        "old_league": "Test League",
        "new_league": "Test League",
        "before_minutes": 900,
    }
    for _, source_column, _, _ in FEATURE_SPECS:
        player[source_column] = value
    if dispossessed is not None:
        player["before_dispossessed_per90"] = dispossessed
    return player


class LearnedSimilarityTests(unittest.TestCase):
    def test_deployed_model_schema_and_offline_validation_are_available(self) -> None:
        status = model_status()
        self.assertTrue(status["available"])
        self.assertEqual(status["version"], "attacker-similarity-v3")
        self.assertEqual(status["features"], 23)
        self.assertEqual(status["model_type"], "logistic_regression_pair_classifier")
        self.assertTrue(status["offline_validation"]["offline_gate_passed"])

    def test_live_core23_profiles_cover_bissoli_and_haaland(self) -> None:
        profiles = live_profiles(data.players_version())
        for player_id in ("bissoli", "fm-737066"):
            profile = profiles[player_id]
            self.assertTrue(profile["eligible"])
            self.assertEqual(profile["available_features"], 23)
            self.assertEqual(len(profile["vector"]), 23)
            self.assertTrue(np.isfinite(profile["vector"]).all())

    def test_live_normalization_reverses_dispossessed_direction(self) -> None:
        players = [
            _complete_player(str(index), float(index), dispossessed=float(9 - index))
            for index in range(1, 9)
        ]
        profiles = build_live_profiles(players)
        feature_names = [spec[0] for spec in FEATURE_SPECS]
        goal_index = feature_names.index("norm_goals_per90")
        retention_index = feature_names.index("norm_dispossessed_per90")
        low = profiles["1"]["vector"]
        high = profiles["8"]["vector"]

        self.assertLess(low[goal_index], high[goal_index])
        # Player 8 has the lowest dispossession count and therefore the best
        # direction-adjusted ball-retention percentile.
        self.assertLess(low[retention_index], high[retention_index])

    def test_model_scores_identical_vector_above_far_vector(self) -> None:
        model = load_model()
        self.assertIsNotNone(model)
        assert model is not None
        identical = model.predict_index(np.zeros((1, 23)))[0]
        far = model.predict_index(np.full((1, 23), 2.0))[0]
        self.assertGreater(identical, far)

        profile_a = {
            "vector": np.zeros(23),
            "eligible": True,
            "role": "ST",
            "feature_coverage": 1.0,
            "data_confidence": 100.0,
        }
        profile_b = {**profile_a, "vector": np.zeros(23)}
        profile_c = {**profile_a, "vector": np.full(23, 2.0)}
        near = score_pair(profile_a, profile_b)
        distant = score_pair(profile_a, profile_c)
        self.assertIsNotNone(near)
        self.assertIsNotNone(distant)
        assert near and distant
        self.assertGreater(near["similarity_score"], distant["similarity_score"])


if __name__ == "__main__":
    unittest.main()
