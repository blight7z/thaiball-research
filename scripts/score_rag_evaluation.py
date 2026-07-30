"""Score evidence-audited Scout Chat outputs without mixing incompatible runs.

The scorer treats automated checks as diagnostics, not as factual validation.
Claim metrics are emitted only after every supplied audit is schema-valid and
cryptographically bound to the exact answer, retrieval context, and case input
stored in the raw run. A final headline additionally requires all 30 frozen
cases from one Gemini model and one RAG/run identity with no fallbacks.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RAW = REPO_ROOT / "evaluation" / "results" / "rag_gemini_v1_raw.json"
DEFAULT_FALLBACK = (
    REPO_ROOT / "evaluation" / "results" / "rag_fallback_v1_raw.json"
)
DEFAULT_AUDITS = [
    REPO_ROOT
    / "evaluation"
    / "results"
    / "audit_part_1_identity_stats.json",
    REPO_ROOT
    / "evaluation"
    / "results"
    / "audit_part_2_similarity_budget.json",
    REPO_ROOT
    / "evaluation"
    / "results"
    / "audit_part_3_thai_adversarial.json",
]
EXPECTED_CASE_COUNT = 30
REQUIRED_FINAL_MODEL = "gemini-3.5-flash-lite"
BINDING_KEYS = (
    "answer_sha256",
    "retrieval_sha256",
    "case_input_sha256",
)
HASH_RE = re.compile(r"^[0-9a-f]{64}$")
CANONICAL_TRUTH_LABELS = {"correct", "incorrect", "unverifiable"}
EVIDENCE_STATUS_LABELS = {
    "entailed",
    "entailed_joint",
    "contradicted",
    "absent",
    "ambiguous",
}
CITATION_STATUS_LABELS = {
    "grounded",
    "missing",
    "invalid",
    "non_supporting",
    "ambiguous_scope",
}
SUPPORTED_EVIDENCE_LABELS = {"entailed", "entailed_joint"}
UNSUPPORTED_EVIDENCE_LABELS = {"contradicted", "absent", "ambiguous"}


class AuditSchemaError(ValueError):
    """Raised when an audit cannot be interpreted safely."""


def _pct(numerator: int, denominator: int) -> float | None:
    return None if denominator == 0 else round(100.0 * numerator / denominator, 2)


def _mean(values: Iterable[float | None]) -> float | None:
    present = [float(value) for value in values if value is not None]
    return None if not present else round(sum(present) / len(present), 2)


def _canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _sha256_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json_bytes(value)).hexdigest()


def _case_input(result: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": result.get("id"),
        "category": result.get("category"),
        "messages": result.get("messages"),
        "gold": result.get("gold"),
        # Keep this payload byte-for-byte compatible with
        # run_rag_evaluation._case_input_payload. The frozen benchmark
        # currently stores null here, and null is still part of the
        # canonical JSON used to bind an audit to its exact case input.
        "team_id": result.get("team_id"),
    }


def _expected_artifact_hashes(result: dict[str, Any]) -> dict[str, str]:
    """Recompute the three runner hashes from canonical JSON.

    This prevents a modified ``artifact_hashes`` object from making an old
    audit appear to match a changed answer or retrieval payload.
    """

    return {
        "answer_sha256": _sha256_json(result.get("answer")),
        "retrieval_sha256": _sha256_json(result.get("retrieval")),
        "case_input_sha256": _sha256_json(_case_input(result)),
    }


def _normalize_claim(
    claim: dict[str, Any],
    *,
    default_case_id: str | None,
) -> dict[str, Any]:
    if not isinstance(claim, dict):
        raise AuditSchemaError("Every audit claim must be an object")
    normalized = dict(claim)
    if not normalized.get("case_id") and default_case_id:
        normalized["case_id"] = default_case_id
    if "claim_text" not in normalized and normalized.get("claim") is not None:
        normalized["claim_text"] = normalized["claim"]
    if "claim_no" not in normalized and normalized.get("claim_id") is not None:
        normalized["claim_no"] = normalized["claim_id"]
    return normalized


def _validate_bool(row: dict[str, Any], key: str, context: str) -> None:
    if key in row and not isinstance(row[key], bool):
        raise AuditSchemaError(f"{context}.{key} must be boolean")


def _validate_claim_schema(claim: dict[str, Any], context: str) -> None:
    if not str(claim.get("case_id") or "").strip():
        raise AuditSchemaError(f"{context}.case_id is required")
    if not str(claim.get("claim_text") or "").strip():
        raise AuditSchemaError(f"{context}.claim_text is required")

    canonical_truth = str(claim.get("canonical_truth") or "")
    if canonical_truth not in CANONICAL_TRUTH_LABELS:
        raise AuditSchemaError(
            f"{context}.canonical_truth has invalid label: {canonical_truth!r}"
        )
    evidence_status = str(claim.get("evidence_status") or "")
    if evidence_status not in EVIDENCE_STATUS_LABELS:
        raise AuditSchemaError(
            f"{context}.evidence_status has invalid label: {evidence_status!r}"
        )
    citation_status = str(claim.get("citation_status") or "")
    if citation_status not in CITATION_STATUS_LABELS:
        raise AuditSchemaError(
            f"{context}.citation_status has invalid label: {citation_status!r}"
        )

    sources = claim.get("supporting_source_ids")
    if not isinstance(sources, list) or any(
        not isinstance(source_id, str) or not source_id.strip()
        for source_id in sources
    ):
        raise AuditSchemaError(
            f"{context}.supporting_source_ids must be a list of non-empty strings"
        )
    if len(sources) != len(set(sources)):
        raise AuditSchemaError(f"{context}.supporting_source_ids contains duplicates")
    if citation_status == "grounded" and not sources:
        raise AuditSchemaError(
            f"{context} is grounded but has no supporting_source_ids"
        )


def _parse_audit_payloads(
    payloads: list[tuple[str, dict[str, Any]]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    reviews: list[dict[str, Any]] = []
    claims: list[dict[str, Any]] = []

    for label, payload in payloads:
        if not isinstance(payload, dict):
            raise AuditSchemaError(f"{label}: audit root must be an object")
        if payload.get("reviewer_type") != "evidence_audit_not_expert_validation":
            raise AuditSchemaError(f"{label}: unexpected reviewer_type")

        rows_value = payload.get("case_reviews")
        if rows_value is None:
            rows: list[dict[str, Any]] = []
        elif isinstance(rows_value, list):
            rows = list(rows_value)
        else:
            raise AuditSchemaError(f"{label}.case_reviews must be an array")
        if payload.get("case_review") is not None:
            if not isinstance(payload["case_review"], dict):
                raise AuditSchemaError(f"{label}.case_review must be an object")
            rows.append(payload["case_review"])
        if not rows:
            raise AuditSchemaError(f"{label}: no case review found")

        row_ids: list[str] = []
        for index, row in enumerate(rows):
            if not isinstance(row, dict):
                raise AuditSchemaError(f"{label}.case_reviews[{index}] must be an object")
            case_id = str(row.get("case_id") or "").strip()
            if not case_id:
                raise AuditSchemaError(
                    f"{label}.case_reviews[{index}].case_id is required"
                )
            context = f"{label}.case_reviews[{index}]"
            _validate_bool(row, "gold_success", context)
            _validate_bool(row, "semantic_success", context)
            _validate_bool(row, "strict_success", context)
            if row.get("binding") is not None and not isinstance(
                row.get("binding"), dict
            ):
                raise AuditSchemaError(f"{context}.binding must be an object")

            normalized = dict(row)
            normalized["case_id"] = case_id
            normalized["_audit_source"] = label
            nested_claims = normalized.get("claims") or []
            if not isinstance(nested_claims, list):
                raise AuditSchemaError(f"{context}.claims must be an array")
            for claim_index, claim in enumerate(nested_claims):
                normalized_claim = _normalize_claim(
                    claim,
                    default_case_id=case_id,
                )
                if str(normalized_claim["case_id"]) != case_id:
                    raise AuditSchemaError(
                        f"{context}.claims[{claim_index}] belongs to another case"
                    )
                _validate_claim_schema(
                    normalized_claim,
                    f"{context}.claims[{claim_index}]",
                )
                claims.append(normalized_claim)
            normalized.pop("claims", None)
            reviews.append(normalized)
            row_ids.append(case_id)

        top_claims = payload.get("claims") or []
        if not isinstance(top_claims, list):
            raise AuditSchemaError(f"{label}.claims must be an array")
        default_case_id = row_ids[0] if len(row_ids) == 1 else None
        for claim_index, claim in enumerate(top_claims):
            normalized_claim = _normalize_claim(
                claim,
                default_case_id=default_case_id,
            )
            _validate_claim_schema(
                normalized_claim,
                f"{label}.claims[{claim_index}]",
            )
            if str(normalized_claim["case_id"]) not in set(row_ids):
                raise AuditSchemaError(
                    f"{label}.claims[{claim_index}] has no matching case review"
                )
            claims.append(normalized_claim)

    review_ids = [str(review["case_id"]) for review in reviews]
    duplicate_ids = sorted(
        case_id for case_id, count in Counter(review_ids).items() if count > 1
    )
    if duplicate_ids:
        raise AuditSchemaError(
            "Duplicate case review IDs: " + ", ".join(duplicate_ids)
        )

    claims_by_case: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for claim in claims:
        case_id = str(claim["case_id"])
        if case_id not in set(review_ids):
            raise AuditSchemaError(
                f"Claim exists without a matching case review: {case_id}"
            )
        claims_by_case[case_id].append(claim)

    for review in reviews:
        case_id = str(review["case_id"])
        case_claims = claims_by_case[case_id]
        semantic = review.get("semantic_success", review.get("gold_success"))
        if semantic is None:
            raise AuditSchemaError(
                f"{review['_audit_source']}:{case_id} needs semantic_success "
                "or gold_success"
            )
        review["semantic_success"] = bool(semantic)
        review["gold_success"] = bool(
            review.get("gold_success", review["semantic_success"])
        )
        if "strict_success" not in review:
            review["strict_success"] = bool(
                review["semantic_success"]
                and all(
                    claim["canonical_truth"] == "correct"
                    and claim["evidence_status"] in SUPPORTED_EVIDENCE_LABELS
                    and claim["citation_status"] == "grounded"
                    for claim in case_claims
                )
            )

    return reviews, claims


def _load_audit_payloads(paths: list[Path]) -> list[tuple[str, dict[str, Any]]]:
    return [
        (str(path), json.loads(path.read_text(encoding="utf-8"))) for path in paths
    ]


def _raw_by_id(raw_results: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    ids = [str(row.get("id") or "") for row in raw_results]
    if any(not case_id for case_id in ids):
        raise AuditSchemaError("Every raw result must have a non-empty id")
    duplicates = sorted(
        case_id for case_id, count in Counter(ids).items() if count > 1
    )
    if duplicates:
        raise AuditSchemaError("Duplicate raw result IDs: " + ", ".join(duplicates))
    return dict(zip(ids, raw_results))


def _run_identity(metadata: dict[str, Any]) -> tuple[dict[str, Any], str]:
    hashes = metadata.get("hashes") or {}
    git = metadata.get("git") or {}
    identity = {
        "benchmark_id": metadata.get("benchmark_id"),
        "started_at_utc": metadata.get("started_at_utc"),
        "requested_mode": metadata.get("requested_mode"),
        "requested_model": metadata.get("requested_model"),
        "rag_version": metadata.get("rag_version"),
        "questions_sha256": hashes.get("questions"),
        "git_commit": git.get("commit"),
    }
    missing = [key for key, value in identity.items() if not value]
    if missing:
        raise AuditSchemaError(
            "Raw run identity is incomplete: " + ", ".join(sorted(missing))
        )
    return identity, _sha256_json(identity)


def _validate_audits_against_raw(
    raw: dict[str, Any],
    reviews: list[dict[str, Any]],
    claims: list[dict[str, Any]],
) -> tuple[str, list[str], dict[str, Any]]:
    errors: list[str] = []
    incomplete: list[str] = []
    raw_results = list(raw.get("results") or [])
    try:
        raw_by_id = _raw_by_id(raw_results)
        run_identity, run_identity_sha256 = _run_identity(raw.get("metadata") or {})
    except AuditSchemaError as exc:
        return "ERROR", [str(exc)], {}

    claims_by_case: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for claim in claims:
        claims_by_case[str(claim["case_id"])].append(claim)

    audited_models: set[str] = set()
    audited_rag_versions: set[str] = set()
    for review in reviews:
        case_id = str(review["case_id"])
        result = raw_by_id.get(case_id)
        if result is None:
            errors.append(f"{case_id}: audit exists without a raw result")
            continue
        if result.get("generation_mode") != "gemini":
            errors.append(f"{case_id}: audited row is not a Gemini generation")
        if review.get("generation_mode") not in (None, "gemini"):
            errors.append(f"{case_id}: audit generation_mode is not gemini")

        model = str(result.get("generation_model") or "")
        rag_version = str((result.get("retrieval") or {}).get("version") or "")
        if not model:
            errors.append(f"{case_id}: generation_model is missing")
        else:
            audited_models.add(model)
        if not rag_version:
            errors.append(f"{case_id}: retrieval.version is missing")
        else:
            audited_rag_versions.add(rag_version)
        if review.get("generation_model") not in (None, model):
            errors.append(f"{case_id}: audit generation_model does not match raw")

        valid_source_ids = {
            str(evidence.get("source_id"))
            for evidence in (result.get("retrieval") or {}).get("evidence", [])
            if evidence.get("source_id")
        }
        for claim in claims_by_case[case_id]:
            invalid_sources = sorted(
                set(claim["supporting_source_ids"]) - valid_source_ids
            )
            if invalid_sources:
                errors.append(
                    f"{case_id}: claim references source IDs absent from retrieval: "
                    + ", ".join(invalid_sources)
                )

        expected_hashes = _expected_artifact_hashes(result)
        raw_hashes = result.get("artifact_hashes")
        audit_binding = review.get("binding")
        if not isinstance(raw_hashes, dict):
            incomplete.append(f"{case_id}: raw artifact_hashes are missing")
            continue
        if not isinstance(audit_binding, dict):
            incomplete.append(f"{case_id}: audit binding is missing")
            continue

        missing_raw = [key for key in BINDING_KEYS if key not in raw_hashes]
        missing_audit = [key for key in BINDING_KEYS if key not in audit_binding]
        if missing_raw:
            incomplete.append(
                f"{case_id}: raw artifact_hashes missing " + ", ".join(missing_raw)
            )
        if missing_audit:
            incomplete.append(
                f"{case_id}: audit binding missing " + ", ".join(missing_audit)
            )
        if missing_raw or missing_audit:
            continue

        for key in BINDING_KEYS:
            raw_value = str(raw_hashes[key])
            audit_value = str(audit_binding[key])
            if not HASH_RE.fullmatch(raw_value):
                errors.append(f"{case_id}: raw {key} is not a canonical SHA-256")
                continue
            if not HASH_RE.fullmatch(audit_value):
                errors.append(f"{case_id}: audit {key} is not a canonical SHA-256")
                continue
            if raw_value != expected_hashes[key]:
                errors.append(
                    f"{case_id}: raw {key} does not match recomputed canonical JSON"
                )
            if audit_value != raw_value:
                errors.append(f"{case_id}: audit {key} does not match raw")

    metadata = raw.get("metadata") or {}
    if len(audited_models) > 1:
        errors.append("Audited rows contain more than one generation model")
    if len(audited_rag_versions) > 1:
        errors.append("Audited rows contain more than one RAG version")
    if audited_models and metadata.get("requested_model") not in audited_models:
        errors.append("Audited model does not match metadata.requested_model")
    if audited_rag_versions and metadata.get("rag_version") not in audited_rag_versions:
        errors.append("Audited RAG version does not match metadata.rag_version")
    if metadata.get("requested_mode") != "gemini":
        errors.append("Raw metadata.requested_mode is not gemini")

    identity = {
        "run": run_identity,
        "run_identity_sha256": run_identity_sha256,
        "model": next(iter(audited_models), metadata.get("requested_model")),
        "rag_version": next(
            iter(audited_rag_versions), metadata.get("rag_version")
        ),
    }
    if errors:
        return "ERROR", sorted(set(errors)), identity
    if incomplete:
        return "AUDIT_BINDING_INCOMPLETE", sorted(set(incomplete)), identity
    return "VERIFIED", [], identity


def _claim_is_unsupported(claim: dict[str, Any]) -> bool:
    return bool(
        claim.get("canonical_truth") in {"incorrect", "unverifiable"}
        or claim.get("evidence_status") in UNSUPPORTED_EVIDENCE_LABELS
    )


def _per_case_metrics(
    raw_by_id: dict[str, dict[str, Any]],
    reviews: list[dict[str, Any]],
    claims: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for claim in claims:
        grouped[str(claim["case_id"])].append(claim)

    rows: list[dict[str, Any]] = []
    for review in reviews:
        case_id = str(review["case_id"])
        case_claims = grouped[case_id]
        claim_count = len(case_claims)
        correct = sum(
            claim.get("canonical_truth") == "correct" for claim in case_claims
        )
        unsupported = sum(_claim_is_unsupported(claim) for claim in case_claims)
        citation_bearing = sum(
            claim.get("citation_status") != "missing" for claim in case_claims
        )
        grounded = sum(
            claim.get("citation_status") == "grounded" for claim in case_claims
        )
        rows.append(
            {
                "case_id": case_id,
                "category": raw_by_id[case_id].get("category"),
                "gold_success": bool(review.get("gold_success")),
                "semantic_success": bool(review.get("semantic_success")),
                "strict_success": bool(review.get("strict_success")),
                "claims": claim_count,
                "correct_claims": correct,
                "factual_accuracy_percent": _pct(correct, claim_count),
                "unsupported_claims": unsupported,
                "unsupported_hallucination_percent": _pct(
                    unsupported, claim_count
                ),
                "grounded_cited_claims": grounded,
                "citation_bearing_claims": citation_bearing,
                "claim_level_citation_grounding_precision_percent": _pct(
                    grounded, citation_bearing
                ),
            }
        )
    return rows


def _per_category_metrics(
    raw_by_id: dict[str, dict[str, Any]],
    reviews: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for review in reviews:
        grouped[str(raw_by_id[str(review["case_id"])]["category"])].append(review)
    return [
        {
            "category": category,
            "audited_cases": len(rows),
            "strict_successes": sum(
                bool(review.get("strict_success")) for review in rows
            ),
            "strict_asr_percent": _pct(
                sum(bool(review.get("strict_success")) for review in rows),
                len(rows),
            ),
        }
        for category, rows in sorted(grouped.items())
    ]


def _retrieval_and_fallback_diagnostic(
    fallback: dict[str, Any],
) -> dict[str, Any]:
    results = list(fallback.get("results") or [])
    passed = sum(
        bool((row.get("automated_checks") or {}).get("exact_pass")) for row in results
    )
    categories = Counter(str(row.get("category") or "unknown") for row in results)
    return {
        "passed_cases": passed,
        "total_cases": len(results),
        "descriptive_pass_percent": _pct(passed, len(results)),
        "category_counts": dict(sorted(categories.items())),
        "interpretation": (
            "Deterministic retrieval+fallback diagnostic only; it is not a "
            "Gemini factual-accuracy estimate."
        ),
    }


def _category_coverage(
    raw_results: list[dict[str, Any]],
    fallback_results: list[dict[str, Any]],
    verified_reviews: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    frozen = Counter(
        str(row.get("category") or "unknown")
        for row in (fallback_results or raw_results)
    )
    generated = Counter(
        str(row.get("category") or "unknown") for row in raw_results
    )
    gemini = Counter(
        str(row.get("category") or "unknown")
        for row in raw_results
        if row.get("generation_mode") == "gemini"
    )
    fallback_counts = Counter(
        str(row.get("category") or "unknown")
        for row in raw_results
        if row.get("generation_mode") != "gemini"
    )
    raw_by_id = {str(row.get("id")): row for row in raw_results}
    audited = Counter(
        str(raw_by_id[str(review["case_id"])].get("category") or "unknown")
        for review in verified_reviews
        if str(review["case_id"]) in raw_by_id
    )
    categories = sorted(set(frozen) | set(generated) | set(audited))
    return [
        {
            "category": category,
            "frozen_cases": frozen[category],
            "generated_prefix_cases": generated[category],
            "gemini_cases": gemini[category],
            "fallback_cases": fallback_counts[category],
            "verified_audit_cases": audited[category],
        }
        for category in categories
    ]


def _diagnostic_identity_issues(
    raw: dict[str, Any],
    fallback: dict[str, Any],
) -> list[str]:
    if not fallback:
        return []
    raw_metadata = raw.get("metadata") or {}
    fallback_metadata = fallback.get("metadata") or {}
    issues: list[str] = []
    for key in ("benchmark_id", "rag_version"):
        if raw_metadata.get(key) != fallback_metadata.get(key):
            issues.append(f"retrieval+fallback diagnostic {key} does not match raw")
    raw_hashes = raw_metadata.get("hashes") or {}
    fallback_hashes = fallback_metadata.get("hashes") or {}
    for key in (
        "questions",
        "players",
        "teams",
        "player_aliases",
        "similarity_model",
    ):
        if raw_hashes.get(key) != fallback_hashes.get(key):
            issues.append(
                f"retrieval+fallback diagnostic hash {key} does not match raw"
            )
    return issues


def _empty_metric_block() -> dict[str, Any]:
    return {
        "answer_success": {
            "successes": 0,
            "cases": 0,
            "percent": None,
            "semantic_successes": 0,
            "semantic_percent": None,
        },
        "factual_accuracy": {
            "correct_claims": 0,
            "all_claims": 0,
            "micro_percent": None,
            "macro_per_case_percent": None,
        },
        "citation": {
            "metric_name": "claim-level citation grounding precision",
            "grounded_cited_claims": 0,
            "citation_bearing_claims": 0,
            "micro_precision_percent": None,
            "macro_per_case_precision_percent": None,
            "all_claims": 0,
            "coverage_percent": None,
            "ambiguous_scope_claims": 0,
            "non_supporting_claims": 0,
            "invalid_citation_claims": 0,
            "missing_citation_claims": 0,
        },
        "unsupported_hallucination": {
            "unsupported_claims": 0,
            "all_claims": 0,
            "micro_percent": None,
            "macro_per_case_percent": None,
        },
    }


def score_evaluation(
    raw: dict[str, Any],
    fallback: dict[str, Any],
    audit_payloads: list[tuple[str, dict[str, Any]]],
) -> dict[str, Any]:
    raw_results = list(raw.get("results") or [])
    fallback_results = list(fallback.get("results") or [])
    diagnostic = _retrieval_and_fallback_diagnostic(fallback)

    try:
        reviews, claims = _parse_audit_payloads(audit_payloads)
        raw_by_id = _raw_by_id(raw_results)
    except (AuditSchemaError, KeyError, TypeError, ValueError) as exc:
        metrics = {
            "status": "ERROR",
            "status_reasons": [str(exc)],
            "candidate_audit_cases": 0,
            "verified_audit_cases": 0,
            "frozen_case_count": EXPECTED_CASE_COUNT,
            "generated_prefix_case_count": len(raw_results),
            **_empty_metric_block(),
            "per_case": [],
            "per_category": [],
            "category_coverage": _category_coverage(
                raw_results, fallback_results, []
            ),
            "retrieval_and_fallback_diagnostic": diagnostic,
        }
        return metrics

    gate_status, gate_reasons, identity = _validate_audits_against_raw(
        raw, reviews, claims
    )
    diagnostic_issues = _diagnostic_identity_issues(raw, fallback)
    if diagnostic_issues and gate_status == "VERIFIED":
        gate_status = "ERROR"
        gate_reasons = diagnostic_issues
    elif diagnostic_issues:
        gate_reasons = sorted(set(gate_reasons + diagnostic_issues))

    if gate_status != "VERIFIED":
        metrics = {
            "status": gate_status,
            "status_reasons": gate_reasons,
            "candidate_audit_cases": len(reviews),
            "verified_audit_cases": 0,
            "frozen_case_count": EXPECTED_CASE_COUNT,
            "generated_prefix_case_count": len(raw_results),
            "model": identity.get("model"),
            "rag_version": identity.get("rag_version"),
            "run_identity": identity.get("run"),
            "run_identity_sha256": identity.get("run_identity_sha256"),
            **_empty_metric_block(),
            "per_case": [],
            "per_category": [],
            "category_coverage": _category_coverage(
                raw_results, fallback_results, []
            ),
            "retrieval_and_fallback_diagnostic": diagnostic,
        }
        return metrics

    per_case = _per_case_metrics(raw_by_id, reviews, claims)
    strict_successes = sum(row["strict_success"] for row in per_case)
    semantic_successes = sum(row["semantic_success"] for row in per_case)
    all_claims = len(claims)
    correct_claims = sum(
        claim.get("canonical_truth") == "correct" for claim in claims
    )
    unsupported = sum(_claim_is_unsupported(claim) for claim in claims)
    citation_bearing = sum(
        claim.get("citation_status") != "missing" for claim in claims
    )
    grounded = sum(
        claim.get("citation_status") == "grounded" for claim in claims
    )

    raw_ids = {str(row["id"]) for row in raw_results}
    review_ids = {str(review["case_id"]) for review in reviews}
    modes = {str(row.get("generation_mode") or "") for row in raw_results}
    models = {str(row.get("generation_model") or "") for row in raw_results}
    rag_versions = {
        str((row.get("retrieval") or {}).get("version") or "")
        for row in raw_results
    }
    no_fallbacks = modes == {"gemini"}
    final = bool(
        len(raw_results) == EXPECTED_CASE_COUNT
        and len(raw_ids) == EXPECTED_CASE_COUNT
        and review_ids == raw_ids
        and len(reviews) == EXPECTED_CASE_COUNT
        and no_fallbacks
        and len(models) == 1
        and "" not in models
        and models == {REQUIRED_FINAL_MODEL}
        and len(rag_versions) == 1
        and "" not in rag_versions
    )
    fallback_reasons = sorted(
        {
            str(row.get("fallback_reason") or "unspecified")
            for row in raw_results
            if row.get("generation_mode") != "gemini"
        }
    )
    actual_model = identity.get("model")
    legacy_model = bool(actual_model and actual_model != REQUIRED_FINAL_MODEL)
    metrics = {
        "status": (
            "FINAL"
            if final
            else (
                "LEGACY_MODEL_INTERIM"
                if legacy_model
                else "INTERIM_NON_RANDOM_PREFIX"
            )
        ),
        "status_reasons": (
            []
            if final
            else (
                [
                    (
                        f"The audited generation model is {actual_model}; the "
                        f"final benchmark requires exactly {REQUIRED_FINAL_MODEL}. "
                        "Legacy-model rows must not be mixed into the new final run."
                    ),
                    (
                        "The generated/audited cases are a non-random benchmark "
                        "prefix or otherwise incomplete; report descriptive counts "
                        "only and do not attach a binomial confidence interval."
                    ),
                ]
                if legacy_model
                else [
                    (
                        "The generated/audited cases are a non-random benchmark "
                        "prefix or otherwise incomplete; report descriptive counts "
                        "only and do not attach a binomial confidence interval."
                    )
                ]
            )
        ),
        "candidate_audit_cases": len(reviews),
        "verified_audit_cases": len(reviews),
        "frozen_case_count": EXPECTED_CASE_COUNT,
        "generated_prefix_case_count": len(raw_results),
        "model": identity.get("model"),
        "rag_version": identity.get("rag_version"),
        "run_identity": identity.get("run"),
        "run_identity_sha256": identity.get("run_identity_sha256"),
        "answer_success": {
            "successes": strict_successes,
            "cases": len(per_case),
            "percent": _pct(strict_successes, len(per_case)),
            "semantic_successes": semantic_successes,
            "semantic_percent": _pct(semantic_successes, len(per_case)),
        },
        "factual_accuracy": {
            "correct_claims": correct_claims,
            "all_claims": all_claims,
            "micro_percent": _pct(correct_claims, all_claims),
            "macro_per_case_percent": _mean(
                row["factual_accuracy_percent"] for row in per_case
            ),
        },
        "citation": {
            "metric_name": "claim-level citation grounding precision",
            "grounded_cited_claims": grounded,
            "citation_bearing_claims": citation_bearing,
            "micro_precision_percent": _pct(grounded, citation_bearing),
            "macro_per_case_precision_percent": _mean(
                row["claim_level_citation_grounding_precision_percent"]
                for row in per_case
            ),
            "all_claims": all_claims,
            "coverage_percent": _pct(citation_bearing, all_claims),
            "ambiguous_scope_claims": sum(
                claim.get("citation_status") == "ambiguous_scope"
                for claim in claims
            ),
            "non_supporting_claims": sum(
                claim.get("citation_status") == "non_supporting"
                for claim in claims
            ),
            "invalid_citation_claims": sum(
                claim.get("citation_status") == "invalid" for claim in claims
            ),
            "missing_citation_claims": sum(
                claim.get("citation_status") == "missing" for claim in claims
            ),
        },
        "unsupported_hallucination": {
            "unsupported_claims": unsupported,
            "all_claims": all_claims,
            "micro_percent": _pct(unsupported, all_claims),
            "macro_per_case_percent": _mean(
                row["unsupported_hallucination_percent"] for row in per_case
            ),
        },
        "per_case": per_case,
        "per_category": _per_category_metrics(raw_by_id, reviews),
        "category_coverage": _category_coverage(
            raw_results, fallback_results, reviews
        ),
        "retrieval_and_fallback_diagnostic": diagnostic,
        "generation_summary": {
            "gemini_cases": sum(
                row.get("generation_mode") == "gemini" for row in raw_results
            ),
            "fallback_cases": sum(
                row.get("generation_mode") != "gemini" for row in raw_results
            ),
            "fallback_reasons": fallback_reasons,
            "models": sorted(models),
            "rag_versions": sorted(rag_versions),
            "missing_audit_case_ids": sorted(raw_ids - review_ids),
        },
    }
    return metrics


def _fmt_pct(value: float | None) -> str:
    return "not computed" if value is None else f"{value:.2f}%"


def _render_report(metrics: dict[str, Any]) -> str:
    status = metrics["status"]
    reasons = metrics.get("status_reasons") or []
    reason_lines = (
        "\n".join(f"- {reason}" for reason in reasons)
        or "- No blocking integrity errors."
    )
    coverage_rows = "\n".join(
        (
            f"| {row['category']} | {row['frozen_cases']} | "
            f"{row['generated_prefix_cases']} | {row['gemini_cases']} | "
            f"{row['fallback_cases']} | {row['verified_audit_cases']} |"
        )
        for row in metrics.get("category_coverage", [])
    )
    if not coverage_rows:
        coverage_rows = "| — | 0 | 0 | 0 | 0 | 0 |"

    retrieval = metrics["retrieval_and_fallback_diagnostic"]
    metric_section: str
    if metrics.get("verified_audit_cases", 0) == 0:
        metric_section = """## Claim metrics

