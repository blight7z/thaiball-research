from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd


CLEAN_DIR = Path(__file__).resolve().parent
CODE_ROOT = CLEAN_DIR.parent
DEFAULT_OUTPUT_DIR = CLEAN_DIR / "output"
PLAYER_READY_FILENAME = "fotmob_player_transfer_stats_model_ready.csv"

ATTACKING_POSITION_ALIASES = {
    "st": "ST",
    "striker": "ST",
    "centre forward": "CF",
    "center forward": "CF",
    "cf": "CF",
    "ss": "SS",
    "second striker": "SS",
    "am": "AMF",
    "amf": "AMF",
    "attacking midfield": "AMF",
    "lw": "LW",
    "left winger": "LW",
    "rw": "RW",
    "right winger": "RW",
}

POSITION_CODES = ("ST", "CF", "SS", "AMF", "LW", "RW")
QUOTA_CODES = ("thai", "asean", "foreign")

# These values are editable assumptions, not labels learned from after-transfer data.
DESTINATION_LEAGUE_RATINGS = {
    "thai league 1": 67.18,
    "premier league": 87.90,
}

LABEL_COLUMNS = [
    "label_minutes_ratio",
    "label_starts_ratio",
    "label_goal_contributions_per90",
]

WEIGHT_COLUMNS = [
    "sample_weight_match_quality",
    "sample_weight_before_reliability",
    "sample_weight_goal_label_reliability",
]

ID_COLUMNS = [
    "transfer_event_id",
    "group_player_id",
    "source_index",
    "input_player_name",
    "fotmob_player_id",
    "input_position",
    "position_code",
    "input_age_at_transfer",
    "input_nationality",
    "input_quota_status",
    "input_season",
    "input_new_team",
    "input_new_league",
    "input_old_club",
    "input_old_country",
    "input_old_league",
    "transfer_join_date",
    "transfer_type",
    "match_status",
    "match_score",
    "is_recommended_quality",
]

# The no-team full set intentionally contains exactly 55 pre-transfer features.
NOTEAM_FULL55 = [
    "input_age_at_transfer",
    "input_old_league_rating",
    "input_old_league_tier",
    "input_old_league_global_rank",
    "destination_league_rating",
    "feat_league_strength_gap",
    "feat_league_strength_gap_abs",
    "season_start_year",
    "position_is_st",
    "position_is_cf",
    "position_is_ss",
    "position_is_amf",
    "position_is_lw",
    "position_is_rw",
    "quota_is_thai",
    "quota_is_asean",
    "quota_is_foreign",
    "before_matches",
    "before_started",
    "before_minutes",
    "before_rating",
    "before_goals_per90",
    "before_assists_per90",
    "before_xg_per90",
    "before_xgot_per90",
    "before_xa_per90",
    "before_shots_per90",
    "before_shots_on_target_per90",
    "before_chances_created_per90",
    "before_big_chances_created_per90",
    "before_accurate_passes_per90",
    "before_pass_accuracy",
    "before_successful_crosses_per90",
    "before_cross_accuracy",
    "before_dribbles_per90",
    "before_dribbles_success_rate",
    "before_duels_won_per90",
    "before_aerials_won_per90",
    "before_touches_per90",
    "before_touches_in_opposition_box_per90",
    "before_dispossessed_per90",
    "before_fouls_won_per90",
    "before_defensive_actions_per90",
    "before_tackles_per90",
    "before_interceptions_per90",
    "before_recoveries_per90",
    "before_possession_won_final_3rd_per90",
    "before_yellow_cards_per90",
    "feat_before_goal_contributions_per90",
    "feat_before_minutes_ratio",
    "feat_before_starts_ratio",
    "feat_before_shot_accuracy",
    "feat_before_xg_per_shot",
    "feat_before_goal_minus_xg_per90",
    "feat_age_peak_distance_abs",
]

NOTEAM_CORE15 = [
    "input_age_at_transfer",
    "input_old_league_rating",
    "destination_league_rating",
    "feat_league_strength_gap",
    "before_minutes",
    "before_rating",
    "before_goals_per90",
    "before_assists_per90",
    "before_shots_per90",
    "before_shots_on_target_per90",
    "before_chances_created_per90",
    "before_touches_in_opposition_box_per90",
    "before_dribbles_per90",
    "feat_before_goal_contributions_per90",
    "feat_before_starts_ratio",
]

