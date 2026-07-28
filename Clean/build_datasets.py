from __future__ import annotations

import argparse
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from pipeline_common import (
    CODE_ROOT,
    DEFAULT_OUTPUT_DIR,
    ID_COLUMNS,
    LABEL_COLUMNS,
    NOTEAM_CORE15,
    NOTEAM_EXPANDED25,
    NOTEAM_FULL55,
    TEAM_FEATURES,
    TEAM_INTERACTIONS,
    WEIGHT_COLUMNS,
    canonical_league,
    clean_season,
    ensure_columns,
    existing_columns,
    normalize_team_name,
    previous_season,
    safe_divide,
    season_from_filename,
    stable_id,
    to_number,
    write_json,
    write_lines,
)


TEAM_DIRECT_RENAME = {
    "fotmob_rating": "team_fotmob_rating",
    "goals_per_match": "team_goals_per_match",
    "goals_conceded_per_match": "team_goals_conceded_per_match",
    "average_possession": "team_average_possession",
    "accurate_passes_per_match": "team_accurate_passes_per_match",
    "accurate_crosses_per_match": "team_accurate_crosses_per_match",
    "shots_on_target_per_match": "team_shots_on_target_per_match",
    "tackles_per_match": "team_tackles_per_match",
    "interceptions_per_match": "team_interceptions_per_match",
    "possession_won_final_3rd_per_match": "team_possession_won_final_3rd_per_match",
}

TEAM_TOTAL_TO_PER_MATCH = {
    "big_chances": "team_big_chances_per_match",
    "big_chances_missed": "team_big_chances_missed_per_match",
    "expected_goals": "team_expected_goals_per_match",
    "xg_conceded": "team_xg_conceded_per_match",
    "xg_difference": "team_xg_difference_per_match",
    "touches_in_opposition_box": "team_touches_in_opposition_box_per_match",
    "clean_sheets": "team_clean_sheets_per_match",
    "set_piece_goals": "team_set_piece_goals_per_match",
    "set_piece_goals_conceded": "team_set_piece_goals_conceded_per_match",
}


def discover_team_files(values: list[Path] | None) -> list[Path]:
    values = values or [CODE_ROOT / "RawData" / "Fotmob" / "DataTeam"]
    result: list[Path] = []
    for value in values:
        path = value.expanduser().resolve()
        if path.is_file():
            result.append(path)
            continue
        if not path.is_dir():
            raise FileNotFoundError(f"Team input not found: {path}")
        for candidate in sorted(path.rglob("*.csv")):
            name = candidate.name.lower()
            if "long" in name or "all_seasons" in name:
                continue
            result.append(candidate)
    return list(dict.fromkeys(result))


