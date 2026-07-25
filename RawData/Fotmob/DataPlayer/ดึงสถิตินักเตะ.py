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
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import pandas as pd


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_INPUT = BASE_DIR / r"C:\Users\satha\Desktop\Project\Code\RawData\Fotmob\DataPlayer\RawDATA\data-EPL.csv"
DEFAULT_OUT_DIR = BASE_DIR / "output_epl"
DEFAULT_CACHE_DIR = BASE_DIR / ".fotmob_cache_epl"

SEARCH_URL = "https://www.fotmob.com/api/data/search/suggest"
PLAYER_DATA_URL = "https://www.fotmob.com/api/data/playerData"
PLAYER_STATS_URL = "https://www.fotmob.com/api/data/playerStats"

USER_AGENT = "Mozilla/5.0"

MODEL_READY_DROP_SUFFIXES = (
    "_percentile_per90",
    "_percentile",
    "_format",
    "_group",
)

MODEL_READY_BASE_COLUMNS = [
    "source_index",
    "input_player_name",
    "input_position",
    "input_age_at_transfer",
    "input_nationality",
    "input_quota_status",
    "input_season",
    "input_new_team",
    "input_new_league",
    "input_old_club",
    "input_old_country",
    "input_old_league",
    "input_old_league_rating",
    "input_old_league_tier",
    "input_old_league_global_rank",
    "input_player_id",
    "input_source_team",
    "input_source_season",
    "input_transfer_date",
    "input_transfer_type",
    "input_transfer_fee_eur",
    "input_market_value_eur",
    "input_team_folder",
    "input_source_file",
    "match_status",
    "match_score",
    "fotmob_player_id",
    "fotmob_player_name",
    "fotmob_country",
    "fotmob_age",
    "transfer_join_date",
    "fotmob_new_team_name",
    "fotmob_old_team_name",
    "fotmob_old_team_end_date",
    "transfer_type",
    "error",
]

MODEL_READY_RELATION_META = {
    "season_relation",
    "stats_season_requested",
    "stats_season_found",
    "stats_season_exact",
    "stats_season_fallback_reason",
    "fotmob_tournament_name",
    "fotmob_has_deep_stats",
    "fotmob_tournament_match_score",
}

MODEL_READY_BEFORE_STATS = {
    "accurate_long_balls",
    "accurate_passes",
    "aerials_won",
    "assists",
    "big_chances_created",
    "blocked_scoring_attempt",
    "chances_created",
    "cross_accuracy",
    "defensive_actions",
    "dispossessed",
    "dribbles",
    "dribbles_success_rate",
    "duels_won",
    "fouls_committed",
    "fouls_won",
    "goals",
    "headed_shots",
    "interceptions",
    "long_ball_accuracy",
    "matches",
    "minutes",
    "pass_accuracy",
    "penalties_awarded",
    "penalty_goals",
    "possession_won_final_3rd",
    "rating",
    "recoveries",
    "red_cards",
    "shot_count",
    "shot_goals",
    "shot_xg_sum",
    "shot_xgot_sum",
    "shots",
    "shots_on_target",
    "started",
    "successful_crosses",
    "tackles",
    "touches",
    "touches_in_opposition_box",
    "xa",
    "xg",
    "xg_excl_penalty",
    "xgot",
    "yellow_cards",
}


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


def normalize_col(value: Any) -> str:
    text = norm_text(value)
    text = re.sub(r"[^0-9a-z]+", "_", text)
    return re.sub(r"_+", "_", text).strip("_") or "unknown"


def to_iso_date(value: Any) -> str | None:
    if not value:
        return None
    text = str(value)
    try:
        text = text.replace("Z", "+00:00")
        return datetime.fromisoformat(text).date().isoformat()
    except ValueError:
        return str(value)[:10]