NOTEAM_EXPANDED25 = NOTEAM_CORE15 + [
    "before_xgot_per90",
    "before_shots_on_target_per90",
    "before_accurate_passes_per90",
    "before_pass_accuracy",
    "before_successful_crosses_per90",
    "before_dribbles_per90",
    "before_duels_won_per90",
    "before_dispossessed_per90",
    "feat_before_minutes_ratio",
    "feat_before_shot_accuracy",
]

TEAM_FEATURES = [
    "team_fotmob_rating",
    "team_goals_per_match",
    "team_goals_conceded_per_match",
    "team_goal_difference_per_match",
    "team_average_possession",
    "team_big_chances_per_match",
    "team_big_chances_missed_per_match",
    "team_expected_goals_per_match",
    "team_xg_conceded_per_match",
    "team_xg_difference_per_match",
    "team_accurate_passes_per_match",
    "team_accurate_crosses_per_match",
    "team_shots_on_target_per_match",
    "team_touches_in_opposition_box_per_match",
    "team_tackles_per_match",
    "team_interceptions_per_match",
    "team_possession_won_final_3rd_per_match",
    "team_clean_sheets_per_match",
    "team_set_piece_goals_per_match",
    "team_set_piece_goals_conceded_per_match",
]

TEAM_INTERACTIONS = [
    "fit_goal_scoring_x_team_xg",
    "fit_creation_x_team_big_chances",
    "fit_xa_x_team_scoring",
    "fit_dribbling_x_team_possession",
    "fit_box_touch_x_team_box_entries",
    "fit_pressing_x_team_final_third_wins",
]

# Small, low-missing feature set for the final Thai/EPL research datasets.
# The three role flags avoid treating ST/CF/winger names as an ordinal number.
RESEARCH_PLAYER_CORE15 = [
    "input_age_at_transfer",
    "input_old_league_rating",
    "destination_league_rating",
    "before_minutes",
    "before_rating",
    "before_goals_per90",
    "before_assists_per90",
    "before_shots_per90",
    "before_chances_created_per90",
    "before_touches_in_opposition_box_per90",
    "feat_before_starts_ratio",
    "feat_before_goal_contributions_per90",
    "role_is_striker",
    "role_is_attacking_midfielder",
    "role_is_winger",
]

RESEARCH_TEAM_CORE8 = [
    "team_fotmob_rating",
    "team_goals_per_match",
    "team_goals_conceded_per_match",
    "team_goal_difference_per_match",
    "team_average_possession",
    "team_big_chances_per_match",
    "team_accurate_passes_per_match",
    "team_shots_on_target_per_match",
]


if (
    len(NOTEAM_CORE15) != 15
    or len(NOTEAM_EXPANDED25) != 25
    or len(NOTEAM_FULL55) != 55
    or len(RESEARCH_PLAYER_CORE15) != 15
    or len(RESEARCH_TEAM_CORE8) != 8
):
    raise RuntimeError("Feature-set sizes must remain Core15, Expanded25, and Full55.")


def is_missing(value: Any) -> bool:
    return value is None or (isinstance(value, float) and math.isnan(value))


