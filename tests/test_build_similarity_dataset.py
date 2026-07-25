from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

import pandas as pd


MODULE_PATH = Path(__file__).resolve().parents[1] / "Clean" / "build_similarity_dataset.py"
SPEC = importlib.util.spec_from_file_location("build_similarity_dataset", MODULE_PATH)
assert SPEC and SPEC.loader
similarity = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = similarity
SPEC.loader.exec_module(similarity)

TRAIN_MODULE_PATH = Path(__file__).resolve().parents[1] / "Clean" / "train_learned_similarity.py"
TRAIN_SPEC = importlib.util.spec_from_file_location("train_learned_similarity", TRAIN_MODULE_PATH)
assert TRAIN_SPEC and TRAIN_SPEC.loader
training = importlib.util.module_from_spec(TRAIN_SPEC)
sys.modules[TRAIN_SPEC.name] = training
TRAIN_SPEC.loader.exec_module(training)


def _source_row(**overrides: object) -> dict[str, object]:
    row: dict[str, object] = {
        "fotmob_player_id": "1",
        "player_name": "Player 1",
        "position": "Striker",
        "team": "Team A",
        "league_key": "thai1",
        "source_league": "Thai League 1",
        "source_season": "2023",
        "minutes_played": 900,
        "stats_available": True,
        "stats_usable_for_training": True,
        "stats_season_exact": True,
        "stats_deep_feature_count": 40,
        "stats_tournament_match_score": 1.0,
        "error": "",
    }
    for feature in (*similarity.CORE23, *similarity.EXTENDED7):
        row.setdefault(feature.source, 50.0 if feature.source.endswith("_pct") else 10.0)
    row.update(overrides)
    return row


def _player_id_for_partition(partition: str, start: int = 1) -> str:
    for value in range(start, start + 10000):
        player_id = str(value)
        if similarity.player_partition(player_id, 42)[1] == partition:
            return player_id
    raise AssertionError(f"Could not find player id for partition {partition}")


def _model_row(player_id: str, year: int, role: str, league: str = "thai1") -> dict[str, object]:
    bucket, partition = similarity.player_partition(player_id, 42)
    return {
        "row_id": f"{player_id}|{year}|{league}",
        "fotmob_player_id": player_id,
        "player_name": f"Player {player_id}",
        "start_year": year,
        "role": role,
        "league_key": league,
        "player_bucket": bucket,
        "player_partition": partition,
        "minute_reliability": 1.0,
    }


