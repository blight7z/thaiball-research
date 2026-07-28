"""Historical transfer-choice ranking benchmark for Tactical Requirement Fit.

This benchmark evaluates *revealed historical recruitment choices*, not player
success.  It asks two complementary questions:

1. Player -> team: where does the real destination rank among clubs in the
   destination league when the same player is scored against every club?
2. Team -> player: where does the signed player rank among plausible attackers
   observed moving into that league in the same season?

All scoring inputs are pre-transfer player statistics plus the destination
team's previous completed season.  No ``after_*`` outcome is used.
"""
from __future__ import annotations

import argparse
import math
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


CLEAN_DIR = Path(__file__).resolve().parent
CODE_ROOT = CLEAN_DIR.parent
if str(CLEAN_DIR) not in sys.path:
    sys.path.insert(0, str(CLEAN_DIR))
if str(CODE_ROOT) not in sys.path:
    sys.path.insert(0, str(CODE_ROOT))

from api.ml.attacker_profiles import (  # noqa: E402
    ATTACKER_AXES,
    ROLE_AXIS_WEIGHTS,
    build_attacker_profiles,
    build_team_attacker_requirements,
    primary_attacker_role,
    role_compatibility,
)
from build_datasets import discover_team_files, load_team_data, match_team_features  # noqa: E402
from pipeline_common import canonical_league, normalize_team_name, write_json  # noqa: E402
from validate_compatibility_historical import (  # noqa: E402
    DEFAULT_LABELS,
    player_record,
    team_record,
)