def normalize_text(value: Any) -> str:
    if is_missing(value):
        return ""
    text = unicodedata.normalize("NFKD", str(value).strip().lower())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.replace("&", " and ")
    text = re.sub(r"[^0-9a-z]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


TEAM_NAME_ALIASES = {
    "khon kaen united": "khonkaen united",
    "lamphun warriors": "lamphun warrior",
    "muangthong united": "muang thong united",
    "nakhonpathom united": "nakhon pathom",
    "nakhon ratchasima mazda": "nakhon ratchasima",
    "nakhonratchasima mazda": "nakhon ratchasima",
    "nakhonratchasima": "nakhon ratchasima",
    "nongbua pitchaya": "nong bua pitchaya",
    "pt prachuap": "prachuap",
    "ratchaburi mitr phol": "ratchaburi",
    "singha chiangrai united": "chiangrai united",
    "true bangkok united": "bangkok united",
    "afc bournemouth": "bournemouth",
}


def normalize_team_name(value: Any) -> str:
    text = normalize_text(value)
    text = re.sub(r"\b(fc|cf|afc|sc|club|football)\b", " ", text)
    text = re.sub(r"\b(19|20)\d{2}\b", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return TEAM_NAME_ALIASES.get(text, text)


def canonical_league(value: Any) -> str:
    text = normalize_text(value)
    if text in {"thai league", "thai league 1", "thaileague", "thaileague 1"}:
        return "thai league 1"
    if text in {"premier league", "english premier league", "epl"}:
        return "premier league"
    return text


def clean_season(value: Any) -> str:
    if is_missing(value):
        return ""
    text = str(value).strip().replace("/", "-")
    match = re.search(r"((?:19|20)\d{2})\D+((?:19|20)\d{2})", text)
    return f"{match.group(1)}-{match.group(2)}" if match else text


def season_from_filename(path: Path) -> str:
    match = re.search(r"((?:19|20)\d{2})-((?:19|20)\d{2})", path.name)
    return f"{match.group(1)}-{match.group(2)}" if match else ""


def season_start_year(value: Any) -> float:
    season = clean_season(value)
    match = re.match(r"((?:19|20)\d{2})", season)
    return float(match.group(1)) if match else np.nan


def previous_season(value: Any) -> str:
    season = clean_season(value)
    match = re.fullmatch(r"((?:19|20)\d{2})-((?:19|20)\d{2})", season)
    if not match:
        return season
    return f"{int(match.group(1)) - 1}-{int(match.group(2)) - 1}"


def standardize_position(value: Any) -> str | float:
    return ATTACKING_POSITION_ALIASES.get(normalize_text(value), np.nan)


def to_number(series: pd.Series) -> pd.Series:
    if pd.api.types.is_numeric_dtype(series):
        return pd.to_numeric(series, errors="coerce").replace([np.inf, -np.inf], np.nan)
    cleaned = series.astype("string").str.strip().str.replace(",", "", regex=False)
    cleaned = cleaned.str.replace("%", "", regex=False)
    cleaned = cleaned.replace({"": pd.NA, "-": pd.NA, "None": pd.NA, "nan": pd.NA})
    return pd.to_numeric(cleaned, errors="coerce").replace([np.inf, -np.inf], np.nan)


def safe_divide(numerator: Any, denominator: Any) -> pd.Series:
    numerator_s = pd.to_numeric(numerator, errors="coerce")
    denominator_s = pd.to_numeric(denominator, errors="coerce").replace(0, np.nan)
    return (numerator_s / denominator_s).replace([np.inf, -np.inf], np.nan)


def stable_id(parts: Iterable[Any], prefix: str = "") -> str:
    payload = "|".join(normalize_text(value) for value in parts)
    digest = hashlib.sha1(payload.encode("utf-8")).hexdigest()[:16]
    return f"{prefix}{digest}"


def ensure_columns(df: pd.DataFrame, columns: Iterable[str]) -> pd.DataFrame:
    for column in columns:
        if column not in df.columns:
            df[column] = np.nan
    return df


def existing_columns(df: pd.DataFrame, columns: Iterable[str]) -> list[str]:
    return [column for column in columns if column in df.columns]


def write_lines(path: Path, values: Iterable[str]) -> None:
    path.write_text("\n".join(values) + "\n", encoding="utf-8")


def write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def find_default_player_input() -> Path:
    root = CODE_ROOT / "RawData" / "Fotmob" / "DataPlayer"
    preferred = root / "output_test111" / PLAYER_READY_FILENAME
    if preferred.exists():
        return preferred
    candidates = list(root.rglob(PLAYER_READY_FILENAME))
    return max(candidates, key=lambda p: p.stat().st_mtime) if candidates else preferred


def resolve_player_inputs(values: list[Path] | None) -> list[Path]:
    values = values or [find_default_player_input()]
    result: list[Path] = []
    for value in values:
        path = value.expanduser().resolve()
        if path.is_dir():
            result.extend(sorted(path.rglob(PLAYER_READY_FILENAME)))
        elif path.is_file():
            result.append(path)
        else:
            raise FileNotFoundError(f"Player input not found: {path}")
    unique = list(dict.fromkeys(result))
    if not unique:
        raise FileNotFoundError("No player model-ready CSV files were found.")
    return unique
