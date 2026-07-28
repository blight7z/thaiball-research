"""Historical validation and ablation study for Tactical Requirement Fit.

The scorer is not fitted to the outcome labels.  This script asks a narrower
research question: does the fixed, interpretable team-aware index rank later
playing-time outcomes better than player quality alone?

Only pre-transfer player statistics and the destination team's *previous
completed season* are used for scoring.  Outcomes are destination-validated
season shares produced by ``build_season_share_labels.py``.
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path
from typing import Any, Iterable

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import pearsonr, rankdata, spearmanr


CLEAN_DIR = Path(__file__).resolve().parent
CODE_ROOT = CLEAN_DIR.parent
if str(CLEAN_DIR) not in sys.path:
    sys.path.insert(0, str(CLEAN_DIR))
if str(CODE_ROOT) not in sys.path:
    sys.path.insert(0, str(CODE_ROOT))

from api.ml.attacker_profiles import compute_attacker_team_fit, primary_attacker_role  # noqa: E402
from build_datasets import discover_team_files, load_team_data, match_team_features  # noqa: E402
from pipeline_common import canonical_league, previous_season, write_json  # noqa: E402


DEFAULT_LABELS = (
    CLEAN_DIR
    / "output_multileague"
    / "season_share"
    / "dataset"
    / "labeled_transfer_events.csv"
)
DEFAULT_OUTPUT = CLEAN_DIR / "output_multileague" / "compatibility_validation"

TARGETS: dict[str, str] = {
    "appearance_share": "label_season_appearance_share",
    "minutes_share": "label_season_minutes_share",
    "starts_share": "label_season_starts_share",
    "goal_contributions_per90": "label_goal_contributions_per90_strict",
}
SCORE_VARIANTS: dict[str, str] = {
    "tactical_requirement_fit": "score_tactical_requirement_fit",
    "quality_only": "score_quality_only",
    "role_style_only": "score_role_style_only",
    "team_need_only": "score_team_need_only",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--labels", type=Path, default=DEFAULT_LABELS)
    parser.add_argument("--team-input", nargs="+", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--holdout-season", default="2025-2026")
    parser.add_argument("--bootstrap", type=int, default=500)
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


def _finite(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _record_value(row: pd.Series | dict[str, Any], key: str) -> Any:
    return row.get(key) if hasattr(row, "get") else None


def player_record(row: pd.Series) -> dict[str, Any]:
    """Convert one clean transfer row to the live V3 player contract."""
    record = {
        key: value
        for key, value in row.items()
        if key.startswith("before_")
    }
    record.update(
        {
            "id": str(row.get("transfer_event_id") or ""),
            "name": row.get("input_player_name"),
            "position": row.get("position_code") or row.get("input_position"),
            "all_positions": row.get("input_position"),
            "age_at_transfer": row.get("input_age_at_transfer"),
            "age": row.get("input_age_at_transfer"),
        }
    )
    return record


def team_record(row: pd.Series | dict[str, Any]) -> dict[str, Any]:
    """Convert per-match research team features to the live V3 team contract."""
    matches = _finite(_record_value(row, "matches_played")) or 1.0

    def per_match(name: str) -> float | None:
        direct = _finite(_record_value(row, f"team_{name}_per_match"))
        if direct is not None:
            return direct
        raw = _finite(_record_value(row, name))
        return raw / matches if raw is not None and matches > 0 else None

    def total_from_per_match(name: str) -> float | None:
        direct = _finite(_record_value(row, name))
        if direct is not None:
            return direct
        pm = _finite(_record_value(row, f"team_{name}_per_match"))
        return pm * matches if pm is not None else None

    league = (
        _record_value(row, "team_league_key")
        or canonical_league(_record_value(row, "input_new_league"))
    )
    season = (
        _record_value(row, "season")
        or _record_value(row, "team_source_season")
        or previous_season(str(_record_value(row, "input_season") or ""))
    )
    return {
        "id": str(_record_value(row, "team_record_id") or _record_value(row, "input_new_team") or ""),
        "name": _record_value(row, "team_name") or _record_value(row, "matched_team_name") or _record_value(row, "input_new_team"),
        "league": league,
        "season": season,
        "matches_played": matches,
        "average_possession": _finite(_record_value(row, "team_average_possession"))
        or _finite(_record_value(row, "average_possession")),
        "accurate_passes_per_match": per_match("accurate_passes"),
        "accurate_long_balls_per_match": per_match("accurate_long_balls"),
        "accurate_crosses_per_match": per_match("accurate_crosses"),
        "shots_on_target_per_match": per_match("shots_on_target"),
        "goals_per_match": per_match("goals"),
        "tackles_per_match": per_match("tackles"),
        "interceptions_per_match": per_match("interceptions"),
        "corners": total_from_per_match("corners"),
        "big_chances": total_from_per_match("big_chances"),
        "big_chances_missed": total_from_per_match("big_chances_missed"),
        "expected_goals": total_from_per_match("expected_goals"),
        "touches_in_opposition_box": total_from_per_match("touches_in_opposition_box"),
    }


def _team_cohorts(raw_teams: pd.DataFrame) -> dict[tuple[str, str], list[dict[str, Any]]]:
    cohorts: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for _, row in raw_teams.iterrows():
        record = team_record(row)
        key = (str(record["league"]), str(record["season"]))
        cohorts.setdefault(key, []).append(record)
    return cohorts


def build_event_scores(labels: pd.DataFrame, raw_teams: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
    matched, match_audit = match_team_features(
        labels,
        raw_teams,
        season_policy="previous",
        fuzzy_threshold=0.86,
        fuzzy_margin=0.08,
    )
    matched["destination_league_key"] = matched["input_new_league"].map(canonical_league)
    matched["strict_destination_valid"] = matched["strict_destination_valid"].fillna(False).astype(bool)

    player_pool_by_season = {
        str(season): [player_record(row) for _, row in group.iterrows()]
        for season, group in labels.groupby("input_season", sort=False)
    }
    team_cohorts = _team_cohorts(raw_teams)

    eligible = matched[
        matched["strict_destination_valid"]
        & matched["team_matched"].fillna(False).astype(bool)
    ].copy()
    rows: list[dict[str, Any]] = []
    failures: list[dict[str, str]] = []

    for _, row in eligible.iterrows():
        player = player_record(row)
        role = primary_attacker_role(player)
        if role is None:
            failures.append({"transfer_event_id": player["id"], "reason": "unsupported_attacking_role"})
            continue

        team = team_record(row)
        cohort_key = (str(team["league"]), str(team["season"]))
        teams = team_cohorts.get(cohort_key, [])
        players = player_pool_by_season.get(str(row.get("input_season")), [])
        if len(players) < 8 or len(teams) < 6:
            failures.append({
                "transfer_event_id": player["id"],
                "reason": f"small_cohort(players={len(players)},teams={len(teams)})",
            })
            continue

        try:
            fit = compute_attacker_team_fit(player, team, players, teams)
        except Exception as exc:  # keep a research audit rather than silently dropping rows
            failures.append({"transfer_event_id": player["id"], "reason": f"score_error:{exc}"})
            continue

        components = fit["components"]
        rows.append(
            {
                "transfer_event_id": player["id"],
                "group_player_id": row.get("group_player_id"),
                "player_name": row.get("input_player_name"),
                "position": row.get("position_code") or row.get("input_position"),
                "role": role,
                "destination_team": row.get("input_new_team"),
                "destination_league": row.get("input_new_league"),
                "destination_league_key": row.get("destination_league_key"),
                "transfer_season": row.get("input_season"),
                "team_source_season": row.get("team_source_season"),
                "before_minutes": row.get("before_minutes"),
                "score_tactical_requirement_fit": components["tactical_fit"],
                "score_quality_only": components["quality_score"],
                "score_role_style_only": components["style_fit"],
                "score_team_need_only": components["team_need_fit"],
                "player_data_confidence": fit["player_profile"]["data_confidence"],
                "team_data_confidence": fit["team_profile"]["data_confidence"],
                "combined_data_confidence": components["data_confidence"],
                **{column: row.get(column) for column in TARGETS.values()},
            }
        )

    audit = {
        "input_rows": int(len(labels)),
        "strict_destination_valid_rows": int(labels["strict_destination_valid"].fillna(False).astype(bool).sum()),
        "previous_season_team_matched_rows": int(matched["team_matched"].fillna(False).astype(bool).sum()),
        "strict_and_team_matched_rows": int(len(eligible)),
        "scored_rows": int(len(rows)),
        "failed_rows": int(len(failures)),
        "failures": failures,
        "team_match_methods": match_audit["team_match_method"].value_counts(dropna=False).to_dict(),
    }
    return pd.DataFrame(rows), audit


def _safe_corr(x: pd.Series, y: pd.Series, method: str) -> tuple[float, float]:
    valid = pd.DataFrame({"x": x, "y": y}).replace([np.inf, -np.inf], np.nan).dropna()
    if len(valid) < 8 or valid["x"].nunique() < 2 or valid["y"].nunique() < 2:
        return np.nan, np.nan
    result = spearmanr(valid["x"], valid["y"]) if method == "spearman" else pearsonr(valid["x"], valid["y"])
    return float(result.statistic), float(result.pvalue)


def _quartile_lift(x: pd.Series, y: pd.Series) -> tuple[float, float, float]:
    valid = pd.DataFrame({"x": x, "y": y}).dropna()
    if len(valid) < 12 or valid["x"].nunique() < 4:
        return np.nan, np.nan, np.nan
    low, high = valid["x"].quantile([0.25, 0.75])
    bottom = float(valid.loc[valid["x"] <= low, "y"].mean())
    top = float(valid.loc[valid["x"] >= high, "y"].mean())
    return top, bottom, top - bottom


def _group_bootstrap_ci(
    frame: pd.DataFrame,
    score_column: str,
    target_column: str,
    *,
    baseline_column: str = "score_quality_only",
    repeats: int,
    seed: int,
) -> tuple[float, float, float, float]:
    selected_columns = list(dict.fromkeys(["group_player_id", score_column, baseline_column, target_column]))
    valid = frame[selected_columns].dropna()
    groups = valid["group_player_id"].astype(str).unique()
    if len(groups) < 8 or repeats <= 0:
        return np.nan, np.nan, np.nan, np.nan
    group_values = valid["group_player_id"].astype(str).to_numpy()
    group_indices = [np.flatnonzero(group_values == group) for group in groups]
    score_array = valid[score_column].to_numpy(dtype=float)
    baseline_array = valid[baseline_column].to_numpy(dtype=float)
    target_array = valid[target_column].to_numpy(dtype=float)

    def fast_spearman(left: np.ndarray, right: np.ndarray) -> float:
        if len(left) < 8 or np.unique(left).size < 2 or np.unique(right).size < 2:
            return np.nan
        left_rank = rankdata(left, method="average")
        right_rank = rankdata(right, method="average")
        return float(np.corrcoef(left_rank, right_rank)[0, 1])

    rng = np.random.default_rng(seed)
    score_values: list[float] = []
    delta_values: list[float] = []
    for _ in range(repeats):
        selected = rng.integers(0, len(groups), size=len(groups))
        sample_indices = np.concatenate([group_indices[index] for index in selected])
        score_corr = fast_spearman(score_array[sample_indices], target_array[sample_indices])
        base_corr = score_corr
        if baseline_column != score_column:
            base_corr = fast_spearman(baseline_array[sample_indices], target_array[sample_indices])
        if math.isfinite(score_corr):
            score_values.append(score_corr)
        if math.isfinite(score_corr) and math.isfinite(base_corr):
            delta_values.append(score_corr - base_corr)
    if not score_values:
        return np.nan, np.nan, np.nan, np.nan
    score_low, score_high = np.quantile(score_values, [0.025, 0.975])
    if delta_values:
        delta_low, delta_high = np.quantile(delta_values, [0.025, 0.975])
    else:
        delta_low = delta_high = np.nan
    return float(score_low), float(score_high), float(delta_low), float(delta_high)


def evaluate_scores(
    scores: pd.DataFrame,
    *,
    holdout_season: str,
    bootstrap: int,
    seed: int,
) -> pd.DataFrame:
    scopes = {
        "pooled": scores,
        "epl": scores[scores["destination_league_key"] == "premier league"],
        "thai": scores[scores["destination_league_key"] == "thai league 1"],
    }
    rows: list[dict[str, Any]] = []
    for scope_name, scope_frame in scopes.items():
        splits = {
            "all_seasons": scope_frame,
            "temporal_holdout": scope_frame[scope_frame["transfer_season"].astype(str) == holdout_season],
        }
        for split_name, split in splits.items():
            for target_name, target_column in TARGETS.items():
                for variant_name, score_column in SCORE_VARIANTS.items():
                    valid = split[["group_player_id", score_column, target_column]].dropna()
                    spearman, spearman_p = _safe_corr(valid[score_column], valid[target_column], "spearman")
                    pearson, pearson_p = _safe_corr(valid[score_column], valid[target_column], "pearson")
                    top, bottom, lift = _quartile_lift(valid[score_column], valid[target_column])
                    ci_low, ci_high, delta_low, delta_high = _group_bootstrap_ci(
                        split,
                        score_column,
                        target_column,
                        repeats=bootstrap,
                        seed=seed + len(rows),
                    )
                    quality_corr, _ = _safe_corr(valid[score_column], valid[target_column], "spearman")
                    if variant_name != "quality_only":
                        baseline_valid = split[["score_quality_only", target_column]].dropna()
                        quality_corr, _ = _safe_corr(
                            baseline_valid["score_quality_only"],
                            baseline_valid[target_column],
                            "spearman",
                        )
                    rows.append(
                        {
                            "scope": scope_name,
                            "split": split_name,
                            "target": target_name,
                            "score_variant": variant_name,
                            "rows": int(len(valid)),
                            "unique_players": int(valid["group_player_id"].astype(str).nunique()),
                            "spearman": spearman,
                            "spearman_p_value": spearman_p,
                            "spearman_ci_low": ci_low,
                            "spearman_ci_high": ci_high,
                            "quality_only_spearman": quality_corr,
                            "delta_vs_quality_spearman": spearman - quality_corr if math.isfinite(spearman) and math.isfinite(quality_corr) else np.nan,
                            "delta_vs_quality_ci_low": delta_low,
                            "delta_vs_quality_ci_high": delta_high,
                            "pearson": pearson,
                            "pearson_p_value": pearson_p,
                            "top_quartile_target_mean": top,
                            "bottom_quartile_target_mean": bottom,
                            "top_bottom_quartile_lift": lift,
                        }
                    )
    return pd.DataFrame(rows)


def expert_review_template(scores: pd.DataFrame) -> pd.DataFrame:
    columns = [
        "transfer_event_id",
        "player_name",
        "position",
        "destination_team",
        "destination_league",
        "transfer_season",
        "score_tactical_requirement_fit",
    ]
    template = scores[columns].copy()
    template.insert(0, "expert_id", "")
    template.insert(1, "assessment_date", "")
    for column in (
        "expert_role_fit_1_to_5",
        "expert_team_style_fit_1_to_5",
        "expert_team_need_fit_1_to_5",
        "expert_overall_fit_1_to_5",
        "expert_confidence_1_to_5",
        "expert_comment",
    ):
        template[column] = ""
    return template


def _plot_baseline(metrics: pd.DataFrame, out_dir: Path, split: str, filename: str) -> None:
    selected = metrics[
        (metrics["scope"] == "pooled")
        & (metrics["split"] == split)
        & metrics["target"].isin(["appearance_share", "minutes_share", "starts_share"])
        & metrics["score_variant"].isin(["tactical_requirement_fit", "quality_only"])
    ].copy()
    if selected.empty:
        return
    pivot = selected.pivot(index="target", columns="score_variant", values="spearman")
    pivot = pivot.reindex(["appearance_share", "minutes_share", "starts_share"])
    ax = pivot.plot(kind="bar", figsize=(9, 5), color=["#2f80ed", "#8b5cf6"])
    ax.axhline(0, color="#6b7280", linewidth=0.8)
    ax.set_title(f"Historical rank association — {split.replace('_', ' ')}")
    ax.set_xlabel("")
    ax.set_ylabel("Spearman correlation")
    ax.legend(title="Score")
    ax.tick_params(axis="x", rotation=0)
    plt.tight_layout()
    plt.savefig(out_dir / filename, dpi=180)
    plt.close()


def _plot_binned_outcomes(scores: pd.DataFrame, out_dir: Path) -> None:
    targets = ["appearance_share", "minutes_share", "starts_share"]
    fig, axes = plt.subplots(1, 3, figsize=(14, 4.5), sharex=True)
    for ax, target_name in zip(axes, targets):
        target = TARGETS[target_name]
        frame = scores[["score_tactical_requirement_fit", target]].dropna().copy()
        if frame["score_tactical_requirement_fit"].nunique() >= 5:
            frame["score_bin"] = pd.qcut(frame["score_tactical_requirement_fit"], q=5, duplicates="drop")
            grouped = frame.groupby("score_bin", observed=True).agg(
                score=("score_tactical_requirement_fit", "mean"), outcome=(target, "mean"), n=(target, "size")
            )
            ax.plot(grouped["score"], grouped["outcome"], marker="o", color="#2f80ed", linewidth=2)
            for _, row in grouped.iterrows():
                ax.annotate(f"n={int(row['n'])}", (row["score"], row["outcome"]), xytext=(0, 7), textcoords="offset points", ha="center", fontsize=8)
        ax.set_title(target_name.replace("_", " ").title())
        ax.set_xlabel("Mean Tactical Requirement Fit")
        ax.grid(alpha=0.2)
    axes[0].set_ylabel("Mean destination-season outcome")
    fig.suptitle("Observed outcome by Tactical Requirement Fit quintile", y=1.02)
    plt.tight_layout()
    plt.savefig(out_dir / "tactical_requirement_fit_quintiles.png", dpi=180, bbox_inches="tight")
    plt.close()


def _summary(metrics: pd.DataFrame, audit: dict[str, Any], holdout_season: str) -> dict[str, Any]:
    primary = metrics[
        (metrics["scope"] == "pooled")
        & metrics["target"].isin(["appearance_share", "minutes_share", "starts_share"])
        & (metrics["score_variant"] == "tactical_requirement_fit")
    ].copy()

    def split_summary(split: str) -> list[dict[str, Any]]:
        rows = primary[primary["split"] == split]
        return [
            {
                "target": row["target"],
                "rows": int(row["rows"]),
                "spearman": None if pd.isna(row["spearman"]) else round(float(row["spearman"]), 4),
                "quality_only_spearman": None if pd.isna(row["quality_only_spearman"]) else round(float(row["quality_only_spearman"]), 4),
                "delta_vs_quality": None if pd.isna(row["delta_vs_quality_spearman"]) else round(float(row["delta_vs_quality_spearman"]), 4),
                "delta_95_ci": [
                    None if pd.isna(row["delta_vs_quality_ci_low"]) else round(float(row["delta_vs_quality_ci_low"]), 4),
                    None if pd.isna(row["delta_vs_quality_ci_high"]) else round(float(row["delta_vs_quality_ci_high"]), 4),
                ],
                "top_bottom_quartile_lift": None if pd.isna(row["top_bottom_quartile_lift"]) else round(float(row["top_bottom_quartile_lift"]), 4),
            }
            for _, row in rows.iterrows()
        ]

    all_rows = primary[primary["split"] == "all_seasons"]
    holdout_rows = primary[primary["split"] == "temporal_holdout"]
    all_wins = int((all_rows["delta_vs_quality_spearman"] > 0).sum())
    holdout_wins = int((holdout_rows["delta_vs_quality_spearman"] > 0).sum())
    ci_supported = int((all_rows["delta_vs_quality_ci_low"] > 0).sum())

    if all_wins >= 2 and holdout_wins >= 2 and ci_supported >= 1:
        decision = "supported_for_decision_support_with_external_expert_validation_pending"
    elif all_wins >= 2 or holdout_wins >= 2:
        decision = "mixed_evidence_keep_as_explainable_decision_support_do_not_claim_superiority"
    else:
        decision = "team_aware_score_not_better_than_quality_baseline_revise_before_research_claim"

    return {
        "method": "fixed rule-based score evaluated against later outcomes; no label fitting",
        "temporal_feature_rule": "destination team previous completed season only",
        "player_percentile_rule": "same transfer-season attacker candidate pool; no outcome labels",
        "holdout_season": holdout_season,
        "audit": audit,
        "primary_all_seasons": split_summary("all_seasons"),
        "primary_temporal_holdout": split_summary("temporal_holdout"),
        "gate": {
            "all_season_targets_better_than_quality": all_wins,
            "holdout_targets_better_than_quality": holdout_wins,
            "all_season_positive_delta_ci_targets": ci_supported,
            "targets_tested": 3,
            "decision": decision,
        },
        "limitations": [
            "Outcome association is not causal evidence of tactical fit.",
            "Playing time also depends on injuries, competition, manager changes, contracts, and transfers.",
            "Team style uses aggregate FotMob proxies; formation and manager labels are unavailable.",
            "Expert pair judgement is not yet collected; use expert_review_template.csv for that study.",
            "Repeated players are handled by player-group bootstrap confidence intervals.",
        ],
    }


def _write_research_report(out_dir: Path, summary: dict[str, Any]) -> None:
    def table_rows(rows: list[dict[str, Any]]) -> list[str]:
        result = []
        for row in rows:
            ci = row["delta_95_ci"]
            ci_text = f"[{ci[0]}, {ci[1]}]" if ci[0] is not None else "n/a"
            result.append(
                f"| {row['target']} | {row['rows']} | {row['spearman']} | "
                f"{row['quality_only_spearman']} | {row['delta_vs_quality']} | {ci_text} | "
                f"{row['top_bottom_quartile_lift']} |"
            )
        return result

    lines = [
        "# Historical Validation of Tactical Requirement Fit",
        "",
        "## Research question",
        "",
        "Does the fixed team-aware Tactical Requirement Fit index rank destination-season playing-time outcomes better than player role quality alone? The scorer was not fitted to these labels.",
        "",
        "## Protocol",
        "",
        f"- Input transfer events: {summary['audit']['input_rows']}",
        f"- Strict destination-valid and previous-season team-matched events: {summary['audit']['scored_rows']}",
        "- Player features: pre-transfer season only",
        "- Team features: destination team's previous completed season only",
        "- Repeated players: player-group bootstrap, 500 resamples, 95% confidence intervals",
        f"- Temporal holdout: {summary['holdout_season']}",
        "- Baseline: role-weighted player quality without team context",
        "",
        "## All-season results",
        "",
        "| Target | Rows | Tactical-fit Spearman | Quality-only Spearman | Delta | Delta 95% CI | Top-bottom quartile lift |",
        "|---|---:|---:|---:|---:|---:|---:|",
        *table_rows(summary["primary_all_seasons"]),
        "",
        "## Temporal holdout results",
        "",
        "| Target | Rows | Tactical-fit Spearman | Quality-only Spearman | Delta | Delta 95% CI | Top-bottom quartile lift |",
        "|---|---:|---:|---:|---:|---:|---:|",
        *table_rows(summary["primary_temporal_holdout"]),
        "",
        "## Conclusion",
        "",
        f"Gate decision: **{summary['gate']['decision']}**.",
        "",
        "Tactical Requirement Fit did not outperform the quality-only baseline on the three playing-time-share targets. It may remain an interpretable scouting view, but this experiment does not support a claim that tactical alignment predicts later playing time. Playing time is also an incomplete proxy for tactical compatibility, so direct pair-level validation is still needed.",
        "",
        "## Files",
        "",
        "- `event_scores.csv`: one row per validated transfer event",
        "- `validation_metrics.csv`: every scope, split, target and score variant",
        "- `ablation_metrics.csv`: tactical/style/team-need ablations",
        "- `expert_review_template.csv`: blank expert judgement sheet",
        "- `validation_summary.json`: machine-readable audit and gate",
        "- `baseline_comparison_all_seasons.png` and `baseline_comparison_temporal_holdout.png`",
        "- `tactical_requirement_fit_quintiles.png`",
        "",
        "## Limitations",
        "",
        *[f"- {item}" for item in summary["limitations"]],
        "",
    ]
    (out_dir / "RESEARCH_REPORT.md").write_text("\n".join(lines), encoding="utf-8")

    expert_lines = [
        "# Expert Review Protocol",
        "",
        "Use `expert_review_template.csv` without showing experts the Tactical Requirement Fit score while they rate each pair. The score column is included for later joining and should be hidden during assessment.",
        "",
        "Recommended design:",
        "",
        "1. Recruit at least 3 coaches, analysts, or licensed scouts.",
        "2. Give each expert the same player pre-transfer profile and previous-season team profile.",
        "3. Ask for 1-5 ratings on role fit, team style fit, team need fit, overall fit, and confidence.",
        "4. Randomise row order and remove outcome labels and model scores.",
        "5. Measure inter-rater agreement (ICC or Krippendorff alpha) before averaging expert scores.",
        "6. Compare Tactical Requirement Fit with expert overall fit using player-group bootstrap Spearman correlation.",
        "7. Report disagreements and qualitative comments; do not discard them silently.",
        "",
        "Formation, manager, injury, and official squad context should only be rated when a dated source is available for the transfer event.",
        "",
    ]
    (out_dir / "EXPERT_REVIEW_PROTOCOL.md").write_text("\n".join(expert_lines), encoding="utf-8")


def main() -> int:
    args = parse_args()
    labels_path = args.labels.expanduser().resolve()
    out_dir = args.out_dir.expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    labels = pd.read_csv(labels_path, low_memory=False)
    team_paths = discover_team_files(args.team_input)
    raw_teams, team_source_audit = load_team_data(team_paths)
    scores, score_audit = build_event_scores(labels, raw_teams)
    metrics = evaluate_scores(
        scores,
        holdout_season=args.holdout_season,
        bootstrap=max(0, args.bootstrap),
        seed=args.seed,
    )

    scores.to_csv(out_dir / "event_scores.csv", index=False, encoding="utf-8-sig")
    metrics.to_csv(out_dir / "validation_metrics.csv", index=False, encoding="utf-8-sig")
    metrics[metrics["score_variant"].isin(["role_style_only", "team_need_only"])].to_csv(
        out_dir / "ablation_metrics.csv", index=False, encoding="utf-8-sig"
    )
    expert_review_template(scores).to_csv(
        out_dir / "expert_review_template.csv", index=False, encoding="utf-8-sig"
    )
    team_source_audit.to_csv(out_dir / "team_source_audit.csv", index=False, encoding="utf-8-sig")
    summary = _summary(metrics, score_audit, args.holdout_season)
    write_json(out_dir / "validation_summary.json", summary)
    _write_research_report(out_dir, summary)

    _plot_baseline(metrics, out_dir, "all_seasons", "baseline_comparison_all_seasons.png")
    _plot_baseline(metrics, out_dir, "temporal_holdout", "baseline_comparison_temporal_holdout.png")
    _plot_binned_outcomes(scores, out_dir)

    print(f"Scored rows: {len(scores)}")
    print(f"Unique players: {scores['group_player_id'].nunique() if len(scores) else 0}")
    print(f"Decision: {summary['gate']['decision']}")
    print(f"Output: {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
