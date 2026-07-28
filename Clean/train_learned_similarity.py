#!/usr/bin/env python3
"""Train and benchmark an experimental learned attacker-similarity model.

The model learns from absolute Core23 percentile differences between adjacent
seasons of the same player and deterministic role-matched proxy negatives.
Hyperparameters are selected only on the player-disjoint validation split.  The
selected model is then refit on early-season train + validation data and compared
with the fixed Similarity V2.1 logic on untouched 2024 -> 2025 retrieval tests.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Sequence

import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler


DEFAULT_DATA_DIR = Path(__file__).resolve().parent / "output_similarity"
DEFAULT_OUTPUT_DIR = DEFAULT_DATA_DIR / "benchmark"
MODEL_NAME = "Learned Similarity (Experimental)"
BASELINE_NAME = "Similarity V2.1 (Core23-compatible)"
UNWEIGHTED_NAME = "Unweighted Core23 distance"
RANDOM_NAME = "Random ranking (expected)"


AXIS_FEATURES: dict[str, tuple[tuple[str, float], ...]] = {
    "Finishing": (
        ("norm_goals_per90", 0.30),
        ("norm_shots_on_target_per90", 0.15),
    ),
    "Shooting": (
        ("norm_shots_per90", 0.35),
        ("norm_shots_on_target_per90", 0.25),
    ),
    "Creativity": (
        ("norm_chances_created_per90", 0.30),
        ("norm_assists_per90", 0.15),
    ),
    "Passing": (
        ("norm_successful_passes_per90", 0.35),
        ("norm_successful_passes_pct", 0.30),
        ("norm_accurate_long_balls_per90", 0.20),
        ("norm_accurate_long_balls_pct", 0.15),
    ),
    "Progression": (
        ("norm_successful_dribbles_per90", 0.30),
        ("norm_accurate_long_balls_per90", 0.20),
        ("norm_fouls_won_per90", 0.15),
        ("norm_touches_per90", 0.10),
    ),
    "Dribbling": (
        ("norm_successful_dribbles_per90", 0.45),
        ("norm_successful_dribbles_pct", 0.30),
        ("norm_fouls_won_per90", 0.15),
        ("norm_dispossessed_per90", 0.10),
    ),
    "Box Presence": (
        ("norm_touches_in_opposition_box_per90", 0.40),
        ("norm_aerial_duels_won_per90", 0.15),
    ),
    "Pressing": (
        ("norm_recoveries_per90", 0.35),
        ("norm_defensive_contributions_per90", 0.25),
        ("norm_tackles_per90", 0.20),
        ("norm_interceptions_per90", 0.10),
        ("norm_duels_won_per90", 0.10),
    ),
}


ROLE_AXIS_WEIGHTS: dict[str, tuple[float, ...]] = {
    "Striker": (0.22, 0.17, 0.06, 0.05, 0.05, 0.06, 0.25, 0.14),
    "Attacking Midfielder": (0.08, 0.06, 0.27, 0.18, 0.15, 0.10, 0.06, 0.10),
    "Left Winger": (0.10, 0.10, 0.19, 0.11, 0.20, 0.18, 0.05, 0.07),
    "Right Winger": (0.10, 0.10, 0.19, 0.11, 0.20, 0.18, 0.05, 0.07),
}


ROLE_COMPATIBILITY = {
    ("Striker", "Striker"): 1.00,
    ("Attacking Midfielder", "Attacking Midfielder"): 1.00,
    ("Left Winger", "Left Winger"): 1.00,
    ("Right Winger", "Right Winger"): 1.00,
    ("Striker", "Attacking Midfielder"): 0.55,
    ("Striker", "Left Winger"): 0.60,
    ("Striker", "Right Winger"): 0.60,
    ("Attacking Midfielder", "Left Winger"): 0.80,
    ("Attacking Midfielder", "Right Winger"): 0.80,
    ("Left Winger", "Right Winger"): 0.90,
}


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def role_compatibility(role_a: str, role_b: str) -> float:
    if (role_a, role_b) in ROLE_COMPATIBILITY:
        return ROLE_COMPATIBILITY[(role_a, role_b)]
    return ROLE_COMPATIBILITY.get((role_b, role_a), 0.0)


def make_model(c_value: float, seed: int) -> Pipeline:
    return Pipeline(
        [
            ("scale", StandardScaler()),
            (
                "classifier",
                LogisticRegression(
                    C=c_value,
                    class_weight="balanced",
                    max_iter=3000,
                    random_state=seed,
                    solver="lbfgs",
                ),
            ),
        ]
    )


def pair_matrix(
    examples: pd.DataFrame,
    core_by_id: pd.DataFrame,
    feature_columns: Sequence[str],
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    missing_queries = sorted(set(examples["query_row_id"]) - set(core_by_id.index))
    missing_candidates = sorted(set(examples["candidate_row_id"]) - set(core_by_id.index))
    if missing_queries or missing_candidates:
        raise ValueError(
            f"Pair rows missing from Core23 table: {len(missing_queries)} queries, "
            f"{len(missing_candidates)} candidates"
        )
    query = core_by_id.loc[examples["query_row_id"], feature_columns].to_numpy(dtype=float)
    candidate = core_by_id.loc[examples["candidate_row_id"], feature_columns].to_numpy(dtype=float)
    x_values = np.abs(query - candidate)
    y_values = examples["label"].to_numpy(dtype=int)
    weights = pd.to_numeric(examples["pair_confidence"], errors="coerce").fillna(1.0).to_numpy(float)
    return x_values, y_values, np.clip(weights, 0.05, 1.0)


def rank_metrics(rank: float, pool_size: int) -> dict[str, float]:
    rank = float(rank)
    return {
        "rank": rank,
        "normalized_rank": (rank - 1.0) / max(1, pool_size - 1),
        "reciprocal_rank": 1.0 / rank,
        "recall_at_1": float(rank <= 1),
        "recall_at_5": float(rank <= 5),
        "recall_at_10": float(rank <= 10),
        "ndcg_at_10": (1.0 / math.log2(rank + 1.0)) if rank <= 10 else 0.0,
    }


def expected_random_metrics(pool_size: int) -> dict[str, float]:
    pool_size = max(1, int(pool_size))
    harmonic = sum(1.0 / rank for rank in range(1, pool_size + 1))
    expected_ndcg10 = sum(
        1.0 / math.log2(rank + 1.0) for rank in range(1, min(10, pool_size) + 1)
    ) / pool_size
    return {
        "rank": (pool_size + 1.0) / 2.0,
        "normalized_rank": 0.5 if pool_size > 1 else 0.0,
        "reciprocal_rank": harmonic / pool_size,
        "recall_at_1": 1.0 / pool_size,
        "recall_at_5": min(5, pool_size) / pool_size,
        "recall_at_10": min(10, pool_size) / pool_size,
        "ndcg_at_10": expected_ndcg10,
    }


def average_tie_rank(scores: np.ndarray, relevant_index: int) -> float:
    relevant_score = float(scores[relevant_index])
    tolerance = 1e-12 + abs(relevant_score) * 1e-10
    greater = int(np.sum(scores > relevant_score + tolerance))
    tied_other = int(np.sum(np.abs(scores - relevant_score) <= tolerance)) - 1
    return 1.0 + greater + max(0, tied_other) / 2.0


def axis_profiles(frame: pd.DataFrame) -> np.ndarray:
    axes: list[np.ndarray] = []
    for specs in AXIS_FEATURES.values():
        columns = [feature for feature, _ in specs]
        weights = np.asarray([weight for _, weight in specs], dtype=float)
        weights /= weights.sum()
        adjusted_percentiles = 50.0 + 50.0 * frame[columns].to_numpy(dtype=float)
        axes.append(adjusted_percentiles @ weights)
    return np.column_stack(axes)


def v21_compatible_scores(query: pd.Series, candidates: pd.DataFrame) -> np.ndarray:
    query_frame = pd.DataFrame([query])
    query_axes = axis_profiles(query_frame)[0]
    candidate_axes = axis_profiles(candidates)
    axis_weights = np.asarray(
        ROLE_AXIS_WEIGHTS.get(str(query["role"]), ROLE_AXIS_WEIGHTS["Attacking Midfielder"]),
        dtype=float,
    )
    axis_weights /= axis_weights.sum()
    distance = np.sqrt(np.sum(axis_weights * ((candidate_axes - query_axes) / 100.0) ** 2, axis=1))
    distance_similarity = np.clip(1.0 - distance, 0.0, 1.0)

    query_centered = (query_axes - 50.0) * np.sqrt(axis_weights)
    candidate_centered = (candidate_axes - 50.0) * np.sqrt(axis_weights)
    query_norm = np.linalg.norm(query_centered)
    candidate_norm = np.linalg.norm(candidate_centered, axis=1)
    denominator = query_norm * candidate_norm
    cosine = np.divide(
        candidate_centered @ query_centered,
        denominator,
        out=np.zeros(len(candidates), dtype=float),
        where=denominator > 1e-9,
    )
    shape_similarity = np.where(denominator > 1e-9, np.clip((cosine + 1.0) / 2.0, 0, 1), 0.5)
    raw_similarity = 0.70 * distance_similarity + 0.30 * shape_similarity
    candidate_role = str(candidates.iloc[0]["role"]) if len(candidates) else str(query["role"])
    match = role_compatibility(str(query["role"]), candidate_role)
    raw_similarity *= 0.85 + 0.15 * match

    query_confidence = 0.65 * float(query["minute_reliability"]) + 0.35
    candidate_confidence = 0.65 * candidates["minute_reliability"].to_numpy(dtype=float) + 0.35
    pair_confidence = np.sqrt(np.clip(query_confidence * candidate_confidence, 0.0, 1.0))
    return pair_confidence * raw_similarity + (1.0 - pair_confidence) * 0.50


def evaluate_retrieval(
    core: pd.DataFrame,
    queries: pd.DataFrame,
    method_name: str,
    feature_columns: Sequence[str],
    model: Pipeline | None = None,
) -> pd.DataFrame:
    core_by_id = core.set_index("row_id", drop=False)
    rows: list[dict[str, object]] = []
    for query_record in queries.to_dict("records"):
        query_row_id = str(query_record["anchor_row_id"])
        relevant_row_id = str(query_record["positive_row_id"])
        query = core_by_id.loc[query_row_id]
        candidates = core.loc[
            core["start_year"].eq(int(query_record["target_year"]))
            & core["role"].eq(str(query_record["target_role"]))
        ].sort_values("row_id", kind="mergesort")
        candidate_ids = candidates["row_id"].astype(str).tolist()
        if relevant_row_id not in candidate_ids:
            raise ValueError(f"Relevant row missing from candidate pool: {relevant_row_id}")
        relevant_index = candidate_ids.index(relevant_row_id)

        if method_name == MODEL_NAME:
            if model is None:
                raise ValueError("Learned method requires a fitted model")
            query_values = query[list(feature_columns)].to_numpy(dtype=float)
            differences = np.abs(candidates[list(feature_columns)].to_numpy(dtype=float) - query_values)
            scores = model.predict_proba(differences)[:, 1]
            rank = average_tie_rank(scores, relevant_index)
            metrics = rank_metrics(rank, len(candidates))
            relevant_score = float(scores[relevant_index])
        elif method_name == BASELINE_NAME:
            scores = v21_compatible_scores(query, candidates)
            rank = average_tie_rank(scores, relevant_index)
            metrics = rank_metrics(rank, len(candidates))
            relevant_score = float(scores[relevant_index])
        elif method_name == UNWEIGHTED_NAME:
            query_values = query[list(feature_columns)].to_numpy(dtype=float)
            differences = np.abs(candidates[list(feature_columns)].to_numpy(dtype=float) - query_values)
            scores = -differences.mean(axis=1)
            rank = average_tie_rank(scores, relevant_index)
            metrics = rank_metrics(rank, len(candidates))
            relevant_score = float(scores[relevant_index])
        elif method_name == RANDOM_NAME:
            metrics = expected_random_metrics(len(candidates))
            relevant_score = 1.0 / len(candidates)
        else:
            raise ValueError(f"Unknown retrieval method: {method_name}")

        rows.append(
            {
                "method": method_name,
                "pair_id": query_record["pair_id"],
                "fotmob_player_id": query_record["fotmob_player_id"],
                "player_name": query_record["player_name"],
                "query_row_id": query_row_id,
                "relevant_row_id": relevant_row_id,
                "anchor_year": int(query_record["anchor_year"]),
                "target_year": int(query_record["target_year"]),
                "anchor_role": query_record["anchor_role"],
                "target_role": query_record["target_role"],
                "cross_league": query_record["cross_league"],
                "player_partition": query_record["player_partition"],
                "player_seen_in_early_trainval": query_record["player_seen_in_early_trainval"],
                "pool_size": len(candidates),
                "relevant_score": relevant_score,
                **metrics,
            }
        )
    return pd.DataFrame(rows)


def aggregate_metrics(per_query: pd.DataFrame, evaluation: str) -> pd.DataFrame:
    metric_map = {
        "recall_at_1": "Recall@1",
        "recall_at_5": "Recall@5",
        "recall_at_10": "Recall@10",
        "reciprocal_rank": "MRR",
        "ndcg_at_10": "NDCG@10",
        "normalized_rank": "Mean normalized rank",
    }
    rows: list[dict[str, object]] = []
    for method, group in per_query.groupby("method", sort=False):
        for column, label in metric_map.items():
            rows.append(
                {
                    "evaluation": evaluation,
                    "method": method,
                    "metric": label,
                    "value": float(group[column].mean()),
                    "queries": len(group),
                    "median_rank": float(group["rank"].median()),
                    "mean_pool_size": float(group["pool_size"].mean()),
                }
            )
    return pd.DataFrame(rows)


def paired_bootstrap(
    per_query: pd.DataFrame,
    evaluation: str,
    baseline_method: str,
    iterations: int,
    seed: int,
) -> pd.DataFrame:
    learned = per_query.loc[per_query["method"].eq(MODEL_NAME)].set_index("pair_id")
    baseline = per_query.loc[per_query["method"].eq(baseline_method)].set_index("pair_id")
    common = learned.index.intersection(baseline.index)
    rng = np.random.default_rng(seed)
    rows: list[dict[str, object]] = []
    for column, metric_name in (
        ("reciprocal_rank", "MRR"),
        ("recall_at_10", "Recall@10"),
        ("ndcg_at_10", "NDCG@10"),
    ):
        differences = (
            learned.loc[common, column].to_numpy(dtype=float)
            - baseline.loc[common, column].to_numpy(dtype=float)
        )
        if len(differences) == 0:
            continue
        samples = rng.choice(differences, size=(iterations, len(differences)), replace=True).mean(axis=1)
        rows.append(
            {
                "evaluation": evaluation,
                "baseline": baseline_method,
                "metric": metric_name,
                "learned_minus_baseline": float(differences.mean()),
                "ci95_low": float(np.percentile(samples, 2.5)),
                "ci95_high": float(np.percentile(samples, 97.5)),
                "bootstrap_probability_above_zero": float(np.mean(samples > 0)),
                "queries": len(differences),
                "iterations": iterations,
            }
        )
    return pd.DataFrame(rows)


def train_with_validation_selection(
    core: pd.DataFrame,
    train_examples: pd.DataFrame,
    validation_examples: pd.DataFrame,
    validation_queries: pd.DataFrame,
    feature_columns: Sequence[str],
    c_values: Sequence[float],
    seed: int,
) -> tuple[Pipeline, float, pd.DataFrame]:
    core_by_id = core.set_index("row_id", drop=False)
    x_train, y_train, train_weight = pair_matrix(train_examples, core_by_id, feature_columns)
    x_validation, y_validation, _ = pair_matrix(validation_examples, core_by_id, feature_columns)
    rows: list[dict[str, object]] = []
    fitted: dict[float, Pipeline] = {}
    for c_value in c_values:
        model = make_model(c_value, seed)
        model.fit(x_train, y_train, classifier__sample_weight=train_weight)
        fitted[float(c_value)] = model
        probability = model.predict_proba(x_validation)[:, 1]
        validation_retrieval = evaluate_retrieval(
            core, validation_queries, MODEL_NAME, feature_columns, model
        )
        rows.append(
            {
                "C": float(c_value),
                "validation_pair_roc_auc": float(roc_auc_score(y_validation, probability)),
                "validation_pair_log_loss": float(log_loss(y_validation, probability)),
                "validation_retrieval_mrr": float(validation_retrieval["reciprocal_rank"].mean()),
                "validation_retrieval_recall_at_5": float(validation_retrieval["recall_at_5"].mean()),
                "validation_retrieval_recall_at_10": float(validation_retrieval["recall_at_10"].mean()),
                "validation_retrieval_ndcg_at_10": float(validation_retrieval["ndcg_at_10"].mean()),
                "validation_queries": len(validation_retrieval),
            }
        )
    selection = pd.DataFrame(rows).sort_values(
        ["validation_retrieval_mrr", "validation_retrieval_ndcg_at_10", "validation_pair_roc_auc"],
        ascending=False,
        kind="mergesort",
    )
    selected_c = float(selection.iloc[0]["C"])

    combined_examples = pd.concat([train_examples, validation_examples], ignore_index=True)
    x_combined, y_combined, combined_weight = pair_matrix(combined_examples, core_by_id, feature_columns)
    final_model = make_model(selected_c, seed)
    final_model.fit(x_combined, y_combined, classifier__sample_weight=combined_weight)
    selection["selected"] = selection["C"].eq(selected_c)
    return final_model, selected_c, selection


def learned_feature_weights(model: Pipeline, feature_columns: Sequence[str]) -> pd.DataFrame:
    classifier = model.named_steps["classifier"]
    scaler = model.named_steps["scale"]
    standardized_coefficient = classifier.coef_[0]
    raw_scale_coefficient = standardized_coefficient / np.where(scaler.scale_ == 0, 1.0, scaler.scale_)
    similarity_importance = np.maximum(0.0, -standardized_coefficient)
    importance_sum = similarity_importance.sum()
    normalized_importance = (
        similarity_importance / importance_sum * 100.0 if importance_sum > 0 else similarity_importance
    )
    rows = []
    for feature, coef_std, coef_raw, importance in zip(
        feature_columns, standardized_coefficient, raw_scale_coefficient, normalized_importance
    ):
        rows.append(
            {
                "feature": feature.removeprefix("norm_"),
                "model_column": feature,
                "standardized_coefficient": float(coef_std),
                "raw_scale_coefficient": float(coef_raw),
                "similarity_importance_pct": float(importance),
                "direction_consistent": bool(coef_std <= 0),
            }
        )
    return pd.DataFrame(rows).sort_values("similarity_importance_pct", ascending=False)


def plot_metric_comparison(metrics: pd.DataFrame, output_path: Path) -> None:
    selected = metrics.loc[
        metrics["metric"].isin(["Recall@5", "Recall@10", "MRR", "NDCG@10"])
    ].copy()
    metric_order = ["Recall@5", "Recall@10", "MRR", "NDCG@10"]
    method_order = [MODEL_NAME, UNWEIGHTED_NAME, BASELINE_NAME, RANDOM_NAME]
    colors = ["#2563eb", "#14b8a6", "#f97316", "#94a3b8"]
    figure, axes = plt.subplots(1, 2, figsize=(15, 5.5), sharey=True)
    for axis, evaluation in zip(axes, ["Temporal 2024→2025", "Strict unseen-player temporal"]):
        subset = selected.loc[selected["evaluation"].eq(evaluation)]
        positions = np.arange(len(metric_order))
        width = 0.20
        for method_index, (method, color) in enumerate(zip(method_order, colors)):
            values = [
                float(
                    subset.loc[
                        subset["method"].eq(method) & subset["metric"].eq(metric), "value"
                    ].iloc[0]
                )
                for metric in metric_order
            ]
            axis.bar(positions + (method_index - 1.5) * width, values, width, label=method, color=color)
        axis.set_title(evaluation, fontweight="bold")
        axis.set_xticks(positions, metric_order)
        axis.set_ylim(0, max(0.35, float(subset["value"].max()) * 1.2))
        axis.grid(axis="y", alpha=0.25)
    axes[0].set_ylabel("Score (higher is better)")
    handles, labels = axes[0].get_legend_handles_labels()
    figure.legend(handles, labels, loc="lower center", ncol=2, frameon=False)
    figure.suptitle("Learned Similarity vs retrieval baselines", fontsize=15, fontweight="bold")
    figure.tight_layout(rect=(0, 0.1, 1, 0.95))
    figure.savefig(output_path, dpi=180, bbox_inches="tight")
    plt.close(figure)


def plot_rank_cdf(per_query: pd.DataFrame, output_path: Path) -> None:
    figure, axes = plt.subplots(1, 2, figsize=(14, 5.5), sharey=True)
    colors = {MODEL_NAME: "#2563eb", UNWEIGHTED_NAME: "#14b8a6", BASELINE_NAME: "#f97316"}
    for axis, evaluation in zip(axes, ["Temporal 2024→2025", "Strict unseen-player temporal"]):
        subset = per_query.loc[
            per_query["evaluation"].eq(evaluation) & ~per_query["method"].eq(RANDOM_NAME)
        ]
        for method in (MODEL_NAME, UNWEIGHTED_NAME, BASELINE_NAME):
            ranks = np.sort(subset.loc[subset["method"].eq(method), "rank"].to_numpy(dtype=float))
            y_values = np.arange(1, len(ranks) + 1) / len(ranks)
            axis.step(ranks, y_values, where="post", label=method, color=colors[method], linewidth=2)
        axis.set_xscale("log")
        axis.set_xlabel("Rank of the observed next-season player (log scale)")
        axis.set_title(evaluation, fontweight="bold")
        axis.grid(alpha=0.25)
    axes[0].set_ylabel("Cumulative share of queries")
    axes[0].legend(frameon=False)
    figure.suptitle("Retrieval-rank distribution", fontsize=15, fontweight="bold")
    figure.tight_layout(rect=(0, 0, 1, 0.94))
    figure.savefig(output_path, dpi=180, bbox_inches="tight")
    plt.close(figure)


def plot_feature_weights(weights: pd.DataFrame, output_path: Path) -> None:
    top = weights.head(15).sort_values("similarity_importance_pct")
    figure, axis = plt.subplots(figsize=(10, 7))
    axis.barh(top["feature"], top["similarity_importance_pct"], color="#2563eb")
    axis.set_xlabel("Learned similarity importance (%)")
    axis.set_title("Top learned Core23 distance weights", fontsize=14, fontweight="bold")
    axis.grid(axis="x", alpha=0.25)
    figure.tight_layout()
    figure.savefig(output_path, dpi=180, bbox_inches="tight")
    plt.close(figure)


def metric_value(metrics: pd.DataFrame, evaluation: str, method: str, metric: str) -> float:
    return float(
        metrics.loc[
            metrics["evaluation"].eq(evaluation)
            & metrics["method"].eq(method)
            & metrics["metric"].eq(metric),
            "value",
        ].iloc[0]
    )


def write_research_report(
    output_path: Path,
    metrics: pd.DataFrame,
    bootstrap: pd.DataFrame,
    selected_c: float,
    gate_passed: bool,
    direction_violations: int,
) -> None:
    def pct(evaluation: str, method: str, metric: str) -> str:
        return f"{metric_value(metrics, evaluation, method, metric) * 100:.2f}%"

    temporal = "Temporal 2024→2025"
    strict = "Strict unseen-player temporal"
    strict_mrr_ci = bootstrap.loc[
        bootstrap["evaluation"].eq(strict)
        & bootstrap["baseline"].eq(UNWEIGHTED_NAME)
        & bootstrap["metric"].eq("MRR")
    ].iloc[0]
    decision = (
        "ผ่าน offline robustness gate และเป็น V3 candidate แต่ยังไม่อนุมัติให้แทน production V2.1"
        if gate_passed
        else "ยังไม่ผ่าน robustness gate จึงต้องคงชื่อ Learned Similarity (Experimental)"
    )
    text = f"""# Learned Similarity: Temporal Benchmark