DEFAULT_OUTPUT = CLEAN_DIR / "output_multileague" / "transfer_ranking"
SCORE_VARIANTS = {
    "tactical_requirement_fit": "score_tactical_requirement_fit",
    "quality_only": "score_quality_only",
}
METRIC_COLUMNS = (
    "hit_at_1",
    "hit_at_3",
    "hit_at_5",
    "mrr",
    "ndcg",
    "normalized_rank",
)
ROLE_FROM_POSITION = {
    "ST": "ST",
    "CF": "ST",
    "SS": "SS",
    "AMF": "AM",
    "AM": "AM",
    "LW": "LW",
    "RW": "RW",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--labels", type=Path, default=DEFAULT_LABELS)
    parser.add_argument("--team-input", nargs="+", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--holdout-season", default="2025-2026")
    parser.add_argument("--min-candidates", type=int, default=8)
    parser.add_argument("--age-window", type=float, default=4.0)
    parser.add_argument("--league-rating-window", type=float, default=15.0)
    parser.add_argument("--bootstrap", type=int, default=500)
    parser.add_argument("--permutations", type=int, default=5000)
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


def _number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _role_from_row(row: pd.Series) -> str | None:
    code = str(row.get("position_code") or "").strip().upper()
    if code in ROLE_FROM_POSITION:
        return ROLE_FROM_POSITION[code]
    return primary_attacker_role(player_record(row))


def _raw_team_cohorts(raw_teams: pd.DataFrame) -> dict[tuple[str, str], list[dict[str, Any]]]:
    cohorts: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for _, row in raw_teams.iterrows():
        record = team_record(row)
        key = (str(record.get("league") or ""), str(record.get("season") or ""))
        cohorts.setdefault(key, []).append(record)
    return cohorts


def _score_profile_team(
    player_profile: dict[str, Any],
    team_profile: dict[str, Any],
    role: str,
) -> dict[str, float]:
    """Score tactical alignment and keep role quality as an unscored baseline."""
    axes = player_profile["axes"]
    axis_fit: dict[str, float] = {}
    for axis in ATTACKER_AXES:
        shortfall = max(
            0.0,
            float(team_profile["requirements"][axis]) - float(axes[axis]),
        )
        axis_fit[axis] = float(np.clip(100.0 - 1.6 * shortfall, 0.0, 100.0))

    style_fit = sum(
        axis_fit[axis] * float(team_profile["demand_weights"][axis])
        for axis in ATTACKER_AXES
    )
    need_fit = sum(
        axis_fit[axis] * float(team_profile["need_weights"][axis])
        for axis in ATTACKER_AXES
    )
    tactical_fit = 0.70 * style_fit + 0.30 * need_fit
    role_weights = ROLE_AXIS_WEIGHTS.get(role, ROLE_AXIS_WEIGHTS["AM"])
    quality_score = sum(float(axes[axis]) * role_weights[axis] for axis in ATTACKER_AXES)
    return {
        "score_tactical_requirement_fit": float(np.clip(tactical_fit, 0.0, 100.0)),
        "score_quality_only": float(np.clip(quality_score, 0.0, 100.0)),
    }


def tie_aware_rank_metrics(scores: Iterable[float], actual_index: int) -> dict[str, float]:
    """Ranking metrics with expected values under random tie-breaking."""
    values = np.asarray(list(scores), dtype=float)
    if not 0 <= actual_index < len(values):
        raise IndexError("actual_index is outside the candidate score array")
    actual = values[actual_index]
    greater = int(np.sum(values > actual + 1e-10))
    equal = int(np.sum(np.isclose(values, actual, rtol=1e-10, atol=1e-10)))
    equal = max(equal, 1)
    positions = np.arange(greater + 1, greater + equal + 1, dtype=float)
    rank_mid = float(positions.mean())
    candidate_count = len(values)

    def hit_at(k: int) -> float:
        return float(np.clip((k - greater) / equal, 0.0, 1.0))

    reciprocal_rank = float(np.mean(1.0 / positions))
    ndcg = float(np.mean(1.0 / np.log2(positions + 1.0)))
    normalized = (
        1.0
        if candidate_count == 1
        else float(1.0 - (rank_mid - 1.0) / (candidate_count - 1.0))
    )
    return {
        "candidate_count": float(candidate_count),
        "actual_score": float(actual),
        "rank": rank_mid,
        "rank_min": float(positions.min()),
        "rank_max": float(positions.max()),
        "hit_at_1": hit_at(1),
        "hit_at_3": hit_at(3),
        "hit_at_5": hit_at(5),
        "mrr": reciprocal_rank,
        "ndcg": ndcg,
        "normalized_rank": normalized,
        "score_delta_vs_candidate_mean": float(actual - values.mean()),
    }


@lru_cache(maxsize=256)
def _harmonic(number: int) -> float:
    return float(sum(1.0 / rank for rank in range(1, number + 1)))


@lru_cache(maxsize=256)
def _random_ndcg(number: int) -> float:
    return float(np.mean([1.0 / math.log2(rank + 1.0) for rank in range(1, number + 1)]))


def random_baseline(candidate_count: int) -> dict[str, float]:
    count = max(1, int(candidate_count))
    return {
        "random_hit_at_1": min(1.0, 1.0 / count),
        "random_hit_at_3": min(1.0, 3.0 / count),
        "random_hit_at_5": min(1.0, 5.0 / count),
        "random_mrr": _harmonic(count) / count,
        "random_ndcg": _random_ndcg(count),
        "random_normalized_rank": 1.0 if count == 1 else 0.5,
    }


def _deduplicate_candidates(candidates: pd.DataFrame, actual: pd.Series) -> pd.DataFrame:
    actual_group = str(actual.get("group_player_id") or actual.get("transfer_event_id"))
    candidates = candidates.copy()
    candidates["_group_key"] = candidates["group_player_id"].fillna(candidates["transfer_event_id"]).astype(str)
    candidates = candidates[candidates["_group_key"] != actual_group]
    candidates["_minutes_sort"] = pd.to_numeric(candidates["before_minutes"], errors="coerce").fillna(0.0)
    candidates = candidates.sort_values("_minutes_sort", ascending=False, kind="stable")
    candidates = candidates.drop_duplicates("_group_key", keep="first")
    actual_frame = pd.DataFrame(
        [{column: actual.get(column) for column in candidates.columns}],
        columns=candidates.columns,
    )
    actual_frame["_group_key"] = actual_group
    actual_frame["_minutes_sort"] = _number(actual.get("before_minutes")) or 0.0
    combined = pd.concat([actual_frame, candidates], ignore_index=True, sort=False)
    return combined.drop(columns=["_group_key", "_minutes_sort"], errors="ignore")


def plausible_player_candidates(
    actual: pd.Series,
    market: pd.DataFrame,
    *,
    min_candidates: int,
    age_window: float,
    rating_window: float,
) -> tuple[pd.DataFrame, str]:
    """Create a documented proxy candidate set and relax only when too small."""
    actual_role = _role_from_row(actual)
    if actual_role is None:
        return actual.to_frame().T, "unsupported_role"
    actual_age = _number(actual.get("input_age_at_transfer"))
    actual_rating = _number(actual.get("input_old_league_rating"))

    role_mask = market.apply(
        lambda row: role_compatibility(actual_role, _role_from_row(row)) >= 0.72,
        axis=1,
    )
    exposure = pd.to_numeric(market["before_minutes"], errors="coerce").fillna(0.0) >= 90.0
    base = market[role_mask & exposure].copy()

    ages = pd.to_numeric(base["input_age_at_transfer"], errors="coerce")
    ratings = pd.to_numeric(base["input_old_league_rating"], errors="coerce")
    age_mask = pd.Series(True, index=base.index)
    rating_mask = pd.Series(True, index=base.index)
    if actual_age is not None:
        age_mask = ages.isna() | ((ages - actual_age).abs() <= age_window)
    if actual_rating is not None:
        rating_mask = ratings.isna() | ((ratings - actual_rating).abs() <= rating_window)

    policies = [
        ("role_age_rating", base[age_mask & rating_mask]),
        ("role_age_relaxed_rating", base[age_mask]),
        ("role_only", base),
    ]
    selected = actual.to_frame().T
    selected_policy = "actual_only"
    for policy, frame in policies:
        deduplicated = _deduplicate_candidates(frame, actual)
        selected = deduplicated
        selected_policy = policy
        if len(deduplicated) >= min_candidates:
            break
    return selected.reset_index(drop=True), selected_policy


class RankingScorer:
    def __init__(
        self,
        labels: pd.DataFrame,
        team_cohorts: dict[tuple[str, str], list[dict[str, Any]]],
    ) -> None:
        self.labels = labels
        self.team_cohorts = team_cohorts
        self.player_pools = {
            str(season): [player_record(row) for _, row in group.iterrows()]
            for season, group in labels.groupby("input_season", sort=False)
        }
        self._profile_sets: dict[tuple[str, str], dict[str, dict[str, Any]]] = {}
        self._team_profiles: dict[tuple[str, str, str, str], dict[str, Any]] = {}

    def profile(self, event_id: str, season: str, role: str) -> dict[str, Any]:
        key = (str(season), role)
        if key not in self._profile_sets:
            pool = self.player_pools.get(str(season), [])
            self._profile_sets[key] = build_attacker_profiles(pool, reference_role=role)
        profile = self._profile_sets[key].get(str(event_id))
        if profile is None:
            raise KeyError(f"Player profile not found: {event_id}/{season}/{role}")
        return profile

    def team_profile(
        self,
        team: dict[str, Any],
        league: str,
        team_season: str,
        role: str,
    ) -> dict[str, Any]:
        team_id = str(team.get("id") or normalize_team_name(team.get("name")))
        key = (league, team_season, team_id, role)
        if key not in self._team_profiles:
            cohort = self.team_cohorts[(league, team_season)]
            self._team_profiles[key] = build_team_attacker_requirements(team, cohort, role)
        return self._team_profiles[key]

    def score(
        self,
        event_id: str,
        transfer_season: str,
        role: str,
        team: dict[str, Any],
        league: str,
        team_season: str,
    ) -> dict[str, float]:
        return _score_profile_team(
            self.profile(event_id, transfer_season, role),
            self.team_profile(team, league, team_season, role),
            role,
        )


def _actual_team(
    row: pd.Series,
    teams: list[dict[str, Any]],
) -> tuple[int | None, dict[str, Any] | None]:
    target_key = normalize_team_name(row.get("matched_team_name") or row.get("input_new_team"))
    for index, team in enumerate(teams):
        if normalize_team_name(team.get("name")) == target_key:
            return index, team
    return None, None


def _query_rows(
    *,
    base: dict[str, Any],
    scores: pd.DataFrame,
    actual_index: int,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    candidate_count = len(scores)
    baseline = random_baseline(candidate_count)
    for variant, score_column in SCORE_VARIANTS.items():
        metrics = tie_aware_rank_metrics(scores[score_column], actual_index)
        rows.append(
            {
                **base,
                "score_variant": variant,
                **metrics,
                **baseline,
            }
        )
    return rows


def build_ranking_queries(
    labels: pd.DataFrame,
    raw_teams: pd.DataFrame,
    *,
    min_candidates: int,
    age_window: float,
    rating_window: float,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    matched, team_match_audit = match_team_features(
        labels,
        raw_teams,
        season_policy="previous",
        fuzzy_threshold=0.86,
        fuzzy_margin=0.08,
    )
    matched["destination_league_key"] = matched["input_new_league"].map(canonical_league)
    matched["strict_destination_valid"] = matched["strict_destination_valid"].fillna(False).astype(bool)
    eligible = matched[
        matched["strict_destination_valid"]
        & matched["team_matched"].fillna(False).astype(bool)
    ].copy()
    eligible = eligible.sort_values("transfer_event_id", kind="stable").reset_index(drop=True)

    labels = labels.copy()
    labels["destination_league_key"] = labels["input_new_league"].map(canonical_league)
    markets = {
        (str(league), str(season)): group.copy()
        for (league, season), group in labels.groupby(["destination_league_key", "input_season"], sort=False)
    }
    team_cohorts = _raw_team_cohorts(raw_teams)
    scorer = RankingScorer(labels, team_cohorts)

    query_rows: list[dict[str, Any]] = []
    candidate_rows: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []

    for _, actual in eligible.iterrows():
        event_id = str(actual["transfer_event_id"])
        player_group = str(actual.get("group_player_id") or event_id)
        transfer_season = str(actual["input_season"])
        league = str(actual["destination_league_key"])
        team_season = str(actual["team_source_season"])
        role = _role_from_row(actual)
        cohort_key = (league, team_season)
        teams = team_cohorts.get(cohort_key, [])
        actual_team_index, target_team = _actual_team(actual, teams)
        if role is None or target_team is None or actual_team_index is None or len(teams) < 6:
            skipped.append({"transfer_event_id": event_id, "reason": "missing_role_or_team_cohort"})
            continue

        # Direction 1: one player ranked against every team in the league.
        p2t_score_rows: list[dict[str, Any]] = []
        for team_index, candidate_team in enumerate(teams):
            values = scorer.score(
                event_id,
                transfer_season,
                role,
                candidate_team,
                league,
                team_season,
            )
            p2t_score_rows.append(
                {
                    "query_id": f"player_to_team:{event_id}",
                    "direction": "player_to_team",
                    "transfer_event_id": event_id,
                    "group_player_id": player_group,
                    "player_name": actual.get("input_player_name"),
                    "destination_team": actual.get("input_new_team"),
                    "destination_league_key": league,
                    "transfer_season": transfer_season,
                    "team_source_season": team_season,
                    "target_role": role,
                    "candidate_id": str(candidate_team.get("id") or team_index),
                    "candidate_name": candidate_team.get("name"),
                    "is_actual": team_index == actual_team_index,
                    "candidate_policy": "all_previous_season_league_teams",
                    **values,
                }
            )
        p2t_scores = pd.DataFrame(p2t_score_rows)
        candidate_rows.extend(p2t_score_rows)
        query_rows.extend(
            _query_rows(
                base={
                    "query_id": f"player_to_team:{event_id}",
                    "direction": "player_to_team",
                    "transfer_event_id": event_id,
                    "group_player_id": player_group,
                    "player_name": actual.get("input_player_name"),
                    "destination_team": actual.get("input_new_team"),
                    "destination_league_key": league,
                    "transfer_season": transfer_season,
                    "team_source_season": team_season,
                    "target_role": role,
                    "candidate_policy": "all_previous_season_league_teams",
                },
                scores=p2t_scores,
                actual_index=actual_team_index,
            )
        )

        # Direction 2: the signed player ranked among plausible observed movers.
        market = markets.get((league, transfer_season), actual.to_frame().T)
        player_candidates, policy = plausible_player_candidates(
            actual,
            market,
            min_candidates=min_candidates,
            age_window=age_window,
            rating_window=rating_window,
        )
        if len(player_candidates) < min_candidates:
            skipped.append({"transfer_event_id": event_id, "reason": f"small_player_candidate_set:{len(player_candidates)}"})
            continue

        t2p_score_rows: list[dict[str, Any]] = []
        actual_player_index: int | None = None
        for candidate_index, (_, candidate) in enumerate(player_candidates.iterrows()):
            candidate_event_id = str(candidate.get("transfer_event_id") or "")
            is_actual = candidate_event_id == event_id
            if is_actual:
                actual_player_index = candidate_index
            values = scorer.score(
                candidate_event_id,
                transfer_season,
                role,
                target_team,
                league,
                team_season,
            )
            t2p_score_rows.append(
                {
                    "query_id": f"team_to_player:{event_id}",
                    "direction": "team_to_player",
                    "transfer_event_id": event_id,
                    "group_player_id": player_group,
                    "player_name": actual.get("input_player_name"),
                    "destination_team": actual.get("input_new_team"),
                    "destination_league_key": league,
                    "transfer_season": transfer_season,
                    "team_source_season": team_season,
                    "target_role": role,
                    "candidate_id": candidate_event_id,
                    "candidate_name": candidate.get("input_player_name"),
                    "is_actual": is_actual,
                    "candidate_policy": policy,
                    **values,
                }
            )
        if actual_player_index is None:
            skipped.append({"transfer_event_id": event_id, "reason": "actual_player_missing_from_candidates"})
            continue
        t2p_scores = pd.DataFrame(t2p_score_rows)
        candidate_rows.extend(t2p_score_rows)
        query_rows.extend(
            _query_rows(
                base={
                    "query_id": f"team_to_player:{event_id}",
                    "direction": "team_to_player",
                    "transfer_event_id": event_id,
                    "group_player_id": player_group,
                    "player_name": actual.get("input_player_name"),
                    "destination_team": actual.get("input_new_team"),
                    "destination_league_key": league,
                    "transfer_season": transfer_season,
                    "team_source_season": team_season,
                    "target_role": role,
                    "candidate_policy": policy,
                },
                scores=t2p_scores,
                actual_index=actual_player_index,
            )
        )

    queries = pd.DataFrame(query_rows)
    candidate_scores = pd.DataFrame(candidate_rows)
    audit = {
        "input_rows": int(len(labels)),
        "strict_destination_valid_rows": int(labels["strict_destination_valid"].fillna(False).astype(bool).sum()),
        "strict_and_previous_team_matched_rows": int(len(eligible)),
        "player_to_team_queries": int(queries.loc[queries["direction"] == "player_to_team", "query_id"].nunique()) if len(queries) else 0,
        "team_to_player_queries": int(queries.loc[queries["direction"] == "team_to_player", "query_id"].nunique()) if len(queries) else 0,
        "skipped": skipped,
        "team_match_methods": team_match_audit["team_match_method"].value_counts(dropna=False).to_dict(),
    }
    return queries, candidate_scores, audit


def _bootstrap_summary(
    frame: pd.DataFrame,
    *,
    repeats: int,
    seed: int,
) -> dict[str, float]:
    if repeats <= 0 or frame.empty:
        return {}
    group_values = frame["group_player_id"].astype(str).to_numpy()
    groups = np.unique(group_values)
    if len(groups) < 8:
        return {}
    group_indices = [np.flatnonzero(group_values == group) for group in groups]
    rng = np.random.default_rng(seed)
    samples: dict[str, list[float]] = {
        metric: [] for metric in METRIC_COLUMNS
    }
    gains: dict[str, list[float]] = {
        metric: [] for metric in METRIC_COLUMNS
    }
    arrays = {metric: frame[metric].to_numpy(dtype=float) for metric in METRIC_COLUMNS}
    random_arrays = {
        metric: frame[f"random_{metric}"].to_numpy(dtype=float)
        for metric in METRIC_COLUMNS
    }
    for _ in range(repeats):
        selected = rng.integers(0, len(groups), size=len(groups))
        indices = np.concatenate([group_indices[index] for index in selected])
        for metric in METRIC_COLUMNS:
            value = float(np.mean(arrays[metric][indices]))
            baseline = float(np.mean(random_arrays[metric][indices]))
            samples[metric].append(value)
            gains[metric].append(value - baseline)
    output: dict[str, float] = {}
    for metric in METRIC_COLUMNS:
        low, high = np.quantile(samples[metric], [0.025, 0.975])
        gain_low, gain_high = np.quantile(gains[metric], [0.025, 0.975])
        output[f"{metric}_ci_low"] = float(low)
        output[f"{metric}_ci_high"] = float(high)
        output[f"{metric}_gain_ci_low"] = float(gain_low)
        output[f"{metric}_gain_ci_high"] = float(gain_high)
    return output


def _permutation_p_values(
    frame: pd.DataFrame,
    *,
    repeats: int,
    seed: int,
) -> dict[str, float]:
    if repeats <= 0 or frame.empty:
        return {}
    counts = frame["candidate_count"].to_numpy(dtype=int)
    rng = np.random.default_rng(seed)
    observed = {
        metric: float(frame[metric].mean())
        for metric in ("hit_at_3", "mrr", "normalized_rank")
    }
    exceed = {metric: 0 for metric in observed}
    remaining = repeats
    batch_size = 500
    while remaining > 0:
        size = min(batch_size, remaining)
        ranks = np.floor(rng.random((size, len(counts))) * counts[None, :]) + 1.0
        random_values = {
            "hit_at_3": np.mean(ranks <= 3, axis=1),
            "mrr": np.mean(1.0 / ranks, axis=1),
            "normalized_rank": np.mean(
                np.where(
                    counts[None, :] > 1,
                    1.0 - (ranks - 1.0) / (counts[None, :] - 1.0),
                    1.0,
                ),
                axis=1,
            ),
        }
        for metric, values in random_values.items():
            exceed[metric] += int(np.sum(values >= observed[metric] - 1e-12))
        remaining -= size
    return {
        f"{metric}_permutation_p_one_sided": (exceed[metric] + 1.0) / (repeats + 1.0)
        for metric in observed
    }


def _paired_quality_bootstrap(
    tactical: pd.DataFrame,
    quality: pd.DataFrame,
    *,
    repeats: int,
    seed: int,
) -> dict[str, float]:
    """Estimate the paired tactical-fit-minus-quality gain by player clusters."""
    paired = tactical[["query_id", "group_player_id", "normalized_rank"]].merge(
        quality[["query_id", "normalized_rank"]],
        on="query_id",
        how="inner",
        validate="one_to_one",
        suffixes=("_tactical", "_quality"),
    )
    if paired.empty:
        return {}
    paired["gain"] = paired["normalized_rank_tactical"] - paired["normalized_rank_quality"]
    output = {
        "normalized_rank_gain_vs_quality": float(paired["gain"].mean()),
    }
    if repeats <= 0:
        return output

    group_values = paired["group_player_id"].astype(str).to_numpy()
    groups = np.unique(group_values)
    if len(groups) < 8:
        return output
    group_indices = [np.flatnonzero(group_values == group) for group in groups]
    gains = paired["gain"].to_numpy(dtype=float)
    rng = np.random.default_rng(seed)
    samples: list[float] = []
    for _ in range(repeats):
        selected = rng.integers(0, len(groups), size=len(groups))
        indices = np.concatenate([group_indices[index] for index in selected])
        samples.append(float(np.mean(gains[indices])))
    low, high = np.quantile(samples, [0.025, 0.975])
    output["normalized_rank_gain_vs_quality_ci_low"] = float(low)
    output["normalized_rank_gain_vs_quality_ci_high"] = float(high)
    return output


def aggregate_metrics(
    queries: pd.DataFrame,
    *,
    holdout_season: str,
    bootstrap: int,
    permutations: int,
    seed: int,
) -> pd.DataFrame:
    scopes = {
        "pooled": queries,
        "epl": queries[queries["destination_league_key"] == "premier league"],
        "thai": queries[queries["destination_league_key"] == "thai league 1"],
    }
    rows: list[dict[str, Any]] = []
    for scope, scope_frame in scopes.items():
        splits = {
            "all_seasons": scope_frame,
            "temporal_holdout": scope_frame[scope_frame["transfer_season"].astype(str) == holdout_season],
        }
        for split, split_frame in splits.items():
            for direction in ("player_to_team", "team_to_player"):
                for variant in SCORE_VARIANTS:
                    frame = split_frame[
                        (split_frame["direction"] == direction)
                        & (split_frame["score_variant"] == variant)
                    ].copy()
                    if frame.empty:
                        continue
                    result: dict[str, Any] = {
                        "scope": scope,
                        "split": split,
                        "direction": direction,
                        "score_variant": variant,
                        "queries": int(len(frame)),
                        "unique_players": int(frame["group_player_id"].astype(str).nunique()),
                        "mean_candidate_count": float(frame["candidate_count"].mean()),
                        "median_rank": float(frame["rank"].median()),
                        "mean_rank": float(frame["rank"].mean()),
                    }
                    for metric in METRIC_COLUMNS:
                        observed = float(frame[metric].mean())
                        random_value = float(frame[f"random_{metric}"].mean())
                        result[metric] = observed
                        result[f"random_{metric}"] = random_value
                        result[f"{metric}_gain_vs_random"] = observed - random_value
                    result.update(
                        _bootstrap_summary(
                            frame,
                            repeats=bootstrap,
                            seed=seed + len(rows) * 101,
                        )
                    )
                    result.update(
                        _permutation_p_values(
                            frame,
                            repeats=permutations,
                            seed=seed + len(rows) * 1009,
                        )
                    )
                    if variant == "tactical_requirement_fit":
                        quality_frame = split_frame[
                            (split_frame["direction"] == direction)
                            & (split_frame["score_variant"] == "quality_only")
                        ].copy()
                        result.update(
                            _paired_quality_bootstrap(
                                frame,
                                quality_frame,
                                repeats=bootstrap,
                                seed=seed + len(rows) * 1543,
                            )
                        )
                    rows.append(result)
    return pd.DataFrame(rows)


def _metric_row(
    metrics: pd.DataFrame,
    scope: str,
    split: str,
    direction: str,
    variant: str,
) -> pd.Series | None:
    selected = metrics[
        (metrics["scope"] == scope)
        & (metrics["split"] == split)
        & (metrics["direction"] == direction)
        & (metrics["score_variant"] == variant)
    ]
    return selected.iloc[0] if len(selected) else None


def build_summary(
    metrics: pd.DataFrame,
    audit: dict[str, Any],
    *,
    holdout_season: str,
    settings: dict[str, Any],
) -> dict[str, Any]:
    primary_rows: list[dict[str, Any]] = []
    gate_passes = 0
    for split in ("all_seasons", "temporal_holdout"):
        for direction in ("player_to_team", "team_to_player"):
            tactical = _metric_row(metrics, "pooled", split, direction, "tactical_requirement_fit")
            quality = _metric_row(metrics, "pooled", split, direction, "quality_only")
            if tactical is None or quality is None:
                continue
            passes = bool(
                tactical["normalized_rank"] > tactical["random_normalized_rank"]
                and tactical["normalized_rank"] > quality["normalized_rank"]
                and tactical.get("normalized_rank_gain_ci_low", -math.inf) > 0.0
                and tactical.get("normalized_rank_gain_vs_quality_ci_low", -math.inf) > 0.0
                and tactical.get("normalized_rank_permutation_p_one_sided", 1.0) < 0.05
            )
            gate_passes += int(passes)
            primary_rows.append(
                {
                    "split": split,
                    "direction": direction,
                    "queries": int(tactical["queries"]),
                    "mean_candidates": round(float(tactical["mean_candidate_count"]), 2),
                    "hit_at_1": round(float(tactical["hit_at_1"]), 4),
                    "hit_at_3": round(float(tactical["hit_at_3"]), 4),
                    "hit_at_5": round(float(tactical["hit_at_5"]), 4),
                    "mrr": round(float(tactical["mrr"]), 4),
                    "normalized_rank": round(float(tactical["normalized_rank"]), 4),
                    "random_normalized_rank": round(float(tactical["random_normalized_rank"]), 4),
                    "quality_normalized_rank": round(float(quality["normalized_rank"]), 4),
                    "normalized_rank_95_ci": [
                        round(float(tactical["normalized_rank_ci_low"]), 4),
                        round(float(tactical["normalized_rank_ci_high"]), 4),
                    ],
                    "gain_vs_random_95_ci": [
                        round(float(tactical["normalized_rank_gain_ci_low"]), 4),
                        round(float(tactical["normalized_rank_gain_ci_high"]), 4),
                    ],
                    "gain_vs_quality": round(float(tactical["normalized_rank_gain_vs_quality"]), 4),
                    "gain_vs_quality_95_ci": [
                        round(float(tactical["normalized_rank_gain_vs_quality_ci_low"]), 4),
                        round(float(tactical["normalized_rank_gain_vs_quality_ci_high"]), 4),
                    ],
                    "permutation_p": round(float(tactical["normalized_rank_permutation_p_one_sided"]), 6),
                    "passes_gate": passes,
                }
            )

    holdout_passes = sum(
        row["passes_gate"] for row in primary_rows if row["split"] == "temporal_holdout"
    )
    if holdout_passes == 2:
        decision = "historical_transfer_choice_support_on_both_directions"
    elif holdout_passes == 1:
        decision = "mixed_historical_transfer_choice_support"
    else:
        decision = "no_temporal_evidence_of_transfer_choice_ranking_advantage"

    return {
        "research_question": "Does Tactical Requirement Fit rank historically observed transfer pairs above counterfactual alternatives?",
        "interpretation": "revealed recruitment choice benchmark, not transfer success prediction",
        "holdout_season": holdout_season,
        "settings": settings,
        "audit": audit,
        "primary_results": primary_rows,
        "gate": {
            "checks_passed": gate_passes,
            "checks_total": len(primary_rows),
            "holdout_directions_passed": int(holdout_passes),
            "decision": decision,
            "rule": "Tactical Requirement Fit normalized rank > random and quality-only, both player-group bootstrap gain CIs above zero, and one-sided permutation p < 0.05",
        },
        "limitations": [
            "A completed transfer is an organisational choice, not proof of optimal tactical compatibility.",
            "Fees, wages, contracts, agents, nationality quotas, injuries, and player willingness are unavailable.",
            "Team-to-player candidates are observed same-league movers, not the full historical market.",
            "Candidate age and source-league-strength filters are documented proxies for plausibility.",
            "The first evaluable seasons depend on previous-season team data availability.",
            "Repeated players are handled with player-group bootstrap confidence intervals.",
        ],
    }


def _plot_hit_at_k(metrics: pd.DataFrame, out_dir: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8), sharey=True)
    colors = {"tactical_requirement_fit": "#2f80ed", "quality_only": "#8b5cf6", "random": "#9ca3af"}
    for ax, direction in zip(axes, ("player_to_team", "team_to_player")):
        tactical = _metric_row(metrics, "pooled", "all_seasons", direction, "tactical_requirement_fit")
        quality = _metric_row(metrics, "pooled", "all_seasons", direction, "quality_only")
        if tactical is None or quality is None:
            continue
        labels = ["Hit@1", "Hit@3", "Hit@5"]
        x = np.arange(len(labels))
        width = 0.24
        series = {
            "Tactical Requirement Fit": ([tactical["hit_at_1"], tactical["hit_at_3"], tactical["hit_at_5"]], colors["tactical_requirement_fit"]),
            "Quality only": ([quality["hit_at_1"], quality["hit_at_3"], quality["hit_at_5"]], colors["quality_only"]),
            "Random": ([tactical["random_hit_at_1"], tactical["random_hit_at_3"], tactical["random_hit_at_5"]], colors["random"]),
        }
        for offset, (name, (values, color)) in enumerate(series.items()):
            bars = ax.bar(x + (offset - 1) * width, values, width, label=name, color=color)
            ax.bar_label(bars, labels=[f"{value * 100:.1f}%" for value in values], padding=2, fontsize=8)
        ax.set_xticks(x, labels)
        ax.set_title(direction.replace("_", " ").title())
        ax.set_ylim(0, max(0.65, ax.get_ylim()[1] * 1.18))
        ax.grid(axis="y", alpha=0.2)
    axes[0].set_ylabel("Queries where actual pair is in top K")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.suptitle("Historical transfer ranking: Hit@K vs baselines", y=0.98)
    fig.legend(handles, labels, loc="upper center", bbox_to_anchor=(0.5, 0.93), ncol=3, frameon=False)
    fig.tight_layout(rect=(0, 0, 1, 0.84))
    plt.savefig(out_dir / "hit_at_k_vs_baselines.png", dpi=180, bbox_inches="tight")
    plt.close()


def _plot_normalized_rank(metrics: pd.DataFrame, out_dir: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8), sharey=True)
    scopes = ["thai", "epl", "pooled"]
    x = np.arange(len(scopes))
    width = 0.25
    for ax, direction in zip(axes, ("player_to_team", "team_to_player")):
        tactical_values, quality_values, random_values = [], [], []
        for scope in scopes:
            tactical = _metric_row(metrics, scope, "all_seasons", direction, "tactical_requirement_fit")
            quality = _metric_row(metrics, scope, "all_seasons", direction, "quality_only")
            tactical_values.append(float(tactical["normalized_rank"]) if tactical is not None else np.nan)
            quality_values.append(float(quality["normalized_rank"]) if quality is not None else np.nan)
            random_values.append(float(tactical["random_normalized_rank"]) if tactical is not None else 0.5)
        for offset, (name, values, color) in enumerate(
            [
                ("Tactical Requirement Fit", tactical_values, "#2f80ed"),
                ("Quality only", quality_values, "#8b5cf6"),
                ("Random", random_values, "#9ca3af"),
            ]
        ):
            bars = ax.bar(x + (offset - 1) * width, values, width, label=name, color=color)
            ax.bar_label(bars, labels=[f"{value:.3f}" for value in values], padding=2, fontsize=8)
        ax.set_xticks(x, [scope.upper() if scope == "epl" else scope.title() for scope in scopes])
        ax.set_title(direction.replace("_", " ").title())
        ax.set_ylim(0, 0.75)
        ax.axhline(0.5, color="#6b7280", linewidth=0.8)
        ax.grid(axis="y", alpha=0.2)
    axes[0].set_ylabel("Mean normalized rank (1 = best)")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.suptitle("Actual transfer-pair rank by league", y=0.98)
    fig.legend(handles, labels, loc="upper center", bbox_to_anchor=(0.5, 0.93), ncol=3, frameon=False)
    fig.tight_layout(rect=(0, 0, 1, 0.84))
    plt.savefig(out_dir / "normalized_rank_by_league.png", dpi=180, bbox_inches="tight")
    plt.close()


def _plot_temporal(metrics: pd.DataFrame, out_dir: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8), sharey=True)
    scopes = ["thai", "epl", "pooled"]
    x = np.arange(len(scopes))
    width = 0.25
    for ax, direction in zip(axes, ("player_to_team", "team_to_player")):
        series = []
        for variant, color, label in (
            ("tactical_requirement_fit", "#2f80ed", "Tactical Requirement Fit"),
            ("quality_only", "#8b5cf6", "Quality only"),
        ):
            values = []
            for scope in scopes:
                row = _metric_row(metrics, scope, "temporal_holdout", direction, variant)
                values.append(float(row["mrr"]) if row is not None else np.nan)
            series.append((label, values, color))
        random_values = []
        for scope in scopes:
            row = _metric_row(metrics, scope, "temporal_holdout", direction, "tactical_requirement_fit")
            random_values.append(float(row["random_mrr"]) if row is not None else np.nan)
        series.append(("Random", random_values, "#9ca3af"))
        for offset, (label, values, color) in enumerate(series):
            bars = ax.bar(x + (offset - 1) * width, values, width, label=label, color=color)
            ax.bar_label(bars, labels=[f"{value:.3f}" if math.isfinite(value) else "" for value in values], padding=2, fontsize=8)
        ax.set_xticks(x, [scope.upper() if scope == "epl" else scope.title() for scope in scopes])
        ax.set_title(direction.replace("_", " ").title())
        ax.set_ylim(0, max(0.45, ax.get_ylim()[1] * 1.18))
        ax.grid(axis="y", alpha=0.2)
    axes[0].set_ylabel("Mean Reciprocal Rank")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.suptitle("2025-2026 temporal holdout", y=0.98)
    fig.legend(handles, labels, loc="upper center", bbox_to_anchor=(0.5, 0.93), ncol=3, frameon=False)
    fig.tight_layout(rect=(0, 0, 1, 0.84))
    plt.savefig(out_dir / "temporal_holdout_mrr.png", dpi=180, bbox_inches="tight")
    plt.close()


def _plot_rank_distribution(queries: pd.DataFrame, out_dir: Path) -> None:
    selected = queries[
        (queries["score_variant"] == "tactical_requirement_fit")
    ]
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5), sharey=True)
    bins = np.linspace(0, 1, 11)
    for ax, direction in zip(axes, ("player_to_team", "team_to_player")):
        frame = selected[selected["direction"] == direction]
        ax.hist(frame["normalized_rank"], bins=bins, color="#2f80ed", alpha=0.85, edgecolor="white")
        ax.axvline(0.5, color="#6b7280", linewidth=1.2, label="Random mean")
        ax.set_title(direction.replace("_", " ").title())
        ax.set_xlabel("Normalized actual-pair rank (1 = best)")
        ax.grid(axis="y", alpha=0.2)
    axes[0].set_ylabel("Transfer queries")
    axes[0].legend(frameon=False)
    fig.suptitle("Distribution of actual transfer-pair ranks")
    plt.tight_layout()
    plt.savefig(out_dir / "actual_pair_rank_distribution.png", dpi=180, bbox_inches="tight")
    plt.close()


