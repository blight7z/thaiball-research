from __future__ import annotations

from collections import Counter
import importlib
import json
from pathlib import Path
import re
import sys
import unittest


REPO_ROOT = Path(__file__).resolve().parents[1]
EVALUATION_ROOT = REPO_ROOT / "evaluation"
RESULTS_ROOT = EVALUATION_ROOT / "results"
QUESTION_SET = EVALUATION_ROOT / "scout_chat_30.json"
METRICS = RESULTS_ROOT / "rag_gemini_v1_metrics.json"
RAW_RESULTS = RESULTS_ROOT / "rag_gemini_v1_raw.json"


class RagEvaluationArtifactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.questions = json.loads(QUESTION_SET.read_text(encoding="utf-8"))
        cls.metrics = (
            json.loads(METRICS.read_text(encoding="utf-8"))
            if METRICS.exists()
            else None
        )
        cls.raw_results = (
            json.loads(RAW_RESULTS.read_text(encoding="utf-8"))
            if RAW_RESULTS.exists()
            else None
        )

    def test_frozen_question_set_has_30_unique_cases_in_six_balanced_categories(
        self,
    ) -> None:
        cases = self.questions.get("cases")
        self.assertIsInstance(cases, list)
        self.assertEqual(len(cases), 30)

        case_ids = [case.get("id") for case in cases]
        self.assertTrue(all(case_ids))
        self.assertEqual(len(case_ids), len(set(case_ids)))

        expected_categories = {
            "identity_team",
            "statistics_comparison",
            "similarity_ranking",
            "budget_screening",
            "thai_entity_multiturn",
            "insufficient_adversarial",
        }
        category_counts = Counter(case.get("category") for case in cases)
        self.assertEqual(set(category_counts), expected_categories)
        self.assertEqual(
            category_counts,
            Counter({category: 5 for category in expected_categories}),
        )

        for case in cases:
            with self.subTest(case_id=case.get("id")):
                self.assertIn("gold", case)
                self.assertIsInstance(case["gold"], dict)
                self.assertTrue(case["gold"])
                self.assertIn("required_sources", case["gold"])
                self.assertIsInstance(case["gold"]["required_sources"], list)
                self.assertIn("answer_mode", case["gold"])

    def test_runner_and_scorer_modules_are_importable(self) -> None:
        repo_root_text = str(REPO_ROOT)
        if repo_root_text not in sys.path:
            sys.path.insert(0, repo_root_text)

        runner = importlib.import_module("scripts.run_rag_evaluation")
        scorer = importlib.import_module("scripts.score_rag_evaluation")

        self.assertTrue(callable(runner._run))
        self.assertTrue(callable(runner._parse_args))
        self.assertTrue(callable(scorer.main))
        self.assertEqual(
            scorer.DEFAULT_FALLBACK.resolve(),
            runner.DEFAULT_FALLBACK_RESULT.resolve(),
        )

    def test_metrics_can_be_final_only_after_all_audits_are_verified(self) -> None:
        if self.metrics is None:
            self.skipTest("No generated metrics artifact has been committed yet.")
        audited_cases = int(self.metrics.get("verified_audit_cases") or 0)
        frozen_cases = int(self.metrics.get("frozen_case_count") or 30)
        status = str(self.metrics.get("status") or "").upper()
        if audited_cases < frozen_cases:
            self.assertNotEqual(status, "FINAL")
        if status == "FINAL":
            self.assertEqual(audited_cases, frozen_cases)
            self.assertEqual(self.metrics.get("generated_prefix_case_count"), frozen_cases)
            self.assertEqual(self.metrics.get("model"), "gemini-3.5-flash-lite")
            self.assertEqual(self.metrics.get("rag_version"), "scout-rag-v1.2")

    def test_raw_results_do_not_contain_api_keys_or_secrets(self) -> None:
        if self.raw_results is None:
            self.skipTest("No generated raw benchmark artifact has been committed yet.")
        forbidden_keys = {
            "api_key",
            "google_api_key",
            "gemini_api_key",
            "authorization",
            "x-goog-api-key",
            "secret",
            "access_token",
            "refresh_token",
        }

        def visit(value: object) -> None:
            if isinstance(value, dict):
                for key, child in value.items():
                    self.assertNotIn(str(key).casefold(), forbidden_keys)
                    visit(child)
            elif isinstance(value, list):
                for child in value:
                    visit(child)

        visit(self.raw_results)

        raw_text = RAW_RESULTS.read_text(encoding="utf-8")
        self.assertIsNone(
            re.search(r"\bAIza[0-9A-Za-z_-]{20,}\b", raw_text),
            "A Google API key-like value was found in the raw evaluation artifact.",
        )
        self.assertIsNone(
            re.search(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{16,}", raw_text),
            "A bearer-token-like value was found in the raw evaluation artifact.",
        )


if __name__ == "__main__":
    unittest.main()