## สรุปผล

{decision}

โมเดลเป็น logistic pair classifier ที่เรียนรู้จากค่าสัมบูรณ์ของความต่าง Core23 ระหว่างผู้เล่นสองฤดูกาล เลือกค่า `C={selected_c:g}` จาก player-disjoint validation เท่านั้น แล้ว refit ด้วยข้อมูลก่อนปีทดสอบ โมเดลไม่รับ player ID, ชื่อทีม, ชื่อลีก, ราคา หรือฤดูกาลเป็น feature

| ชุดทดสอบ | วิธี | Recall@5 | Recall@10 | MRR | NDCG@10 |
|---|---|---:|---:|---:|---:|
| Temporal 2024→2025 | Learned | {pct(temporal, MODEL_NAME, 'Recall@5')} | {pct(temporal, MODEL_NAME, 'Recall@10')} | {pct(temporal, MODEL_NAME, 'MRR')} | {pct(temporal, MODEL_NAME, 'NDCG@10')} |
| Temporal 2024→2025 | Unweighted Core23 | {pct(temporal, UNWEIGHTED_NAME, 'Recall@5')} | {pct(temporal, UNWEIGHTED_NAME, 'Recall@10')} | {pct(temporal, UNWEIGHTED_NAME, 'MRR')} | {pct(temporal, UNWEIGHTED_NAME, 'NDCG@10')} |
| Temporal 2024→2025 | V2.1 Core23 | {pct(temporal, BASELINE_NAME, 'Recall@5')} | {pct(temporal, BASELINE_NAME, 'Recall@10')} | {pct(temporal, BASELINE_NAME, 'MRR')} | {pct(temporal, BASELINE_NAME, 'NDCG@10')} |
| Strict unseen player | Learned | {pct(strict, MODEL_NAME, 'Recall@5')} | {pct(strict, MODEL_NAME, 'Recall@10')} | {pct(strict, MODEL_NAME, 'MRR')} | {pct(strict, MODEL_NAME, 'NDCG@10')} |
| Strict unseen player | Unweighted Core23 | {pct(strict, UNWEIGHTED_NAME, 'Recall@5')} | {pct(strict, UNWEIGHTED_NAME, 'Recall@10')} | {pct(strict, UNWEIGHTED_NAME, 'MRR')} | {pct(strict, UNWEIGHTED_NAME, 'NDCG@10')} |
| Strict unseen player | V2.1 Core23 | {pct(strict, BASELINE_NAME, 'Recall@5')} | {pct(strict, BASELINE_NAME, 'Recall@10')} | {pct(strict, BASELINE_NAME, 'MRR')} | {pct(strict, BASELINE_NAME, 'NDCG@10')} |

