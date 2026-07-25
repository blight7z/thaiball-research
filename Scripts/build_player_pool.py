"""Build api/data/players.json from Thai and multi-league current-player CSVs.

Sources: the dedicated Thai League export plus every per-league current-player
CSV discovered below ``output_current_leagues/<league>/``.  The root-level
combined multi-league CSV is deliberately not read because it contains the
same rows as the per-league files.
Output: api/data/players.json (normalized records with before_* stats)

แปลงค่า raw stats → per90 และ derive quota จาก nationality
ให้ตรงกับ schema ที่โมเดลต้องการ (features.py)

Run:  python -m scripts.build_player_pool
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import warnings
from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parents[1]
THAI_SRC = (
    REPO / "RawData" / "Fotmob" / "DataPlayer" / "output_thaileague"
    / "thaileague_player_current_season_stats.csv"
)
MULTI_ROOT = (
    REPO / "RawData" / "Fotmob" / "DataPlayer" / "output_current_leagues"
)
# Old exports did not always carry source metadata.  Keep their previous
# defaults so rebuilding an existing five-league dataset remains compatible;
# newly added leagues are expected to provide source_league/source_country/
# source_season in their CSV rows.
LEGACY_MULTI_DEFAULTS: dict[str, tuple[str, str, str]] = {
    "epl": ("English Premier League", "England", "2025-2026"),
    "j1": ("J1 League", "Japan", "2026"),
    "k1": ("K League 1", "Korea Republic", "2026"),
    "k2": ("K League 2", "Korea Republic", "2026"),
    "csl": ("Chinese Super League", "China PR", "2026"),
}
LEGACY_MULTI_ORDER = tuple(LEGACY_MULTI_DEFAULTS)
OUT = REPO / "api" / "data" / "players.json"

# nationality → quota_status mapping
ASEAN_COUNTRIES = {
    "thailand", "singapore", "malaysia", "vietnam", "indonesia",
    "myanmar", "philippines", "brunei darussalam", "laos", "cambodia",
    "timor-leste",
}

COUNTRY_CONTINENT = {
    # Europe
    "england": "Europe", "spain": "Europe", "germany": "Europe",
    "italy": "Europe", "france": "Europe", "netherlands": "Europe",
    "portugal": "Europe", "belgium": "Europe",
    # Asia
    "thailand": "Asia", "japan": "Asia", "korea republic": "Asia",
    "china pr": "Asia", "saudi arabia": "Asia",
    "united arab emirates": "Asia", "qatar": "Asia",
    # Americas
    "usa": "North America", "mexico": "North America",
    "canada": "North America", "costa rica": "North America",
    "brazil": "South America", "argentina": "South America",
    "colombia": "South America", "chile": "South America",
    "uruguay": "South America", "ecuador": "South America",
    # Africa / Oceania (geographic grouping, not football confederation)
    "egypt": "Africa", "morocco": "Africa", "south africa": "Africa",
    "algeria": "Africa", "tunisia": "Africa", "australia": "Oceania",
}


# CSV column name → before_* feature name (สำหรับ stats ที่ต้องคำนวณ per90)
# format: (csv_col, before_feature_name)
RAW_TO_PER90 = [
    ("goals", "before_goals"),
    ("assists", "before_assists"),
    ("chances_created", "before_chances_created"),
    ("shots", "before_shots"),
    ("shots_on_target", "before_shots_on_target"),
    ("touches", "before_touches"),
    ("touches_in_opposition_box", "before_touches_in_opposition_box"),
    ("successful_dribbles", "before_dribbles"),
    ("successful_passes", "before_accurate_passes"),
    ("accurate_long_balls", "before_accurate_long_balls"),
    ("successful_crosses", "before_successful_crosses"),
    ("tackles", "before_tackles"),
    ("interceptions", "before_interceptions"),
    ("recoveries", "before_recoveries"),
    ("duels_won", "before_duels_won"),
    ("aerial_duels_won", "before_aerials_won"),
    ("fouls_committed", "before_fouls_committed"),
    ("fouls_won", "before_fouls_won"),
    ("dispossessed", "before_dispossessed"),
    ("dribbled_past", "before_dribbled_past"),
    ("clean_sheets", "before_clean_sheets"),
    ("yellow_cards", "before_yellow_cards"),
    ("red_cards", "before_red_cards"),
    ("defensive_contributions", "before_defensive_actions"),
    ("blocked_shots", "before_blocked_shots"),
    ("clearances", "before_clearances"),
    ("goals_conceded_while_on_pitch", "before_goals_conceded_while_on_pitch"),
    ("xg_against_while_on_pitch", "before_xg_against"),
    ("expected_goals_xg", "before_xg"),
    ("xg_on_target_xgot", "before_xgot"),
    ("non_penalty_xg", "before_npxg"),
    ("expected_assists_xa", "before_xa"),
    ("headed_shots", "before_headed_shots"),
    ("big_chances_created", "before_big_chances_created"),
]

# CSV column (percentage) → before_* feature name (ค่า % ไม่ต้องหาร per90)
PCT_MAP = {
    "successful_dribbles_pct": "before_dribbles_success_rate",
    "successful_passes_pct": "before_pass_accuracy",
    "accurate_long_balls_pct": "before_long_ball_accuracy",
    "successful_crosses_pct": "before_cross_accuracy",
    "duels_won_pct": "before_duels_won_pct",
    "aerial_duels_won_pct": "before_aerials_won_pct",
}


def _num(v):
    """Coerce to float or None."""
    try:
        if pd.isna(v):
            return None
        x = float(v)
        return None if pd.isna(x) else x
    except (TypeError, ValueError):
        return None


def _str(v) -> str:
    """Coerce to a clean string: empty string for NaN/None."""
    if v is None:
        return ""
    try:
        if pd.isna(v):
            return ""
    except (TypeError, ValueError):
        pass
    s = str(v).strip()
    return "" if s.lower() == "nan" else s


def _season_recency(value) -> tuple[int, int, int]:
    """Return a sortable football-season key.

    The first value is the season's final year.  A calendar season wins a tie
    against a split season ending in the same year, so ``2026`` is newer than
    ``2025-2026``.  The final value makes ordering deterministic for unusual
    labels that share an end year.
    """
    text = _str(value)
    if not text:
        return (0, 0, 0)

    raw_years = re.findall(r"(?<!\d)(\d{4}|\d{2})(?!\d)", text)
    if not raw_years:
        return (0, 0, 0)

    years = [int(year) if len(year) == 4 else 2000 + int(year) for year in raw_years]
    if len(years) == 1:
        year = years[0]
        return (year, 1, year)

    start, end = years[0], years[-1]
    # Handles compact labels such as 1999/00 without affecting modern 25/26.
    if end < start:
        while end < start:
            end += 100
    return (end, 0, start)


def _truth_quality(value) -> int:
    """Rank true > unknown > false for optional quality metadata."""
    text = _str(value).casefold()
    if not text:
        return 1
    if text in {"true", "1", "1.0", "yes", "y"}:
        return 2
    if text in {"false", "0", "0.0", "no", "n"}:
        return 0
    return 1


def _clean_identifier(value) -> str:
    return _str(value).removesuffix(".0")


def _team_name_key(value) -> str:
    return "".join(char for char in _str(value).casefold() if char.isalnum())


def _current_team_match_quality(row: pd.Series) -> int:
    """Rank an explicit stats-team/current-team match when metadata exists."""
    stats_team_id = _clean_identifier(row.get("stats_team_id"))
    current_team_id = _clean_identifier(row.get("profile_current_team_id"))
    if stats_team_id and current_team_id:
        return 3 if stats_team_id == current_team_id else 0

    stats_team = _team_name_key(row.get("stats_team"))
    current_team = _team_name_key(row.get("profile_current_team"))
    if stats_team and current_team:
        return 2 if stats_team == current_team else 0

    # Missing metadata is neutral: preferable to a known mismatch, but below
    # an observed id/name match.
    return 1


def _duplicate_row_quality(row: pd.Series) -> tuple[int, int, int, int, int]:
    """Quality key used only for duplicate FotMob ids across source files."""
    stats_season = _season_recency(row.get("stats_season"))
    if stats_season == (0, 0, 0):
        source_season = (
            _str(row.get("source_season")) or _str(row.get("_default_season"))
        )
        stats_season = _season_recency(source_season)
    return (
        *stats_season,
        _truth_quality(row.get("stats_season_exact")),
        _current_team_match_quality(row),
    )


def _preferred_fotmob_rows(df: pd.DataFrame) -> dict[str, int]:
    """Map each FotMob id to its best usable row position.

    Strict ``>`` replacement deliberately keeps the original source order
    when every quality signal ties, retaining the historical Thai precedence.
    """
    preferred: dict[str, int] = {}
    qualities: dict[str, tuple[int, int, int, int, int]] = {}
    for position, (_, row) in enumerate(df.iterrows()):
        name = _str(row.get("player_name"))
        if not name or _str(row.get("error")) or not _attacking_position(row):
            continue
        fotmob_id = _clean_identifier(row.get("fotmob_player_id"))
        if not fotmob_id:
            continue
        quality = _duplicate_row_quality(row)
        if fotmob_id not in qualities or quality > qualities[fotmob_id]:
            preferred[fotmob_id] = position
            qualities[fotmob_id] = quality
    return preferred


def _name_id(name: str, idx: int) -> str:
    base = name.lower().strip().replace(" ", "-").replace(".", "").replace("'", "")
    return base or f"player-{idx}"


def _derive_quota(nationality: str | None) -> str:
    if not nationality or (isinstance(nationality, float) and pd.isna(nationality)):
        return "foreign"
    nat = str(nationality).strip().lower()
    if nat == "thailand":
        return "thai"
    if nat in ASEAN_COUNTRIES:
        return "asean"
    return "foreign"


def _safe_div(a: float | None, b: float | None) -> float | None:
    if a is None or b is None or b == 0:
        return None
    return a / b


ATTACKING_POSITION_MAP = {
    "striker": "Striker",
    "forward": "Striker",
    "centre-forward": "Striker",
    "centre forward": "Striker",
    "center-forward": "Striker",
    "center forward": "Striker",
    "second striker": "Second Striker",
    "left winger": "Left Winger",
    "left midfielder": "Left Winger",
    "left midfield": "Left Winger",
    "right winger": "Right Winger",
    "right midfielder": "Right Winger",
    "right midfield": "Right Winger",
    "attacking midfielder": "Attacking Midfielder",
    "attacking midfield": "Attacking Midfielder",
    "attacking mid": "Attacking Midfielder",
    "midfielder": "Attacking Midfielder",
}


def _attacking_position(row: pd.Series) -> str | None:
    primary = _str(row.get("position")).lower()
    if primary in ATTACKING_POSITION_MAP:
        return ATTACKING_POSITION_MAP[primary]
    for raw in _str(row.get("all_positions")).split(","):
        label = raw.strip().lower()
        if label in ATTACKING_POSITION_MAP:
            return ATTACKING_POSITION_MAP[label]
    return None


def _source_specs(
    thai_src: Path | None = None,
    multi_root: Path | None = None,
) -> list[tuple[Path, str, str, str]]:
    """Return source CSVs in a stable order without reading combined output.

    Thai remains the first source, preserving its precedence when the same
    FotMob player also appears in a discovered league export.  Multi-league
    sources are ordered by their relative path so builds are reproducible on
    every filesystem.
    """
    thai_path = THAI_SRC if thai_src is None else Path(thai_src)
    root = MULTI_ROOT if multi_root is None else Path(multi_root)
    specs: list[tuple[Path, str, str, str]] = [
        (thai_path, "Thai League 1", "Thailand", "2025-2026"),
    ]

    if not root.exists():
        return specs

    def source_order(path: Path) -> tuple[int, int, str]:
        league_key = path.parent.name.casefold()
        relative = path.relative_to(root).as_posix().casefold()
        try:
            legacy_index = LEGACY_MULTI_ORDER.index(league_key)
        except ValueError:
            return (1, len(LEGACY_MULTI_ORDER), relative)
        return (0, legacy_index, relative)

    candidates = sorted(
        (
            path
            for path in root.glob("*/*_player_current_season_stats.csv")
            if path.is_file()
            and path.name != "multileague_player_current_season_stats.csv"
        ),
        key=source_order,
    )
    seen_paths: set[str] = set()
    for path in candidates:
        # resolve(strict=False) also normalizes case/segments on Windows.  It
        # prevents a duplicated source from entering via a directory link.
        canonical = str(path.resolve(strict=False)).casefold()
        if canonical in seen_paths:
            continue
        seen_paths.add(canonical)
        league_key = path.parent.name.casefold()
        league, country, season = LEGACY_MULTI_DEFAULTS.get(
            league_key, ("", "", "")
        )
        specs.append((path, league, country, season))
    return specs


def _source_rows(
    thai_src: Path | None = None,
    multi_root: Path | None = None,
) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for path, league, country, season in _source_specs(thai_src, multi_root):
        if not path.exists():
            continue
        try:
            frame = pd.read_csv(path)
        except (
            pd.errors.EmptyDataError,
            pd.errors.ParserError,
            UnicodeError,
            OSError,
        ) as exc:
            warnings.warn(
                f"Skipping unreadable current-player CSV {path}: {exc}",
                RuntimeWarning,
                stacklevel=2,
            )
            continue
        if frame.empty:
            warnings.warn(
                f"Skipping empty current-player CSV {path}: no data rows",
                RuntimeWarning,
                stacklevel=2,
            )
            continue
        frame.columns = [str(c).strip() for c in frame.columns]
        frame["_default_league"] = league
        frame["_default_country"] = country
        frame["_default_season"] = season
        frame["_source_path"] = str(path)
        frames.append(frame)
    if not frames:
        sys.exit("ERROR: no current-player source CSVs were found")
    return pd.concat(frames, ignore_index=True, sort=False)


def build(
    thai_src: Path | None = None,
    multi_root: Path | None = None,
) -> list[dict]:
    df = _source_rows(thai_src, multi_root)
    preferred_fotmob_rows = _preferred_fotmob_rows(df)

    players: list[dict] = []
    seen_ids: set[str] = set()
    seen_fotmob_ids: set[str] = set()
    seen_people: set[tuple[str, str]] = set()

    for idx, (_, row) in enumerate(df.iterrows()):
        name = _str(row.get("player_name"))
        if not name or _str(row.get("error")):
            continue

        position = _attacking_position(row)
        if not position:
            continue

        fotmob_id = _clean_identifier(row.get("fotmob_player_id"))
        if fotmob_id and preferred_fotmob_rows.get(fotmob_id) != idx:
            continue
        if fotmob_id and fotmob_id in seen_fotmob_ids:
            continue
        birth_date = _str(row.get("birth_date"))
        person_key = (name.casefold(), birth_date or _str(row.get("team")).casefold())
        if person_key in seen_people:
            continue
        if fotmob_id:
            seen_fotmob_ids.add(fotmob_id)
        seen_people.add(person_key)

        # Keep legacy Thai name slugs stable; direct FotMob ids make players
        # from other leagues collision-safe and stable across rebuilds.
        pid = f"fm-{fotmob_id}" if fotmob_id else _name_id(name, idx)
        base_id = pid
        n = 2
        while pid in seen_ids:
            pid = f"{base_id}-{n}"
            n += 1
        seen_ids.add(pid)

        # minutes และ matches สำหรับคำนวณ per90
        minutes = _num(row.get("minutes_played"))
        matches = _num(row.get("matches"))
        started = _num(row.get("started"))
        min_per90 = _safe_div(minutes, 90.0)
        current_league = _str(row.get("source_league")) or _str(row.get("_default_league"))
        source_country = _str(row.get("source_country")) or _str(row.get("_default_country"))
        source_season = _str(row.get("source_season")) or _str(row.get("_default_season"))
        source_continent = (
            _str(row.get("source_continent"))
            or COUNTRY_CONTINENT.get(source_country.casefold(), "")
        )

        rec: dict = {
            "id": pid,
            "fotmob_player_id": fotmob_id or None,
            "fotmob_team_id": _str(row.get("fotmob_team_id")) or None,
            "name": name,
            "player_name": name,
            "position": position,
            "all_positions": _str(row.get("all_positions")),
            "nationality": _str(row.get("nationality")),
            "quota_status": _derive_quota(row.get("nationality")),
            "age": _num(row.get("age")),
            "age_at_transfer": _num(row.get("age")),
            "birth_date": _str(row.get("birth_date")),
            "height_cm": _num(row.get("height_cm")),
            "preferred_foot": _str(row.get("preferred_foot")),
            "market_value_eur": _num(row.get("market_value_eur")),
            "market_value_text": _str(row.get("market_value_text")),
            "market_value_date": _str(row.get("market_value_date")),
            "contract_end": _str(row.get("contract_end")),
            "new_team": _str(row.get("team")),
            "stats_team": _str(row.get("stats_team")) or None,
            "stats_team_id": _clean_identifier(row.get("stats_team_id")) or None,
            "profile_current_team": _str(row.get("profile_current_team")) or None,
            "profile_current_team_id": (
                _clean_identifier(row.get("profile_current_team_id")) or None
            ),
            "data_snapshot_type": _str(row.get("data_snapshot_type")) or None,
            "new_league": current_league,
            "source_country": source_country,
            "source_continent": source_continent,
            "league_collection_status": _str(
                row.get("league_collection_status")
            ),
            "season": source_season,
            "old_club": _str(row.get("old_club")),
            "old_league": _str(row.get("old_league")),
            "old_country": _str(row.get("old_country")),
            "old_league_rating": _num(row.get("old_league_rating")),
            "old_league_tier": _num(row.get("old_league_tier")),
            "old_league_global_rank": _num(row.get("old_league_global_rank")),
        }

        # raw totals
        rec["before_minutes"] = minutes
        rec["before_matches"] = matches
        rec["before_started"] = started
        rec["before_minutes_per_match"] = _safe_div(minutes, matches)

        # raw + per90 stats
        for csv_col, feat_base in RAW_TO_PER90:
            raw_val = _num(row.get(csv_col))
            rec[feat_base] = raw_val
            rec[f"{feat_base}_per90"] = _safe_div(raw_val, min_per90)

        # percentage stats (ไม่ต้องหาร per90)
        for csv_col, feat_name in PCT_MAP.items():
            rec[feat_name] = _num(row.get(csv_col))

        # feat_* engineered (ให้ครบ เผื่อ features.py ต้องการ)
        goals_per90 = rec.get("before_goals_per90")
        assists_per90 = rec.get("before_assists_per90")
        # Both inputs are already per-90 rates.  Dividing by minutes/90 again
        # inflated short appearances and corrupted player similarity.
        rec["before_goal_involvement"] = (
            (goals_per90 or 0.0) + (assists_per90 or 0.0)
            if goals_per90 is not None or assists_per90 is not None
            else None
        )

        players.append(rec)

    return players


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build the website player pool")
    parser.add_argument(
        "--thai-src",
        type=Path,
        default=None,
        help="Override the Thai League source CSV",
    )
    parser.add_argument(
        "--multi-root",
        type=Path,
        default=None,
        help="Override the directory containing per-league CSV folders",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=OUT,
        help="Destination players.json",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    players = build(args.thai_src, args.multi_root)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(players, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    try:
        shown_out = args.out.resolve().relative_to(REPO.resolve())
    except ValueError:
        shown_out = args.out.resolve()
    print(f"Wrote {len(players)} players -> {shown_out}")
    counts: dict[str, int] = {}
    for player in players:
        league = player.get("new_league") or "Unknown"
        counts[league] = counts.get(league, 0) + 1
    for league, count in sorted(counts.items()):
        print(f"  {league}: {count}")


if __name__ == "__main__":
    main()
