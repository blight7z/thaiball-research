from __future__ import annotations

import unittest

from api import data
from api.ml.attacker_profiles import (
    ATTACKER_AXES,
    build_attacker_profile,
    compute_attacker_team_fit,
    primary_attacker_role,
)
from api.ml.similar_compat import build_similarity_report


class AttackerProfileTests(unittest.TestCase):
    def test_specific_all_positions_override_generic_position(self) -> None:
        player = {"position": "midfielder", "all_positions": "Right Winger, Striker"}
        self.assertEqual(primary_attacker_role(player), "RW")

    def test_low_minutes_are_shrunk_towards_median(self) -> None:
        pool = []
        for index in range(30):
            pool.append({
                "id": f"p-{index}",
                "name": f"P {index}",
                "position": "Attacking Midfielder",
                "before_minutes": 900,
                "before_goals_per90": index / 30,
                "before_xg_per90": index / 35,
                "before_xgot_per90": index / 35,
                "before_shots_on_target_per90": index / 12,
                "before_npxg_per90": index / 35,
            })
        target = dict(pool[-1])
        target["id"] = "low-minute"
        target["before_minutes"] = 9
        profile = build_attacker_profile(target, [*pool, target])
        self.assertLess(abs(profile["axes"]["Finishing"] - 50), abs(profile["raw_axes"]["Finishing"] - 50))

    def test_live_data_fit_and_similarity_contract(self) -> None:
        players = data.players()
        teams = data.teams()
        target = next(player for player in players if primary_attacker_role(player))
        fit = compute_attacker_team_fit(target, teams[0], players, teams)
        self.assertTrue(0 <= fit["compatibility_score"] <= 100)
        self.assertEqual([row["dimension"] for row in fit["dim_alignment"]], ATTACKER_AXES)
        self.assertAlmostEqual(
            fit["compatibility_score"],
            fit["components"]["tactical_fit"],
            delta=0.1,
        )
        self.assertEqual(fit["methodology"]["headline_score"], "tactical_requirement_fit")
        self.assertEqual(fit["methodology"]["score_weights"]["role_quality"], 0.0)
        self.assertTrue(all("requirement_fit" in row for row in fit["dim_alignment"]))

        report = build_similarity_report(target["id"], top_k=3, team_id=teams[0]["id"])
        self.assertIsNotNone(report)
        assert report is not None
        self.assertEqual(report["axes"], ATTACKER_AXES)
        self.assertLessEqual(len(report["results"]), 3)
        self.assertTrue(all(row["id"] != target["id"] for row in report["results"]))
        self.assertEqual(
            [row["rank"] for row in report["results"]],
            list(range(1, len(report["results"]) + 1)),
        )
        self.assertEqual(
            [row["similarity_score"] for row in report["results"]],
            sorted(
                [row["similarity_score"] for row in report["results"]],
                reverse=True,
            ),
        )
        for row in report["results"]:
            source = data.get_player(row["id"])
            assert source is not None
            self.assertEqual(row["market_value_eur"], source.get("market_value_eur"))
            self.assertEqual(row["market_value_text"], source.get("market_value_text"))
            self.assertEqual(row["market_value_date"], source.get("market_value_date"))
            self.assertEqual(row["contract_end"], source.get("contract_end"))
            self.assertIsNotNone(row["value_assessment"])
            assessment = row["value_assessment"]
            self.assertEqual(assessment["team_fit_score"], row["team_fit_score"])
            if row["market_value_eur"]:
                self.assertEqual(assessment["status"], "available")
                self.assertTrue(0 <= assessment["screening_score"] <= 100)

    def test_bissoli_buriram_fit_is_not_distorted_by_raw_defensive_volume(self) -> None:
        players = data.players()
        teams = data.teams()
        player = next(row for row in players if row["id"] == "bissoli")
        team = next(row for row in teams if row["id"] == "buriram-united")
        fit = compute_attacker_team_fit(player, team, players, teams)

        self.assertGreaterEqual(fit["compatibility_score"], 65.0)
        self.assertLess(fit["team_profile"]["need_weights"]["Pressing"], 0.30)
        finishing = next(row for row in fit["dim_alignment"] if row["dimension"] == "Finishing")
        self.assertEqual(finishing["match"], "strong")

    def test_squad_context_is_separate_from_headline_score(self) -> None:
        from api.ml.compatibility import compute_compatibility

        player = next(row for row in data.players() if row["id"] == "bissoli")
        team = next(row for row in data.teams() if row["id"] == "buriram-united")
        result = compute_compatibility(player, team)
        context = result["squad_context"]

        self.assertTrue(context["candidate_already_observed_at_team"])
        self.assertFalse(context["included_in_compatibility_score"])
        self.assertGreaterEqual(context["observed_attackers_total"], 1)
        self.assertIn(context["depth_status"], {"thin", "balanced", "crowded"})
        self.assertFalse(context["context_availability"]["formation_history"])


if __name__ == "__main__":
    unittest.main()