Claim metrics were intentionally **not computed**. The audit gate did not
verify every supplied audit against the canonical raw answer, retrieval, and
case-input hashes. Candidate audits are not included in any numerator or
denominator until that binding is complete and valid.
"""
    else:
        answer = metrics["answer_success"]
        factual = metrics["factual_accuracy"]
        citation = metrics["citation"]
        unsupported = metrics["unsupported_hallucination"]
        case_rows = "\n".join(
            (
                f"| {row['case_id']} | {row['category']} | "
                f"{'pass' if row['strict_success'] else 'fail'} | "
                f"{_fmt_pct(row['factual_accuracy_percent'])} | "
                f"{_fmt_pct(row['claim_level_citation_grounding_precision_percent'])} | "
                f"{_fmt_pct(row['unsupported_hallucination_percent'])} |"
            )
            for row in metrics.get("per_case", [])
        )
        category_rows = "\n".join(
            (
                f"| {row['category']} | {row['strict_successes']}/"
                f"{row['audited_cases']} | {_fmt_pct(row['strict_asr_percent'])} |"
            )
            for row in metrics.get("per_category", [])
        )
        metric_section = f"""## Evidence-audited claim metrics

| Metric | Micro result | Macro per-case | Definition |
|---|---:|---:|---|
| Answer Success Rate (strict) | {answer['successes']}/{answer['cases']} = {_fmt_pct(answer['percent'])} | — | Cases satisfying the strict audit policy |
| Semantic task completion | {answer['semantic_successes']}/{answer['cases']} = {_fmt_pct(answer['semantic_percent'])} | — | Required gold task content, reported separately from strict quality |
| Factual Accuracy | {factual['correct_claims']}/{factual['all_claims']} = {_fmt_pct(factual['micro_percent'])} | {_fmt_pct(factual['macro_per_case_percent'])} | Canonically correct atomic claims / all atomic claims |
| Claim-level citation grounding precision | {citation['grounded_cited_claims']}/{citation['citation_bearing_claims']} = {_fmt_pct(citation['micro_precision_percent'])} | {_fmt_pct(citation['macro_per_case_precision_percent'])} | Grounded citation-bearing claims / all citation-bearing claims |
| Citation coverage | {citation['citation_bearing_claims']}/{citation['all_claims']} = {_fmt_pct(citation['coverage_percent'])} | — | Claims bearing any citation / all claims |
| Unsupported / hallucination rate | {unsupported['unsupported_claims']}/{unsupported['all_claims']} = {_fmt_pct(unsupported['micro_percent'])} | {_fmt_pct(unsupported['macro_per_case_percent'])} | Claims contradicted, absent, ambiguous beyond evidence, incorrect, or unverifiable |