def load_team_data(paths: list[Path]) -> tuple[pd.DataFrame, pd.DataFrame]:
    frames: list[pd.DataFrame] = []
    audit_rows: list[dict[str, Any]] = []
    for path in paths:
        try:
            frame = pd.read_csv(path, low_memory=False)
        except Exception as exc:
            audit_rows.append({"source_file": str(path), "used": False, "reason": f"read_error: {exc}"})
            continue
        if not {"team_name", "season"}.issubset(frame.columns):
            audit_rows.append({"source_file": str(path), "used": False, "reason": "not_a_wide_team_file"})
            continue

        internal_seasons = sorted(frame["season"].dropna().astype(str).map(clean_season).unique().tolist())
        filename_season = season_from_filename(path)
        season_conflict = bool(filename_season and internal_seasons and internal_seasons != [filename_season])
        if filename_season:
            frame["season"] = filename_season
        else:
            frame["season"] = frame["season"].map(clean_season)

        frame["team_source_file"] = str(path)
        frame["team_season_from_filename"] = filename_season or ""
        frame["team_season_conflict_fixed"] = season_conflict
        frames.append(frame)
        audit_rows.append(
            {
                "source_file": str(path),
                "used": True,
                "rows": len(frame),
                "internal_seasons": ";".join(internal_seasons),
                "filename_season": filename_season,
                "season_conflict_fixed": season_conflict,
            }
        )

    if not frames:
        return pd.DataFrame(), pd.DataFrame(audit_rows)

    team = pd.concat(frames, ignore_index=True, sort=False)
    team["season"] = team["season"].map(clean_season)
    team["team_league_key"] = team.get("league", pd.Series(index=team.index, dtype="object")).map(canonical_league)
    team["team_name_key"] = team["team_name"].map(normalize_team_name)

    nonnumeric = {
        "team_id",
        "team_name",
        "team_color",
        "league",
        "season",
        "team_source_file",
        "team_season_from_filename",
        "team_season_conflict_fixed",
        "team_league_key",
        "team_name_key",
    }
    for column in team.columns:
        if column not in nonnumeric:
            team[column] = to_number(team[column])

    metric_columns = [column for column in set(TEAM_DIRECT_RENAME) | set(TEAM_TOTAL_TO_PER_MATCH) if column in team.columns]
    team["_team_completeness"] = team[metric_columns].notna().sum(axis=1) if metric_columns else 0
    team = team.sort_values("_team_completeness", ascending=False, kind="stable")
    team["team_duplicate_source_count"] = team.groupby(
        ["team_league_key", "season", "team_name_key"], dropna=False
    )["team_name_key"].transform("size")
    team = team.drop_duplicates(["team_league_key", "season", "team_name_key"], keep="first").copy()
    team = team.drop(columns="_team_completeness")
    team["team_record_id"] = [
        stable_id(parts, prefix="team_")
        for parts in zip(team["team_league_key"], team["season"], team["team_name_key"])
    ]

    matches_played = to_number(team.get("matches_played", pd.Series(index=team.index, dtype="float64")))
    for source, target in TEAM_DIRECT_RENAME.items():
        team[target] = to_number(team[source]) if source in team.columns else np.nan
    for source, target in TEAM_TOTAL_TO_PER_MATCH.items():
        team[target] = safe_divide(team[source], matches_played) if source in team.columns else np.nan
    team["team_goal_difference_per_match"] = team["team_goals_per_match"] - team["team_goals_conceded_per_match"]
    return ensure_columns(team, TEAM_FEATURES), pd.DataFrame(audit_rows)


def best_team_match(
    team_name_key: str,
    league_key: str,
    source_season: str,
    team: pd.DataFrame,
    fuzzy_threshold: float,
    fuzzy_margin: float,
) -> dict[str, Any]:
    candidates = team[(team["team_league_key"] == league_key) & (team["season"] == source_season)]
    if candidates.empty:
        return {
            "team_record_id": np.nan,
            "team_match_method": "unmatched_no_league_season",
            "team_match_score": np.nan,
            "team_match_second_score": np.nan,
        }

    exact = candidates[candidates["team_name_key"] == team_name_key]
    if not exact.empty:
        return {
            "team_record_id": exact.iloc[0]["team_record_id"],
            "team_match_method": "exact_normalized",
            "team_match_score": 1.0,
            "team_match_second_score": np.nan,
        }

    scored = [
        (SequenceMatcher(None, team_name_key, candidate_key).ratio(), row)
        for candidate_key, (_, row) in zip(candidates["team_name_key"], candidates.iterrows())
    ]
    scored.sort(key=lambda pair: pair[0], reverse=True)
    best_score, best_row = scored[0]
    second_score = scored[1][0] if len(scored) > 1 else 0.0
    if best_score >= fuzzy_threshold and best_score - second_score >= fuzzy_margin:
        return {
            "team_record_id": best_row["team_record_id"],
            "team_match_method": "fuzzy_reviewable",
            "team_match_score": best_score,
            "team_match_second_score": second_score,
        }
    return {
        "team_record_id": np.nan,
        "team_match_method": "unmatched_below_threshold",
        "team_match_score": best_score,
        "team_match_second_score": second_score,
    }


