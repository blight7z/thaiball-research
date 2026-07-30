from __future__ import annotations

import copy
import unittest

from scripts import score_rag_evaluation as scorer


class RagEvaluationScorerTests(unittest.TestCase):
    def _metadata(
        self,
        *,
        model: str = scorer.REQUIRED_FINAL_MODEL,
        rag_version: str = "scout-rag-v-test",
        mode: str = "gemini",
    ) -> dict:
        return {
            "benchmark_id": "thaiball-scout-chat-30-v1",
            "started_at_utc": "2026-07-30T00:00:00+00:00",
            "requested_mode": mode,
            "requested_model": model if mode == "gemini" else None,
            "rag_version": rag_version,
            "git": {"commit": "a" * 40, "branch": "main", "dirty": False},
            "hashes": {
                "questions": "1" * 64,
                "players": "2" * 64,
                "teams": "3" * 64,
                "player_aliases": "4" * 64,
                "similarity_model": "5" * 64,
            },
        }

    def _result(
        self,
        case_id: str,
        *,
        category: str = "identity_team",
        model: str = scorer.REQUIRED_FINAL_MODEL,
        rag_version: str = "scout-rag-v-test",
        mode: str = "gemini",
    ) -> dict:
        result = {
            "id": case_id,
            "category": category,
            "messages": [{"role": "user", "content": f"question {case_id}"}],
            "gold": {
                "answer_mode": "answer",
                "required_sources": ["Player"],
            },
            "retrieval": {
                "version": rag_version,
                "evidence": [
                    {
                        "source_id": "S1",
                        "kind": "player",
                        "title": "Player",
                        "facts": ["Fact: true"],
                    }
                ],
            },
            "answer": f"answer {case_id} [S1]",
            "generation_mode": mode,
            "generation_model": model if mode == "gemini" else None,
            "fallback_reason": None if mode == "gemini" else "test_fallback",
            "automated_checks": {"exact_pass": True},
        }
        result["artifact_hashes"] = scorer._expected_artifact_hashes(result)
        return result

    def _raw(self, results: list[dict], *, model: str | None = None) -> dict:
        requested_model = (
            model
            if model is not None
            else next(
                (
                    row["generation_model"]
                    for row in results
                    if row.get("generation_mode") == "gemini"
                ),
                scorer.REQUIRED_FINAL_MODEL,
            )
        )
        return {
            "metadata": self._metadata(model=requested_model),
            "results": results,
        }

    def _diagnostic(self, raw: dict, count: int | None = None) -> dict:
        rows = list(raw["results"])
        if count is not None:
            rows = rows[:count]
        return {
            "metadata": {
                **copy.deepcopy(raw["metadata"]),
                "requested_mode": "fallback",
                "requested_model": None,
            },
            "results": [
                {
                    "id": row["id"],
                    "category": row["category"],
                    "automated_checks": {"exact_pass": True},
                }
                for row in rows
            ],
        }

    def _claim(
        self,
        case_id: str,
        *,
        evidence_status: str = "entailed",
        citation_status: str = "grounded",
        source_ids: list[str] | None = None,
    ) -> dict:
        return {
            "case_id": case_id,
            "claim_text": f"claim {case_id}",
            "canonical_truth": "correct",
            "evidence_status": evidence_status,
            "citation_status": citation_status,
            "supporting_source_ids": (
                ["S1"] if source_ids is None else source_ids
            ),
            "note": "test",
        }

    def _review(
        self,
        result: dict,
        *,
        include_binding: bool = True,
        claim: dict | None = None,
    ) -> dict:
        row = {
            "case_id": result["id"],
            "semantic_success": True,
            "strict_success": True,
            "claims": [claim or self._claim(result["id"])],
        }
        if include_binding:
            row["binding"] = copy.deepcopy(result["artifact_hashes"])
        return row

    def _payload(self, reviews: list[dict]) -> tuple[str, dict]:
        return (
            "audit.json",
            {
                "reviewer_type": "evidence_audit_not_expert_validation",
                "case_reviews": reviews,
            },
        )

    def test_supports_nested_and_singular_current_audit_schemas(self) -> None:
        first = self._result("ID01")
        second = self._result("SIM01", category="similarity_ranking")
        nested = self._payload([self._review(first)])
        singular = (
            "similarity.json",
            {
                "reviewer_type": "evidence_audit_not_expert_validation",
                "case_review": {
                    "case_id": "SIM01",
                    "semantic_success": True,
                    "strict_success": True,
                    "binding": second["artifact_hashes"],
                },
                "claims": [
                    {
                        "claim_id": "C01",
                        "claim": "jointly entailed claim",
                        "canonical_truth": "correct",
                        "evidence_status": "entailed_joint",
                        "citation_status": "grounded",
                        "supporting_source_ids": ["S1"],
                    }
                ],
            },
        )

        reviews, claims = scorer._parse_audit_payloads([nested, singular])

        self.assertEqual({row["case_id"] for row in reviews}, {"ID01", "SIM01"})
        self.assertEqual(len(claims), 2)
        self.assertEqual(claims[1]["claim_text"], "jointly entailed claim")
        self.assertEqual(claims[1]["claim_no"], "C01")

    def test_missing_binding_blocks_all_metrics(self) -> None:
        result = self._result("ID01")
        raw = self._raw([result])
        audit = self._payload([self._review(result, include_binding=False)])

        metrics = scorer.score_evaluation(
            raw,
            self._diagnostic(raw),
            [audit],
        )

        self.assertEqual(metrics["status"], "AUDIT_BINDING_INCOMPLETE")
        self.assertEqual(metrics["candidate_audit_cases"], 1)
        self.assertEqual(metrics["verified_audit_cases"], 0)
        self.assertEqual(metrics["factual_accuracy"]["all_claims"], 0)
        self.assertTrue(
            any("audit binding is missing" in reason for reason in metrics["status_reasons"])
        )

    def test_recomputes_raw_hashes_before_accepting_binding(self) -> None:
        result = self._result("ID01")
        audit = self._payload([self._review(result)])
        result["answer"] = "answer changed after hashing [S1]"
        raw = self._raw([result])

        metrics = scorer.score_evaluation(
            raw,
            self._diagnostic(raw),
            [audit],
        )

        self.assertEqual(metrics["status"], "ERROR")
        self.assertEqual(metrics["verified_audit_cases"], 0)
        self.assertTrue(
            any(
                "does not match recomputed canonical JSON" in reason
                for reason in metrics["status_reasons"]
            )
        )

    def test_case_input_hash_includes_null_team_id_like_runner(self) -> None:
        result = self._result("ID01")
        expected = scorer._sha256_json(
            {
                "id": result["id"],
                "category": result["category"],
                "messages": result["messages"],
                "gold": result["gold"],
                "team_id": None,
            }
        )

        self.assertEqual(
            scorer._expected_artifact_hashes(result)["case_input_sha256"],
            expected,
        )

    def test_binding_mismatch_is_error_and_not_counted(self) -> None:
        result = self._result("ID01")
        review = self._review(result)
        review["binding"]["answer_sha256"] = "f" * 64
        raw = self._raw([result])

        metrics = scorer.score_evaluation(
            raw,
            self._diagnostic(raw),
            [self._payload([review])],
        )

        self.assertEqual(metrics["status"], "ERROR")
        self.assertEqual(metrics["answer_success"]["cases"], 0)
        self.assertTrue(
            any(
                "audit answer_sha256 does not match raw" in reason
                for reason in metrics["status_reasons"]
            )
        )

    def test_invalid_label_and_invalid_source_id_are_schema_errors(self) -> None:
        result = self._result("ID01")
        raw = self._raw([result])
        invalid_label = self._review(
            result,
            claim=self._claim("ID01", evidence_status="probably_true"),
        )
        label_metrics = scorer.score_evaluation(
            raw,
            self._diagnostic(raw),
            [self._payload([invalid_label])],
        )
        self.assertEqual(label_metrics["status"], "ERROR")
        self.assertIn(
            "invalid label",
            " ".join(label_metrics["status_reasons"]),
        )

        invalid_source = self._review(
            result,
            claim=self._claim("ID01", source_ids=["S999"]),
        )
        source_metrics = scorer.score_evaluation(
            raw,
            self._diagnostic(raw),
            [self._payload([invalid_source])],
        )
        self.assertEqual(source_metrics["status"], "ERROR")
        self.assertIn(
            "absent from retrieval",
            " ".join(source_metrics["status_reasons"]),
        )

    def test_verified_prefix_is_descriptive_and_has_macro_metrics(self) -> None:
        results = [
            self._result("ID01", category="identity_team"),
            self._result("ST01", category="statistics_comparison"),
        ]
        raw = self._raw(results)
        reviews = [self._review(result) for result in results]

        metrics = scorer.score_evaluation(
            raw,
            self._diagnostic(raw),
            [self._payload(reviews)],
        )
        report = scorer._render_report(metrics)

        self.assertEqual(metrics["status"], "INTERIM_NON_RANDOM_PREFIX")
        self.assertEqual(metrics["verified_audit_cases"], 2)
        self.assertEqual(metrics["factual_accuracy"]["micro_percent"], 100.0)
        self.assertEqual(
            metrics["factual_accuracy"]["macro_per_case_percent"], 100.0
        )
        self.assertEqual(
            metrics["citation"]["metric_name"],
            "claim-level citation grounding precision",
        )
        self.assertIn("Claim-level citation grounding precision", report)
        self.assertIn("Retrieval+fallback diagnostic", report)
        self.assertIn("non-random", report)
        self.assertNotIn("Wilson", report)
        self.assertNotIn("ST04", report)
        self.assertNotIn("after 11", report)

    def test_legacy_model_is_never_final(self) -> None:
        result = self._result("ID01", model="gemini-2.5-flash")
        raw = self._raw([result], model="gemini-2.5-flash")

        metrics = scorer.score_evaluation(
            raw,
            self._diagnostic(raw),
            [self._payload([self._review(result)])],
        )

        self.assertEqual(metrics["status"], "LEGACY_MODEL_INTERIM")
        self.assertIn(
            scorer.REQUIRED_FINAL_MODEL,
            " ".join(metrics["status_reasons"]),
        )

    def test_mixed_models_or_rag_versions_are_error(self) -> None:
        first = self._result("ID01")
        second = self._result("ID02", model="gemini-2.5-flash")
        raw = self._raw([first, second], model=scorer.REQUIRED_FINAL_MODEL)
        metrics = scorer.score_evaluation(
            raw,
            self._diagnostic(raw),
            [self._payload([self._review(first), self._review(second)])],
        )
        self.assertEqual(metrics["status"], "ERROR")
        self.assertIn(
            "more than one generation model",
            " ".join(metrics["status_reasons"]),
        )

        second_rag = self._result("ID02", rag_version="another-rag")
        raw_rag = self._raw([first, second_rag])
        rag_metrics = scorer.score_evaluation(
            raw_rag,
            self._diagnostic(raw_rag),
            [self._payload([self._review(first), self._review(second_rag)])],
        )
        self.assertEqual(rag_metrics["status"], "ERROR")
        self.assertIn(
            "more than one RAG version",
            " ".join(rag_metrics["status_reasons"]),
        )

    def test_final_requires_all_30_bound_cases_one_required_model(self) -> None:
        results = [
            self._result(
                f"C{index:02d}",
                category=f"category_{index % 3}",
            )
            for index in range(1, scorer.EXPECTED_CASE_COUNT + 1)
        ]
        raw = self._raw(results)
        reviews = [self._review(result) for result in results]

        metrics = scorer.score_evaluation(
            raw,
            self._diagnostic(raw),
            [self._payload(reviews)],
        )

        self.assertEqual(metrics["status"], "FINAL")
        self.assertEqual(metrics["verified_audit_cases"], 30)
        self.assertEqual(metrics["generation_summary"]["fallback_cases"], 0)
        self.assertEqual(metrics["generation_summary"]["models"], [
            scorer.REQUIRED_FINAL_MODEL
        ])

    def test_fallback_row_prevents_final_without_polluting_audited_metrics(self) -> None:
        gemini_results = [
            self._result(f"C{index:02d}") for index in range(1, 30)
        ]
        fallback_result = self._result("C30", mode="local_evidence_fallback")
        results = gemini_results + [fallback_result]
        raw = self._raw(results)
        reviews = [self._review(result) for result in gemini_results]

        metrics = scorer.score_evaluation(
            raw,
            self._diagnostic(raw),
            [self._payload(reviews)],
        )

        self.assertEqual(metrics["status"], "INTERIM_NON_RANDOM_PREFIX")
        self.assertEqual(metrics["verified_audit_cases"], 29)
        self.assertEqual(metrics["generation_summary"]["fallback_cases"], 1)
        self.assertEqual(metrics["answer_success"]["cases"], 29)


if __name__ == "__main__":
    unittest.main()
