"""Collect latest usable attacking-player season snapshots from FotMob leagues.

This script reuses the profile/stat parsing functions from
``ดึงสถิติไทยลีกตัวจริง.py`` but gets the roster directly from each league's
FotMob rating endpoint. Using FotMob player ids avoids ambiguous name search.

The default ``global`` preset collects the curated 26-league set across six
continents.  Use ``--preset core`` for the original five leagues or
``--preset all`` for every configured league, including limited coverage.
Only attacking roles are retained: ST, CF, SS, AMF, LW and RW.  Split-season
leagues use the latest season with a representative sample, so ``stats_team``
can differ from FotMob's live ``profile_current_team`` after a transfer.

Historical mode is opt-in. ``--seasons 2021:2025`` creates a separate
season/league partition for every requested season and never updates the live
backend player pool. This preserves repeated player-season observations for
metric-learning experiments.

This file is the shared collection engine. Normal use should go through the
two mode-safe entry points so current and historical data cannot be mixed:

* ``ดึงสถิติหลายลีกปัจจุบัน.py`` -- current 26-league backend snapshot
* ``ดึงสถิติหลายลีกย้อนหลัง.py`` -- historical similarity dataset
"""
from __future__ import annotations

import argparse
import html
import importlib.util
import json
import math
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import pandas as pd


BASE_DIR = Path(__file__).resolve().parent
REPO_ROOT = BASE_DIR.parents[2]
BASE_SCRIPT = BASE_DIR / "ดึงสถิติไทยลีกตัวจริง.py"
DEFAULT_OUT_ROOT = BASE_DIR / "output_current_leagues_2026"
DEFAULT_HISTORICAL_OUT_ROOT = BASE_DIR / "output_historical_leagues"
DEFAULT_CACHE_DIR = BASE_DIR / ".fotmob_cache_multileague"
ROSTER_CACHE_VERSION = 3
MIN_TOURNAMENT_MATCH_SCORE = 0.35

# Verified against cached FotMob ``positionDescription.positions`` labels.
# FotMob does not separate ST/CF/SS in this payload: 104/105/106/115/116 all
# carry the same Striker label, so the export deliberately keeps one family.
POSITION_CODE_LABELS: dict[int, str] = {
    82: "Right Winger",
    83: "Right Winger",
    92: "Right Winger",
    103: "Right Winger",
    84: "Attacking Midfielder",
    85: "Attacking Midfielder",
    86: "Attacking Midfielder",
    95: "Attacking Midfielder",
    87: "Left Winger",
    88: "Left Winger",
    107: "Left Winger",
    108: "Left Winger",
    104: "Striker",
    105: "Striker",
    106: "Striker",
    115: "Striker",
    116: "Striker",
}
ATTACKER_POSITION_IDS = set(POSITION_CODE_LABELS)


@dataclass(frozen=True)
class LeaguePreset:
    key: str
    league_id: int
    slug: str
    query_season: str
    player_season: str
    expected_tournament: str
    source_league: str
    country: str
    continent: str
    collection_status: str = "standard"
    snapshot_type: str = "latest_usable_season"
    historical_start_year: int | None = None
    calendar_year_through: int | None = None
    historical_expected_tournament: str | None = None
    historical_expected_through_year: int | None = None