class SimilarityDatasetTests(unittest.TestCase):
    def test_midrank_percentile_is_tie_safe_and_zero_to_one_hundred(self) -> None:
        values = pd.Series([1.0, 2.0, 2.0, 4.0])
        result = similarity.midrank_percentile(values)
        self.assertEqual(result.tolist(), [0.0, 50.0, 50.0, 100.0])

    def test_prepare_core_converts_counts_and_keeps_best_player_year(self) -> None:
        source = pd.DataFrame(
            [
                _source_row(goals=10, stats_deep_feature_count=30, minutes_played=900),
                _source_row(
                    league_key="j1",
                    goals=20,
                    stats_deep_feature_count=40,
                    minutes_played=1800,
                ),
                _source_row(
                    fotmob_player_id="2",
                    player_name="Player 2",
                    goals=5,
                    successful_passes_pct=77.0,
                ),
            ]
        )
        core, deduplicated, excluded = similarity.prepare_core_rows(
            source, min_minutes=90, min_cohort_size=8, seed=42
        )

        self.assertEqual(len(core), 2)
        selected = core.loc[core["fotmob_player_id"].eq("1")].iloc[0]
        self.assertEqual(selected["league_key"], "j1")
        self.assertAlmostEqual(selected["goals_per90"], 1.0)
        self.assertEqual(
            core.loc[core["fotmob_player_id"].eq("2"), "successful_passes_pct"].iloc[0],
            77.0,
        )
        self.assertEqual(len(deduplicated), 2)
        self.assertIn("duplicate_player_year_lower_quality", set(excluded["exclusion_reason"]))

    def test_small_league_fallback_and_dispossessed_direction(self) -> None:
        rows = []
        for index, (league, value) in enumerate(
            (("thai1", 1.0), ("thai1", 2.0), ("j1", 3.0), ("j1", 4.0))
        ):
            rows.append(
                {
                    "row_id": str(index),
                    "league_key": league,
                    "start_year": 2024,
                    "role": "Striker",
                    "minutes_played": 900,
                    "dispossessed_per90": value,
                }
            )
        spec = similarity.FeatureSpec(
            "dispossessed", "dispossessed_per90", "per90", higher_is_better=False
        )
        normalized = similarity.normalize_feature_table(pd.DataFrame(rows), (spec,), min_cohort_size=3)

        self.assertEqual(set(normalized["normalization_scope"]), {"global_season_role"})
        best = normalized.loc[normalized["dispossessed_per90"].eq(1.0)].iloc[0]
        worst = normalized.loc[normalized["dispossessed_per90"].eq(4.0)].iloc[0]
        self.assertAlmostEqual(best["pct_dispossessed_per90"], 100.0)
        self.assertAlmostEqual(worst["pct_dispossessed_per90"], 0.0)

    def test_adjacent_pairs_and_strict_temporal_players_stay_unseen(self) -> None:
        train_id = _player_id_for_partition("train")
        strict_id = _player_id_for_partition("strict_test")
        core = pd.DataFrame(
            [
                _model_row(train_id, 2022, "Striker"),
                _model_row(train_id, 2023, "Striker"),
                _model_row(strict_id, 2023, "Left Winger", "j1"),
                _model_row(strict_id, 2024, "Right Winger", "j1"),
                _model_row(strict_id, 2025, "Right Winger", "thai1"),
            ]
        )
        pairs = similarity.build_positive_pairs(core, temporal_test_anchor_year=2024)

        strict_temporal = pairs.loc[
            pairs["fotmob_player_id"].eq(strict_id) & pairs["split"].eq("temporal_test")
        ]
        self.assertEqual(len(strict_temporal), 1)
        self.assertEqual(strict_temporal.iloc[0]["player_partition"], "strict_test")
        train_validation_ids = set(
            pairs.loc[pairs["split"].isin(["train", "validation"]), "fotmob_player_id"]
        )
        self.assertNotIn(strict_id, train_validation_ids)
        self.assertFalse(((pairs["anchor_year"] == 2022) & (pairs["target_year"] == 2024)).any())

    def test_proxy_negatives_match_role_year_partition_and_player_differs(self) -> None:
        train_ids: list[str] = []
        cursor = 1
        while len(train_ids) < 4:
            candidate = _player_id_for_partition("train", cursor)
            if candidate not in train_ids:
                train_ids.append(candidate)
            cursor = int(candidate) + 1
        rows = []
        for index, player_id in enumerate(train_ids):
            league = "thai1" if index < 2 else "j1"
            rows.extend(
                [
                    _model_row(player_id, 2022, "Striker", league),
                    _model_row(player_id, 2023, "Striker", league),
                ]
            )
        core = pd.DataFrame(rows)
        pairs = similarity.build_positive_pairs(core, temporal_test_anchor_year=2024)
        examples = similarity.build_pair_examples(
            core, pairs.iloc[[0]], "train", negatives_per_positive=2, seed=42
        )
        negatives = examples.loc[examples["label"].eq(0)]
        core_by_id = core.set_index("row_id")
        query_player = core_by_id.loc[examples.iloc[0]["query_row_id"], "fotmob_player_id"]

        self.assertEqual(len(negatives), 2)
        for row in negatives.itertuples(index=False):
            candidate = core_by_id.loc[row.candidate_row_id]
            self.assertNotEqual(candidate["fotmob_player_id"], query_player)
            self.assertEqual(candidate["start_year"], row.candidate_year)
            self.assertEqual(candidate["role"], row.candidate_role)
            self.assertEqual(row.candidate_role, "Striker")
            self.assertEqual(candidate["player_partition"], "train")

    def test_pair_matrix_uses_only_absolute_feature_differences(self) -> None:
        core = pd.DataFrame(
            [
                {"row_id": "q", "norm_a": -0.5, "norm_b": 0.2},
                {"row_id": "c", "norm_a": 0.25, "norm_b": -0.1},
            ]
        ).set_index("row_id", drop=False)
        examples = pd.DataFrame(
            [
                {
                    "query_row_id": "q",
                    "candidate_row_id": "c",
                    "label": 1,
                    "pair_confidence": 0.8,
                }
            ]
        )
        x_values, y_values, weights = training.pair_matrix(
            examples, core, ["norm_a", "norm_b"]
        )
        self.assertEqual(x_values.tolist(), [[0.75, 0.30000000000000004]])
        self.assertEqual(y_values.tolist(), [1])
        self.assertEqual(weights.tolist(), [0.8])

    def test_v21_compatible_baseline_scores_identical_profile_higher(self) -> None:
        feature_columns = sorted(
            {feature for specs in training.AXIS_FEATURES.values() for feature, _ in specs}
        )
        query_data = {feature: 0.0 for feature in feature_columns}
        query_data.update({"role": "Striker", "minute_reliability": 1.0})
        identical = dict(query_data)
        far = {feature: 1.0 for feature in feature_columns}
        far.update({"role": "Striker", "minute_reliability": 1.0})
        scores = training.v21_compatible_scores(
            pd.Series(query_data), pd.DataFrame([identical, far])
        )
        self.assertGreater(scores[0], scores[1])

    def test_expected_random_retrieval_metrics_use_candidate_pool_size(self) -> None:
        metrics = training.expected_random_metrics(100)
        self.assertAlmostEqual(metrics["recall_at_1"], 0.01)
        self.assertAlmostEqual(metrics["recall_at_5"], 0.05)
        self.assertAlmostEqual(metrics["recall_at_10"], 0.10)
        self.assertAlmostEqual(metrics["normalized_rank"], 0.5)


if __name__ == "__main__":
    unittest.main()