Strict-test MRR difference (Learned − Unweighted Core23) = {strict_mrr_ci['learned_minus_baseline']:.4f}, paired bootstrap 95% CI [{strict_mrr_ci['ci95_low']:.4f}, {strict_mrr_ci['ci95_high']:.4f}].

## เกณฑ์ตัดสิน V3

กำหนดล่วงหน้าว่า Learned ต้องมี MRR และ NDCG@10 สูงกว่าทั้ง V2.1 และ Unweighted Core23 ใน temporal test และ strict unseen-player test และ lower bound ของ paired-bootstrap 95% CI สำหรับ MRR ต้องมากกว่า 0 เมื่อเทียบกับ baseline ทั้งสองตัวในทั้งสองชุด หากไม่ครบทุกข้อจะไม่อ้างว่า V3 ดีกว่า baseline

## ข้อจำกัด

- Positive label หมายถึงผู้เล่นคนเดิมในฤดูกาลถัดไป ไม่ใช่คะแนนความคล้ายจาก scout
- Negative เป็น role-matched proxy ไม่ใช่ expert-labelled “ไม่คล้าย”
- V2.1 benchmark นี้ใช้เฉพาะ feature ที่มีใน Core23 จึงเรียกว่า Core23-compatible ไม่ใช่การจำลอง production payload ทุกคอลัมน์แบบสมบูรณ์
- มี coefficient ที่ทิศทางไม่สอดคล้องกับ distance intuition {direction_violations} จาก 23 ตัว ดูรายละเอียดใน `learned_feature_weights.csv`
- ผล strict unseen-player มีขนาดตัวอย่างเล็กกว่า temporal test จึงต้องรายงาน confidence interval ทุกครั้ง