def _plot_actual_score_advantage(queries: pd.DataFrame, out_dir: Path) -> None:
    selected = queries[queries["score_variant"] == "tactical_requirement_fit"].copy()
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.6), sharey=True)
    for ax, direction in zip(axes, ("player_to_team", "team_to_player")):
        frame = selected[selected["direction"] == direction]
        thai = frame.loc[frame["destination_league_key"] == "thai league 1", "score_delta_vs_candidate_mean"].dropna()
        epl = frame.loc[frame["destination_league_key"] == "premier league", "score_delta_vs_candidate_mean"].dropna()
        box = ax.boxplot(
            [thai, epl],
            tick_labels=["Thai", "EPL"],
            patch_artist=True,
            showfliers=False,
            medianprops={"color": "#111827", "linewidth": 1.4},
        )
        for patch, color in zip(box["boxes"], ("#10b981", "#2f80ed")):
            patch.set_facecolor(color)
            patch.set_alpha(0.8)
        ax.axhline(0, color="#6b7280", linewidth=1.0)
        ax.set_title(direction.replace("_", " ").title())
        ax.set_xlabel("Destination league")
        ax.grid(axis="y", alpha=0.2)
    axes[0].set_ylabel("Actual-pair score minus candidate mean")
    fig.suptitle("Tactical Requirement Fit advantage of actual transfer pairs")
    plt.tight_layout()
    plt.savefig(out_dir / "actual_pair_score_advantage.png", dpi=180, bbox_inches="tight")
    plt.close()


