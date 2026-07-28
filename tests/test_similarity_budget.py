from __future__ import annotations

import unittest

from fastapi.testclient import TestClient

from api.main import app
from api.ml.similar_compat import EUR_TO_THB, build_similarity_report


class SimilarityBudgetTests(unittest.TestCase):
    def test_no_budget_preserves_existing_ranking(self) -> None:
        baseline = build_similarity_report("andros-townsend", top_k=5)
        explicit = build_similarity_report(
            "andros-townsend",
            top_k=5,
            max_market_value=None,
            budget_currency="THB",
        )
        assert baseline is not None and explicit is not None

        self.assertEqual(
            [row["id"] for row in baseline["results"]],
            [row["id"] for row in explicit["results"]],
        )
        self.assertFalse(explicit["budget_filter"]["active"])

    def test_eur_and_thb_ceilings_are_equivalent(self) -> None:
        ceiling_eur = 600_000.0
        eur = build_similarity_report(
            "andros-townsend",
            top_k=10,
            max_market_value=ceiling_eur,
            budget_currency="EUR",
        )
        thb = build_similarity_report(
            "andros-townsend",
            top_k=10,
            max_market_value=ceiling_eur * EUR_TO_THB,
            budget_currency="THB",
        )
        assert eur is not None and thb is not None

        self.assertEqual(
            [row["id"] for row in eur["results"]],
            [row["id"] for row in thb["results"]],
        )
        self.assertEqual(
            eur["budget_filter"]["eligible_candidate_count"],
            thb["budget_filter"]["eligible_candidate_count"],
        )

    def test_budget_filters_before_top_k_and_excludes_unknown_prices(self) -> None:
        ceiling = 300_000.0
        report = build_similarity_report(
            "andros-townsend",
            top_k=10,
            max_market_value=ceiling,
            budget_currency="EUR",
        )
        assert report is not None
        metadata = report["budget_filter"]

        self.assertTrue(metadata["active"])
        self.assertGreater(metadata["excluded_over_budget_count"], 0)
        self.assertGreater(metadata["excluded_missing_value_count"], 0)
        self.assertFalse(metadata["unknown_values_included"])
        self.assertLessEqual(len(report["results"]), 10)
        self.assertTrue(report["results"])
        for row in report["results"]:
            self.assertIsNotNone(row["market_value_eur"])
            self.assertLessEqual(float(row["market_value_eur"]), ceiling)
        scores = [row["similarity_score"] for row in report["results"]]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_boundary_value_is_included(self) -> None:
        unfiltered = build_similarity_report("andros-townsend", top_k=1)
        assert unfiltered is not None
        candidate = unfiltered["results"][0]
        ceiling = float(candidate["market_value_eur"])

        filtered = build_similarity_report(
            "andros-townsend",
            top_k=10,
            max_market_value=ceiling,
            budget_currency="EUR",
        )
        assert filtered is not None
        self.assertIn(candidate["id"], [row["id"] for row in filtered["results"]])

    def test_api_rejects_invalid_budget_values_and_currency(self) -> None:
        client = TestClient(app)
        zero = client.get(
            "/compatibility/similarity/andros-townsend?max_market_value=0"
        )
        invalid_currency = client.get(
            "/compatibility/similarity/andros-townsend"
            "?max_market_value=100000&budget_currency=USD"
        )

        self.assertEqual(zero.status_code, 422)
        self.assertEqual(invalid_currency.status_code, 422)


if __name__ == "__main__":
    unittest.main()