## การใช้งาน

แม้ offline gate ผ่าน ให้ใช้ Similarity V2.1 เป็นค่าเริ่มต้นบนเว็บก่อน และแสดง Learned Similarity เป็นโหมด Experimental/Shadow จนกว่าจะยืนยัน live feature parity, ทดสอบกับ current-player pool และมี human relevance review เพิ่มเติม
"""
    output_path.write_text(text, encoding="utf-8")


def run(args: argparse.Namespace) -> dict[str, object]:
    data_dir = Path(args.data_dir).resolve()
    output_dir = Path(args.out_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "core": data_dir / "player_seasons_core23.csv",
        "pairs": data_dir / "positive_pairs_all.csv",
        "train": data_dir / "pair_examples_train.csv",
        "validation": data_dir / "pair_examples_validation.csv",
        "temporal": data_dir / "retrieval_queries_temporal_test.csv",
        "strict": data_dir / "retrieval_queries_temporal_strict_test.csv",
        "manifest": data_dir / "feature_manifest.csv",
    }
    missing = [str(path) for path in paths.values() if not path.exists()]
    if missing:
        raise FileNotFoundError("Missing dataset files: " + ", ".join(missing))

    core = pd.read_csv(paths["core"], low_memory=False)
    pairs = pd.read_csv(paths["pairs"], low_memory=False)
    train_examples = pd.read_csv(paths["train"], low_memory=False)
    validation_examples = pd.read_csv(paths["validation"], low_memory=False)
    temporal_queries = pd.read_csv(paths["temporal"], low_memory=False)
    strict_queries = pd.read_csv(paths["strict"], low_memory=False)
    manifest = pd.read_csv(paths["manifest"])
    feature_columns = manifest.loc[manifest["primary_model"].astype(str).str.lower().eq("true"), "model_column"].tolist()
    if len(feature_columns) != 23:
        raise ValueError(f"Expected 23 primary features, found {len(feature_columns)}")
    if core[feature_columns].isna().any().any():
        raise ValueError("Core23 contains missing model features")

    validation_queries = pairs.loc[pairs["split"].eq("validation")].copy()
    final_model, selected_c, model_selection = train_with_validation_selection(
        core,
        train_examples,
        validation_examples,
        validation_queries,
        feature_columns,
        args.c_values,
        args.seed,
    )

    per_query_frames: list[pd.DataFrame] = []
    metric_frames: list[pd.DataFrame] = []
    for evaluation, queries in (
        ("Temporal 2024→2025", temporal_queries),
        ("Strict unseen-player temporal", strict_queries),
    ):
        evaluation_frames = [
            evaluate_retrieval(core, queries, MODEL_NAME, feature_columns, final_model),
            evaluate_retrieval(core, queries, UNWEIGHTED_NAME, feature_columns),
            evaluate_retrieval(core, queries, BASELINE_NAME, feature_columns),
            evaluate_retrieval(core, queries, RANDOM_NAME, feature_columns),
        ]
        combined = pd.concat(evaluation_frames, ignore_index=True)
        combined.insert(0, "evaluation", evaluation)
        per_query_frames.append(combined)
        metric_frames.append(aggregate_metrics(combined, evaluation))

    per_query = pd.concat(per_query_frames, ignore_index=True)
    metrics = pd.concat(metric_frames, ignore_index=True)
    bootstrap = pd.concat(
        [
            paired_bootstrap(
                per_query.loc[per_query["evaluation"].eq(evaluation)],
                evaluation,
                baseline,
                args.bootstrap_iterations,
                args.seed + evaluation_index * 10 + baseline_index,
            )
            for evaluation_index, evaluation in enumerate(
                ("Temporal 2024→2025", "Strict unseen-player temporal")
            )
            for baseline_index, baseline in enumerate((BASELINE_NAME, UNWEIGHTED_NAME))
        ],
        ignore_index=True,
    )
    weights = learned_feature_weights(final_model, feature_columns)
    direction_violations = int((~weights["direction_consistent"]).sum())

    required_evaluations = ("Temporal 2024→2025", "Strict unseen-player temporal")
    baseline_methods = (BASELINE_NAME, UNWEIGHTED_NAME)
    point_estimate_gate = all(
        metric_value(metrics, evaluation, MODEL_NAME, metric)
        > metric_value(metrics, evaluation, baseline, metric)
        for evaluation in required_evaluations
        for baseline in baseline_methods
        for metric in ("MRR", "NDCG@10")
    )
    mrr_ci_gate = all(
        float(
            bootstrap.loc[
                bootstrap["evaluation"].eq(evaluation)
                & bootstrap["baseline"].eq(baseline)
                & bootstrap["metric"].eq("MRR"),
                "ci95_low",
            ].iloc[0]
        )
        > 0
        for evaluation in required_evaluations
        for baseline in baseline_methods
    )
    gate_passed = bool(point_estimate_gate and mrr_ci_gate)

    model_selection.to_csv(output_dir / "model_selection.csv", index=False, encoding="utf-8-sig")
    metrics.to_csv(output_dir / "retrieval_metrics.csv", index=False, encoding="utf-8-sig")
    per_query.to_csv(output_dir / "retrieval_query_results.csv", index=False, encoding="utf-8-sig")
    bootstrap.to_csv(output_dir / "paired_bootstrap.csv", index=False, encoding="utf-8-sig")
    weights.to_csv(output_dir / "learned_feature_weights.csv", index=False, encoding="utf-8-sig")

    model_artifact = {
        "schema_version": "learned-similarity-experimental-v1",
        "model": final_model,
        "feature_columns": feature_columns,
        "pair_transform": "absolute_difference",
        "selected_C": selected_c,
        "seed": args.seed,
        "training_examples": len(train_examples) + len(validation_examples),
        "core23_sha256": file_sha256(paths["core"]),
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "offline_gate_passed": gate_passed,
        "production_approved": False,
    }
    joblib.dump(model_artifact, output_dir / "model_learned_similarity_experimental.joblib")

    plot_metric_comparison(metrics, output_dir / "retrieval_metrics_temporal.png")
    plot_rank_cdf(per_query, output_dir / "rank_distribution.png")
    plot_feature_weights(weights, output_dir / "learned_feature_weights.png")
    write_research_report(
        output_dir / "RESEARCH_REPORT.md",
        metrics,
        bootstrap,
        selected_c,
        gate_passed,
        direction_violations,
    )

    summary = {
        "schema_version": "learned-similarity-benchmark-v1",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "selected_C": selected_c,
        "features": len(feature_columns),
        "train_examples": len(train_examples),
        "validation_examples": len(validation_examples),
        "temporal_queries": len(temporal_queries),
        "strict_unseen_queries": len(strict_queries),
        "v3_robustness_gate_passed": gate_passed,
        "point_estimate_gate_passed": point_estimate_gate,
        "mrr_confidence_interval_gate_passed": mrr_ci_gate,
        "recommended_web_default": "similarity-v2.1",
        "recommended_experimental_mode": "learned-v3-candidate" if gate_passed else "learned-experimental",
        "learned_method_status": "V3 candidate" if gate_passed else "Experimental",
        "core23_sha256": file_sha256(paths["core"]),
        "pair_examples_train_sha256": file_sha256(paths["train"]),
        "pair_examples_validation_sha256": file_sha256(paths["validation"]),
    }
    (output_dir / "benchmark_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return summary


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR))
    parser.add_argument("--out-dir", default=str(DEFAULT_OUTPUT_DIR))
    parser.add_argument("--c-values", type=float, nargs="+", default=[0.01, 0.1, 1.0, 10.0])
    parser.add_argument("--bootstrap-iterations", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)
    if not args.c_values or any(value <= 0 for value in args.c_values):
        parser.error("--c-values must contain positive numbers")
    if args.bootstrap_iterations < 100:
        parser.error("--bootstrap-iterations must be at least 100")
    return args


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    summary = run(args)
    print(f"Saved benchmark to: {Path(args.out_dir).resolve()}")
    print(f"Selected C: {summary['selected_C']}")
    print(f"Temporal queries: {summary['temporal_queries']}")
    print(f"Strict unseen-player queries: {summary['strict_unseen_queries']}")
    print(f"V3 robustness gate passed: {summary['v3_robustness_gate_passed']}")
    print(f"Recommended web default: {summary['recommended_web_default']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