def _format_percent(value: Any) -> str:
    return "n/a" if value is None or pd.isna(value) else f"{float(value) * 100:.1f}%"


def _write_report(out_dir: Path, summary: dict[str, Any], metrics: pd.DataFrame) -> None:
    lines = [
        "# Historical Transfer Ranking Benchmark",
        "",
        "## Research question",
        "",
        "Does Tactical Requirement Fit rank historically observed transfer pairs above counterfactual teams or plausible same-season player alternatives? This is a revealed recruitment-choice benchmark, not a success label.",
        "",
        "## Protocol",
        "",
        f"- Input transfer events: {summary['audit']['input_rows']}",
        f"- Strict destination-valid and previous-team-matched events: {summary['audit']['strict_and_previous_team_matched_rows']}",
        f"- Player-to-team queries: {summary['audit']['player_to_team_queries']}",
        f"- Team-to-player queries: {summary['audit']['team_to_player_queries']}",
        "- Player inputs: pre-transfer statistics only",
        "- Team inputs: previous completed season only",
        "- Candidate tie handling: expected metric under random tie-breaking",
        "- Uncertainty: player-group bootstrap 95% confidence intervals",
        f"- Temporal holdout: {summary['holdout_season']}",
        "",
        "## Primary pooled results",
        "",
        "| Split | Direction | Queries | Candidates | Hit@1 | Hit@3 | Hit@5 | MRR | Normalized rank | Quality rank | Random rank | Permutation p |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in summary["primary_results"]:
        lines.append(
            f"| {row['split']} | {row['direction']} | {row['queries']} | {row['mean_candidates']:.2f} | "
            f"{_format_percent(row['hit_at_1'])} | {_format_percent(row['hit_at_3'])} | {_format_percent(row['hit_at_5'])} | "
            f"{row['mrr']:.4f} | {row['normalized_rank']:.4f} | {row['quality_normalized_rank']:.4f} | "
            f"{row['random_normalized_rank']:.4f} | {row['permutation_p']:.6f} |"
        )

    lines += [
        "",
        "## Robustness gate",
        "",
        "| Split | Direction | Tactical fit - random 95% CI | Tactical fit - quality | Tactical fit - quality 95% CI | Pass |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for row in summary["primary_results"]:
        random_ci = row["gain_vs_random_95_ci"]
        quality_ci = row["gain_vs_quality_95_ci"]
        lines.append(
            f"| {row['split']} | {row['direction']} | [{random_ci[0]:.4f}, {random_ci[1]:.4f}] | "
            f"{row['gain_vs_quality']:.4f} | [{quality_ci[0]:.4f}, {quality_ci[1]:.4f}] | "
            f"{'yes' if row['passes_gate'] else 'no'} |"
        )

    lines += [
        "",
        "## Decision",
        "",
        f"Gate decision: **{summary['gate']['decision']}**.",
        "",
        f"Rule: {summary['gate']['rule']}.",
        "",
        "A positive result means the index reflects historical recruitment choices better than the stated baselines. It does not mean those choices were optimal or that the player later succeeded.",
        "",
        "## Files",
        "",
        "- `ranking_queries.csv`: one row per query and score variant",
        "- `candidate_scores.csv`: every counterfactual candidate score",
        "- `ranking_metrics.csv`: league/split/direction metrics with confidence intervals",
        "- `ranking_summary.json`: machine-readable audit and decision gate",
        "- `hit_at_k_vs_baselines.png`",
        "- `normalized_rank_by_league.png`",
        "- `temporal_holdout_mrr.png`",
        "- `actual_pair_rank_distribution.png`",
        "- `actual_pair_score_advantage.png`",
        "",
        "## Limitations",
        "",
        *[f"- {item}" for item in summary["limitations"]],
        "",
    ]
    (out_dir / "RESEARCH_REPORT.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    args = parse_args()
    labels_path = args.labels.expanduser().resolve()
    out_dir = args.out_dir.expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    labels = pd.read_csv(labels_path, low_memory=False)
    team_paths = discover_team_files(args.team_input)
    raw_teams, team_source_audit = load_team_data(team_paths)
    queries, candidate_scores, audit = build_ranking_queries(
        labels,
        raw_teams,
        min_candidates=max(4, args.min_candidates),
        age_window=max(0.0, args.age_window),
        rating_window=max(0.0, args.league_rating_window),
    )
    metrics = aggregate_metrics(
        queries,
        holdout_season=args.holdout_season,
        bootstrap=max(0, args.bootstrap),
        permutations=max(0, args.permutations),
        seed=args.seed,
    )
    settings = {
        "min_candidates": max(4, args.min_candidates),
        "age_window_years": max(0.0, args.age_window),
        "source_league_rating_window": max(0.0, args.league_rating_window),
        "role_compatibility_threshold": 0.72,
        "minimum_before_minutes": 90,
        "headline_score": "tactical_requirement_fit",
        "headline_score_formula": "0.70 * role_style_fit + 0.30 * team_need_fit",
        "role_quality_in_headline_score": False,
        "bootstrap_repeats": max(0, args.bootstrap),
        "permutation_repeats": max(0, args.permutations),
        "team_candidate_definition": "all clubs in destination league using previous completed season",
        "player_candidate_definition": "observed same-destination-league movers in same season, compatible role, age/rating filters with documented relaxation",
    }
    summary = build_summary(
        metrics,
        audit,
        holdout_season=args.holdout_season,
        settings=settings,
    )

    queries.to_csv(out_dir / "ranking_queries.csv", index=False, encoding="utf-8-sig")
    candidate_scores.to_csv(out_dir / "candidate_scores.csv", index=False, encoding="utf-8-sig")
    metrics.to_csv(out_dir / "ranking_metrics.csv", index=False, encoding="utf-8-sig")
    baseline_columns = [
        "query_id",
        "direction",
        "transfer_event_id",
        "group_player_id",
        "destination_league_key",
        "transfer_season",
        "candidate_count",
        *[f"random_{metric}" for metric in METRIC_COLUMNS],
    ]
    queries[queries["score_variant"] == "tactical_requirement_fit"][baseline_columns].to_csv(
        out_dir / "random_query_baselines.csv", index=False, encoding="utf-8-sig"
    )
    team_source_audit.to_csv(out_dir / "team_source_audit.csv", index=False, encoding="utf-8-sig")
    write_json(out_dir / "ranking_summary.json", summary)
    _write_report(out_dir, summary, metrics)
    _plot_hit_at_k(metrics, out_dir)
    _plot_normalized_rank(metrics, out_dir)
    _plot_temporal(metrics, out_dir)
    _plot_rank_distribution(queries, out_dir)
    _plot_actual_score_advantage(queries, out_dir)

    print(f"Player-to-team queries: {audit['player_to_team_queries']}")
    print(f"Team-to-player queries: {audit['team_to_player_queries']}")
    print(f"Decision: {summary['gate']['decision']}")
    print(f"Output: {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
