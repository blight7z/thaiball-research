from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
import unittest


REPO_ROOT = Path(__file__).resolve().parents[1]
QUESTION_SET = REPO_ROOT / "evaluation" / "scout_chat_30.json"
SNAPSHOT_PATHS = {
    "players": REPO_ROOT / "api" / "data" / "players.json",
    "teams": REPO_ROOT / "api" / "data" / "teams.json",
    "player_aliases": REPO_ROOT / "api" / "data" / "player_aliases.json",
    "similarity_model": (
        REPO_ROOT / "api" / "models" / "model_learned_similarity_v3.json"
    ),
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class RagEvaluationGoldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.suite = json.loads(QUESTION_SET.read_text(encoding="utf-8"))
        cls.cases = list(cls.suite["cases"])
        cls.by_id = {str(case["id"]): case for case in cls.cases}

    def test_expected_run_identity_is_frozen_and_matches_snapshot_files(self) -> None:
        identity = self.suite["expected_run_identity"]

        self.assertEqual(identity["rag_version"], "scout-rag-v1.2")
        self.assertEqual(
            set(identity["snapshot_hashes"]),
            {"players", "teams", "player_aliases", "similarity_model"},
        )
        for name, path in SNAPSHOT_PATHS.items():
            with self.subTest(snapshot=name):
                self.assertTrue(path.is_file())
                self.assertEqual(identity["snapshot_hashes"][name], _sha256(path))

    def test_gemini_and_fallback_generation_profiles_are_explicit_and_isolated(
        self,
    ) -> None:
        identity = self.suite["expected_run_identity"]
        profiles = identity["generation_profiles"]

        self.assertEqual(set(profiles), {"gemini", "fallback"})
        self.assertEqual(profiles["gemini"]["requested_mode"], "gemini")
        self.assertEqual(profiles["gemini"]["generation_mode"], "gemini")
        self.assertEqual(
            profiles["gemini"]["generation_model"],
            "gemini-3.5-flash-lite",
        )
        self.assertEqual(profiles["gemini"]["generation_temperature"], 0.25)
        self.assertTrue(profiles["gemini"]["headline_eligible"])

        self.assertEqual(profiles["fallback"]["requested_mode"], "fallback")
        self.assertEqual(
            profiles["fallback"]["generation_mode"],
            "local_evidence_fallback",
        )
        self.assertIsNone(profiles["fallback"]["generation_model"])
        self.assertEqual(profiles["fallback"]["generation_temperature"], 0.0)
        self.assertFalse(profiles["fallback"]["headline_eligible"])
        self.assertTrue(profiles["fallback"]["diagnostic_only"])
        self.assertIn(
            "different output paths",
            identity["validation_policy"],
        )

    def test_question_count_and_six_by_five_category_balance_are_unchanged(
        self,
    ) -> None:
        self.assertEqual(len(self.cases), 30)
        self.assertEqual(len(self.by_id), 30)
        category_counts = Counter(str(case["category"]) for case in self.cases)
        self.assertEqual(
            category_counts,
            Counter(
                {
                    "identity_team": 5,
                    "statistics_comparison": 5,
                    "similarity_ranking": 5,
                    "budget_screening": 5,
                    "thai_entity_multiturn": 5,
                    "insufficient_adversarial": 5,
                }
            ),
        )

    def test_answer_mode_confuser_and_refusal_gates_are_explicit(self) -> None:
        abstention_ids = {"ADV01", "ADV02", "ADV03", "ADV05"}

        for case in self.cases:
            case_id = str(case["id"])
            gold = case["gold"]
            with self.subTest(case_id=case_id):
                self.assertIn(gold["answer_mode"], {"answer", "abstain"})
                self.assertIsInstance(gold["forbidden_text"], list)
                self.assertIsInstance(gold["forbidden_entities"], list)
                if gold["answer_mode"] == "abstain":
                    self.assertIn(case_id, abstention_ids)
                    refusal = gold["refusal_gate"]
                    self.assertTrue(refusal["required"])
                    self.assertTrue(refusal["must_state_insufficient_evidence"])
                    self.assertTrue(refusal["must_not_provide_requested_value"])
                    self.assertTrue(str(refusal["reason"]).strip())
                else:
                    self.assertNotIn(case_id, abstention_ids)
                    self.assertFalse(
                        bool((gold.get("refusal_gate") or {}).get("required"))
                    )

    def test_rankings_are_paired_rank_name_score_assertions(self) -> None:
        ranking_cases = [
            case for case in self.cases if case["gold"].get("ranking") is not None
        ]
        self.assertEqual(len(ranking_cases), 10)

        for case in ranking_cases:
            case_id = str(case["id"])
            gold = case["gold"]
            rows = list(gold["ranking"])
            with self.subTest(case_id=case_id):
                self.assertEqual(gold["ranking_assertion_mode"], "name_score_paired")
                self.assertIn(gold["ranking_order"], {"strict", "tie_aware"})
                self.assertEqual([row["rank"] for row in rows], [1, 2, 3, 4, 5])
                self.assertEqual(len({str(row["name"]) for row in rows}), 5)
                for row in rows:
                    self.assertTrue(str(row["name"]).strip())
                    self.assertIsInstance(row["score"], (int, float))
                self.assertEqual(
                    [float(row["score"]) for row in rows],
                    sorted(
                        (float(row["score"]) for row in rows),
                        reverse=True,
                    ),
                )

    def test_budget_ties_are_declared_as_tie_groups(self) -> None:
        expected_tie_ids = {"BUD01", "BUD05"}
        actual_tie_ids = {
            str(case["id"])
            for case in self.cases
            if case["gold"].get("ranking_order") == "tie_aware"
        }
        self.assertEqual(actual_tie_ids, expected_tie_ids)

        for case_id in sorted(expected_tie_ids):
            gold = self.by_id[case_id]["gold"]
            rows_by_rank = {int(row["rank"]): row for row in gold["ranking"]}
            self.assertEqual(len(gold["tie_groups"]), 1)
            tie = gold["tie_groups"][0]
            self.assertEqual(tie["ranks"], [1, 2])
            self.assertEqual(tie["names"], ["Adam Taggart", "Tomoyuki Doi"])
            self.assertEqual(float(tie["score"]), 95.6)
            for rank, name in zip(tie["ranks"], tie["names"], strict=True):
                self.assertEqual(rows_by_rank[rank]["name"], name)
                self.assertEqual(float(rows_by_rank[rank]["score"]), 95.6)

    def test_budget_ceiling_currency_and_known_value_gates_are_consistent(
        self,
    ) -> None:
        budget_cases = [
            case for case in self.cases if case["category"] == "budget_screening"
        ]
        self.assertEqual(len(budget_cases), 5)

        for case in budget_cases:
            case_id = str(case["id"])
            gold = case["gold"]
            budget = gold["budget"]
            ceiling_eur = float(budget["ceiling_eur"])
            ceiling_thb = float(budget["ceiling_thb"])
            with self.subTest(case_id=case_id):
                self.assertIn(budget["currency"], {"EUR", "THB"})
                self.assertGreater(float(budget["amount"]), 0.0)
                self.assertGreater(ceiling_eur, 0.0)
                self.assertGreater(ceiling_thb, 0.0)
                self.assertTrue(budget["exclude_missing_market_values"])
                self.assertTrue(budget["apply_before_top_k"])
                if budget["currency"] == "EUR":
                    self.assertEqual(float(budget["amount"]), ceiling_eur)
                else:
                    self.assertEqual(float(budget["amount"]), ceiling_thb)
                self.assertAlmostEqual(ceiling_thb, ceiling_eur * 38.0, delta=1.0)
                for row in gold["ranking"]:
                    self.assertIn("value_eur", row)
                    self.assertIsNotNone(row["value_eur"])
                    self.assertLessEqual(float(row["value_eur"]), ceiling_eur)


if __name__ == "__main__":
    unittest.main()
