from __future__ import annotations

import unittest
from unittest.mock import Mock, patch

from api.core.gemini import scouting_report
from api.routers.explain import scouting_report_route
from api.schemas import ExplainRequest


class LocalScoutingReportTests(unittest.TestCase):
    def test_local_report_is_grounded_in_compatibility_not_outcome_prediction(self) -> None:
        context = {
            "player": {
                "id": "player-1",
                "name": "Test Player",
                "position": "Left Winger",
                "age": 22,
                "new_team": "Current Club",
            },
            "team": {"id": "team-1", "name": "Target Team"},
            "compatibility": {
                "compatibility_score": 70.0,
                "verdict": "Good Tactical Alignment",
                "components": {
                    "tactical_fit": 70.0,
                    "quality_score": 63.2,
                    "readiness_score": 91.0,
                    "data_confidence": 96.0,
                },
                "player_style_vector": {"Finishing": 75.0, "Dribbling": 62.0},
                "strengths": ["Finishing"],
                "weaknesses": ["Progression"],
                "dim_alignment": [
                    {
                        "dimension": "Finishing",
                        "player_projected": 75.0,
                        "team_requirement": 68.0,
                        "gap": 7.0,
                        "importance": 20.0,
                        "match": "strong",
                    }
                ],
            },
        }

        with patch("api.core.gemini._client", return_value=None):
            result = scouting_report(context)

        self.assertTrue(result["is_mock"])
        self.assertEqual(len(result["sections"]), 9)
        report_text = result["markdown"]
        self.assertIn("70.0/100", report_text)
        self.assertIn("Local evidence report", report_text)
        self.assertNotIn("Predicted Adaptation", report_text)
        self.assertNotIn("Minutes Ratio", report_text)


class ScoutingReportRouteTests(unittest.TestCase):
    @patch("api.routers.explain.enforce_llm_rate_limit")
    @patch("api.routers.explain.similar_players", return_value=[])
    @patch("api.routers.explain.player_percentiles", return_value={"Finishing": 80.0})
    @patch("api.routers.explain.compute_compatibility", return_value={"compatibility_score": 70.0})
    @patch("api.routers.explain.data.get_team", return_value={"id": "team-1", "name": "Team"})
    @patch("api.routers.explain.data.get_player", return_value={"id": "player-1", "name": "Player"})
    @patch("api.routers.explain.scouting_report")
    def test_team_report_calls_ai_layer_with_compatibility_context(
        self,
        report_mock: Mock,
        _get_player: Mock,
        _get_team: Mock,
        _compute: Mock,
        _percentiles: Mock,
        _similar: Mock,
        _rate_limit: Mock,
    ) -> None:
        report_mock.return_value = {
            "sections": [{"title": "Summary", "content": "Grounded"}],
            "markdown": "## Summary\nGrounded",
            "is_mock": False,
        }

        response = scouting_report_route(
            ExplainRequest(player_id="player-1", team_id="team-1"),
            Mock(),
        )

        self.assertFalse(response.is_mock)
        context = report_mock.call_args.args[0]
        self.assertEqual(context["compatibility"]["compatibility_score"], 70.0)
        self.assertNotIn("prediction", context)


if __name__ == "__main__":
    unittest.main()