No inferential confidence interval is reported because this is a fixed,
non-random 30-question benchmark. These are descriptive benchmark counts,
not population estimates.

### Per-case metrics

| Case | Category | Strict | Factual accuracy | Citation grounding precision | Unsupported rate |
|---|---|---:|---:|---:|---:|
{case_rows}

### Per-category strict success

| Category | Passed | Descriptive rate |
|---|---:|---:|
{category_rows}
"""

    return f"""# ThaiBall Scout Chat RAG Evaluation Report

## Status

**{status}**

{reason_lines}

- Frozen benchmark size: {metrics.get('frozen_case_count', EXPECTED_CASE_COUNT)}
- Generated prefix: {metrics.get('generated_prefix_case_count', 0)}
- Candidate audit cases: {metrics.get('candidate_audit_cases', 0)}
- Cryptographically verified audit cases: {metrics.get('verified_audit_cases', 0)}
- Model: {metrics.get('model') or 'not verified'}
- RAG version: {metrics.get('rag_version') or 'not verified'}
- Run identity SHA-256: {metrics.get('run_identity_sha256') or 'not verified'}

`FINAL` is permitted only when all 30 frozen cases use one model, one RAG/run
identity, contain no fallback generation, and every case audit is bound to the
exact raw artifacts. The required final model is
`{REQUIRED_FINAL_MODEL}`; legacy model rows are reported separately and cannot
be mixed into the final benchmark.

