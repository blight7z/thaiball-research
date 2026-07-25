from __future__ import annotations

import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from api import data
from api.core.config import get_settings
from api.main import app, create_app
from api.ml.predict import _build_row_for_model


class _SchemaOnlyModel:
    feature_names_ = [
        "before_goals_per90",
        "before_yellow_cards_per90",
        "input_position",
        "position_encoded",
        "input_quota_status",
        "quota_encoded",
    ]

    @staticmethod
    def get_cat_feature_indices() -> list[int]:
        return [2, 3, 4, 5]


class InferenceContractTests(unittest.TestCase):
    def test_zero_values_and_training_categories_are_preserved(self) -> None:
        player = {
            "position": "Striker",
            "position_code": "ST",
            "quota_status": "thai",
            "before_goals_per90": 0.0,
            "before_yellow_cards_per90": 0.0,
        }
        frame, cat_names = _build_row_for_model(
            _SchemaOnlyModel(),
            player,
            {},
            {"before_goals_per90": 0.0, "before_yellow_cards_per90": 0.0},
        )
        row = frame.iloc[0]
        self.assertEqual(row["before_goals_per90"], 0.0)
        self.assertEqual(row["before_yellow_cards_per90"], 0.0)
        self.assertEqual(row["input_position"], "Centre-Forward")
        self.assertEqual(row["position_encoded"], "0")
        self.assertEqual(row["input_quota_status"], "thai")
        self.assertEqual(row["quota_encoded"], "0")
        self.assertEqual(set(cat_names), set(_SchemaOnlyModel.feature_names_[2:]))

    def test_compatibility_api_excludes_outcome_experiments(self) -> None:
        player = next(row for row in data.players() if row["id"] == "bissoli")
        team = next(row for row in data.teams() if row["id"] == "buriram-united")
        client = TestClient(app)
        response = client.post(
            "/compatibility/score",
            json={"player_id": player["id"], "team_id": team["id"]},
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(
            payload["methodology"]["version"],
            "attacker-fit-v3.1-tactical-only",
        )
        self.assertEqual(
            payload["compatibility_score"],
            payload["components"]["tactical_fit"],
        )
        self.assertEqual(payload["methodology"]["score_weights"]["role_quality"], 0.0)
        self.assertNotIn("ml_experiment", payload)
        self.assertNotIn("ml_predictions", payload)

        info = client.get("/model-info")
        self.assertEqual(info.status_code, 200)
        self.assertFalse(info.json()["product_policy"]["thai_outcome_predictions_enabled"])
        self.assertFalse(info.json()["product_policy"]["epl_outcome_predictions_enabled"])
        self.assertFalse(info.json()["product_policy"]["outcome_experiments_publicly_exposed"])
        self.assertTrue(info.json()["product_policy"]["learned_similarity_enabled"])
        self.assertEqual(info.json()["learned_similarity_policy"]["status"], "active")
        self.assertEqual(
            info.json()["learned_similarity_policy"]["version"],
            "attacker-similarity-v3",
        )

    def test_epl_outlook_is_hidden_by_default_but_archived_route_is_reproducible(self) -> None:
        client = TestClient(app)
        hidden = client.post(
            "/experimental/epl-outlook",
            json={"player_id": "bissoli", "target_season": "2026-2027"},
        )
        self.assertEqual(hidden.status_code, 404)

        with patch.dict("os.environ", {"ENABLE_OUTCOME_EXPERIMENTS": "true"}):
            get_settings.cache_clear()
            archived_client = TestClient(create_app())
            response = archived_client.post(
                "/experimental/epl-outlook",
                json={"player_id": "bissoli", "target_season": "2026-2027"},
            )

        get_settings.cache_clear()
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["destination_scope"], "English Premier League")
        self.assertEqual(len(payload["predictions"]), 3)
        self.assertGreaterEqual(payload["overall_feature_coverage"], 80)
        self.assertTrue(all(0 <= row["predicted_share"] <= 1 for row in payload["predictions"]))
        self.assertTrue(all("temporal_epl_validation" in row for row in payload["predictions"]))
        self.assertFalse(payload["methodology"]["team_specific"])

    def test_similarity_api_exposes_value_screening_without_roi_claims(self) -> None:
        client = TestClient(app)
        response = client.get(
            "/compatibility/similarity/bissoli?top_k=3&team_id=buriram-united"
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["methodology"]["version"], "attacker-similarity-v3")
        self.assertTrue(payload["methodology"]["learned_model_active"])
        self.assertEqual(payload["methodology"]["model_features"], 23)
        self.assertEqual(payload["methodology"]["primary_engine"], "logistic_regression_pair_classifier")
        self.assertEqual(
            payload["methodology"]["value_screening_version"],
            "recruitment-value-screening-v1",
        )
        self.assertTrue(payload["methodology"]["value_screening_changes_similarity_ranking"] is False)
        self.assertGreater(len(payload["results"]), 0)
        for row in payload["results"]:
            self.assertEqual(row["scoring_method"], "learned-v3")
            self.assertIsNotNone(row["learned_model_score"])
            self.assertGreaterEqual(row["model_feature_coverage"], 80)
            self.assertIn("market_value_eur", row)
            self.assertIn("market_value_text", row)
            self.assertIn("value_assessment", row)
            serialized = str(row).lower()
            self.assertNotIn("predicted_roi", serialized)
            self.assertNotIn("profit_probability", serialized)
            self.assertNotIn("success_probability", serialized)

        without_team = client.get(
            "/compatibility/similarity/bissoli?top_k=1"
        )
        self.assertEqual(without_team.status_code, 200)
        row = without_team.json()["results"][0]
        self.assertIn("market_value_eur", row)
        self.assertEqual(row["value_assessment"]["status"], "team_required")
        self.assertIsNone(row["value_assessment"]["screening_score"])

        missing_team = client.get(
            "/compatibility/similarity/bissoli?top_k=1&team_id=does-not-exist"
        )
        self.assertEqual(missing_team.status_code, 404)


if __name__ == "__main__":
    unittest.main()
