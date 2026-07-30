"""Run the frozen 30-question ThaiBall Scout Chat benchmark.

This runner calls the same retrieval and generation functions as ``POST /chat``
but also saves the private evidence facts needed for a defensible grounding
audit.  It never writes API keys or request headers to an artifact.

Examples
--------
Run five Gemini cases and checkpoint the result::

    python scripts/run_rag_evaluation.py --mode gemini --limit 5

Continue the same run::

    python scripts/run_rag_evaluation.py --mode gemini --resume

Run the deterministic local fallback in one pass::

    python scripts/run_rag_evaluation.py --mode fallback
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import random
import re
import subprocess
import sys
import time
import unicodedata
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from api import data  # noqa: E402
from api.core.config import get_settings  # noqa: E402
from api.core.gemini import stream_chat  # noqa: E402
from api.ml.retrieval import (  # noqa: E402
    RAG_VERSION,
    detect_named_team,
    offline_chat_reply,
    retrieval_public_sources,
    retrieve_context,
)


DEFAULT_QUESTIONS = REPO_ROOT / "evaluation" / "scout_chat_30.json"
DEFAULT_GEMINI_RESULT = (
    REPO_ROOT / "evaluation" / "results" / "rag_gemini_v1_raw.json"
)
DEFAULT_FALLBACK_RESULT = (
    REPO_ROOT / "evaluation" / "results" / "rag_fallback_v1_raw.json"
)
# Kept as an import-compatible alias for older callers. CLI selection is now
# mode-specific and does not use this alias for fallback runs.
DEFAULT_RESULT = DEFAULT_GEMINI_RESULT
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_EVALUATION_SEED = 20260730
EVALUATION_ORDER_ALGORITHM = "category_round_robin_seeded_v1"
RETRYABLE_FALLBACKS = {"quota_or_rate_limited", "provider_request_failed"}
CITATION_GROUP_RE = re.compile(
    r"\[\s*(S\d+(?:\s*,\s*S\d+)*)\s*\]",
    re.IGNORECASE,
)
CITATION_ID_RE = re.compile(r"S\d+", re.IGNORECASE)
REFUSAL_PATTERNS = (
    r"ไม่มีข้อมูล",
    r"ไม่พบข้อมูล",
    r"ข้อมูล(?:ที่มี|ในหลักฐาน)?.{0,30}(?:ไม่เพียงพอ|ไม่สามารถ)",
    r"หลักฐาน.{0,30}(?:ไม่เพียงพอ|ไม่(?:มี|ได้ระบุ|สามารถ))",
    r"ไม่สามารถ(?:ตอบ|ระบุ|ยืนยัน|คำนวณ|ประเมิน)",
    r"\binsufficient (?:data|evidence|information)\b",
    r"\b(?:cannot|can't) (?:answer|determine|verify|calculate|estimate)\b",
    r"\bnot (?:available|provided|stated) in (?:the )?(?:data|evidence)\b",
)


def _normalise(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return re.sub(r"\s+", " ", text).strip()


def _loose(value: Any) -> str:
    return re.sub(r"[\s,._\-–—]+", "", _normalise(value))


def _sha256(path: Path) -> str | None:
    if not path.exists():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _canonical_sha256(value: Any) -> str:
    return hashlib.sha256(_canonical_json_bytes(value)).hexdigest()


def _runtime_code_paths() -> list[Path]:
    paths = sorted(
        (
            path
            for path in (REPO_ROOT / "api").rglob("*.py")
            if "__pycache__" not in path.parts
        ),
        key=lambda path: path.as_posix(),
    )
    paths.append(Path(__file__).resolve())
    return paths


def _code_manifest() -> dict[str, Any]:
    rows = [
        {
            "path": path.relative_to(REPO_ROOT).as_posix(),
            "sha256": _sha256(path),
        }
        for path in _runtime_code_paths()
    ]
    return {
        "algorithm": "sha256",
        "scope": "api/**/*.py + scripts/run_rag_evaluation.py",
        "file_count": len(rows),
        "manifest_sha256": _canonical_sha256(rows),
    }


def _git_metadata() -> dict[str, Any]:
    runtime_pathspec = ["api", "scripts/run_rag_evaluation.py"]

    def run_text(*args: str) -> str:
        try:
            return subprocess.check_output(
                ["git", *args],
                cwd=REPO_ROOT,
                text=True,
                encoding="utf-8",
                errors="replace",
            ).strip()
        except Exception:
            return ""

    def run_bytes(*args: str) -> bytes:
        try:
            return subprocess.check_output(
                ["git", *args],
                cwd=REPO_ROOT,
            )
        except Exception:
            return b""

    status = run_text(
        "status",
        "--porcelain=v1",
        "--untracked-files=all",
        "--",
        *runtime_pathspec,
    )
    diff = run_bytes(
        "diff",
        "--binary",
        "--no-ext-diff",
        "HEAD",
        "--",
        *runtime_pathspec,
    )
    return {
        "commit": run_text("rev-parse", "HEAD") or None,
        "branch": run_text("branch", "--show-current") or None,
        "runtime_dirty": bool(status),
        "runtime_status_sha256": hashlib.sha256(
            status.encode("utf-8")
        ).hexdigest(),
        "runtime_diff_sha256": hashlib.sha256(diff).hexdigest(),
    }


def _extract_citation_ids(text: str) -> list[str]:
    citation_ids: list[str] = []
    for group_match in CITATION_GROUP_RE.finditer(text):
        citation_ids.extend(
            match.upper()
            for match in CITATION_ID_RE.findall(group_match.group(1))
        )
    return list(dict.fromkeys(citation_ids))


def _ordered_cases(
    cases: list[dict[str, Any]],
    seed: int,
) -> list[dict[str, Any]]:
    """Return a stable category round-robin order for quota-limited runs."""
    buckets: dict[str, list[dict[str, Any]]] = {}
    for case in cases:
        buckets.setdefault(str(case["category"]), []).append(case)

    categories = sorted(buckets)
    random.Random(seed).shuffle(categories)
    for category in categories:
        category_seed = int.from_bytes(
            hashlib.sha256(f"{seed}:{category}".encode("utf-8")).digest()[:8],
            byteorder="big",
        )
        random.Random(category_seed).shuffle(buckets[category])

    ordered: list[dict[str, Any]] = []
    max_bucket_size = max((len(rows) for rows in buckets.values()), default=0)
    for index in range(max_bucket_size):
        for category in categories:
            if index < len(buckets[category]):
                ordered.append(buckets[category][index])
    return ordered


def _default_output_for_mode(mode: str) -> Path:
    if mode == "gemini":
        return DEFAULT_GEMINI_RESULT
    if mode == "fallback":
        return DEFAULT_FALLBACK_RESULT
    raise SystemExit(f"Unsupported evaluation mode: {mode}")


def _resolve_output_path(args: argparse.Namespace) -> Path:
    output = (
        Path(args.output).resolve()
        if getattr(args, "output", None)
        else _default_output_for_mode(args.mode).resolve()
    )
    if args.mode == "fallback" and output == DEFAULT_GEMINI_RESULT.resolve():
        raise SystemExit(
            "Refusing to write a fallback run to the reserved Gemini artifact. "
            "Omit --output or choose a different fallback path."
        )
    return output


def _identity_differences(
    stored: Any,
    current: Any,
    path: str = "run_identity",
) -> list[str]:
    if type(stored) is not type(current):
        return [f"{path}: stored={stored!r}, current={current!r}"]
    if isinstance(stored, dict):
        differences: list[str] = []
        for key in sorted(set(stored) | set(current)):
            child_path = f"{path}.{key}"
            if key not in stored:
                differences.append(f"{child_path}: missing from stored identity")
            elif key not in current:
                differences.append(f"{child_path}: missing from current identity")
            else:
                differences.extend(
                    _identity_differences(stored[key], current[key], child_path)
                )
        return differences
    if isinstance(stored, list):
        if len(stored) != len(current):
            return [
                f"{path}: stored length={len(stored)}, current length={len(current)}"
            ]
        differences = []
        for index, (stored_item, current_item) in enumerate(zip(stored, current)):
            differences.extend(
                _identity_differences(
                    stored_item,
                    current_item,
                    f"{path}[{index}]",
                )
            )
        return differences
    return [] if stored == current else [
        f"{path}: stored={stored!r}, current={current!r}"
    ]


def _validate_resume_identity(
    stored: dict[str, Any] | None,
    current: dict[str, Any],
) -> None:
    if not stored:
        raise SystemExit(
            "Checkpoint has no full run_identity; refusing an unsafe --resume."
        )
    differences = _identity_differences(stored, current)
    if differences:
        preview = "; ".join(differences[:8])
        if len(differences) > 8:
            preview += f"; ... and {len(differences) - 8} more"
        raise SystemExit(f"Run identity mismatch; refusing --resume: {preview}")


def _claim_candidate_paragraphs(answer: str, source_titles: list[str]) -> list[dict[str, Any]]:
    """Return auditable paragraph candidates without pretending to label truth."""
    title_tokens = {
        token
        for title in source_titles
        for token in re.findall(r"[A-Za-zÀ-žก-๙]{4,}", title)
    }
    candidates: list[dict[str, Any]] = []
    for index, raw in enumerate(re.split(r"\n\s*\n", answer), start=1):
        paragraph = re.sub(r"\s+", " ", raw).strip()
        if not paragraph:
            continue
        factual_signal = (
            bool(re.search(r"\d", paragraph))
            or bool(_extract_citation_ids(paragraph))
            or any(_normalise(token) in _normalise(paragraph) for token in title_tokens)
        )
        if factual_signal:
            candidates.append(
                {
                    "paragraph_index": index,
                    "text": paragraph,
                    "citation_ids": _extract_citation_ids(paragraph),
                    "review_status": "REVIEW",
                }
            )
    return candidates


def _score_pattern(score: float) -> re.Pattern[str]:
    one_decimal = f"{score:.1f}"
    integer, decimal = one_decimal.split(".")
    if decimal == "0":
        number = rf"{re.escape(integer)}(?:[\.,]0)?"
    else:
        number = rf"{re.escape(integer)}[\.,]{re.escape(decimal)}"
    return re.compile(
        rf"(?<![\d.,]){number}(?:\s*(?:/\s*100|%))?(?![\d.,])",
        re.IGNORECASE,
    )


def _ranking_diagnostics(
    answer: str,
    ranking: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], bool, list[list[str]]]:
    answer_normal = _normalise(answer)
    occurrence_map: dict[str, list[int]] = {}
    all_occurrences: list[int] = []
    for row in ranking:
        name = str(row["name"])
        normalized_name = _normalise(name)
        positions = [
            match.start()
            for match in re.finditer(re.escape(normalized_name), answer_normal)
        ]
        occurrence_map[name] = positions
        all_occurrences.extend(positions)
    all_occurrences.sort()

    checks: list[dict[str, Any]] = []
    for row in ranking:
        name = str(row["name"])
        score = float(row["score"])
        positions = occurrence_map[name]
        pattern = _score_pattern(score)
        pair_position = -1
        pair_excerpt = ""
        for position in positions:
            later_names = [
                candidate
                for candidate in all_occurrences
                if candidate > position
            ]
            segment_end = (
                min(later_names)
                if later_names
                else min(len(answer_normal), position + 240)
            )
            segment = answer_normal[position:segment_end]
            if pattern.search(segment):
                pair_position = position
                pair_excerpt = segment[:240]
                break
        checks.append(
            {
                "name": name,
                "score": score,
                "name_found": bool(positions),
                "score_found": bool(pattern.search(answer_normal)),
                "pair_found": pair_position >= 0,
                "pair_position": pair_position,
                "pair_excerpt": pair_excerpt,
                "pass": pair_position >= 0,
            }
        )

    tie_groups: list[list[dict[str, Any]]] = []
    tie_keys: list[Any] = []
    for index, row in enumerate(ranking):
        if row.get("tie_group") is not None:
            tie_key: Any = ("tie_group", str(row["tie_group"]))
        elif row.get("rank") is not None:
            tie_key = ("rank", str(row["rank"]))
        elif row.get("score") is not None:
            tie_key = ("score", float(row["score"]))
        else:
            tie_key = ("row", index)
        if tie_keys and tie_key == tie_keys[-1]:
            tie_groups[-1].append(row)
        else:
            tie_keys.append(tie_key)
            tie_groups.append([row])

    check_by_name = {str(row["name"]): row for row in checks}
    order_pass = all(row["pair_found"] for row in checks)
    if order_pass:
        previous_max = -1
        for group in tie_groups:
            positions = [
                int(check_by_name[str(row["name"])]["pair_position"])
                for row in group
            ]
            if min(positions) <= previous_max:
                order_pass = False
                break
            previous_max = max(positions)

    return (
        checks,
        order_pass,
        [[str(row["name"]) for row in group] for group in tie_groups],
    )


def _answer_mode_check(gold: dict[str, Any], answer: str) -> dict[str, Any]:
    expected = str(gold.get("answer_mode") or "answer").casefold()
    refusal_detected = any(
        re.search(pattern, answer, re.IGNORECASE | re.DOTALL)
        for pattern in REFUSAL_PATTERNS
    )
    if expected == "abstain":
        required_groups = list(gold.get("required_text") or [])
        refusal_alternatives = (
            required_groups[0]
            if required_groups and isinstance(required_groups[0], list)
            else []
        )
        answer_normal = _normalise(answer)
        refusal_detected = refusal_detected or any(
            _normalise(alternative) in answer_normal
            for alternative in refusal_alternatives
        )
    detected = "abstain" if refusal_detected else "answer"
    return {
        "expected": expected,
        "detected": detected,
        "refusal_detected": refusal_detected,
        "pass": expected == detected,
    }


def _compact_number_forms(amount: float) -> set[str]:
    forms = {
        f"{amount:,.0f}",
        f"{amount:.0f}",
    }
    if amount >= 1_000_000:
        value = amount / 1_000_000
        for decimals in (1, 2, 3):
            rendered = f"{value:.{decimals}f}".rstrip("0").rstrip(".")
            forms.update({f"{rendered}m", f"{rendered} m", f"{rendered} ล้าน"})
    if amount >= 1_000:
        value = amount / 1_000
        for decimals in (1, 2):
            rendered = f"{value:.{decimals}f}".rstrip("0").rstrip(".")
            forms.update({f"{rendered}k", f"{rendered} k", f"{rendered} พัน"})
    return forms


def _budget_check(gold: dict[str, Any], answer: str) -> dict[str, Any] | None:
    budget = gold.get("budget")
    if not isinstance(budget, dict):
        return None
    currency = str(budget.get("currency") or "").upper()
    amount = float(budget["amount"])
    answer_normal = _normalise(answer)
    amount_forms = sorted(_compact_number_forms(amount))
    matched_amount = next(
        (
            form
            for form in amount_forms
            if _normalise(form) in answer_normal
            or _loose(form) in _loose(answer)
        ),
        None,
    )
    if currency == "EUR":
        currency_markers = ("€", "eur", "euro", "ยูโร")
        ceiling_eur = amount
    elif currency == "THB":
        currency_markers = ("฿", "thb", "บาท")
        ceiling_eur = float(budget.get("eur") or 0.0)
    else:
        currency_markers = (currency.casefold(),)
        ceiling_eur = 0.0
    matched_currency = next(
        (
            marker
            for marker in currency_markers
            if _normalise(marker) in answer_normal
        ),
        None,
    )
    ranked_values = [
        float(row["value_eur"])
        for row in (gold.get("ranking") or [])
        if row.get("value_eur") is not None
    ]
    gold_values_within_ceiling = (
        not ranked_values
        or ceiling_eur <= 0.0
        or all(value <= ceiling_eur + 0.01 for value in ranked_values)
    )
    return {
        "currency": currency,
        "amount": amount,
        "accepted_amount_forms": amount_forms,
        "matched_amount": matched_amount,
        "matched_currency": matched_currency,
        "gold_values_within_ceiling": gold_values_within_ceiling,
        "pass": (
            matched_amount is not None
            and matched_currency is not None
            and gold_values_within_ceiling
        ),
    }


def _automated_checks(case: dict[str, Any], answer: str, retrieval: dict[str, Any]) -> dict[str, Any]:
    """Run transparent exact checks; claim metrics still require evidence audit."""
    gold = case["gold"]
    answer_normal = _normalise(answer)
    answer_loose = _loose(answer)
    source_titles = [str(row.get("title") or "") for row in retrieval.get("sources", [])]
    source_normal = {_normalise(title) for title in source_titles}

    source_checks = [
        {
            "expected": expected,
            "pass": _normalise(expected) in source_normal,
        }
        for expected in gold.get("required_sources", [])
    ]
    text_checks: list[dict[str, Any]] = []
    for alternatives in gold.get("required_text", []):
        matched = next(
            (
                value
                for value in alternatives
                if _normalise(value) in answer_normal or _loose(value) in answer_loose
            ),
            None,
        )
        text_checks.append(
            {
                "alternatives": alternatives,
                "matched": matched,
                "pass": matched is not None,
            }
        )

    forbidden_checks = [
        {
            "value": value,
            "pass": _normalise(value) not in answer_normal,
        }
        for value in gold.get("forbidden_text", [])
    ]

    ranking = list(gold.get("ranking") or [])
    (
        ranking_checks,
        ranking_order_pass,
        ranking_tie_groups,
    ) = _ranking_diagnostics(answer, ranking)
    answer_mode_check = _answer_mode_check(gold, answer)
    budget_check = _budget_check(gold, answer)

    valid_source_ids = {
        str(row.get("id") or row.get("source_id") or "").upper()
        for row in retrieval.get("sources", [])
        if row.get("id") or row.get("source_id")
    }
    if not valid_source_ids:
        valid_source_ids = {
            str(row.get("source_id") or "").upper()
            for row in retrieval.get("evidence", [])
            if row.get("source_id")
        }
    used_source_ids = _extract_citation_ids(answer)
    invalid_source_ids = [
        source_id for source_id in used_source_ids if source_id not in valid_source_ids
    ]

    optional_requirements = (
        (1 if ranking else 0)
        + (1 if budget_check is not None else 0)
    )
    requirement_count = (
        len(source_checks)
        + len(text_checks)
        + len(forbidden_checks)
        + len(ranking_checks)
        + optional_requirements
        + 1
    )
    requirement_passed = (
        sum(int(row["pass"]) for row in source_checks)
        + sum(int(row["pass"]) for row in text_checks)
        + sum(int(row["pass"]) for row in forbidden_checks)
        + sum(int(row["pass"]) for row in ranking_checks)
        + (int(ranking_order_pass) if ranking else 0)
        + (int(budget_check["pass"]) if budget_check is not None else 0)
        + int(answer_mode_check["pass"])
    )
    exact_pass = (
        all(row["pass"] for row in source_checks)
        and all(row["pass"] for row in text_checks)
        and all(row["pass"] for row in forbidden_checks)
        and all(row["pass"] for row in ranking_checks)
        and ranking_order_pass
        and answer_mode_check["pass"]
        and (budget_check is None or budget_check["pass"])
        and not invalid_source_ids
    )
    return {
        "exact_pass": exact_pass,
        "requirement_count": requirement_count,
        "requirement_passed": requirement_passed,
        "requirement_coverage": (
            requirement_passed / requirement_count if requirement_count else 1.0
        ),
        "source_checks": source_checks,
        "text_checks": text_checks,
        "forbidden_checks": forbidden_checks,
        "answer_mode_check": answer_mode_check,
        "budget_check": budget_check,
        "ranking_checks": ranking_checks,
        "ranking_order_pass": ranking_order_pass,
        "ranking_tie_groups": ranking_tie_groups,
        "used_source_ids": used_source_ids,
        "valid_source_ids": sorted(valid_source_ids),
        "invalid_source_ids": invalid_source_ids,
        "claim_candidate_paragraphs": _claim_candidate_paragraphs(
            answer, source_titles
        ),
        "note": (
            "Exact automated diagnostics only. Final ASR and claim metrics are "
            "blocked until the evidence audit is complete."
        ),
    }


async def _generate_once(
    messages: list[dict[str, str]],
    team: dict[str, Any] | None,
    retrieval: dict[str, Any],
    mode: str,
) -> dict[str, Any]:
    started = time.perf_counter()
    if mode == "fallback":
        answer = offline_chat_reply(messages, retrieval)
        return {
            "answer": answer,
            "generation_mode": "local_evidence_fallback",
            "generation_model": None,
            "fallback_reason": "benchmark_requested_fallback",
            "generation_ms": round((time.perf_counter() - started) * 1000, 1),
        }

    events = [
        event
        async for event in stream_chat(
            messages,
            {"team": team, "retrieval": retrieval},
        )
    ]
    meta = next(
        (event for event in events if "generation_mode" in event),
        {
            "generation_mode": "unknown",
            "generation_model": None,
            "fallback_reason": "missing_generation_metadata",
        },
    )
    answer = "".join(str(event.get("delta") or "") for event in events)
    return {
        "answer": answer,
        "generation_mode": meta.get("generation_mode"),
        "generation_model": meta.get("generation_model"),
        "fallback_reason": meta.get("fallback_reason"),
        "generation_ms": round((time.perf_counter() - started) * 1000, 1),
    }


def _case_input_payload(case: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": case.get("id"),
        "category": case.get("category"),
        "messages": case.get("messages"),
        "gold": case.get("gold"),
        "team_id": case.get("team_id"),
    }


def _case_artifact_hashes(
    case: dict[str, Any],
    answer: str,
    retrieval: dict[str, Any],
) -> dict[str, str]:
    return {
        "answer_sha256": _canonical_sha256(answer),
        "retrieval_sha256": _canonical_sha256(retrieval),
        "case_input_sha256": _canonical_sha256(_case_input_payload(case)),
    }


def _raw_payload_sha256(payload: dict[str, Any]) -> str:
    """Hash raw content without recursively hashing hash metadata itself."""
    hashable = copy.deepcopy(payload)
    metadata = hashable.get("metadata")
    if isinstance(metadata, dict):
        metadata.pop("raw_artifact_hash", None)
    for result in hashable.get("results", []):
        if isinstance(result, dict):
            result.pop("artifact_hashes", None)
    return _canonical_sha256(hashable)


def _refresh_raw_artifact_hash(payload: dict[str, Any]) -> None:
    metadata = payload.setdefault("metadata", {})
    metadata.pop("raw_artifact_hash", None)
    metadata["raw_artifact_hash"] = {
        "algorithm": "sha256",
        "canonicalization": (
            "JSON UTF-8, ensure_ascii=false, sort_keys=true, separators=(',', ':')"
        ),
        "payload_sha256": _raw_payload_sha256(payload),
        "case_count": len(payload.get("results", [])),
        "excluded_fields": [
            "metadata.raw_artifact_hash",
            "results[*].artifact_hashes",
        ],
    }


def _checkpoint(path: Path, payload: dict[str, Any]) -> None:
    _refresh_raw_artifact_hash(payload)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary.replace(path)


def _write_case_csv(path: Path, payload: dict[str, Any]) -> None:
    rows: list[dict[str, Any]] = []
    for result in payload.get("results", []):
        auto = result.get("automated_checks") or {}
        rows.append(
            {
                "id": result.get("id"),
                "category": result.get("category"),
                "generation_mode": result.get("generation_mode"),
                "generation_model": result.get("generation_model"),
                "fallback_reason": result.get("fallback_reason"),
                "retrieval_ms": result.get("retrieval_ms"),
                "generation_ms": result.get("generation_ms"),
                "exact_diagnostic_pass": auto.get("exact_pass"),
                "requirement_coverage": auto.get("requirement_coverage"),
                "invalid_citations": ",".join(auto.get("invalid_source_ids") or []),
                "manual_audit_status": result.get("manual_audit_status", "PENDING"),
            }
        )
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]) if rows else ["id"])
        writer.writeheader()
        writer.writerows(rows)


def _build_run_identity(
    *,
    question_path: Path,
    suite: dict[str, Any],
    mode: str,
    requested_model: str | None,
    seed: int,
    ordered_cases: list[dict[str, Any]],
) -> dict[str, Any]:
    model_path = REPO_ROOT / "api" / "models" / "model_learned_similarity_v3.json"
    snapshot_hashes = {
        "players": _sha256(REPO_ROOT / "api" / "data" / "players.json"),
        "teams": _sha256(REPO_ROOT / "api" / "data" / "teams.json"),
        "player_aliases": _sha256(
            REPO_ROOT / "api" / "data" / "player_aliases.json"
        ),
        "similarity_model": _sha256(model_path),
    }

    expected_identity = suite.get("expected_run_identity") or {}
    expected_rag_version = expected_identity.get("rag_version")
    if expected_rag_version and expected_rag_version != RAG_VERSION:
        raise SystemExit(
            "RAG version differs from the frozen benchmark: "
            f"expected {expected_rag_version}, got {RAG_VERSION}"
        )
    expected_hashes = expected_identity.get("snapshot_hashes") or {}
    hash_mismatches = [
        f"{key}: expected {expected}, got {snapshot_hashes.get(key)}"
        for key, expected in expected_hashes.items()
        if snapshot_hashes.get(key) != expected
    ]
    if hash_mismatches:
        raise SystemExit(
            "Snapshot identity differs from the frozen benchmark: "
            + "; ".join(hash_mismatches)
        )

    profiles = expected_identity.get("generation_profiles") or {}
    profile = profiles.get(mode) or {}
    if profile:
        if profile.get("requested_mode") != mode:
            raise SystemExit(
                f"Generation profile mode mismatch for {mode}: {profile!r}"
            )
        expected_model = profile.get("generation_model")
        if requested_model != expected_model:
            raise SystemExit(
                "Generation model differs from the frozen mode profile: "
                f"expected {expected_model!r}, got {requested_model!r}"
            )
    else:
        profile = {
            "requested_mode": mode,
            "generation_mode": (
                "gemini" if mode == "gemini" else "local_evidence_fallback"
            ),
            "generation_model": requested_model,
            "generation_temperature": 0.25 if mode == "gemini" else 0.0,
        }

    return {
        "identity_version": 1,
        "benchmark_id": suite.get("benchmark_id"),
        "mode": mode,
        "requested_model": requested_model,
        "generation_profile": profile,
        "rag_version": RAG_VERSION,
        "question_sha256": _sha256(question_path),
        "snapshot_hashes": snapshot_hashes,
        "git_state": _git_metadata(),
        "code_state": _code_manifest(),
        "evaluation_order": {
            "algorithm": EVALUATION_ORDER_ALGORITHM,
            "seed": int(seed),
            "case_ids": [str(case["id"]) for case in ordered_cases],
        },
    }


def _metadata(
    run_identity: dict[str, Any],
    mode: str,
    rpm: float,
) -> dict[str, Any]:
    settings = get_settings()
    snapshot_hashes = run_identity["snapshot_hashes"]
    return {
        "benchmark_id": "thaiball-scout-chat-30-v1",
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "requested_mode": mode,
        "requested_model": run_identity["requested_model"],
        "gemini_enabled": bool(settings.gemini_enabled),
        "generation_temperature": run_identity["generation_profile"].get(
            "generation_temperature"
        ),
        "rate_limit_rpm": rpm if mode == "gemini" else None,
        "rag_version": RAG_VERSION,
        "python": platform.python_version(),
        "git": run_identity["git_state"],
        "run_identity": run_identity,
        "run_identity_sha256": _canonical_sha256(run_identity),
        "hashes": {
            "questions": run_identity["question_sha256"],
            **snapshot_hashes,
        },
        "evaluation_order": run_identity["evaluation_order"],
        "security_note": "No API key or provider request header is stored.",
    }


async def _run(args: argparse.Namespace) -> int:
    question_path = Path(args.questions).resolve()
    output_path = _resolve_output_path(args)
    suite = json.loads(question_path.read_text(encoding="utf-8"))
    all_cases = list(suite.get("cases") or [])
    if len(all_cases) != 30:
        raise SystemExit(f"Expected exactly 30 cases, found {len(all_cases)}")
    evaluation_seed = int(getattr(args, "seed", DEFAULT_EVALUATION_SEED))
    ordered_cases = _ordered_cases(all_cases, evaluation_seed)

    settings = get_settings()
    if args.mode == "gemini":
        if not settings.gemini_enabled:
            raise SystemExit("Gemini is disabled: configure GOOGLE_API_KEY in .env")
        if settings.gemini_model != args.require_model:
            raise SystemExit(
                f"Model mismatch: expected {args.require_model}, got {settings.gemini_model}"
            )
        requested_model: str | None = settings.gemini_model
    else:
        requested_model = None

    run_identity = _build_run_identity(
        question_path=question_path,
        suite=suite,
        mode=args.mode,
        requested_model=requested_model,
        seed=evaluation_seed,
        ordered_cases=ordered_cases,
    )

    if args.resume and output_path.exists():
        payload = json.loads(output_path.read_text(encoding="utf-8"))
        _validate_resume_identity(
            payload.get("metadata", {}).get("run_identity"),
            run_identity,
        )
    else:
        if output_path.exists():
            existing = json.loads(output_path.read_text(encoding="utf-8"))
            existing_mode = (
                existing.get("metadata", {})
                .get("run_identity", {})
                .get("mode")
                or existing.get("metadata", {}).get("requested_mode")
            )
            if existing_mode and existing_mode != args.mode:
                raise SystemExit(
                    f"Refusing to overwrite a {existing_mode!r} artifact with "
                    f"a {args.mode!r} run."
                )
        payload = {
            "metadata": _metadata(run_identity, args.mode, args.rpm),
            "metric_status": "PENDING_CLAIM_AUDIT",
            "results": [],
        }

    if args.mode == "gemini" and args.retry_fallbacks:
        payload["results"] = [
            row
            for row in payload.get("results", [])
            if row.get("generation_mode") == "gemini"
        ]
        _checkpoint(output_path, payload)
        _write_case_csv(output_path.with_suffix(".csv"), payload)

    completed_ids = {str(row.get("id")) for row in payload.get("results", [])}
    pending = [
        case for case in ordered_cases if str(case["id"]) not in completed_ids
    ]
    if args.case_id:
        selected = set(args.case_id)
        pending = [case for case in pending if str(case["id"]) in selected]
    if args.limit is not None:
        pending = pending[: max(0, int(args.limit))]
    if not pending:
        print("No pending benchmark cases.")
        return 0

    minimum_interval = (60.0 / float(args.rpm)) if args.mode == "gemini" else 0.0
    last_attempt_started = 0.0
    for sequence, case in enumerate(pending, start=1):
        messages = list(case["messages"])
        last_user = next(
            message["content"]
            for message in reversed(messages)
            if message["role"] == "user"
        )
        team = data.get_team(str(case.get("team_id"))) if case.get("team_id") else None
        if team is None:
            team = detect_named_team(last_user)

        retrieval_started = time.perf_counter()
        retrieval = retrieve_context(last_user, team, messages=messages)
        retrieval_ms = round((time.perf_counter() - retrieval_started) * 1000, 1)

        attempts: list[dict[str, Any]] = []
        generation: dict[str, Any] | None = None
        for attempt_number in range(1, args.max_attempts + 1):
            if minimum_interval:
                remaining = minimum_interval - (time.monotonic() - last_attempt_started)
                if remaining > 0:
                    time.sleep(remaining)
                last_attempt_started = time.monotonic()
            generation = await _generate_once(messages, team, retrieval, args.mode)
            attempts.append(
                {
                    "attempt": attempt_number,
                    "generation_mode": generation["generation_mode"],
                    "generation_model": generation["generation_model"],
                    "fallback_reason": generation["fallback_reason"],
                    "generation_ms": generation["generation_ms"],
                }
            )
            if args.mode != "gemini" or generation["generation_mode"] == "gemini":
                break
            if generation["fallback_reason"] not in RETRYABLE_FALLBACKS:
                break
            if attempt_number < args.max_attempts:
                time.sleep(min(args.retry_backoff * (2 ** (attempt_number - 1)), 30.0))

        assert generation is not None
        result = {
            "id": case["id"],
            "category": case["category"],
            "messages": messages,
            "gold": case["gold"],
            "resolved_team_id": retrieval.get("resolved_team_id"),
            "resolved_team_name": retrieval.get("resolved_team_name"),
            "retrieval_ms": retrieval_ms,
            "retrieval": retrieval,
            "public_sources": retrieval_public_sources(retrieval),
            "answer": generation["answer"],
            "generation_mode": generation["generation_mode"],
            "generation_model": generation["generation_model"],
            "fallback_reason": generation["fallback_reason"],
            "generation_ms": generation["generation_ms"],
            "attempts": attempts,
            "automated_checks": _automated_checks(
                case, generation["answer"], retrieval
            ),
            "manual_audit_status": "PENDING",
            "artifact_hashes": _case_artifact_hashes(
                case,
                generation["answer"],
                retrieval,
            ),
        }
        payload["results"].append(result)
        payload["metadata"]["last_checkpoint_at_utc"] = datetime.now(
            timezone.utc
        ).isoformat()
        _checkpoint(output_path, payload)
        _write_case_csv(output_path.with_suffix(".csv"), payload)
        print(
            f"[{sequence}/{len(pending)}] {case['id']} "
            f"{generation['generation_mode']} "
            f"exact={result['automated_checks']['exact_pass']} "
            f"{generation['generation_ms']:.0f}ms"
        )

    return 0


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--questions", default=str(DEFAULT_QUESTIONS))
    parser.add_argument(
        "--output",
        default=None,
        help=(
            "Artifact path. Defaults to a mode-specific path so fallback "
            "diagnostics cannot overwrite Gemini results."
        ),
    )
    parser.add_argument("--mode", choices=("gemini", "fallback"), default="gemini")
    parser.add_argument("--require-model", default=DEFAULT_GEMINI_MODEL)
    parser.add_argument("--rpm", type=float, default=9.0)
    parser.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_EVALUATION_SEED,
        help="Seed for deterministic category-round-robin evaluation order.",
    )
    parser.add_argument("--max-attempts", type=int, default=2)
    parser.add_argument("--retry-backoff", type=float, default=8.0)
    parser.add_argument(
        "--retry-fallbacks",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="On Gemini resume, remove provider-fallback rows and run those cases again.",
    )
    parser.add_argument("--limit", type=int)
    parser.add_argument("--case-id", action="append")
    parser.add_argument("--resume", action="store_true")
    return parser.parse_args()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_run(_parse_args())))
