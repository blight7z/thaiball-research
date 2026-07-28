from __future__ import annotations

import unittest
from unittest.mock import patch

from api.core.gemini import local_team_summary, scouting_report
from api.ml.compatibility_report import build_compatibility_report


class BilingualReportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.player = {
            "name": "Test Player",
            "position": "Left Winger",
            "position_code": "LW",
            "age": 23,
            "new_team": "Current Club",
        }
        self.team = {
            "name": "Target Team",
            "average_possession": 58.0,
            "goals_per_match": 1.8,
            "goals_conceded_per_match": 1.1,
            "big_chances": 40,
            "shots_on_target_per_match": 5.2,
            "touches_in_opposition_box": 650,
            "fotmob_rating": 7.0,
        }
        self.compatibility = {
            "compatibility_score": 72.0,
            "verdict": "Good Tactical Alignment",
            "components": {
                "tactical_fit": 72.0,
                "quality_score": 68.0,
                "readiness_score": 90.0,
                "data_confidence": 95.0,
            },
            "player_style_vector": {"Finishing": 75.0, "Progression": 55.0},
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
                },
                {
                    "dimension": "Progression",
                    "player_projected": 55.0,
                    "team_requirement": 70.0,
                    "gap": -15.0,
                    "importance": 18.0,
                    "match": "weak",
                },
            ],
        }

    def test_compatibility_report_follows_requested_language(self) -> None:
        english = build_compatibility_report(
            self.player,
            self.team,
            self.compatibility,
            language="en",
        )
        thai = build_compatibility_report(
            self.player,
            self.team,
            self.compatibility,
            language="th",
        )

        self.assertIn("# Compatibility Report", english)
        self.assertIn("not a probability of success", english)
        self.assertIn("# รายงานความเข้ากัน", thai)

    def test_local_scouting_report_follows_requested_language(self) -> None:
        context = {
            "player": self.player,
            "team": self.team,
            "compatibility": self.compatibility,
            "language": "en",
        }
        with patch("api.core.gemini._client", return_value=None):
            report = scouting_report(context)

        self.assertTrue(report["is_mock"])
        self.assertEqual(report["sections"][0]["title"], "Executive Summary")
        self.assertIn("Gemini was unavailable", report["markdown"])

    def test_team_summary_follows_requested_language(self) -> None:
        english = local_team_summary(self.team, "en")
        thai = local_team_summary(self.team, "th")

        self.assertIn("Tactical Profile", english)
        self.assertIn("not a match-outcome prediction", english)
        self.assertIn("โปรไฟล์แท็กติก", thai)


if __name__ == "__main__":
    unittest.main()