def parse_date(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        text = str(value).replace("Z", "+00:00")
        return datetime.fromisoformat(text)
    except ValueError:
        return None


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


def market_value_join_fallback(player_data: dict[str, Any], new_team: Any) -> dict[str, Any] | None:
    values = (player_data.get("marketValues") or {}).get("values") or []
    matches = [
        item
        for item in values
        if item.get("isPeriodStart") and similarity(new_team, item.get("teamName")) >= 0.72
    ]
    return matches[-1] if matches else None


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


def choose_after_selection(row: pd.Series, player_data: dict[str, Any]) -> dict[str, Any]:
    groups = season_groups(player_data)
    requested = clean_season(row.get("season"))
    index, group = find_season_group(groups, requested)
    tournament, tournament_score = choose_tournament(group, row.get("new_league"))
    return {
        "relation": "after_transfer",
        "requested_season": requested,
        "season_index": index,
        "season_name": clean_season(group.get("seasonName")) if group else None,
        "season_found": group is not None,
        "tournament": tournament,
        "tournament_score": tournament_score,
    }


def choose_before_selection(
    row: pd.Series,
    player_data: dict[str, Any],
    after_selection: dict[str, Any],
) -> dict[str, Any]:
    groups = season_groups(player_data)
    requested = previous_season(row.get("season"))
    index, group = find_season_group(groups, requested)
    fallback_reason = None

    if group is None:
        after_index = after_selection.get("season_index")
        if isinstance(after_index, int) and after_index + 1 < len(groups):
            index = after_index + 1
            group = groups[index]
            fallback_reason = "next_available_before_after_season"
        else:
            expected_year = season_start_year(requested)
            candidates = []
            for idx, candidate_group in enumerate(groups):
                candidate_year = season_start_year(candidate_group.get("seasonName"))
                if candidate_year and expected_year and candidate_year <= expected_year:
                    candidates.append((idx, candidate_group))
            if candidates:
                index, group = candidates[0]
                fallback_reason = "nearest_available_year"

    tournament, tournament_score = choose_tournament(group, row.get("old_league"))
    return {
        "relation": "before_transfer",
        "requested_season": requested,
        "season_index": index,
        "season_name": clean_season(group.get("seasonName")) if group else None,
        "season_found": group is not None,
        "season_fallback_reason": fallback_reason,
        "tournament": tournament,
        "tournament_score": tournament_score,
    }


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


def flatten_stats(payload: dict[str, Any] | None) -> dict[str, Any]:
    if not payload:
        return {}
    flat: dict[str, Any] = {}
    for item in iter_stat_items(payload):
        key = normalize_col(item.get("title") or item.get("localizedTitleId"))
        if key not in flat:
            flat[key] = stat_value_to_number(item.get("statValue"))
            flat[f"{key}_per90"] = item.get("per90")
            flat[f"{key}_percentile"] = item.get("percentileRank")
            flat[f"{key}_percentile_per90"] = item.get("percentileRankPer90")
            flat[f"{key}_format"] = item.get("statFormat")
            flat[f"{key}_group"] = item.get("stat_group")

    shotmap = payload.get("shotmap") or []
    if shotmap:
        flat["shot_count"] = len(shotmap)
        flat["shot_goals"] = sum(1 for shot in shotmap if shot.get("eventType") == "Goal")
        flat["shot_xg_sum"] = round(sum(float(shot.get("expectedGoals") or 0) for shot in shotmap), 4)
        flat["shot_xgot_sum"] = round(
            sum(float(shot.get("expectedGoalsOnTarget") or 0) for shot in shotmap),
            4,
        )
    return flat


def get_stats_payload_for_selection(
    player_data: dict[str, Any],
    selection: dict[str, Any],
    cache_dir: Path,
    use_cache: bool,
    sleep_seconds: float,
) -> tuple[dict[str, Any] | None, str]:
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


def transfer_metadata(row: pd.Series, player_data: dict[str, Any], match: dict[str, Any]) -> dict[str, Any]:
    entries = get_senior_entries(player_data)
    new_entry = match.get("new_entry")
    old_entry = match.get("old_entry")
    new_score = match.get("new_team_score")
    old_score = match.get("old_club_score")

    if not new_entry:
        new_entry, new_score = best_entry_for_team(entries, row.get("new_team"), row.get("season"))
    if not old_entry:
        old_entry, old_score = best_entry_for_team(entries, row.get("old_club"), previous_season(row.get("season")))

    fallback = None
    if not new_entry or not new_entry.get("startDate"):
        fallback = market_value_join_fallback(player_data, row.get("new_team"))

    transfer_type = None
    if new_entry and isinstance(new_entry.get("transferType"), dict):
        transfer_type = new_entry["transferType"].get("text")

    return {
        "transfer_join_date": to_iso_date((new_entry or {}).get("startDate"))
        or to_iso_date((fallback or {}).get("date")),
        "transfer_join_source": "careerHistory.startDate"
        if new_entry and new_entry.get("startDate")
        else ("marketValues.isPeriodStart" if fallback else None),
        "fotmob_new_team_id": (new_entry or {}).get("teamId") or (fallback or {}).get("teamId"),
        "fotmob_new_team_name": (new_entry or {}).get("team") or (fallback or {}).get("teamName"),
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
        "input_player_id": row.get("player_id"),
        "input_source_team": row.get("source_team"),
        "input_source_season": row.get("source_season"),
        "input_transfer_date": row.get("transfer_date"),
        "input_transfer_type": row.get("transfer_type"),
        "input_transfer_fee_eur": row.get("transfer_fee_eur"),
        "input_market_value_eur": row.get("market_value_eur"),
        "input_team_folder": row.get("team_folder"),
        "input_source_file": row.get("source_file"),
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


def build_relation_row(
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
            "season_relation": selection.get("relation"),
            "stats_season_requested": selection.get("requested_season"),
            "stats_season_found": selection.get("season_name"),
            "stats_season_exact": selection.get("requested_season") == selection.get("season_name"),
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


def prefixed_stats(row: dict[str, Any], prefix: str, base_keys: set[str]) -> dict[str, Any]:
    return {f"{prefix}_{key}": value for key, value in row.items() if key not in base_keys}


def model_ready_stat_name(column_name: str) -> str:
    if column_name.endswith("_per90"):
        return column_name[: -len("_per90")]
    return column_name


def has_model_ready_drop_suffix(column_name: str) -> bool:
    return any(column_name.endswith(suffix) for suffix in MODEL_READY_DROP_SUFFIXES)


def keep_model_ready_column(column_name: str) -> bool:
    if column_name in MODEL_READY_BASE_COLUMNS:
        return True

    if column_name.startswith("before_"):
        body = column_name[len("before_") :]
        if body in MODEL_READY_RELATION_META:
            return True
        if has_model_ready_drop_suffix(body):
            return False
        return model_ready_stat_name(body) in MODEL_READY_BEFORE_STATS

    if column_name.startswith("after_"):
        body = column_name[len("after_") :]
        if body in MODEL_READY_RELATION_META:
            return True
        if has_model_ready_drop_suffix(body):
            return False
        return True

    return False


def build_model_ready_wide_df(wide_df: pd.DataFrame) -> pd.DataFrame:
    keep_columns = [column for column in wide_df.columns if keep_model_ready_column(column)]
    return wide_df.loc[:, keep_columns].copy()


def process_rows(args: argparse.Namespace) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    source = pd.read_csv(args.input)
    if args.limit is not None:
        source = source.iloc[args.start : args.start + args.limit]
    elif args.start:
        source = source.iloc[args.start :]

    wide_rows: list[dict[str, Any]] = []
    long_rows: list[dict[str, Any]] = []
    match_rows: list[dict[str, Any]] = []

    for source_index, row in source.iterrows():
        print(f"[{source_index}] {row.get('player_name')} -> search", flush=True)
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

            after_selection = choose_after_selection(row, player_data)
            before_selection = choose_before_selection(row, player_data, after_selection)

            relation_rows: list[dict[str, Any]] = []
            for selection in (after_selection, before_selection):
                stats_payload, stats_source = get_stats_payload_for_selection(
                    player_data,
                    selection,
                    args.cache_dir,
                    not args.no_cache,
                    args.sleep,
                )
                relation_row = build_relation_row(
                    base,
                    player_data,
                    selection,
                    stats_payload,
                    stats_source,
                )
                relation_rows.append(relation_row)
                long_rows.append(relation_row)

            base_keys = set(base.keys())
            wide_row = dict(base)
            for relation_row in relation_rows:
                prefix = "after" if relation_row["season_relation"] == "after_transfer" else "before"
                wide_row.update(prefixed_stats(relation_row, prefix, base_keys))
            wide_rows.append(wide_row)
            match_rows.append(base)
        except Exception as exc:  # noqa: BLE001 - report and continue list
            error_row = row.to_dict()
            error_row.update(
                {
                    "source_index": source_index,
                    "match_status": "error",
                    "error": str(exc),
                }
            )
            wide_rows.append(error_row)
            match_rows.append(error_row)
            print(f"  ERROR: {exc}", file=sys.stderr, flush=True)

    return pd.DataFrame(wide_rows), pd.DataFrame(long_rows), pd.DataFrame(match_rows)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="ดึงสถิตินักเตะ FotMob ก่อน/หลังย้ายทีมจาก all_3.csv",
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

    wide_df, long_df, match_df = process_rows(args)
    model_ready_df = build_model_ready_wide_df(wide_df)

    wide_path = args.out_dir / "fotmob_player_transfer_stats_wide.csv"
    long_path = args.out_dir / "fotmob_player_transfer_stats_long.csv"
    match_path = args.out_dir / "fotmob_player_match_report.csv"
    model_ready_path = args.out_dir / "fotmob_player_transfer_stats_model_ready.csv"

    wide_df.to_csv(wide_path, index=False, encoding="utf-8-sig")
    long_df.to_csv(long_path, index=False, encoding="utf-8-sig")
    match_df.to_csv(match_path, index=False, encoding="utf-8-sig")
    model_ready_df.to_csv(model_ready_path, index=False, encoding="utf-8-sig")

    print(f"saved: {wide_path}")
    print(f"saved: {long_path}")
    print(f"saved: {match_path}")
    print(f"saved: {model_ready_path}")
    print(f"wide rows: {len(wide_df)}")
    print(f"model-ready columns: {len(model_ready_df.columns)}")
    print(f"long rows: {len(long_df)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