def match_team_features(
    players: pd.DataFrame,
    team: pd.DataFrame,
    season_policy: str,
    fuzzy_threshold: float,
    fuzzy_margin: float,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    players = players.copy()
    players["team_source_season"] = (
        players["input_season"].map(previous_season) if season_policy == "previous" else players["input_season"].map(clean_season)
    )
    players["team_input_name_key"] = players["input_new_team"].map(normalize_team_name)
    players["destination_league_key"] = players.get(
        "destination_league_key", players["input_new_league"].map(canonical_league)
    )

    audit_rows: list[dict[str, Any]] = []
    if team.empty:
        for _, row in players.iterrows():
            audit_rows.append(
                {
                    "transfer_event_id": row["transfer_event_id"],
                    "input_new_team": row["input_new_team"],
                    "destination_league_key": row["destination_league_key"],
                    "input_season": row["input_season"],
                    "team_source_season": row["team_source_season"],
                    "team_record_id": np.nan,
                    "team_match_method": "unmatched_no_team_data",
                    "team_match_score": np.nan,
                    "team_match_second_score": np.nan,
                }
            )
    else:
        for _, row in players.iterrows():
            match = best_team_match(
                row["team_input_name_key"],
                row["destination_league_key"],
                row["team_source_season"],
                team,
                fuzzy_threshold,
                fuzzy_margin,
            )
            audit_rows.append(
                {
                    "transfer_event_id": row["transfer_event_id"],
                    "input_new_team": row["input_new_team"],
                    "team_input_name_key": row["team_input_name_key"],
                    "destination_league_key": row["destination_league_key"],
                    "input_season": row["input_season"],
                    "team_source_season": row["team_source_season"],
                    **match,
                }
            )

    audit = pd.DataFrame(audit_rows)
    team_payload_columns = [
        "team_record_id",
        "team_name",
        "team_name_key",
        "team_source_file",
        "team_duplicate_source_count",
        *TEAM_FEATURES,
    ]
    team_payload = team[existing_columns(team, team_payload_columns)].copy() if not team.empty else pd.DataFrame(
        columns=team_payload_columns
    )
    audit = audit.merge(team_payload, on="team_record_id", how="left")
    audit = audit.rename(columns={"team_name": "matched_team_name"})
    audit["team_matched"] = audit["team_record_id"].notna()

    merged = players.merge(
        audit[
            existing_columns(
                audit,
                [
                    "transfer_event_id",
                    "team_source_season",
                    "team_match_method",
                    "team_match_score",
                    "team_match_second_score",
                    "matched_team_name",
                    "team_matched",
                    *TEAM_FEATURES,
                ],
            )
        ],
        on="transfer_event_id",
        how="left",
        suffixes=("", "_audit"),
        validate="one_to_one",
    )
    if "team_source_season_audit" in merged.columns:
        merged = merged.drop(columns="team_source_season_audit")
    return ensure_columns(merged, TEAM_FEATURES), audit


def add_team_interactions(df: pd.DataFrame) -> pd.DataFrame:
    df = ensure_columns(df.copy(), TEAM_FEATURES)
    df["fit_goal_scoring_x_team_xg"] = df["before_goals_per90"] * df["team_expected_goals_per_match"]
    df["fit_creation_x_team_big_chances"] = (
        df["before_chances_created_per90"] * df["team_big_chances_per_match"]
    )
    df["fit_xa_x_team_scoring"] = df["before_xa_per90"] * df["team_goals_per_match"]
    df["fit_dribbling_x_team_possession"] = df["before_dribbles_per90"] * df["team_average_possession"] / 100.0
    df["fit_box_touch_x_team_box_entries"] = (
        df["before_touches_in_opposition_box_per90"] * df["team_touches_in_opposition_box_per_match"]
    )
    df["fit_pressing_x_team_final_third_wins"] = (
        df["before_possession_won_final_3rd_per90"] * df["team_possession_won_final_3rd_per_match"]
    )
    return ensure_columns(df, TEAM_INTERACTIONS)


def select_dataset(df: pd.DataFrame, features: list[str], include_team_meta: bool = False) -> pd.DataFrame:
    label_flags = ["valid_minutes_label", "valid_starts_label", "valid_goal_contributions_label"]
    team_meta = [
        "team_source_season",
        "team_match_method",
        "team_match_score",
        "matched_team_name",
        "team_matched",
    ] if include_team_meta else []
    columns = list(
        dict.fromkeys(
            existing_columns(df, ID_COLUMNS)
            + features
            + existing_columns(df, LABEL_COLUMNS + label_flags + WEIGHT_COLUMNS + team_meta)
        )
    )
    dataset = ensure_columns(df.copy(), features)[columns].copy()
    return dataset


def validate_no_leakage(feature_sets: dict[str, list[str]], datasets: dict[str, pd.DataFrame]) -> dict[str, Any]:
    feature_leaks: dict[str, list[str]] = {}
    for name, features in feature_sets.items():
        feature_leaks[name] = [
            feature
            for feature in features
            if feature.startswith("after_") or feature.startswith("label_") or feature.startswith("valid_")
        ]
    duplicate_events = {
        name: int(dataset.duplicated("transfer_event_id").sum()) for name, dataset in datasets.items()
    }
    leaked_dataset_columns = {
        name: [column for column in dataset.columns if column.startswith("after_")]
        for name, dataset in datasets.items()
    }
    audit = {
        "feature_leaks": feature_leaks,
        "after_columns_in_datasets": leaked_dataset_columns,
        "duplicate_transfer_events": duplicate_events,
        "passed": not any(feature_leaks.values())
        and not any(leaked_dataset_columns.values())
        and not any(duplicate_events.values()),
    }
    if not audit["passed"]:
        raise RuntimeError(f"Dataset validation failed: {audit}")
    return audit


def make_feature_manifest(
    noteam: pd.DataFrame,
    with_team: pd.DataFrame,
    feature_sets: dict[str, list[str]],
) -> pd.DataFrame:
    all_features = list(dict.fromkeys(feature for values in feature_sets.values() for feature in values))
    rows: list[dict[str, Any]] = []
    for feature in all_features:
        target = with_team if feature in TEAM_FEATURES + TEAM_INTERACTIONS else noteam
        rows.append(
            {
                "feature": feature,
                "feature_group": (
                    "team_interaction"
                    if feature in TEAM_INTERACTIONS
                    else "team"
                    if feature in TEAM_FEATURES
                    else "player_context"
                ),
                "missing_rate": float(target[feature].isna().mean()) if feature in target.columns and len(target) else np.nan,
                "non_null_rows": int(target[feature].notna().sum()) if feature in target.columns else 0,
                **{f"in_{name}": feature in values for name, values in feature_sets.items()},
            }
        )
    return pd.DataFrame(rows)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build leakage-safe no-team and with-team training datasets.")
    parser.add_argument(
        "--clean-input",
        type=Path,
        default=DEFAULT_OUTPUT_DIR / "cleaned_transfer_events_eligible.csv",
    )
    parser.add_argument("--team-input", nargs="+", type=Path, default=None, help="Team CSV file(s) or directories.")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--team-season-policy", choices=["previous", "same"], default="previous")
    parser.add_argument("--fuzzy-threshold", type=float, default=0.86)
    parser.add_argument("--fuzzy-margin", type=float, default=0.08)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    clean_input = args.clean_input.expanduser().resolve()
    if not clean_input.exists():
        raise FileNotFoundError(f"Clean input not found: {clean_input}. Run clean_data.py first.")
    out_dir = args.out_dir.expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    players = pd.read_csv(clean_input, low_memory=False)
    players = ensure_columns(players, NOTEAM_FULL55 + LABEL_COLUMNS + WEIGHT_COLUMNS)
    if players["transfer_event_id"].duplicated().any():
        raise ValueError("clean_input contains duplicate transfer_event_id values.")

    noteam = select_dataset(players, NOTEAM_FULL55)
    noteam_recommended = noteam[noteam["is_recommended_quality"].fillna(False).astype(bool)].copy()

    team_paths = discover_team_files(args.team_input)
    team, team_source_audit = load_team_data(team_paths)
    players_with_team, team_match_audit = match_team_features(
        players,
        team,
        season_policy=args.team_season_policy,
        fuzzy_threshold=args.fuzzy_threshold,
        fuzzy_margin=args.fuzzy_margin,
    )
    players_with_team = add_team_interactions(players_with_team)
    with_team_features = NOTEAM_FULL55 + TEAM_FEATURES + TEAM_INTERACTIONS
    with_team = select_dataset(players_with_team, with_team_features, include_team_meta=True)
    with_team_matched = with_team[with_team["team_matched"].fillna(False).astype(bool)].copy()
    with_team_recommended = with_team[
        with_team["is_recommended_quality"].fillna(False).astype(bool)
        & with_team["team_matched"].fillna(False).astype(bool)
    ].copy()

    with_team_core15 = NOTEAM_CORE15[:10] + TEAM_FEATURES[:5]
    with_team_expanded25 = NOTEAM_CORE15 + TEAM_FEATURES[:10]
    feature_sets = {
        "noteam_core15": NOTEAM_CORE15,
        "noteam_expanded25": NOTEAM_EXPANDED25,
        "noteam_full55": NOTEAM_FULL55,
        "with_team_core15": with_team_core15,
        "with_team_expanded25": with_team_expanded25,
        "with_team_full81": with_team_features,
    }
    datasets = {
        "noteam": noteam,
        "noteam_recommended": noteam_recommended,
        "with_team": with_team,
        "with_team_matched": with_team_matched,
        "with_team_recommended": with_team_recommended,
    }
    leakage_audit = validate_no_leakage(feature_sets, datasets)
    manifest = make_feature_manifest(noteam, with_team, feature_sets)

    for name, dataset in datasets.items():
        dataset.to_csv(out_dir / f"dataset_{name}.csv", index=False, encoding="utf-8-sig")
    for name, features in feature_sets.items():
        write_lines(out_dir / f"features_{name}.txt", features)

    team_source_audit.to_csv(out_dir / "team_source_audit.csv", index=False, encoding="utf-8-sig")
    team_match_audit.to_csv(out_dir / "team_match_audit.csv", index=False, encoding="utf-8-sig")
    manifest.to_csv(out_dir / "feature_manifest.csv", index=False, encoding="utf-8-sig")
    write_lines(out_dir / "label_columns.txt", LABEL_COLUMNS)
    write_lines(out_dir / "group_column.txt", ["group_player_id"])
    write_lines(out_dir / "sample_weight_columns.txt", WEIGHT_COLUMNS)
    write_json(out_dir / "leakage_audit.json", leakage_audit)

    report = {
        "clean_input": str(clean_input),
        "team_files_discovered": len(team_paths),
        "team_rows_after_deduplication": int(len(team)),
        "team_season_policy": args.team_season_policy,
        "same_season_leakage_warning": args.team_season_policy == "same",
        "noteam_rows": int(len(noteam)),
        "noteam_recommended_rows": int(len(noteam_recommended)),
        "with_team_rows": int(len(with_team)),
        "with_team_matched_rows": int(len(with_team_matched)),
        "with_team_recommended_rows": int(len(with_team_recommended)),
        "team_match_rate": float(with_team["team_matched"].fillna(False).mean()) if len(with_team) else 0.0,
        "unique_players": int(noteam["group_player_id"].nunique()),
        "repeated_player_rows": int(noteam.duplicated("group_player_id", keep=False).sum()),
        "feature_set_sizes": {name: len(features) for name, features in feature_sets.items()},
        "missing_values_left_unimputed": True,
        "imputation_note": "Impute inside each GroupKFold training fold; never impute the complete dataset before splitting.",
        "leakage_audit_passed": leakage_audit["passed"],
    }
    write_json(out_dir / "dataset_report.json", report)
    pd.DataFrame([{"metric": key, "value": value} for key, value in report.items() if not isinstance(value, dict)]).to_csv(
        out_dir / "dataset_summary.csv", index=False, encoding="utf-8-sig"
    )

    print(f"No-team rows: {len(noteam)} (recommended: {len(noteam_recommended)})")
    print(f"With-team matched rows: {len(with_team_matched)} / {len(with_team)}")
    print(f"Feature sets: Core15, Expanded25, Full55; with-team full={len(with_team_features)}")
    print(f"Leakage audit passed: {leakage_audit['passed']}")
    print(f"Output: {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

