from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import run_rag_evaluation as runner


class RagEvaluationRunnerTests(unittest.TestCase):
    def test_mode_specific_default_outputs_keep_fallback_separate(self) -> None:
        with patch.object(sys, "argv", ["run_rag_evaluation.py"]):
            parsed_defaults = runner._parse_args()
        self.assertEqual(
            parsed_defaults.require_model,
            "gemini-3.5-flash-lite",
        )
        self.assertIsNone(parsed_defaults.output)

        gemini = runner._resolve_output_path(
            argparse.Namespace(mode="gemini", output=None)
        )
        fallback = runner._resolve_output_path(
            argparse.Namespace(mode="fallback", output=None)
        )
        self.assertEqual(gemini, runner.DEFAULT_GEMINI_RESULT.resolve())
        self.assertEqual(fallback, runner.DEFAULT_FALLBACK_RESULT.resolve())
        self.assertNotEqual(gemini, fallback)

        with self.assertRaisesRegex(SystemExit, "reserved Gemini artifact"):
            runner._resolve_output_path(
                argparse.Namespace(
                    mode="fallback",
                    output=str(runner.DEFAULT_GEMINI_RESULT),
                )
            )

    def test_citation_extractor_accepts_only_bracketed_source_ids(self) -> None:
        text = (
            "plain S1; valid [S2]; grouped [S3, S4]; "
            "invalid [source S5]; invalid [S6; S7]"
        )
        self.assertEqual(runner._extract_citation_ids(text), ["S2", "S3", "S4"])

    def test_stratified_order_is_stable_and_round_robins_categories(self) -> None:
        categories = [f"category_{index}" for index in range(6)]
        cases = [
            {"id": f"{category}_{index}", "category": category}
            for category in categories
            for index in range(3)
        ]
        first = runner._ordered_cases(cases, seed=12345)
        second = runner._ordered_cases(cases, seed=12345)

        self.assertEqual(
            [case["id"] for case in first],
            [case["id"] for case in second],
        )
        self.assertEqual(
            len({case["category"] for case in first[:6]}),
            6,
        )

    def test_run_identity_contains_full_stable_manifest(self) -> None:
        question_path = REPO_ROOT / "evaluation" / "scout_chat_30.json"
        suite = json.loads(question_path.read_text(encoding="utf-8"))
        ordered = runner._ordered_cases(
            list(suite["cases"]),
            runner.DEFAULT_EVALUATION_SEED,
        )
        identity = runner._build_run_identity(
            question_path=question_path,
            suite=suite,
            mode="gemini",
            requested_model="gemini-3.5-flash-lite",
            seed=runner.DEFAULT_EVALUATION_SEED,
            ordered_cases=ordered,
        )
        repeated = runner._build_run_identity(
            question_path=question_path,
            suite=suite,
            mode="gemini",
            requested_model="gemini-3.5-flash-lite",
            seed=runner.DEFAULT_EVALUATION_SEED,
            ordered_cases=ordered,
        )

        self.assertEqual(identity, repeated)
        self.assertEqual(identity["mode"], "gemini")
        self.assertEqual(identity["requested_model"], "gemini-3.5-flash-lite")
        self.assertEqual(identity["rag_version"], runner.RAG_VERSION)
        self.assertEqual(
            set(identity["snapshot_hashes"]),
            {"players", "teams", "player_aliases", "similarity_model"},
        )
        self.assertRegex(identity["question_sha256"], r"^[0-9a-f]{64}$")
        self.assertRegex(
            identity["git_state"]["runtime_diff_sha256"],
            r"^[0-9a-f]{64}$",
        )
        self.assertRegex(
            identity["code_state"]["manifest_sha256"],
            r"^[0-9a-f]{64}$",
        )
        self.assertEqual(
            identity["evaluation_order"]["algorithm"],
            runner.EVALUATION_ORDER_ALGORITHM,
        )
        self.assertEqual(len(identity["evaluation_order"]["case_ids"]), 30)

        fallback_identity = runner._build_run_identity(
            question_path=question_path,
            suite=suite,
            mode="fallback",
            requested_model=None,
            seed=runner.DEFAULT_EVALUATION_SEED,
            ordered_cases=ordered,
        )
        self.assertIsNone(fallback_identity["requested_model"])
        self.assertEqual(
            fallback_identity["generation_profile"]["generation_temperature"],
            0.0,
        )

    def test_resume_requires_the_complete_identity_to_match(self) -> None:
        identity = {
            "mode": "gemini",
            "requested_model": "gemini-3.5-flash-lite",
            "rag_version": "scout-rag-v1.2",
            "evaluation_order": {
                "algorithm": "category_round_robin_seeded_v1",
                "seed": 42,
                "case_ids": ["ID01", "ST01"],
            },
        }
        runner._validate_resume_identity(copy.deepcopy(identity), identity)

        changed = copy.deepcopy(identity)
        changed["evaluation_order"]["seed"] = 43
        with self.assertRaisesRegex(SystemExit, "Run identity mismatch"):
            runner._validate_resume_identity(identity, changed)
        with self.assertRaisesRegex(SystemExit, "no full run_identity"):
            runner._validate_resume_identity(None, identity)

    def test_case_and_raw_artifact_hashes_are_canonical_and_bind_content(
        self,
    ) -> None:
        case = {
            "id": "ID01",
            "category": "identity_team",
            "messages": [{"role": "user", "content": "question"}],
            "gold": {"answer_mode": "answer"},
        }
        retrieval = {"sources": [{"id": "S1", "title": "Player"}]}
        first = runner._case_artifact_hashes(case, "answer [S1]", retrieval)
        repeated = runner._case_artifact_hashes(case, "answer [S1]", retrieval)
        changed = runner._case_artifact_hashes(case, "changed [S1]", retrieval)

        self.assertEqual(
            set(first),
            {"answer_sha256", "retrieval_sha256", "case_input_sha256"},
        )
        self.assertEqual(first, repeated)
        self.assertNotEqual(first["answer_sha256"], changed["answer_sha256"])
        self.assertEqual(
            first["retrieval_sha256"],
            changed["retrieval_sha256"],
        )

        payload = {
            "metadata": {"run_identity_sha256": "run"},
            "results": [
                {
                    "id": "ID01",
                    "answer": "answer [S1]",
                    "artifact_hashes": first,
                }
            ],
        }
        payload_hash = runner._raw_payload_sha256(payload)
        payload["results"][0]["artifact_hashes"]["answer_sha256"] = "tampered"
        self.assertEqual(payload_hash, runner._raw_payload_sha256(payload))
        payload["results"][0]["answer"] = "tampered answer"
        self.assertNotEqual(payload_hash, runner._raw_payload_sha256(payload))

        runner._refresh_raw_artifact_hash(payload)
        recorded = payload["metadata"]["raw_artifact_hash"]["payload_sha256"]
        self.assertEqual(recorded, runner._raw_payload_sha256(payload))

    def test_ranking_requires_name_score_pairs_and_allows_ties(self) -> None:
        ranking = [
            {"name": "Alpha", "score": 95.6},
            {"name": "Beta", "score": 95.6},
            {"name": "Gamma", "score": 90.0},
        ]
        tied_answer = (
            "1. Beta: 95.6/100 [S2]\n"
            "2. Alpha: 95.6/100 [S1]\n"
            "3. Gamma: 90/100 [S3]"
        )
        checks, order_pass, groups = runner._ranking_diagnostics(
            tied_answer,
            ranking,
        )
        self.assertTrue(all(row["pair_found"] for row in checks))
        self.assertTrue(order_pass)
        self.assertEqual(groups[0], ["Alpha", "Beta"])

        unpaired_answer = (
            "Alpha: 95.6/100 [S1]\n"
            "คะแนน 95.6 ถูกกล่าวซ้ำ แต่ Beta ไม่มีคะแนน [S2]\n"
            "Gamma: 90/100 [S3]"
        )
        checks, order_pass, _ = runner._ranking_diagnostics(
            unpaired_answer,
            ranking,
        )
        beta = next(row for row in checks if row["name"] == "Beta")
        self.assertTrue(beta["score_found"])
        self.assertFalse(beta["pair_found"])
        self.assertFalse(order_pass)

    def test_automated_checks_cover_answer_mode_budget_and_forbidden_text(
        self,
    ) -> None:
        retrieval = {"sources": []}
        budget_case = {
            "gold": {
                "answer_mode": "answer",
                "required_sources": [],
                "required_text": [],
                "forbidden_text": ["ห้ามกล่าวคำนี้"],
                "budget": {"currency": "THB", "amount": 10_000_000},
            }
        }
        checks = runner._automated_checks(
            budget_case,
            "ใช้งบไม่เกิน 10,000,000 บาท",
            retrieval,
        )
        self.assertTrue(checks["answer_mode_check"]["pass"])
        self.assertTrue(checks["budget_check"]["pass"])
        self.assertTrue(checks["exact_pass"])

        forbidden = runner._automated_checks(
            budget_case,
            "ใช้งบไม่เกิน 10,000,000 บาท แต่ห้ามกล่าวคำนี้",
            retrieval,
        )
        self.assertFalse(forbidden["exact_pass"])

        abstain_case = {
            "gold": {
                "answer_mode": "abstain",
                "required_sources": [],
                "required_text": [],
                "forbidden_text": [],
            }
        }
        abstention = runner._automated_checks(
            abstain_case,
            "ไม่มีข้อมูลนี้ในหลักฐานที่ระบบค้นคืนได้",
            retrieval,
        )
        self.assertTrue(abstention["answer_mode_check"]["pass"])
        self.assertTrue(abstention["exact_pass"])


if __name__ == "__main__":
    unittest.main()
