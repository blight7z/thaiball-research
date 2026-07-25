from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from pipeline_common import (
    ATTACKING_POSITION_ALIASES,
    DEFAULT_OUTPUT_DIR,
    DESTINATION_LEAGUE_RATINGS,
    LABEL_COLUMNS,
    NOTEAM_FULL55,
    POSITION_CODES,
    QUOTA_CODES,
    canonical_league,
    clean_season,
    ensure_columns,
    normalize_text,
    resolve_player_inputs,
    safe_divide,
    season_start_year,
    stable_id,
    standardize_position,
    to_number,
    write_json,
)


CORE_NUMERIC_COLUMNS = {
    "input_age_at_transfer",
    "input_old_league_rating",
    "input_old_league_tier",
    "input_old_league_global_rank",
    "input_transfer_fee_eur",
    "input_market_value_eur",
    "match_score",
    "before_goals",
    "before_assists",
    "before_matches",
    "before_started",
    "before_minutes",
    "before_rating",
    "before_xg",
    "before_xgot",
    "before_xa",
    "before_shots",
    "before_shots_on_target",
    "before_chances_created",
    "before_big_chances_created",
    "before_touches",
    "before_touches_in_opposition_box",
    "after_goals",
    "after_assists",
    "after_matches",
    "after_started",
    "after_minutes",
}

REQUIRED_COLUMNS = {
    "input_player_name",
    "input_position",
    "input_season",
    "input_new_team",
    "input_new_league",
    "input_old_club",
}

NON_NUMERIC_STAT_TOKENS = (
    "season",
    "source",
    "reason",
    "relation",
    "tournament_name",
    "has_deep_stats",
)


def parse_bool(series: pd.Series) -> pd.Series:
    if pd.api.types.is_bool_dtype(series):
        return series.astype("boolean")
    mapped = series.astype("string").str.strip().str.lower().map(
        {"true": True, "1": True, "yes": True, "false": False, "0": False, "no": False}
    )
    return mapped.astype("boolean")


def long_player_stats_to_wide(frame: pd.DataFrame) -> pd.DataFrame:
    """Convert the scraper's two-row before/after format to one transfer event row."""
    if "season_relation" not in frame.columns:
        return frame
    relations = set(frame["season_relation"].dropna().astype(str).unique())
    if not {"before_transfer", "after_transfer"}.issubset(relations):
        raise ValueError(f"Unsupported season_relation values: {sorted(relations)}")
    if "source_index" not in frame.columns:
        raise ValueError("Long player data requires source_index.")

    relation_position = frame.columns.get_loc("season_relation")
    base_columns = list(frame.columns[:relation_position])
    relation_columns = list(frame.columns[relation_position + 1 :])
    drop_suffixes = ("_percentile_per90", "_percentile", "_format", "_group")
    relation_columns = [column for column in relation_columns if not column.endswith(drop_suffixes)]

    base = frame[base_columns].groupby("source_index", sort=False, as_index=False).first()
    result = base.set_index("source_index")
    for relation, prefix in (("before_transfer", "before"), ("after_transfer", "after")):
        subset = frame.loc[frame["season_relation"] == relation, ["source_index", *relation_columns]].copy()
        if subset["source_index"].duplicated().any():
            raise ValueError(f"Duplicate {relation} rows found for the same source_index.")
        subset = subset.set_index("source_index")
        subset = subset.rename(columns={column: f"{prefix}_{column}" for column in relation_columns})
        result = result.join(subset, how="left")
    return result.reset_index()


def load_players(paths: list[Path]) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for path in paths:
        frame = pd.read_csv(path, low_memory=False)
        source_schema = "long_before_after" if "season_relation" in frame.columns else "wide_model_ready"
        frame = long_player_stats_to_wide(frame)
        missing = sorted(REQUIRED_COLUMNS - set(frame.columns))
        if missing:
            raise ValueError(f"{path} is missing required columns: {missing}")
        frame["source_file"] = str(path)
        frame["source_schema"] = source_schema
        frame["source_row_number"] = np.arange(2, len(frame) + 2)
        frames.append(frame)
    return pd.concat(frames, ignore_index=True, sort=False)


