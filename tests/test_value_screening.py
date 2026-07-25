from __future__ import annotations

import math
import unittest

from api.ml.value_screening import build_value_screening, market_value_context


def _player(
    player_id: str,
    *,
    position: str = "Striker",
    market_value_eur: float | None = None,
    age: float | None = None,
) -> dict:
    return {
        "id": player_id,
        "name": player_id,
        "position": position,
        "market_value_eur": market_value_eur,
        "market_value_text": f"€{market_value_eur:,.0f}" if market_value_eur else None,
        "age": age,
    }


class ValueScreeningTests(unittest.TestCase):
    def setUp(self) -> None:
        self.target = _player("target", market_value_eur=1_000_000, age=23)
        self.pool = [
            _player("low", market_value_eur=500_000, age=20),
            self.target,
            _player("tie", market_value_eur=1_000_000, age=23),
            _player("high", market_value_eur=2_000_000, age=30),
            _player(
                "different-role-outlier",
                position="Attacking Midfielder",
                market_value_eur=100_000_000,
                age=19,
            ),
        ]
        self.fit = {
            "compatibility_score": 80.0,
            "components": {
                "tactical_fit": 80.0,
                "quality_score": 70.0,
                "data_confidence": 85.0,
            },
        }
        self.team = {"id": "team", "name": "Test Team"}

    def test_role_cohort_percentiles_are_tie_safe(self) -> None:
        context = market_value_context(self.target, self.pool)
        self.assertEqual(context["role"], "ST")
        self.assertEqual(context["market_value_cohort_size"], 4)
        self.assertEqual(context["market_value_percentile"], 50.0)
        self.assertEqual(context["relative_cost_score"], 50.0)
        self.assertEqual(context["age_percentile"], 50.0)
        self.assertEqual(context["development_runway_score"], 50.0)

    def test_formula_is_transparent_and_bounded(self) -> None:
        result = build_value_screening(
            self.target,
            self.pool,
            team=self.team,
            fit_result=self.fit,
        )
        self.assertEqual(result["status"], "available")
        self.assertEqual(result["sporting_case_score"], 75.0)
        self.assertEqual(result["screening_score"], 67.5)
        self.assertEqual(result["methodology"]["version"], "recruitment-value-screening-v1")
        self.assertIn("not financial ROI", result["methodology"]["score_type"])
        for key in (
            "screening_score",
            "sporting_case_score",
            "team_fit_score",
            "tactical_fit_score",
            "role_quality_score",
            "relative_cost_score",
            "development_runway_score",
        ):
            value = result[key]
            self.assertIsNotNone(value)
            self.assertTrue(math.isfinite(value))
            self.assertTrue(0.0 <= value <= 100.0)

    def test_missing_or_invalid_price_is_not_treated_as_free(self) -> None:
        for invalid in (None, 0.0, -1.0, float("nan")):
            with self.subTest(invalid=invalid):
                player = _player("missing", market_value_eur=invalid, age=23)
                result = build_value_screening(
                    player,
                    [*self.pool, player],
                    team=self.team,
                    fit_result=self.fit,
                )
                self.assertEqual(result["status"], "missing_market_value")
                self.assertIsNone(result["screening_score"])
                self.assertIsNone(result["market_value_percentile"])
                self.assertIsNone(result["relative_cost_score"])

    def test_team_context_is_required_for_a_value_judgement(self) -> None:
        result = build_value_screening(self.target, self.pool)
        self.assertEqual(result["status"], "team_required")
        self.assertIsNone(result["screening_score"])
        self.assertEqual(result["verdict_label"], "Select a target team")

    def test_missing_age_does_not_use_an_imputed_default(self) -> None:
        player = _player("missing-age", market_value_eur=1_000_000, age=None)
        result = build_value_screening(
            player,
            [*self.pool, player],
            team=self.team,
            fit_result=self.fit,
        )
        self.assertEqual(result["status"], "missing_age")
        self.assertIsNone(result["development_runway_score"])
        self.assertIsNone(result["screening_score"])

    def test_limitations_name_the_unobserved_financial_inputs(self) -> None:
        result = build_value_screening(
            self.target,
            self.pool,
            team=self.team,
            fit_result=self.fit,
        )
        limitations = " ".join(result["limitations"]).lower()
        for phrase in ("transfer fee", "wages", "bonuses", "financial roi"):
            self.assertIn(phrase, limitations)


if __name__ == "__main__":
    unittest.main()
