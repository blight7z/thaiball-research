from __future__ import annotations

import unittest

import numpy as np
import pandas as pd

from Clean.validate_transfer_ranking import (
    _paired_quality_bootstrap,
    plausible_player_candidates,
    random_baseline,
    tie_aware_rank_metrics,
)


class TransferRankingTests(unittest.TestCase):
    def test_equal_scores_match_random_tie_breaking_baseline(self) -> None:
        scores = [50.0] * 16
        metrics = tie_aware_rank_metrics(scores, actual_index=0)
        baseline = random_baseline(16)

        self.assertAlmostEqual(metrics["rank"], 8.5)
        self.assertAlmostEqual(metrics["hit_at_1"], baseline["random_hit_at_1"])
        self.assertAlmostEqual(metrics["hit_at_3"], baseline["random_hit_at_3"])
        self.assertAlmostEqual(metrics["hit_at_5"], baseline["random_hit_at_5"])
        self.assertAlmostEqual(metrics["mrr"], baseline["random_mrr"])
        self.assertAlmostEqual(metrics["normalized_rank"], 0.5)

    def test_best_actual_candidate_receives_perfect_rank(self) -> None:
        metrics = tie_aware_rank_metrics([90.0, 80.0, 70.0, 60.0], actual_index=0)
        self.assertEqual(metrics["rank"], 1.0)
        self.assertEqual(metrics["hit_at_1"], 1.0)
        self.assertEqual(metrics["mrr"], 1.0)
        self.assertEqual(metrics["ndcg"], 1.0)
        self.assertEqual(metrics["normalized_rank"], 1.0)

    def test_plausible_candidate_set_keeps_actual_and_deduplicates_players(self) -> None:
        rows = []
        for index in range(10):
            rows.append(
                {
                    "transfer_event_id": f"event-{index}",
                    "group_player_id": f"player-{index}",
                    "position_code": "CF",
                    "input_age_at_transfer": 24 + (index % 3),
                    "input_old_league_rating": 70 + (index % 4),
                    "before_minutes": 500 + index,
                }
            )
        rows.append({**rows[1], "transfer_event_id": "duplicate-player", "before_minutes": 100})
        market = pd.DataFrame(rows)
        actual = market.iloc[0]

        candidates, policy = plausible_player_candidates(
            actual,
            market,
            min_candidates=8,
            age_window=4,
            rating_window=15,
        )

        self.assertEqual(policy, "role_age_rating")
        self.assertIn("event-0", candidates["transfer_event_id"].tolist())
        self.assertEqual(candidates["group_player_id"].nunique(), len(candidates))
        self.assertGreaterEqual(len(candidates), 8)
        self.assertFalse(np.any(candidates["before_minutes"].astype(float) < 90))

    def test_paired_quality_bootstrap_uses_query_level_differences(self) -> None:
        compatibility = pd.DataFrame(
            {
                "query_id": [f"q-{index}" for index in range(10)],
                "group_player_id": [f"p-{index}" for index in range(10)],
                "normalized_rank": [0.60] * 10,
            }
        )
        quality = pd.DataFrame(
            {
                "query_id": [f"q-{index}" for index in range(10)],
                "normalized_rank": [0.50] * 10,
            }
        )

        result = _paired_quality_bootstrap(
            compatibility,
            quality,
            repeats=50,
            seed=42,
        )

        self.assertAlmostEqual(result["normalized_rank_gain_vs_quality"], 0.10)
        self.assertAlmostEqual(result["normalized_rank_gain_vs_quality_ci_low"], 0.10)
        self.assertAlmostEqual(result["normalized_rank_gain_vs_quality_ci_high"], 0.10)


if __name__ == "__main__":
    unittest.main()