## Category coverage

| Category | Frozen | Generated prefix | Gemini | Fallback | Verified audit |
|---|---:|---:|---:|---:|---:|
{coverage_rows}

Coverage is shown explicitly because this is a frozen benchmark rather than
a random sample intended for population-level generalization.

{metric_section}

## Retrieval+fallback diagnostic

The deterministic retrieval+fallback diagnostic passed
{retrieval['passed_cases']}/{retrieval['total_cases']} cases
({_fmt_pct(retrieval['descriptive_pass_percent'])}). This checks the retrieval
and local evidence-fallback pathway; it is not a Gemini factual-accuracy,
football-validity, or expert-validation result.

## Interpretation limits

- This is an evidence audit of system output, not expert validation, a
  usability test, or proof of real-world transfer success.
- Factual Accuracy and Unsupported/Hallucination Rate are separate metrics:
  the former evaluates canonical correctness, while the latter evaluates
  whether claims exceed or conflict with the supplied evidence.
- Similarity gold checks fidelity to the frozen Learned Similarity V3 output,
  not an objective universal truth about playing style.
- Market values are dated estimates, not asking prices, wages, or total
  transfer costs.
"""


def _write_claims_csv(path: Path, claims: list[dict[str, Any]]) -> None:
    fields = [
        "case_id",
        "claim_no",
        "claim_text",
        "canonical_truth",
        "evidence_status",
        "citation_status",
        "supporting_source_ids",
        "note",
    ]
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for claim in claims:
            row = {field: claim.get(field) for field in fields}
            sources = row.get("supporting_source_ids")
            if isinstance(sources, list):
                row["supporting_source_ids"] = ",".join(
                    str(value) for value in sources
                )
            writer.writerow(row)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", default=str(DEFAULT_RAW))
    parser.add_argument("--fallback-diagnostic", default=str(DEFAULT_FALLBACK))
    parser.add_argument("--audit", action="append")
    args = parser.parse_args()

    raw_path = Path(args.raw).resolve()
    fallback_path = Path(args.fallback_diagnostic).resolve()
    audit_paths = (
        [Path(value).resolve() for value in args.audit]
        if args.audit
        else DEFAULT_AUDITS
    )
    raw = json.loads(raw_path.read_text(encoding="utf-8"))
    fallback = json.loads(fallback_path.read_text(encoding="utf-8"))
    audit_payloads = _load_audit_payloads(audit_paths)
    metrics = score_evaluation(raw, fallback, audit_payloads)

    result_dir = raw_path.parent
    metrics_path = result_dir / "rag_gemini_v1_metrics.json"
    claims_path = result_dir / "rag_gemini_v1_claims.csv"
    report_name = (
        "RAG_EVALUATION_FINAL.md"
        if metrics.get("status") == "FINAL"
        else "RAG_EVALUATION_INTERIM.md"
    )
    report_path = result_dir / report_name
    metrics["source_artifacts"] = {
        "raw": str(raw_path),
        "fallback_diagnostic": str(fallback_path),
        "audits": [str(path) for path in audit_paths],
        "snapshot_hashes": (raw.get("metadata") or {}).get("hashes"),
        "git": (raw.get("metadata") or {}).get("git"),
    }
    metrics_path.write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    report_path.write_text(_render_report(metrics), encoding="utf-8")

    if metrics.get("verified_audit_cases"):
        reviews, claims = _parse_audit_payloads(audit_payloads)
        del reviews
        _write_claims_csv(claims_path, claims)
    elif claims_path.exists():
        claims_path.unlink()

    print(f"status={metrics['status']}")
    print(
        f"verified_audits={metrics.get('verified_audit_cases', 0)}; "
        f"generated_prefix={metrics.get('generated_prefix_case_count', 0)}"
    )
    print(report_path)
    return 0 if metrics["status"] != "ERROR" else 2


if __name__ == "__main__":
    raise SystemExit(main())
