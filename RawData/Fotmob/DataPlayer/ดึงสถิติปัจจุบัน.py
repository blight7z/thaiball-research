"""ดึงสถิตินักเตะ FotMob ฤดูกาลปัจจุบัน (2025/2026)

ทำงานตาม flow:
    all_2.csv
      -> อ่านข้อมูลนักเตะทีละแถว (Pandas)
      -> search_players() ค้นหาใน FotMob
      -> ได้ Candidate หลายคน
      -> load_player_data() โหลดข้อมูลแต่ละ Candidate
      -> score_candidate() ให้คะแนนความเหมือน
           (ชื่อ / ทีมใหม่ / ทีมเก่า / สัญชาติ / อายุ / ฤดูกาล)
      -> เลือก Candidate คะแนนดีที่สุด
      -> โหลด Player Stats Season ปัจจุบัน 2025/2026
      -> รวมข้อมูลทั้งหมดเป็น DataFrame
      -> เขียนออก CSV

ฟิลด์สถิติ (ตามที่ต้องการ):
    Shooting:   Goals, Expected goals (xG), xG on target (xGOT),
                Non-penalty xG, Shots, Shots on target, Headed shots
    Passing:    Assists, Expected assists (xA), Successful passes,
                Successful passes %, Accurate long balls, Accurate long balls %,
                Chances created, Big chances created, Successful crosses,
                Successful crosses %
    Possession: Successful dribbles, Successful dribbles %, Duels won,
                Duels won %, Aerial duels won, Aerial duels won %, Touches,
                Touches in opposition box, Dispossessed, Fouls won
    Defending:  Defensive contributions, Tackles, Interceptions, Blocked shots,
                Fouls committed, Recoveries, Dribbled past, Clearances,
                Clean sheets, Goals conceded while on pitch, xG against while on pitch
    Discipline: Yellow cards, Red cards
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import time
import unicodedata
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import pandas as pd


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_INPUT = BASE_DIR / "thai_league_attackers_2025.csv"
DEFAULT_OUT_DIR = BASE_DIR / "output3"
DEFAULT_CACHE_DIR = BASE_DIR / ".fotmob_cache"

SEARCH_URL = "https://www.fotmob.com/api/data/search/suggest"
PLAYER_DATA_URL = "https://www.fotmob.com/api/data/playerData"
PLAYER_STATS_URL = "https://www.fotmob.com/api/data/playerStats"

USER_AGENT = "Mozilla/5.0"

# ฤดูกาลปัจจุบันที่ต้องการดึง (สองรูปแบบ: แบบมี "/" และแบบมี "-")
CURRENT_SEASON_SLASH = "2025/2026"
CURRENT_SEASON_DASH = "2025-2026"


# ---------------------------------------------------------------------------
# เครื่องมือช่วยเทียบข้อความ / ทำความสะอาดค่า
# ---------------------------------------------------------------------------

def norm_text(value: Any) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return ""
    text = str(value).strip().lower()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.replace("&", " and ")
    text = re.sub(r"[^0-9a-z]+", " ", text)
    stop_words = {
        "fc",
        "cf",
        "afc",
        "sc",
        "club",
        "football",
        "sporting",
        "united",
        "the",
        "de",
        "da",
        "do",
        "dos",
    }
    tokens = [token for token in text.split() if token not in stop_words]
    return " ".join(tokens)


def similarity(left: Any, right: Any) -> float:
    left_norm = norm_text(left)
    right_norm = norm_text(right)
    if not left_norm or not right_norm:
        return 0.0
    if left_norm == right_norm:
        return 1.0
    if left_norm in right_norm or right_norm in left_norm:
        shorter = min(len(left_norm), len(right_norm))
        longer = max(len(left_norm), len(right_norm))
        return max(0.82, shorter / longer)
    return SequenceMatcher(None, left_norm, right_norm).ratio()


def clean_season(value: Any) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return ""
    text = str(value).strip()
    return text.replace("-", "/")


def previous_season(value: Any) -> str:
    season = clean_season(value)
    match = re.fullmatch(r"(\d{4})/(\d{4})", season)
    if match:
        start, end = map(int, match.groups())
        return f"{start - 1}/{end - 1}"
    match = re.fullmatch(r"(\d{4})", season)
    if match:
        return str(int(match.group(1)) - 1)
    return season


def season_start_year(value: Any) -> int | None:
    match = re.search(r"\d{4}", str(value or ""))
    return int(match.group(0)) if match else None


def to_iso_date(value: Any) -> str | None:
    if not value:
        return None
    text = str(value)
    try:
        text = text.replace("Z", "+00:00")
        return datetime.fromisoformat(text).date().isoformat()
    except ValueError:
        return str(value)[:10]


# ---------------------------------------------------------------------------
# HTTP + cache (ใช้ curl เหมือนสคริปต์เดิม)
# ---------------------------------------------------------------------------

def http_get_json(
    url: str,
    cache_dir: Path,
    use_cache: bool = True,
    sleep_seconds: float = 0.0,
    retries: int = 2,
) -> Any:
    cache_dir.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(url.encode("utf-8")).hexdigest()
    cache_path = cache_dir / f"{key}.json"

    if use_cache and cache_path.exists():
        return json.loads(cache_path.read_text(encoding="utf-8"))

    curl = shutil.which("curl.exe") or shutil.which("curl")
    if not curl:
        raise RuntimeError("ไม่พบ curl.exe/curl ในเครื่อง")

    last_error: Exception | None = None
    for attempt in range(retries + 1):
        try:
            result = subprocess.run(
                [
                    curl,
                    "-L",
                    "-s",
                    "--compressed",
                    "-H",
                    f"User-Agent: {USER_AGENT}",
                    "-H",
                    "Accept: application/json",
                    url,
                ],
                check=True,
                capture_output=True,
                timeout=45,
            )
            text = result.stdout.decode("utf-8", "replace").strip()
            if text.startswith("<"):
                raise RuntimeError(f"FotMob returned HTML, not JSON: {url}")
            data = json.loads(text)
            if use_cache:
                cache_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            if sleep_seconds:
                time.sleep(sleep_seconds)
            return data
        except Exception as exc:  # noqa: BLE001 - keep retry context
            last_error = exc
            if attempt < retries:
                time.sleep(1 + attempt)

    raise RuntimeError(f"โหลด JSON ไม่สำเร็จ: {url}") from last_error


def build_url(base: str, params: dict[str, Any]) -> str:
    return f"{base}?{urlencode(params)}"


# ---------------------------------------------------------------------------
# ค้นหานักเตะ + โหลดข้อมูล
# ---------------------------------------------------------------------------

def flatten_search_results(payload: Any) -> list[dict[str, Any]]:
    seen: set[str] = set()
    players: list[dict[str, Any]] = []
    if not isinstance(payload, list):
        return players
    for group in payload:
        for item in group.get("suggestions", []) if isinstance(group, dict) else []:
            if item.get("type") != "player" or item.get("isCoach"):
                continue
            player_id = str(item.get("id") or "")
            if not player_id or player_id in seen:
                continue
            seen.add(player_id)
            players.append(item)
    return players


def search_players(
    name: str,
    cache_dir: Path,
    use_cache: bool,
    sleep_seconds: float,
    hits: int,
) -> list[dict[str, Any]]:
    tokens = [token for token in re.split(r"\s+", str(name).strip()) if token]
    queries = [str(name).strip()]
    if len(tokens) > 2:
        queries.append(f"{tokens[0]} {tokens[-1]}")
    if len(tokens) > 1:
        queries.append(tokens[-1])

    all_candidates: list[dict[str, Any]] = []
    seen: set[str] = set()
    for query in dict.fromkeys(q for q in queries if q):
        url = build_url(SEARCH_URL, {"hits": hits, "lang": "en", "term": query})
        payload = http_get_json(url, cache_dir, use_cache, sleep_seconds)
        for candidate in flatten_search_results(payload):
            player_id = str(candidate.get("id") or "")
            if player_id not in seen:
                seen.add(player_id)
                all_candidates.append(candidate)
    return all_candidates


def load_player_data(
    player_id: str | int,
    cache_dir: Path,
    use_cache: bool,
    sleep_seconds: float,
) -> dict[str, Any]:
    url = build_url(PLAYER_DATA_URL, {"id": player_id})
    return http_get_json(url, cache_dir, use_cache, sleep_seconds)


def load_player_stats(
    player_id: str | int,
    season_id: str,
    cache_dir: Path,
    use_cache: bool,
    sleep_seconds: float,
) -> dict[str, Any] | None:
    if not season_id:
        return None
    url = build_url(PLAYER_STATS_URL, {"playerId": player_id, "seasonId": season_id})
    return http_get_json(url, cache_dir, use_cache, sleep_seconds)


# ---------------------------------------------------------------------------
# ดึง metadata พื้นฐานของนักเตะ (สัญชาติ/อายุ/career history)
# ---------------------------------------------------------------------------

def get_player_country(player_data: dict[str, Any]) -> tuple[str | None, str | None]:
    for item in player_data.get("playerInformation", []) or []:
        if item.get("translationKey") == "country_sentencecase" or item.get("title") == "Country":
            value = item.get("value") or {}
            return value.get("fallback"), item.get("countryCode")
    person = (player_data.get("meta") or {}).get("personJSONLD") or {}
    nationality = person.get("nationality") or {}
    return nationality.get("name"), None


def get_player_age(player_data: dict[str, Any]) -> int | None:
    for item in player_data.get("playerInformation", []) or []:
        if item.get("translationKey") == "age_sentencecase" or item.get("title") == "Age":
            value = item.get("value") or {}
            number = value.get("numberValue")
            if number is not None:
                return int(number)
    return None


def get_senior_entries(player_data: dict[str, Any]) -> list[dict[str, Any]]:
    career = player_data.get("careerHistory") or {}
    items = career.get("careerItems") or {}
    senior = items.get("senior") or {}
    return senior.get("teamEntries") or []


def best_entry_for_team(
    entries: list[dict[str, Any]],
    team_name: Any,
    season: Any | None = None,
) -> tuple[dict[str, Any] | None, float]:
    if not entries or not team_name:
        return None, 0.0
    target_year = season_start_year(clean_season(season)) if season else None
    best_entry: dict[str, Any] | None = None
    best_score = 0.0
    for entry in entries:
        score = similarity(team_name, entry.get("team"))
        start_year = season_start_year(entry.get("startDate"))
        end_year = season_start_year(entry.get("endDate")) or 9999
        if target_year and start_year and start_year <= target_year <= end_year:
            score += 0.12
        if entry.get("active"):
            score += 0.03
        if score > best_score:
            best_entry = entry
            best_score = score
    return best_entry, best_score


# ---------------------------------------------------------------------------
# ให้คะแนน Candidate ความเหมือน (ชื่อ/ทีมใหม่/ทีมเก่า/สัญชาติ/อายุ/ฤดูกาล)
# ---------------------------------------------------------------------------

def score_candidate(
    row: pd.Series,
    candidate: dict[str, Any],
    player_data: dict[str, Any],
) -> dict[str, Any]:
    input_name = row.get("player_name")
    new_team = row.get("new_team")
    old_club = row.get("old_club")
    nationality = row.get("nationality")
    target_season = clean_season(row.get("season"))
    before_season = previous_season(row.get("season"))

    entries = get_senior_entries(player_data)
    country_name, country_code = get_player_country(player_data)
    player_age = get_player_age(player_data)

    primary_team = (player_data.get("primaryTeam") or {}).get("teamName")
    new_entry, new_entry_score = best_entry_for_team(entries, new_team, target_season)
    old_entry, old_entry_score = best_entry_for_team(entries, old_club, before_season)

    seasons = {clean_season(s.get("seasonName")) for s in player_data.get("statSeasons", []) or []}

    name_score = similarity(input_name, player_data.get("name") or candidate.get("name"))
    primary_team_score = similarity(new_team, primary_team)
    country_score = similarity(nationality, country_name)

    score = 0.0
    score += name_score * 35
    score += max(primary_team_score, new_entry_score) * 22
    score += old_entry_score * 16
    score += country_score * 14
    if target_season in seasons:
        score += 5
    if before_season in seasons:
        score += 4
    if pd.notna(row.get("age_at_transfer")) and player_age is not None:
        age_diff = abs(float(row.get("age_at_transfer")) - player_age)
        if age_diff <= 1:
            score += 4
        elif age_diff <= 2:
            score += 2

    return {
        "score": round(score, 2),
        "name_score": round(name_score, 3),
        "new_team_score": round(max(primary_team_score, new_entry_score), 3),
        "old_club_score": round(old_entry_score, 3),
        "nationality_score": round(country_score, 3),
        "fotmob_player_id": player_data.get("id"),
        "fotmob_player_name": player_data.get("name"),
        "fotmob_country": country_name,
        "fotmob_country_code": country_code,
        "fotmob_primary_team": primary_team,
        "fotmob_age": player_age,
        "new_entry": new_entry,
        "old_entry": old_entry,
    }


def resolve_player(
    row: pd.Series,
    cache_dir: Path,
    use_cache: bool,
    sleep_seconds: float,
    search_hits: int,
    candidate_limit: int,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    candidates = search_players(
        str(row.get("player_name") or ""),
        cache_dir,
        use_cache,
        sleep_seconds,
        search_hits,
    )[:candidate_limit]

    best_data: dict[str, Any] | None = None
    best_match: dict[str, Any] | None = None

    for candidate in candidates:
        try:
            player_data = load_player_data(candidate["id"], cache_dir, use_cache, sleep_seconds)
            match = score_candidate(row, candidate, player_data)
        except Exception as exc:  # noqa: BLE001 - keep bad candidate visible
            match = {
                "score": 0,
                "fotmob_player_id": candidate.get("id"),
                "fotmob_player_name": candidate.get("name"),
                "error": str(exc),
            }
            player_data = None

        if best_match is None or match["score"] > best_match["score"]:
            best_match = match
            best_data = player_data

    return best_data, best_match


# ---------------------------------------------------------------------------
# เลือกฤดูกาล 2025/2026 (current) + tournament หลัก
# ---------------------------------------------------------------------------

def season_groups(player_data: dict[str, Any]) -> list[dict[str, Any]]:
    return player_data.get("statSeasons", []) or []


def find_season_group(
    groups: list[dict[str, Any]],
    requested_season: str,
) -> tuple[int | None, dict[str, Any] | None]:
    requested = clean_season(requested_season)
    for index, group in enumerate(groups):
        if clean_season(group.get("seasonName")) == requested:
            return index, group
    return None, None


def choose_tournament(
    season_group: dict[str, Any] | None,
    expected_league: Any,
) -> tuple[dict[str, Any] | None, float]:
    if not season_group:
        return None, 0.0
    tournaments = season_group.get("tournaments") or []
    if not tournaments:
        return None, 0.0
    if not expected_league:
        return tournaments[0], 0.0
    scored = [(similarity(expected_league, item.get("name")), item) for item in tournaments]
    scored.sort(key=lambda item: item[0], reverse=True)
    best_score, best_tournament = scored[0]
    if best_score < 0.35:
        return tournaments[0], best_score
    return best_tournament, best_score


def choose_current_season(
    row: pd.Series,
    player_data: dict[str, Any],
) -> dict[str, Any]:
    """เลือกฤดูกาล 2025/2026 — ถ้าไม่มีให้ fallback ไปฤดูกาลล่าสุดที่มี (index 0)."""
    groups = season_groups(player_data)
    index, group = find_season_group(groups, CURRENT_SEASON_SLASH)
    fallback_reason = None

    if group is None:
        # fallback: ใช้ฤดูกาลแรกสุดในรายการ = ล่าสุดที่ FotMob มีให้
        if groups:
            index = 0
            group = groups[0]
            fallback_reason = "latest_available_season"

    tournament, tournament_score = choose_tournament(group, row.get("new_league"))
    return {
        "relation": "current_season",
        "requested_season": CURRENT_SEASON_SLASH,
        "season_index": index,
        "season_name": clean_season(group.get("seasonName")) if group else None,
        "season_found": group is not None,
        "season_exact": clean_season(group.get("seasonName")) == CURRENT_SEASON_SLASH if group else False,
        "season_fallback_reason": fallback_reason,
        "tournament": tournament,
        "tournament_score": tournament_score,
    }


def get_stats_payload_for_selection(
    player_data: dict[str, Any],
    selection: dict[str, Any],
    cache_dir: Path,
    use_cache: bool,
    sleep_seconds: float,
) -> tuple[dict[str, Any] | None, str]:
    """firstSeasonStats == ฤดูกาลปัจจุบัน league หลักเสมอ -> ใช้ได้เลย;
    ถ้า tournament ตรงไม่ได้เป็น league แรก ให้เรียก playerStats."""
    tournament = selection.get("tournament") or {}
    entry_id = tournament.get("entryId")
    if not entry_id:
        return None, "missing_entry_id"

    first_group = (player_data.get("statSeasons") or [{}])[0]
    first_tournament = (first_group.get("tournaments") or [{}])[0]
    if entry_id == first_tournament.get("entryId") and player_data.get("firstSeasonStats"):
        return player_data["firstSeasonStats"], "playerData.firstSeasonStats"

    payload = load_player_stats(
        player_data["id"],
        entry_id,
        cache_dir,
        use_cache,
        sleep_seconds,
    )
    return payload, "playerStats"


# ---------------------------------------------------------------------------
# Flatten stats -> แมปตามฟิลด์ที่ต้องการ (ตรง schema ผู้ใช้)
# ---------------------------------------------------------------------------

def stat_value_to_number(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return value
    text = str(value).strip().replace("%", "")
    try:
        if "." in text:
            return float(text)
        return int(text)
    except ValueError:
        return value


def iter_stat_items(payload: dict[str, Any]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []

    def collect(group: Any, parent_title: str | None = None) -> None:
        if isinstance(group, dict):
            if "statValue" in group and ("title" in group or "localizedTitleId" in group):
                item = dict(group)
                item["stat_group"] = parent_title
                items.append(item)
            for child in group.get("items", []) or []:
                collect(child, group.get("title") or parent_title)
        elif isinstance(group, list):
            for child in group:
                collect(child, parent_title)

    collect(payload.get("topStatCard"))
    collect(payload.get("statsSection"))
    return items


# แมป "ชื่อที่ผู้ใช้ต้องการ" -> (ชื่อ FotMob จริงใน payload, กลุ่มที่คาดไว้)
# สร้างไว้ก่อนวนลูป เพื่อรองรับชื่อที่อาจมีหลายแบบใน payload
FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    # Shooting
    "goals": ("Goals",),
    "expected_goals_xg": ("xG",),
    "xg_on_target_xgot": ("xGOT",),
    "non_penalty_xg": ("xG excl. penalty",),
    "shots": ("Shots",),
    "shots_on_target": ("Shots on target",),
    "headed_shots": ("Headed shots",),
    # Passing
    "assists": ("Assists",),
    "expected_assists_xa": ("xA",),
    "successful_passes": ("Accurate passes",),
    "successful_passes_pct": ("Pass accuracy",),
    "accurate_long_balls": ("Accurate long balls",),
    "accurate_long_balls_pct": ("Long ball accuracy",),
    "chances_created": ("Chances created",),
    "big_chances_created": ("Big chances created",),
    "successful_crosses": ("Successful crosses",),
    "successful_crosses_pct": ("Cross accuracy",),
    # Possession
    "successful_dribbles": ("Dribbles",),
    "successful_dribbles_pct": ("Dribbles success rate",),
    "duels_won": ("Duels won",),
    "duels_won_pct": ("Duels won %",),
    "aerial_duels_won": ("Aerials won",),
    "aerial_duels_won_pct": ("Aerials won %",),
    "touches": ("Touches",),
    "touches_in_opposition_box": ("Touches in opposition box",),
    "dispossessed": ("Dispossessed",),
    "fouls_won": ("Fouls won",),
    # Defending
    "defensive_contributions": ("Defensive actions",),
    "tackles": ("Tackles",),
    "interceptions": ("Interceptions",),
    "blocked_shots": ("Blocked scoring attempt",),
    "fouls_committed": ("Fouls committed",),
    "recoveries": ("Recoveries",),
    "dribbled_past": ("Dribbled past",),
    "clearances": ("Clearances",),
    "clean_sheets": ("Clean sheets",),
    "goals_conceded_while_on_pitch": ("Goals conceded while on pitch",),
    "xg_against_while_on_pitch": ("xG against while on pitch",),
    # Discipline
    "yellow_cards": ("Yellow cards",),
    "red_cards": ("Red cards",),
}

# ลำดับคอลัมน์สถิติในผลลัพธ์ (ตามกลุ่มของผู้ใช้)
STAT_COLUMN_ORDER: list[str] = [
    # Shooting
    "goals",
    "expected_goals_xg",
    "xg_on_target_xgot",
    "non_penalty_xg",
    "shots",
    "shots_on_target",
    "headed_shots",
    # Passing
    "assists",
    "expected_assists_xa",
    "successful_passes",
    "successful_passes_pct",
    "accurate_long_balls",
    "accurate_long_balls_pct",
    "chances_created",
    "big_chances_created",
    "successful_crosses",
    "successful_crosses_pct",
    # Possession
    "successful_dribbles",
    "successful_dribbles_pct",
    "duels_won",
    "duels_won_pct",
    "aerial_duels_won",
    "aerial_duels_won_pct",
    "touches",
    "touches_in_opposition_box",
    "dispossessed",
    "fouls_won",
    # Defending
    "defensive_contributions",
    "tackles",
    "interceptions",
    "blocked_shots",
    "fouls_committed",
    "recoveries",
    "dribbled_past",
    "clearances",
    "clean_sheets",
    "goals_conceded_while_on_pitch",
    "xg_against_while_on_pitch",
    # Discipline
    "yellow_cards",
    "red_cards",
]


def flatten_stats(payload: dict[str, Any] | None) -> dict[str, Any]:
    """แปลง payload ให้เป็น dict ตาม schema ที่ผู้ใช้กำหนด."""
    if not payload:
        return {col: None for col in STAT_COLUMN_ORDER}

    # index stat ตามชื่อ FotMob จริง (เอาตัวแรกที่เจอในแต่ละ group)
    by_title: dict[str, Any] = {}
    for item in iter_stat_items(payload):
        title = item.get("title") or item.get("localizedTitleId")
        if title and title not in by_title:
            by_title[title] = stat_value_to_number(item.get("statValue"))

    out: dict[str, Any] = {}
    for col in STAT_COLUMN_ORDER:
        aliases = FIELD_ALIASES.get(col, ())
        value = None
        for alias in aliases:
            if alias in by_title:
                value = by_title[alias]
                break
        out[col] = value
    return out


# ---------------------------------------------------------------------------
# สร้างแถวผลลัพธ์
# ---------------------------------------------------------------------------

def transfer_metadata(row: pd.Series, player_data: dict[str, Any], match: dict[str, Any]) -> dict[str, Any]:
    entries = get_senior_entries(player_data)
    new_entry = match.get("new_entry")
    old_entry = match.get("old_entry")
    new_score = match.get("new_team_score")
    old_score = match.get("old_club_score")

    if not new_entry:
        new_entry, new_score = best_entry_for_team(entries, row.get("new_team"), row.get("season"))
    if not old_entry:
        old_entry, old_score = best_entry_for_team(
            entries, row.get("old_club"), previous_season(row.get("season"))
        )

    transfer_type = None
    if new_entry and isinstance(new_entry.get("transferType"), dict):
        transfer_type = new_entry["transferType"].get("text")

    return {
        "transfer_join_date": to_iso_date((new_entry or {}).get("startDate")),
        "fotmob_new_team_id": (new_entry or {}).get("teamId"),
        "fotmob_new_team_name": (new_entry or {}).get("team"),
        "fotmob_new_team_match_score": round(float(new_score or 0), 3),
        "fotmob_old_team_id": (old_entry or {}).get("teamId"),
        "fotmob_old_team_name": (old_entry or {}).get("team"),
        "fotmob_old_team_match_score": round(float(old_score or 0), 3),
        "fotmob_old_team_end_date": to_iso_date((old_entry or {}).get("endDate")),
        "transfer_type": transfer_type,
    }


def row_base_metadata(
    source_index: int,
    row: pd.Series,
    match: dict[str, Any],
    transfer_meta: dict[str, Any],
) -> dict[str, Any]:
    status = "high"
    if match.get("score", 0) < 55:
        status = "low"
    elif match.get("score", 0) < 72:
        status = "medium"

    base = {
        "source_index": source_index,
        "input_player_name": row.get("player_name"),
        "input_position": row.get("position"),
        "input_age_at_transfer": row.get("age_at_transfer"),
        "input_nationality": row.get("nationality"),
        "input_quota_status": row.get("quota_status"),
        "input_season": row.get("season"),
        "input_new_team": row.get("new_team"),
        "input_new_league": row.get("new_league"),
        "input_old_club": row.get("old_club"),
        "input_old_country": row.get("old_country"),
        "input_old_league": row.get("old_league"),
        "input_old_league_rating": row.get("old_league_rating"),
        "input_old_league_tier": row.get("old_league_tier"),
        "input_old_league_global_rank": row.get("old_league_global_rank"),
        "match_status": status,
        "match_score": match.get("score"),
        "match_name_score": match.get("name_score"),
        "match_new_team_score": match.get("new_team_score"),
        "match_old_club_score": match.get("old_club_score"),
        "match_nationality_score": match.get("nationality_score"),
        "fotmob_player_id": match.get("fotmob_player_id"),
        "fotmob_player_name": match.get("fotmob_player_name"),
        "fotmob_country": match.get("fotmob_country"),
        "fotmob_country_code": match.get("fotmob_country_code"),
        "fotmob_primary_team": match.get("fotmob_primary_team"),
        "fotmob_age": match.get("fotmob_age"),
    }
    base.update(transfer_meta)
    return base


def build_current_season_row(
    base: dict[str, Any],
    player_data: dict[str, Any],
    selection: dict[str, Any],
    stats_payload: dict[str, Any] | None,
    stats_source: str,
) -> dict[str, Any]:
    tournament = selection.get("tournament") or {}
    row = dict(base)
    row.update(
        {
            "stats_season_requested": selection.get("requested_season"),
            "stats_season_found": selection.get("season_name"),
            "stats_season_exact": selection.get("season_exact"),
            "stats_season_fallback_reason": selection.get("season_fallback_reason"),
            "fotmob_tournament_id": tournament.get("tournamentId"),
            "fotmob_tournament_name": tournament.get("name"),
            "fotmob_entry_id": tournament.get("entryId"),
            "fotmob_has_deep_stats": tournament.get("hasDeepStats"),
            "fotmob_tournament_match_score": round(float(selection.get("tournament_score") or 0), 3),
            "stats_source": stats_source,
        }
    )
    row.update(flatten_stats(stats_payload))
    return row


# ---------------------------------------------------------------------------
# Main loop
# ---------------------------------------------------------------------------

def process_rows(args: argparse.Namespace) -> tuple[pd.DataFrame, pd.DataFrame]:
    source = pd.read_csv(args.input)
    if args.limit is not None:
        source = source.iloc[args.start : args.start + args.limit]
    elif args.start:
        source = source.iloc[args.start :]

    out_rows: list[dict[str, Any]] = []
    match_rows: list[dict[str, Any]] = []

    total = len(source)
    for source_index, row in source.iterrows():
        print(f"[{source_index + 1}/{total}] {row.get('player_name')} -> search", flush=True)
        try:
            player_data, match = resolve_player(
                row,
                args.cache_dir,
                not args.no_cache,
                args.sleep,
                args.search_hits,
                args.candidate_limit,
            )
            if not player_data or not match:
                raise RuntimeError("หา candidate ใน FotMob ไม่เจอ")

            transfer_meta = transfer_metadata(row, player_data, match)
            base = row_base_metadata(source_index, row, match, transfer_meta)

            selection = choose_current_season(row, player_data)
            stats_payload, stats_source = get_stats_payload_for_selection(
                player_data,
                selection,
                args.cache_dir,
                not args.no_cache,
                args.sleep,
            )
            out_row = build_current_season_row(base, player_data, selection, stats_payload, stats_source)
            out_rows.append(out_row)
            match_rows.append(base)

            season_label = selection.get("season_name") or "?"
            tm = (selection.get("tournament") or {}).get("name") or "?"
            print(
                f"  OK  -> {match.get('fotmob_player_name')} (score {match.get('score')}) "
                f"| season {season_label} | {tm} | via {stats_source}",
                flush=True,
            )
        except Exception as exc:  # noqa: BLE001 - report and continue list
            error_row = row.to_dict()
            error_row.update(
                {
                    "source_index": source_index,
                    "match_status": "error",
                    "error": str(exc),
                }
            )
            out_rows.append(error_row)
            match_rows.append(error_row)
            print(f"  ERROR: {exc}", file=sys.stderr, flush=True)

    return pd.DataFrame(out_rows), pd.DataFrame(match_rows)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="ดึงสถิตินักเตะ FotMob ฤดูกาลปัจจุบัน 2025/2026 จาก all_2.csv",
    )
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    parser.add_argument("--limit", type=int, default=None, help="ใช้ทดสอบบางแถวก่อน")
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--sleep", type=float, default=0.15, help="หน่วงเวลาแต่ละ request")
    parser.add_argument("--search-hits", type=int, default=12)
    parser.add_argument("--candidate-limit", type=int, default=5)
    parser.add_argument("--no-cache", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)

    out_df, match_df = process_rows(args)

    out_path = args.out_dir / "fotmob_player_current_season_stats.csv"
    match_path = args.out_dir / "fotmob_player_match_report.csv"

    out_df.to_csv(out_path, index=False, encoding="utf-8-sig")
    match_df.to_csv(match_path, index=False, encoding="utf-8-sig")

    print(f"saved: {out_path}")
    print(f"saved: {match_path}")
    print(f"rows: {len(out_df)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
