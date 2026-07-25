#!/usr/bin/env python3
"""Build leakage-aware datasets for experimental learned player similarity.

The builder turns historical FotMob attacker-season snapshots into:

* a primary Core23 feature table with league/season/role percentiles;
* an Extended30 sensitivity table for leagues with richer event data;
* adjacent-season positive pairs for metric-learning experiments;
* deterministic player-disjoint train/validation splits;
* temporal and strict player-unseen retrieval test queries.

No player identity, team identity, market value, or league-strength field is used
as a model feature.  Identity columns are retained only for grouping, auditing,
and retrieval evaluation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Sequence

import numpy as np
import pandas as pd


DEFAULT_INPUT = (
    Path(__file__).resolve().parents[1]
    / "RawData"
    / "Fotmob"
    / "DataPlayer"
    / "output_historical_leagues"
    / "multileague_player_seasons.csv"
)
DEFAULT_OUTPUT = Path(__file__).resolve().parent / "output_similarity"


@dataclass(frozen=True)
class FeatureSpec:
    source: str
    output: str
    transform: str
    higher_is_better: bool = True
    description: str = ""


CORE23: tuple[FeatureSpec, ...] = (
    FeatureSpec("goals", "goals_per90", "per90", description="Goals per 90"),
    FeatureSpec("assists", "assists_per90", "per90", description="Assists per 90"),
    FeatureSpec("shots", "shots_per90", "per90", description="Shots per 90"),
    FeatureSpec(
        "shots_on_target", "shots_on_target_per90", "per90", description="Shots on target per 90"
    ),
    FeatureSpec(
        "chances_created", "chances_created_per90", "per90", description="Chances created per 90"
    ),
    FeatureSpec(
        "successful_passes", "successful_passes_per90", "per90", description="Completed passes per 90"
    ),
    FeatureSpec(
        "successful_passes_pct", "successful_passes_pct", "identity", description="Pass completion percentage"
    ),
    FeatureSpec(
        "accurate_long_balls", "accurate_long_balls_per90", "per90", description="Accurate long balls per 90"
    ),
    FeatureSpec(
        "accurate_long_balls_pct", "accurate_long_balls_pct", "identity", description="Long-ball accuracy"
    ),
    FeatureSpec(
        "successful_dribbles", "successful_dribbles_per90", "per90", description="Successful dribbles per 90"
    ),
    FeatureSpec(
        "successful_dribbles_pct", "successful_dribbles_pct", "identity", description="Dribble success percentage"
    ),
    FeatureSpec("duels_won", "duels_won_per90", "per90", description="Duels won per 90"),
    FeatureSpec("duels_won_pct", "duels_won_pct", "identity", description="Duel win percentage"),
    FeatureSpec(
        "aerial_duels_won", "aerial_duels_won_per90", "per90", description="Aerial duels won per 90"
    ),
    FeatureSpec(
        "aerial_duels_won_pct", "aerial_duels_won_pct", "identity", description="Aerial-duel win percentage"
    ),
    FeatureSpec("touches", "touches_per90", "per90", description="Touches per 90"),
    FeatureSpec(
        "touches_in_opposition_box",
        "touches_in_opposition_box_per90",
        "per90",
        description="Touches in opposition box per 90",
    ),
    FeatureSpec(
        "dispossessed",
        "dispossessed_per90",
        "per90",
        higher_is_better=False,
        description="Times dispossessed per 90; percentile direction is reversed",
    ),
    FeatureSpec("fouls_won", "fouls_won_per90", "per90", description="Fouls won per 90"),
    FeatureSpec(
        "defensive_contributions",
        "defensive_contributions_per90",
        "per90",
        description="Defensive contributions per 90",
    ),
    FeatureSpec("tackles", "tackles_per90", "per90", description="Tackles per 90"),
    FeatureSpec("interceptions", "interceptions_per90", "per90", description="Interceptions per 90"),
    FeatureSpec("recoveries", "recoveries_per90", "per90", description="Recoveries per 90"),
)


EXTENDED7: tuple[FeatureSpec, ...] = (
    FeatureSpec(
        "big_chances_created", "big_chances_created_per90", "per90", description="Big chances created per 90"
    ),
    FeatureSpec(
        "successful_crosses", "successful_crosses_per90", "per90", description="Successful crosses per 90"
    ),
    FeatureSpec(
        "successful_crosses_pct", "successful_crosses_pct", "identity", description="Cross completion percentage"
    ),
    FeatureSpec(
        "expected_goals_xg",
        "expected_goals_xg",
        "identity",
        description="FotMob expected-goals rate supplied by the source payload",
    ),
    FeatureSpec(
        "non_penalty_xg",
        "non_penalty_xg",
        "identity",
        description="FotMob non-penalty xG rate supplied by the source payload",
    ),
    FeatureSpec(
        "xg_on_target_xgot",
        "xg_on_target_xgot",
        "identity",
        description="FotMob xG-on-target rate supplied by the source payload",
    ),
    FeatureSpec(
        "expected_assists_xa",
        "expected_assists_xa",
        "identity",
        description="FotMob expected-assists rate supplied by the source payload",
    ),
)


SUPPORTED_POSITIONS = {
    "striker": "Striker",
    "centre-forward": "Striker",
    "center-forward": "Striker",
    "cf": "Striker",
    "st": "Striker",
    "attacking midfielder": "Attacking Midfielder",
    "attacking midfield": "Attacking Midfielder",
    "am": "Attacking Midfielder",
    "amf": "Attacking Midfielder",
    "left winger": "Left Winger",
    "left wing": "Left Winger",
    "lw": "Left Winger",
    "right winger": "Right Winger",
    "right wing": "Right Winger",
    "rw": "Right Winger",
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


METADATA_COLUMNS = (
    "row_id",
    "source_row_id",
    "fotmob_player_id",
    "player_name",
    "team",
    "fotmob_team_id",
    "league_key",
    "source_league",
    "source_country",
    "source_continent",
    "source_season",
    "start_year",
    "role",
    "position",
    "age",
    "nationality",
    "market_value_eur",
    "minutes_played",
    "matches",
    "started",
    "stats_deep_feature_count",
    "stats_tournament_match_score",
    "minute_reliability",
    "normalization_scope",
    "normalization_cohort_size",
    "player_bucket",
    "player_partition",
)


def stable_int(value: str, seed: int = 42) -> int:
    digest = hashlib.sha256(f"{seed}|{value}".encode("utf-8")).hexdigest()
    return int(digest[:16], 16)


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_bool_series(series: pd.Series) -> pd.Series:
    return series.astype("string").fillna("").str.strip().str.lower().isin({"true", "1", "yes", "y"})


def normalize_identifier(value: object) -> str:
    if pd.isna(value):
        return ""
    text = str(value).strip()
    if re.fullmatch(r"-?\d+\.0", text):
        text = text[:-2]
    return text


def normalize_position(value: object) -> str | None:
    if pd.isna(value):
        return None
    return SUPPORTED_POSITIONS.get(str(value).strip().lower())


def extract_start_year(value: object) -> float:
    match = re.search(r"(?:19|20)\d{2}", str(value))
    return float(match.group(0)) if match else np.nan


def midrank_percentile(series: pd.Series) -> pd.Series:
    """Tie-safe percentile on a true 0-100 scale."""
    numeric = pd.to_numeric(series, errors="coerce")
    result = pd.Series(np.nan, index=series.index, dtype=float)
    valid = numeric.notna()
    count = int(valid.sum())
    if count == 0:
        return result
    if count == 1 or numeric.loc[valid].nunique(dropna=True) == 1:
        result.loc[valid] = 50.0
        return result
    ranks = numeric.loc[valid].rank(method="average")
    result.loc[valid] = (ranks - 1.0) / (count - 1.0) * 100.0
    return result


def player_partition(player_id: str, seed: int = 42) -> tuple[int, str]:
    bucket = stable_int(player_id, seed) % 100
    if bucket < 70:
        return bucket, "train"
    if bucket < 85:
        return bucket, "validation"
    return bucket, "strict_test"


def role_compatibility(role_a: str, role_b: str) -> float:
    if (role_a, role_b) in ROLE_COMPATIBILITY:
        return ROLE_COMPATIBILITY[(role_a, role_b)]
    return ROLE_COMPATIBILITY.get((role_b, role_a), 0.0)


def require_columns(frame: pd.DataFrame, columns: Iterable[str]) -> None:
    missing = sorted(set(columns) - set(frame.columns))
    if missing:
        raise ValueError(f"Input is missing required columns: {', '.join(missing)}")


def derive_features(frame: pd.DataFrame, specs: Sequence[FeatureSpec]) -> pd.DataFrame:
    result = frame.copy()
    minutes = pd.to_numeric(result["minutes_played"], errors="coerce")
    for spec in specs:
        source = pd.to_numeric(result[spec.source], errors="coerce")
        if spec.transform == "per90":
            result[spec.output] = source * 90.0 / minutes.where(minutes > 0)
        elif spec.transform == "identity":
            result[spec.output] = source
        else:
            raise ValueError(f"Unknown transform: {spec.transform}")
    return result


def normalize_feature_table(
    frame: pd.DataFrame,
    specs: Sequence[FeatureSpec],
    min_cohort_size: int,
) -> pd.DataFrame:
    result = frame.copy()
    league_keys = ["league_key", "start_year", "role"]
    global_keys = ["start_year", "role"]
    league_size = result.groupby(league_keys, dropna=False)["row_id"].transform("size")
    global_size = result.groupby(global_keys, dropna=False)["row_id"].transform("size")
    use_league = league_size >= min_cohort_size
    result["normalization_scope"] = np.where(use_league, "league_season_role", "global_season_role")
    result["normalization_cohort_size"] = np.where(use_league, league_size, global_size).astype(int)
    result["_normalization_key"] = np.where(
        use_league,
        "L|"
        + result["league_key"].astype(str)
        + "|"
        + result["start_year"].astype(int).astype(str)
        + "|"
        + result["role"].astype(str),
        "G|" + result["start_year"].astype(int).astype(str) + "|" + result["role"].astype(str),
    )

    minutes = pd.to_numeric(result["minutes_played"], errors="coerce").clip(lower=0)
    result["minute_reliability"] = np.minimum(1.0, np.sqrt(minutes / 900.0))
    for spec in specs:
        percentile = result.groupby("_normalization_key", group_keys=False)[spec.output].transform(
            midrank_percentile
        )
        if not spec.higher_is_better:
            percentile = 100.0 - percentile
        result[f"pct_{spec.output}"] = percentile
        adjusted = 50.0 + result["minute_reliability"] * (percentile - 50.0)
        result[f"norm_{spec.output}"] = ((adjusted - 50.0) / 50.0).clip(-1.0, 1.0)
    return result.drop(columns=["_normalization_key"])


def _append_reason(reason_lists: list[list[str]], mask: pd.Series, reason: str) -> None:
    positions = np.flatnonzero(mask.to_numpy(dtype=bool))
    for position in positions:
        reason_lists[position].append(reason)


def _missing_feature_names(frame: pd.DataFrame, outputs: Sequence[str]) -> pd.Series:
    missing = frame[list(outputs)].isna()
    return missing.apply(lambda row: "|".join(row.index[row].tolist()), axis=1)


def prepare_core_rows(
    source: pd.DataFrame,
    min_minutes: float,
    min_cohort_size: int,
    seed: int,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    required = {
        "fotmob_player_id",
        "player_name",
        "position",
        "league_key",
        "source_season",
        "minutes_played",
        "stats_available",
        "stats_usable_for_training",
        "stats_season_exact",
        "error",
        *(spec.source for spec in CORE23),
    }
    require_columns(source, required)

    frame = source.copy().reset_index(drop=True)
    frame["_source_index"] = np.arange(len(frame))
    frame["fotmob_player_id"] = frame["fotmob_player_id"].map(normalize_identifier)
    frame["role"] = frame["position"].map(normalize_position)
    frame["start_year"] = frame["source_season"].map(extract_start_year)
    frame["minutes_played"] = pd.to_numeric(frame["minutes_played"], errors="coerce")
    frame["source_row_id"] = (
        frame["league_key"].fillna("unknown").astype(str)
        + "|"
        + frame["source_season"].fillna("unknown").astype(str)
        + "|"
        + frame["fotmob_player_id"].replace("", "missing")
        + "|"
        + frame["_source_index"].astype(str)
    )

    reason_lists: list[list[str]] = [[] for _ in range(len(frame))]
    _append_reason(reason_lists, frame["fotmob_player_id"].eq(""), "invalid_player_id")
    errors = frame["error"].fillna("").astype(str).str.strip()
    _append_reason(reason_lists, errors.ne(""), "source_error")
    _append_reason(reason_lists, ~parse_bool_series(frame["stats_available"]), "stats_unavailable")
    _append_reason(
        reason_lists,
        ~parse_bool_series(frame["stats_usable_for_training"]),
        "not_training_usable",
    )
    _append_reason(reason_lists, ~parse_bool_series(frame["stats_season_exact"]), "stats_season_not_exact")
    _append_reason(reason_lists, frame["role"].isna(), "unsupported_position")
    _append_reason(reason_lists, frame["start_year"].isna(), "invalid_source_season")
    _append_reason(
        reason_lists,
        frame["minutes_played"].isna() | frame["minutes_played"].lt(min_minutes),
        "minutes_below_threshold",
    )

    frame = derive_features(frame, CORE23)
    core_outputs = [spec.output for spec in CORE23]
    missing_core = _missing_feature_names(frame, core_outputs)
    _append_reason(reason_lists, missing_core.ne(""), "missing_core_features")
    frame["missing_features"] = missing_core
    frame["exclusion_reason"] = [";".join(reasons) for reasons in reason_lists]
    frame["exclusion_scope"] = "core23"

    initially_excluded = frame.loc[frame["exclusion_reason"].ne("")].copy()
    valid = frame.loc[frame["exclusion_reason"].eq("")].copy()
    valid["start_year"] = valid["start_year"].astype(int)

    for quality_column in (
        "stats_deep_feature_count",
        "stats_tournament_match_score",
        "minutes_played",
    ):
        if quality_column not in valid:
            valid[quality_column] = np.nan
        valid[f"_quality_{quality_column}"] = pd.to_numeric(valid[quality_column], errors="coerce").fillna(-1)

    valid = valid.sort_values(
        [
            "fotmob_player_id",
            "start_year",
            "_quality_stats_deep_feature_count",
            "_quality_minutes_played",
            "_quality_stats_tournament_match_score",
            "league_key",
            "source_row_id",
        ],
        ascending=[True, True, False, False, False, True, True],
        kind="mergesort",
    )
    duplicate_mask = valid.duplicated(["fotmob_player_id", "start_year"], keep="first")
    duplicate_rows = valid.loc[duplicate_mask].copy()
    duplicate_rows["exclusion_reason"] = "duplicate_player_year_lower_quality"
    duplicate_rows["exclusion_scope"] = "core23"
    deduplicated = valid.loc[~duplicate_mask].copy()

    deduplicated["row_id"] = (
        deduplicated["fotmob_player_id"]
        + "|"
        + deduplicated["start_year"].astype(str)
        + "|"
        + deduplicated["league_key"].astype(str)
    )
    partitions = deduplicated["fotmob_player_id"].map(lambda value: player_partition(value, seed))
    deduplicated["player_bucket"] = partitions.map(lambda item: item[0])
    deduplicated["player_partition"] = partitions.map(lambda item: item[1])

    normalized = normalize_feature_table(deduplicated, CORE23, min_cohort_size)
    excluded = pd.concat([initially_excluded, duplicate_rows], ignore_index=True, sort=False)
    excluded_columns = [
        column
        for column in (
            "source_row_id",
            "fotmob_player_id",
            "player_name",
            "team",
            "league_key",
            "source_season",
            "position",
            "minutes_played",
            "exclusion_scope",
            "exclusion_reason",
            "missing_features",
            "error",
        )
        if column in excluded.columns
    ]
    return normalized, deduplicated, excluded[excluded_columns]


def build_extended_rows(
    core_deduplicated: pd.DataFrame,
    min_cohort_size: int,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    require_columns(core_deduplicated, (spec.source for spec in EXTENDED7))
    extended = derive_features(core_deduplicated, EXTENDED7)
    extended_outputs = [spec.output for spec in EXTENDED7]
    missing = _missing_feature_names(extended, extended_outputs)
    excluded = extended.loc[missing.ne("")].copy()
    excluded["missing_features"] = missing.loc[missing.ne("")]
    excluded["exclusion_reason"] = "missing_extended_features"
    excluded["exclusion_scope"] = "extended30_only"
    complete = extended.loc[missing.eq("")].copy()
    normalized = normalize_feature_table(complete, (*CORE23, *EXTENDED7), min_cohort_size)
    columns = [
        column
        for column in (
            "source_row_id",
            "fotmob_player_id",
            "player_name",
            "team",
            "league_key",
            "source_season",
            "position",
            "minutes_played",
            "exclusion_scope",
            "exclusion_reason",
            "missing_features",
            "error",
        )
        if column in excluded.columns
    ]
    return normalized, excluded[columns]


def select_feature_columns(frame: pd.DataFrame, specs: Sequence[FeatureSpec]) -> pd.DataFrame:
    columns = [column for column in METADATA_COLUMNS if column in frame.columns]
    columns += [spec.output for spec in specs]
    columns += [f"pct_{spec.output}" for spec in specs]
    columns += [f"norm_{spec.output}" for spec in specs]
    return frame[columns].sort_values(["start_year", "league_key", "role", "player_name"], kind="mergesort")


def build_positive_pairs(
    core: pd.DataFrame,
    temporal_test_anchor_year: int,
    minimum_role_compatibility: float = 0.72,
) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    sorted_core = core.sort_values(["fotmob_player_id", "start_year", "row_id"], kind="mergesort")
    for player_id, group in sorted_core.groupby("fotmob_player_id", sort=True):
        records = group.to_dict("records")
        for anchor, positive in zip(records, records[1:]):
            if int(positive["start_year"]) - int(anchor["start_year"]) != 1:
                continue
            compatibility = role_compatibility(str(anchor["role"]), str(positive["role"]))
            if compatibility < minimum_role_compatibility:
                continue
            partition = str(anchor["player_partition"])
            if int(anchor["start_year"]) >= temporal_test_anchor_year:
                split = "temporal_test"
            elif partition in {"train", "validation"}:
                split = partition
            else:
                split = "history_holdout"
            pair_id = f"{anchor['row_id']}->{positive['row_id']}"
            confidence = math.sqrt(
                float(anchor["minute_reliability"]) * float(positive["minute_reliability"])
            ) * compatibility
            rows.append(
                {
                    "pair_id": pair_id,
                    "fotmob_player_id": player_id,
                    "player_name": anchor["player_name"],
                    "anchor_row_id": anchor["row_id"],
                    "positive_row_id": positive["row_id"],
                    "anchor_year": int(anchor["start_year"]),
                    "target_year": int(positive["start_year"]),
                    "anchor_league": anchor["league_key"],
                    "target_league": positive["league_key"],
                    "anchor_role": anchor["role"],
                    "target_role": positive["role"],
                    "role_compatibility": compatibility,
                    "cross_league": anchor["league_key"] != positive["league_key"],
                    "pair_confidence": confidence,
                    "player_bucket": int(anchor["player_bucket"]),
                    "player_partition": partition,
                    "split": split,
                }
            )
    pairs = pd.DataFrame(rows)
    if pairs.empty:
        return pairs
    early_seen = set(pairs.loc[pairs["split"].isin(["train", "validation"]), "fotmob_player_id"])
    pairs["player_seen_in_early_trainval"] = pairs["fotmob_player_id"].isin(early_seen)
    return pairs.sort_values(["anchor_year", "split", "pair_id"], kind="mergesort").reset_index(drop=True)


def _choose_deterministic_candidate(
    pool: pd.DataFrame,
    token: str,
    used_row_ids: set[str],
    seed: int,
) -> pd.Series | None:
    if pool.empty:
        return None
    available = pool.loc[~pool["row_id"].isin(used_row_ids)].sort_values("row_id", kind="mergesort")
    if available.empty:
        available = pool.sort_values("row_id", kind="mergesort")
    position = stable_int(token, seed) % len(available)
    return available.iloc[position]


def build_pair_examples(
    core: pd.DataFrame,
    pairs: pd.DataFrame,
    split: str,
    negatives_per_positive: int,
    seed: int,
) -> pd.DataFrame:
    eligible_pairs = pairs.loc[pairs["split"].eq(split)]
    core_by_id = core.set_index("row_id", drop=False)
    examples: list[dict[str, object]] = []
    for pair in eligible_pairs.to_dict("records"):
        positive = core_by_id.loc[pair["positive_row_id"]]
        base = {
            "pair_id": pair["pair_id"],
            "split": split,
            "query_row_id": pair["anchor_row_id"],
            "query_year": pair["anchor_year"],
            "candidate_year": pair["target_year"],
            "query_role": pair["anchor_role"],
            "candidate_role": pair["target_role"],
            "pair_confidence": pair["pair_confidence"],
        }
        examples.append(
            {
                **base,
                "example_id": f"{pair['pair_id']}|positive",
                "candidate_row_id": pair["positive_row_id"],
                "label": 1,
                "example_type": "observed_same_player_next_season",
            }
        )

        pool = core.loc[
            core["start_year"].eq(pair["target_year"])
            & core["role"].eq(pair["target_role"])
            & core["player_partition"].eq(pair["player_partition"])
            & core["fotmob_player_id"].ne(pair["fotmob_player_id"])
        ]
        used: set[str] = {str(pair["positive_row_id"])}
        for negative_index in range(negatives_per_positive):
            wants_cross_league = negative_index % 2 == 1
            candidate_pool = pool
            example_type = "proxy_role_matched_random"
            if wants_cross_league:
                cross_league = pool.loc[pool["league_key"].ne(positive["league_key"])]
                if not cross_league.empty:
                    candidate_pool = cross_league
                    example_type = "proxy_role_matched_cross_league"
                else:
                    example_type = "proxy_role_matched_random_fallback"
            candidate = _choose_deterministic_candidate(
                candidate_pool,
                f"{pair['pair_id']}|negative|{negative_index}|{example_type}",
                used,
                seed,
            )
            if candidate is None:
                continue
            candidate_row_id = str(candidate["row_id"])
            used.add(candidate_row_id)
            examples.append(
                {
                    **base,
                    "example_id": f"{pair['pair_id']}|negative|{negative_index}",
                    "candidate_row_id": candidate_row_id,
                    "candidate_role": candidate["role"],
                    "label": 0,
                    "example_type": example_type,
                }
            )
    columns = [
        "example_id",
        "pair_id",
        "split",
        "query_row_id",
        "candidate_row_id",
        "label",
        "example_type",
        "query_year",
        "candidate_year",
        "query_role",
        "candidate_role",
        "pair_confidence",
    ]
    return pd.DataFrame(examples, columns=columns)


def build_retrieval_queries(core: pd.DataFrame, pairs: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    temporal = pairs.loc[pairs["split"].eq("temporal_test")].copy()
    if temporal.empty:
        temporal["candidate_pool_size"] = pd.Series(dtype=int)
        return temporal, temporal.copy()
    pool_sizes: list[int] = []
    for pair in temporal.to_dict("records"):
        count = int(
            (
                core["start_year"].eq(pair["target_year"])
                & core["role"].eq(pair["target_role"])
                & core["fotmob_player_id"].ne(pair["fotmob_player_id"])
            ).sum()
        ) + 1
        pool_sizes.append(count)
    temporal["candidate_pool_size"] = pool_sizes
    temporal["evaluation_label"] = "observed_same_player_next_season"
    strict = temporal.loc[temporal["player_partition"].eq("strict_test")].copy()
    return temporal.reset_index(drop=True), strict.reset_index(drop=True)


def feature_manifest() -> pd.DataFrame:
    rows = []
    for set_name, specs, primary in (("Core23", CORE23, True), ("Extended7", EXTENDED7, False)):
        for spec in specs:
            rows.append(
                {
                    "feature_set": set_name,
                    "source_column": spec.source,
                    "output_feature": spec.output,
                    "transform": spec.transform,
                    "higher_is_better": spec.higher_is_better,
                    "normalization": "league-season-role midrank percentile; global season-role fallback; minute reliability shrinkage",
                    "model_column": f"norm_{spec.output}",
                    "primary_model": primary,
                    "description": spec.description,
                }
            )
    return pd.DataFrame(rows)


def make_quality_summary(
    source: pd.DataFrame,
    core: pd.DataFrame,
    extended: pd.DataFrame,
    excluded: pd.DataFrame,
    pairs: pd.DataFrame,
    train_examples: pd.DataFrame,
    validation_examples: pd.DataFrame,
    temporal: pd.DataFrame,
    strict: pd.DataFrame,
) -> pd.DataFrame:
    metrics: list[tuple[str, object]] = [
        ("source_rows", len(source)),
        ("source_unique_players", source["fotmob_player_id"].map(normalize_identifier).replace("", np.nan).nunique()),
        ("core23_rows", len(core)),
        ("core23_unique_players", core["fotmob_player_id"].nunique()),
        ("core23_source_coverage_pct", round(len(core) / len(source) * 100, 2) if len(source) else 0),
        ("extended30_rows", len(extended)),
        ("extended30_core_coverage_pct", round(len(extended) / len(core) * 100, 2) if len(core) else 0),
        ("excluded_core_rows", int(excluded["exclusion_scope"].eq("core23").sum()) if not excluded.empty else 0),
        ("excluded_extended_only_rows", int(excluded["exclusion_scope"].eq("extended30_only").sum()) if not excluded.empty else 0),
        ("positive_pairs_all", len(pairs)),
        ("positive_pairs_cross_league", int(pairs["cross_league"].sum()) if not pairs.empty else 0),
        ("train_positive_pairs", int(pairs["split"].eq("train").sum()) if not pairs.empty else 0),
        ("validation_positive_pairs", int(pairs["split"].eq("validation").sum()) if not pairs.empty else 0),
        ("history_holdout_pairs", int(pairs["split"].eq("history_holdout").sum()) if not pairs.empty else 0),
        ("temporal_test_queries", len(temporal)),
        ("temporal_strict_unseen_queries", len(strict)),
        ("train_pair_examples", len(train_examples)),
        ("validation_pair_examples", len(validation_examples)),
    ]
    return pd.DataFrame(metrics, columns=["metric", "value"])


def make_split_summary(
    pairs: pd.DataFrame,
    train_examples: pd.DataFrame,
    validation_examples: pd.DataFrame,
    temporal: pd.DataFrame,
    strict: pd.DataFrame,
) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for split in ("train", "validation", "history_holdout", "temporal_test"):
        subset = pairs.loc[pairs["split"].eq(split)] if not pairs.empty else pairs
        rows.append(
            {
                "dataset": "positive_pairs",
                "split": split,
                "rows": len(subset),
                "unique_players": subset["fotmob_player_id"].nunique() if not subset.empty else 0,
                "positive_examples": len(subset),
                "negative_examples": 0,
            }
        )
    for name, examples in (("train", train_examples), ("validation", validation_examples)):
        rows.append(
            {
                "dataset": "pair_examples",
                "split": name,
                "rows": len(examples),
                "unique_players": np.nan,
                "positive_examples": int(examples["label"].eq(1).sum()),
                "negative_examples": int(examples["label"].eq(0).sum()),
            }
        )
    for name, queries in (("temporal_test", temporal), ("temporal_strict_test", strict)):
        rows.append(
            {
                "dataset": "retrieval_queries",
                "split": name,
                "rows": len(queries),
                "unique_players": queries["fotmob_player_id"].nunique() if not queries.empty else 0,
                "positive_examples": len(queries),
                "negative_examples": np.nan,
            }
        )
    return pd.DataFrame(rows)


def write_output_readme(output_dir: Path, metadata: dict[str, object]) -> None:
    text = f"""# Learned Similarity experimental dataset