LEAGUES: dict[str, LeaguePreset] = {
    # Target competition for this project. Historical collection uses the
    # league rating roster directly, so it does not need the hand-maintained
    # current Thai player input used by the dedicated live scraper.
    "thai1": LeaguePreset(
        "thai1", 8984, "thai-league", "2025-2026", "2025/2026",
        "Thai League", "Thai League 1", "Thailand", "Asia",
        historical_start_year=2022,
    ),
    "thai2": LeaguePreset(
        "thai2", 9498, "thai-league-2", "2025-2026", "2025/2026",
        "Thai League 2", "Thai League 2", "Thailand", "Asia",
        collection_status="basic_only",
        historical_start_year=2024,
    ),
    # Europe — latest completed split season.  This gives a useful sample
    # while the new European season has not accumulated meaningful minutes.
    "epl": LeaguePreset(
        "epl", 47, "premier-league", "2025-2026", "2025/2026",
        "Premier League", "English Premier League", "England", "Europe",
    ),
    "laliga": LeaguePreset(
        "laliga", 87, "laliga", "2025-2026", "2025/2026",
        "LaLiga", "Spanish La Liga", "Spain", "Europe",
    ),
    "bundesliga": LeaguePreset(
        "bundesliga", 54, "bundesliga", "2025-2026", "2025/2026",
        "Bundesliga", "German Bundesliga", "Germany", "Europe",
    ),
    "seriea": LeaguePreset(
        "seriea", 55, "serie-a", "2025-2026", "2025/2026",
        "Serie A", "Italian Serie A", "Italy", "Europe",
    ),
    "ligue1": LeaguePreset(
        "ligue1", 53, "ligue-1", "2025-2026", "2025/2026",
        "Ligue 1", "French Ligue 1", "France", "Europe",
    ),
    "eredivisie": LeaguePreset(
        "eredivisie", 57, "eredivisie", "2025-2026", "2025/2026",
        "Eredivisie", "Dutch Eredivisie", "Netherlands", "Europe",
    ),
    "liga_portugal": LeaguePreset(
        "liga_portugal", 61, "liga-portugal", "2025-2026", "2025/2026",
        "Liga Portugal", "Portuguese Primeira Liga", "Portugal", "Europe",
    ),
    "belgium": LeaguePreset(
        "belgium", 40, "first-division", "2025-2026", "2025/2026",
        "Belgian Pro League", "Belgian Jupiler Pro League", "Belgium", "Europe",
    ),

    # Asia
    "j1": LeaguePreset(
        "j1", 223, "j-league", "2026", "2026",
        "J. League", "J1 League", "Japan", "Asia", "transition",
    ),
    "j2": LeaguePreset(
        "j2", 8974, "j-league-2", "2026", "2026",
        "J. League 2", "Japanese J2 League", "Japan", "Asia", "basic_only",
    ),
    "k1": LeaguePreset(
        "k1", 9080, "k-league-1", "2026", "2026",
        "K League 1", "K League 1", "Korea Republic", "Asia",
    ),
    "k2": LeaguePreset(
        "k2", 9116, "k-league-2", "2026", "2026",
        "K League 2", "K League 2", "Korea Republic", "Asia",
    ),
    "csl": LeaguePreset(
        "csl", 120, "super-league", "2026", "2026",
        "Super League", "Chinese Super League", "China PR", "Asia",
    ),
    "saudi": LeaguePreset(
        "saudi", 536, "saudi-pro-league", "2025-2026", "2025/2026",
        "Saudi Pro League", "Saudi Arabian League", "Saudi Arabia", "Asia",
    ),
    "uae": LeaguePreset(
        "uae", 538, "pro-league", "2025-2026", "2025/2026",
        "Pro League", "UAE Pro League", "United Arab Emirates", "Asia",
    ),
    "qatar": LeaguePreset(
        "qatar", 535, "qatar-stars-league", "2025-2026", "2025/2026",
        "Qatar Stars League", "Qatar Stars League", "Qatar", "Asia", "limited",
    ),
    "india": LeaguePreset(
        "india", 9478, "indian-super-league", "2025-2026", "2025/2026",
        "Indian Super League", "Indian Super League", "India", "Asia",
    ),
    "indonesia": LeaguePreset(
        "indonesia", 8983, "super-league", "2025-2026", "2025/2026",
        "Super League", "Indonesia Super League", "Indonesia", "Asia", "basic_only",
        historical_expected_tournament="Liga 1",
        historical_expected_through_year=2024,
    ),
    "malaysia": LeaguePreset(
        "malaysia", 8985, "liga-super", "2025-2026", "2025/2026",
        "Liga Super", "Malaysian Super League", "Malaysia", "Asia", "basic_only",
        calendar_year_through=2023,
    ),
    "vietnam": LeaguePreset(
        "vietnam", 9088, "v-league", "2025-2026", "2025/2026",
        "V-League", "V.League 1", "Vietnam", "Asia", "basic_only",
        # FotMob exposes both the short calendar 2023 competition and the
        # later 2023/24 season. ``--seasons 2023`` means the season starting
        # in 2023, so select 2023/24; only 2022 and older remain calendar-year.
        calendar_year_through=2022,
    ),

    # North and Central America
    "mls": LeaguePreset(
        "mls", 130, "mls", "2026", "2026",
        "Major League Soccer", "US Major League Soccer", "USA", "North America",
    ),
    "liga_mx": LeaguePreset(
        "liga_mx", 230, "liga-mx", "2025-2026 - Clausura", "2025/2026",
        "Liga MX Clausura", "Liga MX", "Mexico", "North America",
    ),
    "canada": LeaguePreset(
        "canada", 9986, "premier-league", "2026", "2026",
        "Premier League", "Canadian Premier League", "Canada", "North America",
    ),
    "costa_rica": LeaguePreset(
        "costa_rica", 121, "primera-division", "2025-2026", "2025/2026",
        "Primera Division", "Costa Rica Primera Division Apertura",
        "Costa Rica", "North America", "limited",
    ),

    # South America — calendar-year seasons.
    "brazil": LeaguePreset(
        "brazil", 268, "serie-a", "2026", "2026",
        "Serie A", "Brazilian Serie A", "Brazil", "South America",
    ),
    "brazil_b": LeaguePreset(
        "brazil_b", 8814, "serie-b", "2026", "2026",
        "Serie B", "Brazilian Serie B", "Brazil", "South America",
    ),
    "argentina": LeaguePreset(
        "argentina", 112, "liga-profesional", "2026", "2026",
        "Liga Profesional Apertura", "Liga Profesional Argentina", "Argentina",
        "South America",
    ),
    "colombia": LeaguePreset(
        "colombia", 274, "primera-a", "2026 - Apertura", "2026",
        "Primera A", "Colombia Primera A Apertura", "Colombia",
        "South America",
    ),
    "chile": LeaguePreset(
        "chile", 273, "liga-de-primera", "2026", "2026",
        "Liga de Primera", "Chile Primera", "Chile", "South America",
    ),
    "uruguay": LeaguePreset(
        "uruguay", 161, "primera-division", "2026", "2026",
        "Primera Division", "Liga AUF", "Uruguay", "South America", "check",
    ),
    "ecuador": LeaguePreset(
        "ecuador", 246, "serie-a", "2026", "2026",
        "Serie A", "Ecuador Liga Pro", "Ecuador", "South America",
    ),

    # Africa
    "egypt": LeaguePreset(
        "egypt", 519, "premier-league", "2025-2026", "2025/2026",
        "Premier League", "Egyptian Premier League", "Egypt", "Africa",
    ),
    "morocco": LeaguePreset(
        "morocco", 530, "botola-pro", "2025-2026", "2025/2026",
        "Botola Pro", "Botola Pro", "Morocco", "Africa", "limited",
    ),
    "south_africa": LeaguePreset(
        "south_africa", 537, "premier-soccer-league", "2025-2026", "2025/2026",
        "Premiership", "South Africa PSL", "South Africa", "Africa",
    ),
    "algeria": LeaguePreset(
        "algeria", 516, "ligue-1", "2025-2026", "2025/2026",
        "Ligue 1", "Algerian Ligue 1", "Algeria", "Africa", "check",
    ),
    "tunisia": LeaguePreset(
        "tunisia", 544, "ligue-i", "2025-2026", "2025/2026",
        "Ligue I", "Ligue 1", "Tunisia", "Africa", "limited",
    ),

    # Oceania.  The Australian A-League has substantially better player-stat
    # coverage than the currently partial New Zealand competition.
    "a_league": LeaguePreset(
        "a_league", 113, "league", "2025-2026", "2025/2026",
        "A-League Men", "Australian A-League Men", "Australia", "Oceania",
    ),
}


CONTINENT_PRESETS: dict[str, tuple[str, ...]] = {
    "europe": tuple(key for key, item in LEAGUES.items() if item.continent == "Europe"),
    "asia": tuple(key for key, item in LEAGUES.items() if item.continent == "Asia"),
    "north_america": tuple(
        key for key, item in LEAGUES.items() if item.continent == "North America"
    ),
    "south_america": tuple(
        key for key, item in LEAGUES.items() if item.continent == "South America"
    ),
    "africa": tuple(key for key, item in LEAGUES.items() if item.continent == "Africa"),
    "oceania": tuple(key for key, item in LEAGUES.items() if item.continent == "Oceania"),
}

# ``global`` reproduces the 26-league live website pool from a clean output
# directory. Thai League 1 is included here even though ``build_player_pool``
# also reads the dedicated Thai export first; duplicate FotMob ids are resolved
# deterministically in favour of the best row. K League 2 is the only second
# division retained because it is part of the current public snapshot and has
# usable coverage.
GLOBAL_CURATED = (
    "thai1",
    *CONTINENT_PRESETS["europe"],
    # J1 is retained as the verified replacement for Qatar.  Its 2026 data
    # comes from the transition tournament, so the catalog marks it clearly.
    # Qatar's public page currently exposes no rating roster for 2025/2026,
    # so it remains an explicit opt-in instead of blocking the global run.
    "j1", "k1", "k2", "csl", "saudi", "uae",
    "mls", "liga_mx", "canada",
    "brazil", "argentina", "colombia", "chile", "ecuador",
    # Morocco/Tunisia/Costa Rica currently lack consistent domestic deep
    # stats in sampled profiles.  They remain opt-in through continent/all.
    "egypt", "south_africa",
    "a_league",
)

BENCHMARK_QUALITY = (
    "epl", "laliga", "bundesliga", "seriea", "ligue1",
    "eredivisie", "liga_portugal", "belgium", "brazil",
)

THAI_RELEVANT = (
    "thai1", "thai2",
    "j1", "j2", "k1", "k2", "csl", "a_league",
    "india", "indonesia", "malaysia", "vietnam",
    "brazil_b", "saudi", "uae", "qatar",
)

SIMILARITY_PILOT = (
    "thai1", "epl", "j1", "j2", "k1", "k2", "csl", "saudi",
    "uae", "a_league", "brazil", "mls",
)

# Full experimental corpus: a strong-stat benchmark for checking whether the
# method works under high coverage, competitions relevant to Thai clubs, and
# the MLS control retained from the original pilot. Some included regional
# leagues have basic/limited FotMob coverage; the manifest and ``stats_*``
# columns must be used to admit only usable deep-stat rows into model training.
SIMILARITY_TRAIN = tuple(dict.fromkeys(
    (*BENCHMARK_QUALITY, *THAI_RELEVANT, *SIMILARITY_PILOT)
))