def convert_types(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [str(column).strip() for column in df.columns]
    for column in df.columns:
        is_stat = column.startswith(("before_", "after_")) and not any(
            token in column for token in NON_NUMERIC_STAT_TOKENS
        )
        if column in CORE_NUMERIC_COLUMNS or is_stat:
            df[column] = to_number(df[column])

    for column in ("before_stats_season_exact", "after_stats_season_exact"):
        if column in df.columns:
            df[column] = parse_bool(df[column])

    df["input_season"] = df["input_season"].map(clean_season)
    if "transfer_join_date" in df.columns:
        parsed = pd.to_datetime(df["transfer_join_date"], errors="coerce")
        df["transfer_join_date"] = parsed.dt.strftime("%Y-%m-%d").where(parsed.notna(), df["transfer_join_date"])
    return df


def clean_impossible_values(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    df = df.copy()
    report: dict[str, int] = {}

    if "input_age_at_transfer" in df.columns:
        invalid = df["input_age_at_transfer"].notna() & ~df["input_age_at_transfer"].between(14, 50)
        report["invalid_age_values_set_missing"] = int(invalid.sum())
        df.loc[invalid, "input_age_at_transfer"] = np.nan

    for column in [c for c in df.columns if c in {"before_rating", "after_rating"}]:
        invalid = df[column].notna() & ~df[column].between(0, 10)
        report[f"invalid_{column}_set_missing"] = int(invalid.sum())
        df.loc[invalid, column] = np.nan

    percent_columns = [
        column
        for column in df.columns
        if column.endswith(("_accuracy", "_success_rate", "_save_percentage"))
        and not column.endswith("_per90")
    ]
    for column in percent_columns:
        invalid = df[column].notna() & ~df[column].between(0, 100)
        report[f"invalid_{column}_set_missing"] = int(invalid.sum())
        df.loc[invalid, column] = np.nan

    nonnegative_columns = [
        column
        for column in df.columns
        if column.startswith(("before_", "after_"))
        and pd.api.types.is_numeric_dtype(df[column])
        and column not in {"before_goal_difference", "after_goal_difference"}
    ]
    invalid_negative = pd.Series(False, index=df.index)
    for column in nonnegative_columns:
        invalid = df[column].notna() & (df[column] < 0)
        invalid_negative |= invalid
        df.loc[invalid, column] = np.nan
    report["rows_with_negative_stats_set_missing"] = int(invalid_negative.sum())
    return df, report


def deduplicate_events(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, int]]:
    df = df.copy()
    player_identity = df.get("fotmob_player_id", pd.Series(index=df.index, dtype="object")).astype("string")
    player_identity = player_identity.where(player_identity.notna() & player_identity.ne(""), df["input_player_name"])

    df["duplicate_group_id"] = [
        stable_id(parts, prefix="dup_")
        for parts in zip(
            player_identity,
            df["input_season"],
            df["input_old_club"],
            df["input_new_team"],
        )
    ]
    df["duplicate_group_size"] = df.groupby("duplicate_group_id")["duplicate_group_id"].transform("size")

    status_score = df.get("match_status", pd.Series(index=df.index, dtype="object")).astype("string").str.lower().map(
        {"high": 4.0, "medium": 3.0, "low": 2.0, "error": 0.0}
    ).fillna(1.0)
    match_score = to_number(df.get("match_score", pd.Series(index=df.index, dtype="float64"))).fillna(0)
    exact_score = pd.Series(0.0, index=df.index)
    for column in ("before_stats_season_exact", "after_stats_season_exact"):
        if column in df.columns:
            exact_score += parse_bool(df[column]).fillna(False).astype(float)
    completeness_columns = [
        column
        for column in (
            "before_minutes",
            "before_rating",
            "before_goals_per90",
            "before_xg_per90",
            "after_minutes",
            "after_rating",
            "after_goals",
            "after_assists",
        )
        if column in df.columns
    ]
    completeness = df[completeness_columns].notna().sum(axis=1) if completeness_columns else 0
    df["dedup_quality_score"] = status_score * 1000 + match_score * 10 + exact_score * 5 + completeness
    df["_load_order"] = np.arange(len(df))
    df = df.sort_values(
        ["duplicate_group_id", "dedup_quality_score", "_load_order"],
        ascending=[True, False, True],
        kind="stable",
    )
    removed = df[df.duplicated("duplicate_group_id", keep="first")].copy()
    kept = df.drop_duplicates("duplicate_group_id", keep="first").copy()
    kept["transfer_event_id"] = kept["duplicate_group_id"].str.replace("dup_", "evt_", regex=False)
    kept = kept.sort_values("_load_order", kind="stable").drop(columns="_load_order")
    removed = removed.sort_values("_load_order", kind="stable").drop(columns="_load_order")
    return kept, removed, {
        "duplicate_groups": int((kept["duplicate_group_size"] > 1).sum()),
        "duplicate_rows_removed": int(len(removed)),
    }


def add_identity_and_context(df: pd.DataFrame, destination_rating: float | None) -> pd.DataFrame:
    df = df.copy()
    player_identity = df.get("fotmob_player_id", pd.Series(index=df.index, dtype="object")).astype("string")
    player_identity = player_identity.where(player_identity.notna() & player_identity.ne(""), df["input_player_name"])
    df["group_player_id"] = [stable_id([value], prefix="player_") for value in player_identity]

    df["position_code"] = df["input_position"].map(standardize_position)
    for code in POSITION_CODES:
        df[f"position_is_{code.lower()}"] = (df["position_code"] == code).astype("int8")
    df["role_is_striker"] = df["position_code"].isin(["ST", "CF", "SS"]).astype("int8")
    df["role_is_attacking_midfielder"] = (df["position_code"] == "AMF").astype("int8")
    df["role_is_winger"] = df["position_code"].isin(["LW", "RW"]).astype("int8")

    quota = df.get("input_quota_status", pd.Series(index=df.index, dtype="object")).map(normalize_text)
    quota = quota.replace({"thai player": "thai", "asean quota": "asean", "foreign player": "foreign"})
    for code in QUOTA_CODES:
        df[f"quota_is_{code}"] = (quota == code).astype("int8")

    df["season_start_year"] = df["input_season"].map(season_start_year)
    df["destination_league_key"] = df["input_new_league"].map(canonical_league)
    if destination_rating is None:
        df["destination_league_rating"] = df["destination_league_key"].map(DESTINATION_LEAGUE_RATINGS)
    else:
        df["destination_league_rating"] = float(destination_rating)
    df["feat_league_strength_gap"] = df["input_old_league_rating"] - df["destination_league_rating"]
    df["feat_league_strength_gap_abs"] = df["feat_league_strength_gap"].abs()
    return df


def add_player_features(df: pd.DataFrame) -> pd.DataFrame:
    df = ensure_columns(
        df.copy(),
        [
            "before_goals",
            "before_assists",
            "before_matches",
            "before_started",
            "before_minutes",
            "before_shots",
            "before_shots_on_target",
            "before_xg",
            "after_goals",
            "after_assists",
            "after_matches",
            "after_started",
            "after_minutes",
        ],
    )
    before_90 = df["before_minutes"] / 90.0
    before_gc = df[["before_goals", "before_assists"]].sum(axis=1, min_count=1)
    df["feat_before_goal_contributions_per90"] = safe_divide(before_gc, before_90)
    df["feat_before_minutes_ratio"] = safe_divide(df["before_minutes"], df["before_matches"] * 90).clip(0, 1)
    df["feat_before_starts_ratio"] = safe_divide(df["before_started"], df["before_matches"]).clip(0, 1)
    df["feat_before_shot_accuracy"] = safe_divide(df["before_shots_on_target"], df["before_shots"])
    df["feat_before_xg_per_shot"] = safe_divide(df["before_xg"], df["before_shots"])
    df["feat_before_goal_minus_xg_per90"] = safe_divide(df["before_goals"] - df["before_xg"], before_90)
    df["feat_age_peak_distance_abs"] = (df["input_age_at_transfer"] - 27.0).abs()
    return ensure_columns(df, NOTEAM_FULL55)


def add_labels_and_weights(df: pd.DataFrame, min_goal_minutes: float) -> pd.DataFrame:
    df = df.copy()
    df["label_minutes_ratio_raw"] = safe_divide(df["after_minutes"], df["after_matches"] * 90)
    df["label_starts_ratio_raw"] = safe_divide(df["after_started"], df["after_matches"])
    df["minutes_label_was_clipped"] = df["label_minutes_ratio_raw"].notna() & ~df["label_minutes_ratio_raw"].between(0, 1)
    df["starts_label_was_clipped"] = df["label_starts_ratio_raw"].notna() & ~df["label_starts_ratio_raw"].between(0, 1)
    df["label_minutes_ratio"] = df["label_minutes_ratio_raw"].clip(0, 1)
    df["label_starts_ratio"] = df["label_starts_ratio_raw"].clip(0, 1)

    after_gc = df[["after_goals", "after_assists"]].sum(axis=1, min_count=1)
    df["label_goal_contributions_per90"] = safe_divide(after_gc * 90, df["after_minutes"])
    df["valid_minutes_label"] = df["label_minutes_ratio"].notna()
    df["valid_starts_label"] = df["label_starts_ratio"].notna()
    df["valid_goal_contributions_label"] = (
        df["label_goal_contributions_per90"].notna() & (df["after_minutes"] >= min_goal_minutes)
    )
    df.loc[~df["valid_goal_contributions_label"], "label_goal_contributions_per90"] = np.nan

    status = df.get("match_status", pd.Series(index=df.index, dtype="object")).astype("string").str.lower()
    df["sample_weight_match_quality"] = status.map({"high": 1.0, "medium": 0.8, "low": 0.5}).fillna(0.25)
    df["sample_weight_before_reliability"] = np.sqrt((df["before_minutes"] / 900.0).clip(0, 1)).clip(0.10, 1.0)
    df["sample_weight_goal_label_reliability"] = np.sqrt((df["after_minutes"] / 900.0).clip(0, 1)).clip(0.10, 1.0)
    return df


def add_eligibility(
    df: pd.DataFrame,
    accepted_statuses: list[str],
    min_match_score: float | None,
    min_before_minutes: float,
    recommended_before_minutes: float,
    attacking_only: bool,
) -> pd.DataFrame:
    df = df.copy()
    status = df.get("match_status", pd.Series(index=df.index, dtype="object")).astype("string").str.lower()
    df["eligible_match_status"] = status.isin([value.lower() for value in accepted_statuses])
    if min_match_score is None:
        df["eligible_match_score"] = True
    else:
        df["eligible_match_score"] = df["match_score"].fillna(-np.inf) >= min_match_score
    df["eligible_position"] = df["position_code"].notna() if attacking_only else True
    df["eligible_before_exposure"] = df["before_minutes"].fillna(0) >= min_before_minutes
    df["eligible_any_label"] = df[LABEL_COLUMNS].notna().any(axis=1)
    criteria = [
        "eligible_match_status",
        "eligible_match_score",
        "eligible_position",
        "eligible_before_exposure",
        "eligible_any_label",
    ]
    df["is_dataset_eligible"] = df[criteria].all(axis=1)
    df["is_recommended_quality"] = df["is_dataset_eligible"] & (
        df["before_minutes"].fillna(0) >= recommended_before_minutes
    )

    reasons: list[str] = []
    reason_map = {
        "eligible_match_status": "match_status_not_accepted",
        "eligible_match_score": "match_score_below_minimum",
        "eligible_position": "not_attacking_position",
        "eligible_before_exposure": "insufficient_before_minutes",
        "eligible_any_label": "no_valid_label",
    }
    for _, row in df[criteria].iterrows():
        reasons.append(";".join(reason for column, reason in reason_map.items() if not bool(row[column])))
    df["exclusion_reasons"] = reasons
    return df


def build_reports(
    df: pd.DataFrame,
    eligible: pd.DataFrame,
    recommended: pd.DataFrame,
    duplicate_report: dict[str, int],
    value_report: dict[str, int],
    raw_rows: int,
    inputs: list[Path],
    args: argparse.Namespace,
) -> tuple[dict[str, Any], pd.DataFrame, pd.DataFrame]:
    summary: dict[str, Any] = {
        "player_inputs": [str(path) for path in inputs],
        "raw_rows_loaded": raw_rows,
        "rows_after_event_deduplication": int(len(df)),
        **duplicate_report,
        **value_report,
        "dataset_eligible_rows": int(len(eligible)),
        "recommended_quality_rows": int(len(recommended)),
        "unique_players_eligible": int(eligible["group_player_id"].nunique()),
        "repeated_player_rows_eligible": int(eligible.duplicated("group_player_id", keep=False).sum()),
        "accepted_match_statuses": args.match_status,
        "min_before_minutes": args.min_before_minutes,
        "recommended_before_minutes": args.recommended_before_minutes,
        "min_goal_minutes": args.min_goal_minutes,
        "attacking_only": not args.all_positions,
    }
    for label in LABEL_COLUMNS:
        values = eligible[label]
        summary[f"{label}_non_null"] = int(values.notna().sum())
        summary[f"{label}_mean"] = float(values.mean()) if values.notna().any() else None
        summary[f"{label}_median"] = float(values.median()) if values.notna().any() else None

    reason_counts = (
        df.loc[~df["is_dataset_eligible"], "exclusion_reasons"]
        .str.split(";")
        .explode()
        .replace("", np.nan)
        .dropna()
        .value_counts()
        .rename_axis("reason")
        .reset_index(name="rows")
    )
    feature_quality = pd.DataFrame(
        {
            "column": NOTEAM_FULL55 + LABEL_COLUMNS,
            "non_null_rows": [int(eligible[column].notna().sum()) for column in NOTEAM_FULL55 + LABEL_COLUMNS],
            "missing_rows": [int(eligible[column].isna().sum()) for column in NOTEAM_FULL55 + LABEL_COLUMNS],
            "missing_rate": [float(eligible[column].isna().mean()) for column in NOTEAM_FULL55 + LABEL_COLUMNS],
            "unique_values": [int(eligible[column].nunique(dropna=True)) for column in NOTEAM_FULL55 + LABEL_COLUMNS],
        }
    )
    return summary, reason_counts, feature_quality


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Clean FotMob transfer rows without losing repeated player transfers.")
    parser.add_argument("--player-input", nargs="+", type=Path, default=None, help="CSV file(s) or directories.")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--match-status", nargs="+", default=["high", "medium"])
    parser.add_argument("--min-match-score", type=float, default=None)
    parser.add_argument("--min-before-minutes", type=float, default=1.0)
    parser.add_argument("--recommended-before-minutes", type=float, default=90.0)
    parser.add_argument("--min-goal-minutes", type=float, default=450.0)
    parser.add_argument("--destination-rating", type=float, default=None)
    parser.add_argument("--all-positions", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    inputs = resolve_player_inputs(args.player_input)
    out_dir = args.out_dir.expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    raw = load_players(inputs)
    raw_rows = len(raw)
    typed = convert_types(raw)
    typed, value_report = clean_impossible_values(typed)
    deduped, duplicates_removed, duplicate_report = deduplicate_events(typed)
    enriched = add_identity_and_context(deduped, args.destination_rating)
    enriched = add_player_features(enriched)
    enriched = add_labels_and_weights(enriched, args.min_goal_minutes)
    enriched = add_eligibility(
        enriched,
        accepted_statuses=args.match_status,
        min_match_score=args.min_match_score,
        min_before_minutes=args.min_before_minutes,
        recommended_before_minutes=args.recommended_before_minutes,
        attacking_only=not args.all_positions,
    )

    eligible = enriched[enriched["is_dataset_eligible"]].copy()
    recommended = enriched[enriched["is_recommended_quality"]].copy()
    excluded = enriched[~enriched["is_dataset_eligible"]].copy()

    summary, reason_counts, feature_quality = build_reports(
        enriched,
        eligible,
        recommended,
        duplicate_report,
        value_report,
        raw_rows,
        inputs,
        args,
    )

    enriched.to_csv(out_dir / "cleaned_transfer_events_all.csv", index=False, encoding="utf-8-sig")
    eligible.to_csv(out_dir / "cleaned_transfer_events_eligible.csv", index=False, encoding="utf-8-sig")
    recommended.to_csv(out_dir / "cleaned_transfer_events_recommended.csv", index=False, encoding="utf-8-sig")
    excluded.to_csv(out_dir / "excluded_transfer_events.csv", index=False, encoding="utf-8-sig")
    duplicates_removed.to_csv(out_dir / "duplicate_events_removed.csv", index=False, encoding="utf-8-sig")
    reason_counts.to_csv(out_dir / "exclusion_reason_counts.csv", index=False, encoding="utf-8-sig")
    feature_quality.to_csv(out_dir / "cleaned_column_quality.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame([{"metric": key, "value": value} for key, value in summary.items() if not isinstance(value, list)]).to_csv(
        out_dir / "cleaning_summary.csv", index=False, encoding="utf-8-sig"
    )
    write_json(out_dir / "cleaning_report.json", summary)

    print(f"Player input files: {len(inputs)}")
    print(f"Raw rows: {raw_rows}")
    print(f"Unique transfer events: {len(enriched)}")
    print(f"Eligible rows (>= {args.min_before_minutes:g} before minutes): {len(eligible)}")
    print(f"Recommended rows (>= {args.recommended_before_minutes:g} before minutes): {len(recommended)}")
    print(f"Output: {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