Generated at `{metadata['generated_at_utc']}` from a read-only historical snapshot.

## Primary experiment

Use `player_seasons_core23.csv` and the `norm_*` columns as model inputs. Player,
team, league, market-value and season columns are metadata only. Train with
`pair_examples_train.csv`, tune once with `pair_examples_validation.csv`, and
report final Recall@K, MRR and NDCG on `retrieval_queries_temporal_test.csv`.

The stricter `retrieval_queries_temporal_strict_test.csv` contains players that
never appear in train or validation and is the strongest leakage check.

## Important interpretation

Positive labels mean “the same player observed in the next adjacent season”.
Negative labels are deterministic role-matched proxy negatives, not expert
judgements that two players are genuinely dissimilar. Therefore the learned
method remains **Experimental** until it beats the fixed Similarity V2.1 baseline
on the untouched temporal tests.

Percentiles are calculated within league + season + role. Small cohorts fall
back to all leagues in the same season + role. Percentiles are shrunk toward 50
for low-minute players. This normalization uses only the candidate season's
feature distribution and never uses future labels.

## Reproducibility

* Input SHA-256: `{metadata['input_sha256']}`
* Seed: `{metadata['parameters']['seed']}`
* Minimum minutes: `{metadata['parameters']['min_minutes']}`
* Minimum league-season-role cohort: `{metadata['parameters']['min_cohort_size']}`
* Temporal anchor year: `{metadata['parameters']['temporal_test_anchor_year']}`
"""
    (output_dir / "README.md").write_text(text, encoding="utf-8")


def build_datasets(args: argparse.Namespace) -> dict[str, object]:
    input_path = Path(args.input).resolve()
    output_dir = Path(args.out_dir).resolve()
    if not input_path.exists():
        raise FileNotFoundError(f"Input CSV not found: {input_path}")
    output_dir.mkdir(parents=True, exist_ok=True)

    source = pd.read_csv(input_path, low_memory=False)
    core, core_deduplicated, excluded_core = prepare_core_rows(
        source,
        min_minutes=args.min_minutes,
        min_cohort_size=args.min_cohort_size,
        seed=args.seed,
    )
    extended, excluded_extended = build_extended_rows(core_deduplicated, args.min_cohort_size)
    excluded = pd.concat([excluded_core, excluded_extended], ignore_index=True, sort=False)
    pairs = build_positive_pairs(
        core,
        temporal_test_anchor_year=args.temporal_test_anchor_year,
        minimum_role_compatibility=args.minimum_role_compatibility,
    )
    train_examples = build_pair_examples(core, pairs, "train", args.negatives_per_positive, args.seed)
    validation_examples = build_pair_examples(
        core, pairs, "validation", args.negatives_per_positive, args.seed
    )
    temporal, strict = build_retrieval_queries(core, pairs)

    core_export = select_feature_columns(core, CORE23)
    extended_export = select_feature_columns(extended, (*CORE23, *EXTENDED7))
    manifest = feature_manifest()
    quality = make_quality_summary(
        source,
        core,
        extended,
        excluded,
        pairs,
        train_examples,
        validation_examples,
        temporal,
        strict,
    )
    splits = make_split_summary(pairs, train_examples, validation_examples, temporal, strict)

    outputs = {
        "player_seasons_core23.csv": core_export,
        "player_seasons_extended30.csv": extended_export,
        "positive_pairs_all.csv": pairs,
        "pair_examples_train.csv": train_examples,
        "pair_examples_validation.csv": validation_examples,
        "retrieval_queries_temporal_test.csv": temporal,
        "retrieval_queries_temporal_strict_test.csv": strict,
        "excluded_rows.csv": excluded,
        "feature_manifest.csv": manifest,
        "quality_summary.csv": quality,
        "split_summary.csv": splits,
    }
    for filename, frame in outputs.items():
        frame.to_csv(output_dir / filename, index=False, encoding="utf-8-sig")

    metadata: dict[str, object] = {
        "schema_version": "learned-similarity-dataset-v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "input_path": str(input_path),
        "input_sha256": file_sha256(input_path),
        "parameters": {
            "min_minutes": args.min_minutes,
            "min_cohort_size": args.min_cohort_size,
            "temporal_test_anchor_year": args.temporal_test_anchor_year,
            "minimum_role_compatibility": args.minimum_role_compatibility,
            "negatives_per_positive": args.negatives_per_positive,
            "seed": args.seed,
        },
        "feature_sets": {
            "Core23": [asdict(spec) for spec in CORE23],
            "Extended7": [asdict(spec) for spec in EXTENDED7],
        },
        "row_counts": {filename: len(frame) for filename, frame in outputs.items()},
        "label_policy": {
            "positive": "same FotMob player observed in the immediately following season",
            "negative": "deterministic exact-role proxy player from the positive target season",
            "warning": "proxy negatives are not expert-labelled dissimilarity judgements",
        },
        "split_policy": {
            "player_partition": "SHA-256 deterministic 70/15/15 train/validation/strict-test",
            "temporal_test": f"adjacent pairs with anchor year >= {args.temporal_test_anchor_year}",
            "strict_test": "temporal-test players assigned to strict-test and absent from train/validation",
        },
    }
    (output_dir / "build_metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    write_output_readme(output_dir, metadata)
    return metadata


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default=str(DEFAULT_INPUT), help="Combined historical player-season CSV")
    parser.add_argument("--out-dir", default=str(DEFAULT_OUTPUT), help="Output directory")
    parser.add_argument("--min-minutes", type=float, default=90.0)
    parser.add_argument("--min-cohort-size", type=int, default=8)
    parser.add_argument("--temporal-test-anchor-year", type=int, default=2024)
    parser.add_argument("--minimum-role-compatibility", type=float, default=0.72)
    parser.add_argument("--negatives-per-positive", type=int, default=2)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)
    if args.min_minutes <= 0:
        parser.error("--min-minutes must be greater than zero")
    if args.min_cohort_size < 2:
        parser.error("--min-cohort-size must be at least 2")
    if not 0 <= args.minimum_role_compatibility <= 1:
        parser.error("--minimum-role-compatibility must be between 0 and 1")
    if args.negatives_per_positive < 0:
        parser.error("--negatives-per-positive cannot be negative")
    return args


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    metadata = build_datasets(args)
    counts = metadata["row_counts"]
    print(f"Saved learned-similarity datasets to: {Path(args.out_dir).resolve()}")
    print(f"Core23 player-seasons: {counts['player_seasons_core23.csv']}")
    print(f"Extended30 player-seasons: {counts['player_seasons_extended30.csv']}")
    print(f"Positive adjacent-season pairs: {counts['positive_pairs_all.csv']}")
    print(f"Temporal test queries: {counts['retrieval_queries_temporal_test.csv']}")
    print(f"Strict unseen-player queries: {counts['retrieval_queries_temporal_strict_test.csv']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