PRESETS: dict[str, tuple[str, ...]] = {
    "core": ("epl", "j1", "k1", "k2", "csl"),
    "benchmark_quality": BENCHMARK_QUALITY,
    "thai_relevant": THAI_RELEVANT,
    "similarity_pilot": SIMILARITY_PILOT,
    "similarity_train": SIMILARITY_TRAIN,
    **CONTINENT_PRESETS,
    "global": GLOBAL_CURATED,
    "all": tuple(LEAGUES),
}


def load_base_module():
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    spec = importlib.util.spec_from_file_location("fotmob_thai_current", BASE_SCRIPT)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot import base scraper: {BASE_SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def get_text(url: str) -> str:
    curl = shutil.which("curl.exe") or shutil.which("curl")
    if not curl:
        raise RuntimeError("curl.exe/curl is required")
    result = subprocess.run(
        [
            curl,
            "-L",
            "-s",
            "--compressed",
            "-H",
            "User-Agent: Mozilla/5.0",
            "-H",
            "Accept: application/json,text/html,*/*",
            url,
        ],
        check=True,
        capture_output=True,
        timeout=45,
    )
    return result.stdout.decode("utf-8", "replace")


def load_next_data(url: str) -> dict[str, Any]:
    page = get_text(url)
    match = re.search(
        r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>',
        page,
        re.S,
    )
    if not match:
        raise RuntimeError(f"__NEXT_DATA__ not found: {url}")
    return json.loads(html.unescape(match.group(1)))


def _int(value: Any) -> int | None:
    try:
        if value is None or (isinstance(value, float) and math.isnan(value)):
            return None
        return int(value)
    except (TypeError, ValueError):
        return None


def _canonical_player_id(value: Any) -> str:
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    return str(value).strip().removesuffix(".0")


def parse_season_start_years(value: str | None) -> list[int]:
    """Parse historical seasons into ordered, unique season-start years.

    Supported forms:
      - ``2021:2025`` expands to 2021, 2022, 2023, 2024, 2025.
      - ``2021-2022`` or ``2021/2022`` represents one split season.
      - ``2021,2023,2025`` selects explicit start/calendar years.

    Calendar-year leagues use the start year directly. Split-season leagues
    convert it to ``YYYY-YYYY+1`` for the league page and ``YYYY/YYYY+1`` for
    the player profile season group.
    """
    if value is None or not value.strip():
        return []

    years: list[int] = []
    for raw_token in value.split(","):
        token = raw_token.strip()
        if not token:
            continue
        range_match = re.fullmatch(r"(\d{4}):(\d{4})", token)
        if range_match:
            start, end = (int(part) for part in range_match.groups())
            if end < start:
                raise ValueError(f"Invalid descending season range: {token}")
            years.extend(range(start, end + 1))
            continue

        season_match = re.fullmatch(r"(\d{4})(?:[-/](\d{4}))?", token)
        if not season_match:
            raise ValueError(
                f"Invalid season {token!r}; use 2021, 2021-2022, or 2021:2025"
            )
        start = int(season_match.group(1))
        end_text = season_match.group(2)
        if end_text is not None and int(end_text) != start + 1:
            raise ValueError(
                f"Split season must span consecutive years: {token}"
            )
        years.append(start)

    if not years:
        raise ValueError("--seasons must contain at least one season")
    if any(year < 2000 or year > 2100 for year in years):
        raise ValueError("Season years must be between 2000 and 2100")
    return list(dict.fromkeys(years))


def historical_preset(preset: LeaguePreset, start_year: int) -> LeaguePreset:
    """Return a season-specific preset while preserving league phase suffixes."""
    query = preset.query_season
    if (
        preset.calendar_year_through is not None
        and start_year <= preset.calendar_year_through
    ):
        # Some ASEAN leagues changed from calendar-year seasons to split
        # seasons. FotMob keeps the original labels for those older years.
        query_season = str(start_year)
        player_season = str(start_year)
    elif split_match := re.match(r"^\d{4}-\d{4}(.*)$", query):
        query_season = f"{start_year}-{start_year + 1}{split_match.group(1)}"
        player_season = f"{start_year}/{start_year + 1}"
    else:
        calendar_match = re.match(r"^\d{4}(.*)$", query)
        if calendar_match is None:
            raise ValueError(
                f"Cannot derive historical season format for {preset.key}: {query}"
            )
        query_season = f"{start_year}{calendar_match.group(1)}"
        player_season = str(start_year)
    expected_tournament = preset.expected_tournament
    if (
        preset.historical_expected_tournament
        and (
            preset.historical_expected_through_year is None
            or start_year <= preset.historical_expected_through_year
        )
    ):
        expected_tournament = preset.historical_expected_tournament
    return replace(
        preset,
        query_season=query_season,
        player_season=player_season,
        expected_tournament=expected_tournament,
        # J1 uses a special transition label only for the configured 2026
        # competition. Older calendar seasons are normal league seasons.
        collection_status=(
            "standard"
            if preset.collection_status == "transition" and start_year < 2026
            else preset.collection_status
        ),
        snapshot_type="historical_season",
    )


def season_partition(preset: LeaguePreset) -> str:
    """Filesystem-safe season label used above each league directory."""
    return re.sub(r"[^0-9A-Za-z]+", "-", preset.query_season).strip("-").lower()


def season_date_bounds(preset: LeaguePreset) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Return explicit dates used for historical age/value snapshots."""
    year_match = re.match(r"^(\d{4})(?:-(\d{4}))?", preset.query_season)
    if year_match is None:
        raise ValueError(f"Cannot derive dates from season {preset.query_season!r}")
    start_year = int(year_match.group(1))
    end_year_text = year_match.group(2)
    phase = preset.query_season.lower()
    if end_year_text:
        end_year = int(end_year_text)
        if "clausura" in phase:
            return pd.Timestamp(end_year, 1, 1), pd.Timestamp(end_year, 6, 30)
        if "apertura" in phase:
            return pd.Timestamp(start_year, 7, 1), pd.Timestamp(start_year, 12, 31)
        return pd.Timestamp(start_year, 7, 1), pd.Timestamp(end_year, 6, 30)
    if "apertura" in phase:
        return pd.Timestamp(start_year, 1, 1), pd.Timestamp(start_year, 6, 30)
    if "clausura" in phase:
        return pd.Timestamp(start_year, 7, 1), pd.Timestamp(start_year, 12, 31)
    return pd.Timestamp(start_year, 1, 1), pd.Timestamp(start_year, 12, 31)


def age_on_date(birth_date: Any, reference: pd.Timestamp) -> int | None:
    born = pd.to_datetime(birth_date, errors="coerce")
    if pd.isna(born):
        return None
    return int(
        reference.year
        - born.year
        - ((reference.month, reference.day) < (born.month, born.day))
    )


def historical_market_value(
    base: Any,
    player_data: dict[str, Any],
    cutoff: pd.Timestamp,
) -> dict[str, Any]:
    """Select the latest market-value observation known by season end."""
    candidates: list[tuple[pd.Timestamp, dict[str, Any], str]] = []
    values = (player_data.get("marketValues") or {}).get("values") or []
    for item in values:
        raw_date = item.get("date")
        iso_date = base.to_iso_date(raw_date) if raw_date else None
        parsed = pd.to_datetime(iso_date, errors="coerce")
        if pd.isna(parsed) or parsed > cutoff:
            continue
        candidates.append((parsed, item, str(iso_date)))
    if not candidates:
        return {
            "market_value_text": None,
            "market_value_eur": None,
            "market_value_date": None,
        }
    _, selected, iso_date = max(candidates, key=lambda value: value[0])
    return {
        # The profile's pretty text describes the current value, not this
        # historical point, so only retain the dated numeric observation.
        "market_value_text": None,
        "market_value_eur": selected.get("value"),
        "market_value_date": iso_date,
    }


def _truthy_series(values: pd.Series) -> pd.Series:
    return values.map(
        lambda value: value is True
        or str(value).strip().lower() in {"1", "true", "yes"}
    )


def league_page_url(preset: LeaguePreset) -> str:
    query = urlencode({"season": preset.query_season})
    return (
        f"https://www.fotmob.com/leagues/{preset.league_id}/stats/"
        f"{preset.slug}/players?{query}"
    )


def rating_endpoint(preset: LeaguePreset) -> str:
    next_data = load_next_data(league_page_url(preset))
    try:
        stats = next_data["props"]["pageProps"]["stats"]
    except (KeyError, TypeError) as exc:
        raise RuntimeError(
            f"Player-stat payload not found for {preset.key} "
            f"({preset.query_season})"
        ) from exc
    # Rating is the best roster because it contains positions and minutes.
    # A few competitions (notably Thai League 2) expose the same fields only
    # through ``mins_played``. Prefer rating but accept that lossless fallback.
    stat_meta = None
    player_stats = stats.get("players", [])
    for preferred_name in ("rating", "mins_played", "minutes_played"):
        stat_meta = next(
            (
                item for item in player_stats
                if str(item.get("name", "")).strip().lower() == preferred_name
                or str(item.get("fetchAllUrl", "")).lower().endswith(
                    f"/{preferred_name}.json"
                )
            ),
            None,
        )
        if stat_meta:
            break
    if not stat_meta or not stat_meta.get("fetchAllUrl"):
        raise RuntimeError(
            f"Rating/minutes roster endpoint not found for {preset.key} "
            f"({preset.query_season})"
        )
    return str(stat_meta["fetchAllUrl"])


def build_roster(
    base: Any,
    preset: LeaguePreset,
    cache_dir: Path,
    use_cache: bool,
    sleep_seconds: float,
    min_minutes: int,
) -> pd.DataFrame:
    rating_payload = base.http_get_json(
        rating_endpoint(preset), cache_dir, use_cache, sleep_seconds,
    )
    top_lists = rating_payload.get("TopLists", []) if isinstance(rating_payload, dict) else []
    roster_list = next(
        (item for item in top_lists if item.get("StatName") == "rating"),
        top_lists[0] if top_lists else {},
    )

    rows: list[dict[str, Any]] = []
    for item in roster_list.get("StatList", []) or []:
        positions: list[int] = []
        for raw_position in item.get("Positions", []) or []:
            position_code = _int(raw_position)
            if position_code is not None and position_code not in positions:
                positions.append(position_code)
        primary_position_code = positions[0] if positions else None
        minutes = _int(item.get("MinutesPlayed")) or 0
        # In FotMob's ordered rating roster, the first code agrees with the
        # profile's primary role in >98% of the local cache. Requiring it here
        # avoids admitting a fullback/central midfielder who only appeared in
        # an advanced slot briefly.
        if primary_position_code not in ATTACKER_POSITION_IDS or minutes < min_minutes:
            continue
        player_id = item.get("ParticiantId") or item.get("ParticipantId")
        if not player_id:
            continue
        rows.append({
            "fotmob_player_id": str(player_id),
            "player": item.get("ParticipantName"),
            "club": item.get("TeamName"),
            "fotmob_team_id": item.get("TeamId"),
            "nationality_code": item.get("ParticipantCountryCode"),
            "primary_position_code": primary_position_code,
            "primary_position": POSITION_CODE_LABELS.get(primary_position_code),
            "position_codes": ",".join(str(pos) for pos in positions),
            "played_rw": any(
                POSITION_CODE_LABELS.get(pos) == "Right Winger" for pos in positions
            ),
            "played_amf": any(
                POSITION_CODE_LABELS.get(pos) == "Attacking Midfielder"
                for pos in positions
            ),
            "played_lw": any(
                POSITION_CODE_LABELS.get(pos) == "Left Winger" for pos in positions
            ),
            "played_st": any(
                POSITION_CODE_LABELS.get(pos) == "Striker" for pos in positions
            ),
            "minutes_played": minutes,
            "matches": item.get("MatchesPlayed"),
            "league_key": preset.key,
            "source_league": preset.source_league,
            "source_country": preset.country,
            "source_continent": preset.continent,
            "source_season": preset.query_season,
            "league_collection_status": preset.collection_status,
        })
    frame = pd.DataFrame(rows)
    if frame.empty:
        return pd.DataFrame(
            columns=[
                "fotmob_player_id", "player", "club", "fotmob_team_id",
                "nationality_code", "primary_position_code", "primary_position",
                "position_codes", "played_rw", "played_amf", "played_lw",
                "played_st", "minutes_played",
                "matches", "league_key", "source_league", "source_country",
                "source_continent", "source_season", "league_collection_status",
            ],
        )
    return frame.drop_duplicates(subset=["fotmob_player_id"])


ATTACKING_LABELS = {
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


def attacking_position(base: Any, player_data: dict[str, Any]) -> str | None:
    primary = str(base.get_player_position(player_data) or "").strip().lower()
    # Keep a strict primary-role boundary. A central midfielder or full-back
    # who briefly appeared in an attacking slot must not enter this research
    # pool merely because FotMob lists that role in their position history.
    if primary in ATTACKING_LABELS and primary != "midfielder":
        return ATTACKING_LABELS[primary]

    # FotMob occasionally exposes only the generic label "midfielder". In
    # that case use its detailed position list, but still require an explicit
    # attacking role.
    if primary in {"", "midfielder"}:
        for raw in base.get_player_all_positions(player_data):
            label = str(raw).strip().lower()
            if label in ATTACKING_LABELS and label != "midfielder":
                return ATTACKING_LABELS[label]
    return None


def choose_selection(base: Any, player_data: dict[str, Any], preset: LeaguePreset) -> dict[str, Any]:
    groups = base.season_groups(player_data)
    index, group = base.find_season_group(groups, preset.player_season)
    fallback_reason = None
    if group is None and groups:
        if preset.snapshot_type == "historical_season":
            available = [
                base.clean_season(item.get("seasonName"))
                for item in groups
                if item.get("seasonName")
            ]
            raise RuntimeError(
                f"Historical player stats are unavailable for "
                f"{preset.player_season}; available seasons: "
                f"{', '.join(value for value in available if value) or 'none'}"
            )
        index = 0
        group = groups[0]
        fallback_reason = "latest_available_season"
    tournament, tournament_score = base.choose_tournament(
        group, preset.expected_tournament,
    )
    season_name = base.clean_season(group.get("seasonName")) if group else None
    return {
        "requested_season": preset.player_season,
        "season_index": index,
        "season_name": season_name,
        "season_found": group is not None,
        "season_exact": season_name == preset.player_season,
        "season_fallback_reason": fallback_reason,
        "tournament": tournament,
        "tournament_score": tournament_score,
    }


def league_strength(base: Any, preset: LeaguePreset) -> dict[str, Any]:
    try:
        return base.get_league_info(preset.source_league, preset.country) or {}
    except Exception as exc:  # keep the collection usable without the Opta file
        print(f"WARNING: league strength unavailable for {preset.key}: {exc}", file=sys.stderr)
        return {}


def build_player_row(
    base: Any,
    player_data: dict[str, Any],
    preset: LeaguePreset,
    cache_dir: Path,
    use_cache: bool,
    sleep_seconds: float,
    strength: dict[str, Any],
    roster_row: pd.Series,
) -> dict[str, Any] | None:
    current_profile_position = attacking_position(base, player_data)
    historical_mode = preset.snapshot_type == "historical_season"
    if not current_profile_position and not historical_mode:
        return None
    roster_position = str(roster_row.get("primary_position") or "").strip()
    if not roster_position:
        roster_position = POSITION_CODE_LABELS.get(
            _int(roster_row.get("primary_position_code")),
            "",
        )
    # Historical inclusion and role come from the ordered, season-specific
    # rating roster. A player's present-day profile may have changed role.
    position = (
        roster_position or current_profile_position or "Attacker"
        if historical_mode
        else current_profile_position
    )
    position_source = (
        "historical_roster_primary"
        if historical_mode and roster_position
        else "historical_roster_codes"
        if historical_mode
        else "current_profile"
    )

    selection = choose_selection(base, player_data, preset)
    tournament = selection.get("tournament") or {}
    tournament_score = float(selection.get("tournament_score") or 0.0)
    if not tournament or tournament_score < MIN_TOURNAMENT_MATCH_SCORE:
        actual = tournament.get("name") or "none"
        raise RuntimeError(
            f"Tournament mismatch: expected {preset.expected_tournament!r}, "
            f"selected {actual!r} (score={tournament_score:.3f})"
        )
    stats_payload, stats_source = base.get_stats_payload_for_selection(
        player_data, selection, cache_dir, use_cache, sleep_seconds,
    )
    profile = base.extract_profile(player_data)
    flat_stats = base.flatten_stats(stats_payload)
    roster_minutes = _int(roster_row.get("minutes_played"))
    roster_matches = _int(roster_row.get("matches"))
    if flat_stats.get("minutes_played") is None and roster_minutes is not None:
        flat_stats["minutes_played"] = roster_minutes
    if flat_stats.get("matches") is None and roster_matches is not None:
        flat_stats["matches"] = roster_matches
    stat_columns = list(getattr(base, "STAT_COLUMN_ORDER", flat_stats))
    stats_feature_count = sum(
        not pd.isna(flat_stats.get(column)) for column in stat_columns
    )
    deep_stat_columns = [
        column for column in stat_columns
        if column not in {"minutes_played", "matches", "started"}
    ]
    stats_deep_feature_count = sum(
        not pd.isna(flat_stats.get(column)) for column in deep_stat_columns
    )
    stats_available = bool(
        stats_payload
        and stats_deep_feature_count > 0
        and (_int(flat_stats.get("minutes_played")) or 0) > 0
    )
    if not stats_available:
        raise RuntimeError(
            f"No usable deep-stat payload for {preset.player_season} "
            f"({stats_source})"
        )

    age_reference_date: str | None = None
    feature_cutoff_date: str | None = None
    market_value_snapshot_type = "current_profile"
    contract_snapshot_type = "current_profile"
    if historical_mode:
        season_start, season_end = season_date_bounds(preset)
        age_reference_date = season_start.date().isoformat()
        feature_cutoff_date = season_end.date().isoformat()
        profile["age"] = age_on_date(profile.get("birth_date"), season_start)
        profile.update(historical_market_value(base, player_data, season_end))
        # FotMob exposes only the player's current contract and current list of
        # roles. Null them rather than mislabelling those values as historical.
        profile["contract_end"] = None
        profile["all_positions"] = None
        market_value_snapshot_type = "historical_as_of_season_end"
        contract_snapshot_type = "historical_unavailable"

    training_exclusion_reason: str | None = None
    if preset.collection_status != "standard":
        training_exclusion_reason = (
            f"league_coverage_{preset.collection_status}"
        )
    elif not selection.get("season_exact"):
        training_exclusion_reason = "stats_season_not_exact"
    elif not stats_available:
        training_exclusion_reason = "deep_stats_unavailable"
    stats_usable_for_training = training_exclusion_reason is None
    roster_club = str(roster_row.get("club") or "").strip()
    roster_team_id = _int(roster_row.get("fotmob_team_id"))
    primary_team = player_data.get("primaryTeam") or {}
    profile_current_team = str(
        profile.get("team") or primary_team.get("teamName") or "",
    ).strip()
    profile_current_team_id = _int(
        primary_team.get("teamId") or primary_team.get("id"),
    )

    row = {column: profile.get(column) for column in base.PROFILE_COLUMN_ORDER}
    row.update(flat_stats)
    row.update({
        "fotmob_player_id": str(player_data.get("id") or ""),
        # ``team``/``fotmob_team_id`` remain the stats-season context for
        # backward compatibility with the model and existing UI.  Keep the
        # live profile team separately so a summer transfer is not lost.
        "fotmob_team_id": roster_team_id,
        "nationality_code": profile.get("nationality_code"),
        "team": roster_club or profile.get("team"),
        "stats_team": roster_club or None,
        "stats_team_id": roster_team_id,
        "profile_current_team": profile_current_team or None,
        "profile_current_team_id": profile_current_team_id,
        "data_snapshot_type": preset.snapshot_type,
        "position": position,
        "position_source": position_source,
        "historical_primary_position_code": roster_row.get(
            "primary_position_code"
        ),
        "historical_position_codes": roster_row.get("position_codes"),
        "played_rw": roster_row.get("played_rw"),
        "played_amf": roster_row.get("played_amf"),
        "played_lw": roster_row.get("played_lw"),
        "played_st": roster_row.get("played_st"),
        "age_reference_date": age_reference_date,
        "feature_cutoff_date": feature_cutoff_date,
        "market_value_snapshot_type": market_value_snapshot_type,
        "contract_snapshot_type": contract_snapshot_type,
        "league_key": preset.key,
        "source_league": preset.source_league,
        "source_country": preset.country,
        "source_continent": preset.continent,
        "source_season": preset.query_season,
        "league_collection_status": preset.collection_status,
        "stats_season": selection.get("season_name"),
        "stats_tournament": tournament.get("name"),
        "stats_source": stats_source,
        "requested_stats_season": selection.get("requested_season"),
        "stats_season_exact": selection.get("season_exact"),
        "stats_season_fallback_reason": selection.get("season_fallback_reason"),
        "stats_tournament_match_score": selection.get("tournament_score"),
        "stats_available": stats_available,
        "stats_usable_for_training": stats_usable_for_training,
        "training_exclusion_reason": training_exclusion_reason,
        "stats_feature_count": stats_feature_count,
        "stats_deep_feature_count": stats_deep_feature_count,
        "roster_minutes_played": roster_minutes,
        "roster_matches": roster_matches,
        # For a scouting candidate, the current club/league is the source
        # context supplied to the transfer-adaptation model.
        "old_club": roster_club or profile.get("team"),
        "old_team_id": roster_team_id,
        "old_league": preset.source_league,
        "old_league_id": preset.league_id,
        "old_country": preset.country,
        # The available strength table is current-only. Null it on historical
        # rows so a temporal experiment cannot accidentally learn from future
        # league rankings while claiming an as-of-season snapshot.
        "old_league_rating": None if historical_mode else strength.get("rating"),
        "old_league_tier": None if historical_mode else strength.get("tier"),
        "old_league_global_rank": None if historical_mode else strength.get("rank"),
        "league_strength_snapshot_type": (
            "historical_unavailable" if historical_mode else "current_reference"
        ),
        "error": None,
    })
    return row


def collect_league(
    base: Any,
    preset: LeaguePreset,
    args: argparse.Namespace,
) -> Path:
    partition = getattr(args, "season_partition", None)
    league_dir = (
        args.out_root / partition / preset.key
        if partition
        else args.out_root / preset.key
    )
    league_dir.mkdir(parents=True, exist_ok=True)
    roster_path = league_dir / f"{preset.key}_attackers_roster.csv"
    roster_meta_path = league_dir / f"{preset.key}_attackers_roster.meta.json"
    stats_filename = (
        f"{preset.key}_player_season_stats.csv"
        if partition
        else f"{preset.key}_player_current_season_stats.csv"
    )
    stats_path = league_dir / stats_filename

    roster_meta: dict[str, Any] = {}
    if roster_meta_path.exists():
        try:
            roster_meta = json.loads(roster_meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            roster_meta = {}
    roster_is_current = (
        roster_path.exists()
        and roster_meta.get("cache_version") == ROSTER_CACHE_VERSION
        and roster_meta.get("query_season") == preset.query_season
        and roster_meta.get("league_id") == preset.league_id
    )
    roster_rebuilt = args.refresh_roster or not roster_is_current

    if roster_rebuilt:
        # Cache every attacker from the rating/minutes roster. Apply the
        # requested minute threshold below so users can change --min-minutes
        # without discovering that an older filtered roster hid players.
        roster = build_roster(
            base, preset, args.cache_dir,
            not args.no_cache and not args.refresh_roster,
            args.sleep, 0,
        )
        roster.to_csv(roster_path, index=False, encoding="utf-8-sig")
        roster_meta_path.write_text(
            json.dumps(
                {
                    "cache_version": ROSTER_CACHE_VERSION,
                    "league_key": preset.key,
                    "league_id": preset.league_id,
                    "query_season": preset.query_season,
                    "unfiltered_min_minutes": 0,
                    "rows": len(roster),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    else:
        roster = pd.read_csv(roster_path)

    roster_minutes = pd.to_numeric(
        roster.get("minutes_played", pd.Series(index=roster.index, dtype=float)),
        errors="coerce",
    ).fillna(0)
    roster = roster.loc[roster_minutes >= args.min_minutes].copy()
    eligible_roster_ids = {
        _canonical_player_id(value)
        for value in roster.get(
            "fotmob_player_id", pd.Series(index=roster.index, dtype=object),
        )
        if _canonical_player_id(value)
    }
    full_roster_run = args.limit is None and args.start == 0

    if args.limit is not None:
        roster = roster.iloc[args.start:args.start + args.limit]
    elif args.start:
        roster = roster.iloc[args.start:]
    selected_roster_ids = {
        _canonical_player_id(value)
        for value in roster.get(
            "fotmob_player_id", pd.Series(index=roster.index, dtype=object),
        )
        if _canonical_player_id(value)
    }

    existing: list[dict[str, Any]] = []
    done_ids: set[str] = set()
    if args.resume and stats_path.exists():
        old = pd.read_csv(stats_path)
        if "source_season" in old:
            old = old[
                old["source_season"].fillna("").astype(str)
                == str(preset.query_season)
            ].copy()
        if "fotmob_player_id" in old:
            old["fotmob_player_id"] = old["fotmob_player_id"].map(
                _canonical_player_id,
            )
            # A complete run represents a fresh snapshot: players no longer
            # in the selected roster (or below --min-minutes) must not leak
            # into the website forever.  Sliced smoke tests preserve rows
            # outside their slice.
            if full_roster_run:
                old = old[
                    old["fotmob_player_id"].isin(eligible_roster_ids)
                ].copy()
            # A manual refresh or roster-schema upgrade must also rebuild rows
            # in the selected scope so clubs, roles and derived fields match.
            # Player/profile API payloads can still come from their normal
            # cache unless the caller also supplied --no-cache.
            if roster_rebuilt:
                old = old[
                    ~old["fotmob_player_id"].isin(selected_roster_ids)
                ].copy()
        existing = old.to_dict("records")
        errors = old.get(
            "error", pd.Series("", index=old.index, dtype=object),
        ).fillna("").astype(str).str.strip()
        if "fotmob_player_id" in old:
            done_ids = {
                _canonical_player_id(value)
                for value in old.loc[
                    errors == "", "fotmob_player_id"
                ].dropna()
                if _canonical_player_id(value)
            }

    # The local strength lookup is a current reference, not a historical
    # season series. Exclude it from historical rows to prevent time leakage.
    strength = (
        {} if preset.snapshot_type == "historical_season"
        else league_strength(base, preset)
    )
    output_rows = existing
    total = len(roster)
    added = 0
    last_checkpoint = 0
    for offset, (_, roster_row) in enumerate(roster.iterrows(), start=1):
        player_id = _canonical_player_id(roster_row.get("fotmob_player_id"))
        if not player_id or player_id in done_ids:
            continue
        name = roster_row.get("player") or player_id
        print(f"[{preset.key} {offset}/{total}] {name}", flush=True)
        try:
            player_data = base.load_player_data(
                player_id, args.cache_dir, not args.no_cache, args.sleep,
            )
            row = build_player_row(
                base, player_data, preset, args.cache_dir,
                not args.no_cache, args.sleep, strength, roster_row,
            )
            if row is None:
                print("  SKIP: profile has no attacking role", flush=True)
                continue
            output_rows.append(row)
            done_ids.add(player_id)
            added += 1
            print(
                f"  OK: {row.get('player_name')} | {row.get('team')} | "
                f"{row.get('position')} | {row.get('stats_season')}",
                flush=True,
            )
        except Exception as exc:  # keep the run resumable
            output_rows.append({
                "fotmob_player_id": player_id,
                "player_name": name,
                "team": roster_row.get("club"),
                "league_key": preset.key,
                "source_league": preset.source_league,
                "source_country": preset.country,
                "source_continent": preset.continent,
                "source_season": preset.query_season,
                "league_collection_status": preset.collection_status,
                "data_snapshot_type": preset.snapshot_type,
                "historical_primary_position_code": roster_row.get(
                    "primary_position_code"
                ),
                "historical_position_codes": roster_row.get("position_codes"),
                "played_rw": roster_row.get("played_rw"),
                "played_amf": roster_row.get("played_amf"),
                "played_lw": roster_row.get("played_lw"),
                "played_st": roster_row.get("played_st"),
                "stats_available": False,
                "stats_usable_for_training": False,
                "training_exclusion_reason": "collection_error",
                "league_strength_snapshot_type": (
                    "historical_unavailable"
                    if preset.snapshot_type == "historical_season"
                    else "current_reference"
                ),
                "error": str(exc),
            })
            print(f"  ERROR: {exc}", file=sys.stderr, flush=True)

        if added and added % 10 == 0 and added != last_checkpoint:
            pd.DataFrame(output_rows).to_csv(
                stats_path, index=False, encoding="utf-8-sig",
            )
            last_checkpoint = added

    final = pd.DataFrame(output_rows)
    if "fotmob_player_id" in final:
        final["fotmob_player_id"] = final["fotmob_player_id"].map(
            _canonical_player_id,
        )
        final = final.drop_duplicates(
            subset=["fotmob_player_id"], keep="last",
        )
    final.to_csv(stats_path, index=False, encoding="utf-8-sig")
    usable = final.get(
        "error", pd.Series("", index=final.index, dtype=object),
    ).fillna("").astype(str).str.strip().eq("").sum()
    print(f"saved: {stats_path} ({usable}/{len(final)} usable rows)")
    return stats_path


def resolve_requested_leagues(
    preset: str,
    leagues: str | None,
) -> list[str]:
    if leagues is None:
        requested = list(PRESETS[preset])
    else:
        requested = [
            value.strip().lower().replace("-", "_")
            for value in leagues.split(",")
            if value.strip()
        ]
        if not requested:
            raise ValueError("--leagues must contain at least one league key")

    unknown = sorted(set(requested) - set(LEAGUES))
    if unknown:
        raise ValueError(f"Unknown league(s): {', '.join(unknown)}")
    return list(dict.fromkeys(requested))


def print_league_catalog() -> None:
    marker_presets = {
        "core": set(PRESETS["core"]),
        "benchmark": set(PRESETS["benchmark_quality"]),
        "thai": set(PRESETS["thai_relevant"]),
        "pilot": set(PRESETS["similarity_pilot"]),
        "train": set(PRESETS["similarity_train"]),
        "global": set(PRESETS["global"]),
    }
    print(
        f"{'KEY':<16} {'CONTINENT':<14} {'SEASON':<22} "
        f"{'STATUS':<11} {'LEAGUE':<38} PRESETS"
    )
    print("-" * 124)
    for key, item in LEAGUES.items():
        markers = [
            name for name, league_keys in marker_presets.items()
            if key in league_keys
        ]
        print(
            f"{key:<16} {item.continent:<14} {item.query_season:<22} "
            f"{item.collection_status:<11} {item.source_league:<38} "
            f"{','.join(markers) or 'continent/all'}"
        )
    print("\nAvailable presets: " + ", ".join(PRESETS))


def rebuild_combined_output(out_root: Path) -> Path | None:
    paths = sorted(
        path
        for path in out_root.glob("*/*_player_current_season_stats.csv")
        if path.is_file()
    )
    frames: list[pd.DataFrame] = []
    for path in paths:
        try:
            frame = pd.read_csv(path)
        except (OSError, pd.errors.EmptyDataError) as exc:
            print(f"WARNING: cannot read {path}: {exc}", file=sys.stderr)
            continue
        if frame.empty:
            continue
        frames.append(frame)
    if not frames:
        return None

    combined = pd.concat(frames, ignore_index=True, sort=False)
    dedupe_columns = [
        name for name in ("league_key", "fotmob_player_id")
        if name in combined.columns
    ]
    if dedupe_columns:
        combined = combined.drop_duplicates(subset=dedupe_columns, keep="last")
    combined_path = out_root / "multileague_player_current_season_stats.csv"
    combined.to_csv(combined_path, index=False, encoding="utf-8-sig")
    error_values = combined.get(
        "error", pd.Series("", index=combined.index, dtype=object),
    ).fillna("").astype(str).str.strip()
    print(
        f"combined: {combined_path} | "
        f"{error_values.eq('').sum()}/{len(combined)} usable rows "
        f"from {len(frames)} league files"
    )
    return combined_path


def rebuild_historical_output(out_root: Path) -> Path | None:
    """Combine every season partition without collapsing repeated players."""
    paths = sorted(
        path
        for path in out_root.rglob("*_player_season_stats.csv")
        if path.is_file()
    )
    frames: list[pd.DataFrame] = []
    required_identity = {"league_key", "source_season", "fotmob_player_id"}
    for path in paths:
        try:
            frame = pd.read_csv(path)
        except (OSError, pd.errors.EmptyDataError) as exc:
            print(f"WARNING: cannot read {path}: {exc}", file=sys.stderr)
            continue
        if frame.empty:
            continue
        frame = frame.copy()
        missing_identity = sorted(required_identity - set(frame.columns))
        if missing_identity:
            print(
                f"WARNING: skipping malformed historical file {path}; "
                f"missing identity columns: {', '.join(missing_identity)}",
                file=sys.stderr,
            )
            continue
        frame["fotmob_player_id"] = frame["fotmob_player_id"].map(
            _canonical_player_id,
        )
        identity_valid = (
            frame["fotmob_player_id"].ne("")
            & frame["league_key"].notna()
            & frame["league_key"].astype(str).str.strip().ne("")
            & frame["source_season"].notna()
            & frame["source_season"].astype(str).str.strip().ne("")
        )
        if not identity_valid.all():
            print(
                f"WARNING: dropping {(~identity_valid).sum()} historical rows "
                f"with incomplete identity from {path}",
                file=sys.stderr,
            )
            frame = frame.loc[identity_valid].copy()
        if frame.empty:
            continue
        frame["historical_source_file"] = str(path.relative_to(out_root))
        frames.append(frame)
    if not frames:
        return None

    combined = pd.concat(frames, ignore_index=True, sort=False)
    identity = ["league_key", "source_season", "fotmob_player_id"]
    combined = combined.drop_duplicates(subset=identity, keep="last")
    sort_columns = [
        name
        for name in ("source_season", "league_key", "fotmob_player_id")
        if name in combined.columns
    ]
    if sort_columns:
        combined = combined.sort_values(sort_columns, kind="stable")

    combined_path = out_root / "multileague_player_seasons.csv"
    combined.to_csv(combined_path, index=False, encoding="utf-8-sig")

    error_values = combined.get(
        "error", pd.Series("", index=combined.index, dtype=object),
    ).fillna("").astype(str).str.strip()
    error_free_mask = error_values.eq("")
    exact_mask = (
        _truthy_series(combined["stats_season_exact"])
        if "stats_season_exact" in combined
        else pd.Series(False, index=combined.index)
    )
    stats_available_mask = (
        _truthy_series(combined["stats_available"])
        if "stats_available" in combined
        else pd.Series(False, index=combined.index)
    )
    usable_mask = error_free_mask & exact_mask & stats_available_mask
    if "stats_usable_for_training" in combined:
        training_usable_mask = (
            usable_mask
            & _truthy_series(combined["stats_usable_for_training"])
        )
    elif "league_collection_status" in combined:
        training_usable_mask = (
            usable_mask
            & combined["league_collection_status"].fillna("").eq("standard")
        )
    else:
        # Backward-compatible fallback for older exports made before the
        # explicit eligibility flag existed.
        training_usable_mask = usable_mask.copy()
    manifest_rows: list[dict[str, Any]] = []
    group_columns = [
        name for name in ("source_season", "league_key")
        if name in combined.columns
    ]
    if group_columns:
        for group_key, group in combined.groupby(group_columns, dropna=False):
            values = group_key if isinstance(group_key, tuple) else (group_key,)
            record = dict(zip(group_columns, values))
            record.update({
                "rows": len(group),
                "usable_rows": int(usable_mask.loc[group.index].sum()),
                "training_usable_rows": int(
                    training_usable_mask.loc[group.index].sum()
                ),
                "error_free_rows": int(error_free_mask.loc[group.index].sum()),
                "stats_available_rows": int(
                    stats_available_mask.loc[group.index].sum()
                ),
                "unique_players": int(group["fotmob_player_id"].nunique())
                if "fotmob_player_id" in group else len(group),
            })
            if "stats_season_exact" in group:
                # CSV round-trips can leave booleans as strings.  ``astype(bool)``
                # would incorrectly count the non-empty string "False" as true.
                exact = _truthy_series(group["stats_season_exact"])
                record["exact_stats_rows"] = int(exact.sum())
            manifest_rows.append(record)
    manifest_path = out_root / "historical_collection_manifest.csv"
    pd.DataFrame(manifest_rows).to_csv(
        manifest_path, index=False, encoding="utf-8-sig",
    )
    print(
        f"historical combined: {combined_path} | "
        f"{usable_mask.sum()}/{len(combined)} usable rows "
        f"from {len(frames)} league-season files"
    )
    return combined_path


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Collect current or historical attacking-player season snapshots "
            "from curated FotMob leagues"
        ),
    )
    parser.add_argument(
        "--preset",
        type=lambda value: value.strip().lower().replace("-", "_"),
        choices=tuple(PRESETS),
        default="global",
        help="League group to collect (default: global, 26 curated leagues)",
    )
    parser.add_argument(
        "--leagues",
        default=None,
        help=(
            "Explicit comma-separated league keys; overrides --preset. "
            "Use --list-leagues to see all keys."
        ),
    )
    parser.add_argument(
        "--seasons",
        default=None,
        help=(
            "Historical season start years. Examples: 2021:2025, "
            "2021-2022,2022-2023, or 2021,2023,2025. Calendar-year "
            "leagues use each start year directly."
        ),
    )
    parser.add_argument(
        "--out-root",
        type=Path,
        default=None,
        help=(
            "Output root. Defaults to output_current_leagues_2026 for current "
            "mode and output_historical_leagues when --seasons is supplied."
        ),
    )
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    parser.add_argument("--min-minutes", type=int, default=90)
    parser.add_argument("--limit", type=int, default=None, help="Limit per league (smoke tests)")
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument(
        "--sleep",
        type=float,
        default=0.20,
        help="Delay between cached API requests in seconds (default: 0.20)",
    )
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument("--refresh-roster", action="store_true")
    parser.add_argument("--no-resume", dest="resume", action="store_false")
    parser.add_argument(
        "--list-leagues",
        action="store_true",
        help="Print the curated catalog and exit without network access",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print selected leagues and URLs without downloading data",
    )
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="Check rating rosters only; do not fetch individual player profiles",
    )
    parser.add_argument(
        "--update-backend",
        action="store_true",
        help="Rebuild api/data/players.json after a successful collection",
    )
    parser.set_defaults(resume=True)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    # Windows Thai locales often default to CP874, which cannot print many
    # European player names. Keep long collection runs from crashing on logs.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    args = parse_args(argv)
    if args.list_leagues:
        print_league_catalog()
        return 0
    try:
        requested = resolve_requested_leagues(args.preset, args.leagues)
        season_years = parse_season_start_years(args.seasons)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    historical_mode = bool(season_years)
    if args.out_root is None:
        args.out_root = (
            DEFAULT_HISTORICAL_OUT_ROOT
            if historical_mode
            else DEFAULT_OUT_ROOT
        )
    tasks: list[tuple[str | None, LeaguePreset]] = []
    coverage_skips: list[str] = []
    if historical_mode:
        for start_year in season_years:
            for key in requested:
                base_preset = LEAGUES[key]
                if (
                    base_preset.historical_start_year is not None
                    and start_year < base_preset.historical_start_year
                ):
                    coverage_skips.append(
                        f"{key}@{start_year} (available from "
                        f"{base_preset.historical_start_year})"
                    )
                    continue
                item = historical_preset(base_preset, start_year)
                tasks.append((season_partition(item), item))
    else:
        tasks = [(None, LEAGUES[key]) for key in requested]

    if coverage_skips:
        print(
            "SKIP: known unavailable historical league-seasons: "
            + ", ".join(coverage_skips),
            file=sys.stderr,
        )

    attention = list(dict.fromkeys(
        f"{item.key}@{item.query_season}={item.collection_status}"
        for _, item in tasks
        if item.collection_status != "standard"
    ))
    if attention:
        print(
            "WARNING: review/smoke-test these opt-in league configurations: "
            + ", ".join(attention),
            file=sys.stderr,
        )

    if args.min_minutes < 0:
        raise SystemExit("--min-minutes must be zero or greater")
    if args.start < 0:
        raise SystemExit("--start must be zero or greater")
    if args.limit is not None and args.limit < 0:
        raise SystemExit("--limit must be zero or greater")
    if args.sleep < 0:
        raise SystemExit("--sleep must be zero or greater")
    if args.update_backend and (args.limit is not None or args.start):
        raise SystemExit(
            "--update-backend cannot be combined with --limit/--start; "
            "finish the league export before rebuilding website data"
        )
    if args.update_backend and historical_mode:
        raise SystemExit(
            "--update-backend cannot be used with --seasons; historical "
            "snapshots must stay separate from the live website player pool"
        )
    if args.dry_run:
        print(
            f"Preset: {args.preset} | selected leagues: {len(requested)} | "
            f"mode: {'historical' if historical_mode else 'current'} | "
            f"collection tasks: {len(tasks)} | coverage skips: "
            f"{len(coverage_skips)} | out: {args.out_root}"
        )
        for partition, item in tasks:
            print(
                f"{item.key:<16} {item.continent:<14} "
                f"{item.query_season:<22} "
                f"{item.collection_status:<11} "
                f"{partition or 'current':<24} {league_page_url(item)}"
            )
        return 0

    args.out_root.mkdir(parents=True, exist_ok=True)
    args.cache_dir.mkdir(parents=True, exist_ok=True)
    base = load_base_module()

    if args.validate_only:
        failures: list[str] = []
        for partition, item in tasks:
            task_label = f"{item.key}@{item.query_season}"
            try:
                roster = build_roster(
                    base, item, args.cache_dir,
                    not args.no_cache and not args.refresh_roster,
                    args.sleep, args.min_minutes,
                )
                if roster.empty:
                    raise RuntimeError(
                        "rating/minutes roster returned zero eligible attackers; "
                        "check the configured season/coverage"
                    )
                print(
                    f"[OK] {task_label:<30} {len(roster):>4} attackers "
                    f"with at least {args.min_minutes} minutes"
                )
            except Exception as exc:
                failures.append(task_label)
                print(f"[FAIL] {task_label}: {exc}", file=sys.stderr)
        if failures:
            print(
                "Validation failed: " + ", ".join(failures),
                file=sys.stderr,
            )
            return 1
        return 0

    print(
        f"Preset: {args.preset} | selected leagues: {len(requested)} | "
        f"mode: {'historical' if historical_mode else 'current'} | "
        f"collection tasks: {len(tasks)} | "
        f"coverage skips: {len(coverage_skips)} | "
        f"backend update: {'on' if args.update_backend else 'off'}",
        flush=True,
    )
    failures: dict[str, str] = {}
    for partition, item in tasks:
        task_label = f"{item.key}@{item.query_season}"
        args.season_partition = partition
        try:
            collect_league(base, item, args)
        except Exception as exc:
            failures[task_label] = str(exc)
            print(
                f"LEAGUE ERROR [{task_label}]: {exc} -- continuing with the next task",
                file=sys.stderr,
                flush=True,
            )
    args.season_partition = None
    if historical_mode:
        rebuild_historical_output(args.out_root)
    else:
        rebuild_combined_output(args.out_root)

    if failures:
        print(
            "Completed with skipped leagues: "
            + ", ".join(f"{key} ({message})" for key, message in failures.items()),
            file=sys.stderr,
        )
        return 1
    if args.update_backend:
        subprocess.run(
            [
                sys.executable,
                "-m",
                "scripts.build_player_pool",
                "--multi-root",
                str(args.out_root),
            ],
            cwd=REPO_ROOT,
            check=True,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
