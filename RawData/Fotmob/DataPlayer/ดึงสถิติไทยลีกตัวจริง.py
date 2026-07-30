"""ดึงสถิตินักเตะ FotMob ฤดูกาลปัจจุบัน (2025/2026) สำหรับไทยลีก

ออกแบบเฉพาะสำหรับไฟล์ thai_league_attackers_2025.csv ที่มีคอลัมน์:
    player, club, position, age, height_m, preferred_foot, nationality

(ไม่มี old_club / season / league เหมือน all_2.csv)

ทำงานตาม flow:
    thai_league_attackers_2025.csv
      -> อ่านข้อมูลนักเตะทีละแถว (Pandas)
      -> search_players() ค้นหาใน FotMob
      -> ได้ Candidate หลายคน
      -> load_player_data() โหลดข้อมูลแต่ละ Candidate
      -> score_candidate() ให้คะแนนความเหมือน
           (ชื่อ / ทีม(club) / สัญชาติ / อายุ / ตำแหน่ง)
      -> เลือก Candidate คะแนนดีที่สุด
      -> โหลด Player Stats Season ปัจจุบัน 2025/2026
      -> รวมข้อมูลทั้งหมดเป็น DataFrame
      -> เขียนออก CSV

ฟิลด์สถิติ:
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

from RawData.Fotmob.DataPlayer.league_lookup import (
    get_league_info,
    iso3_to_country,
)


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_INPUT = BASE_DIR / "thai_league_attackers_2025.csv"
# Keep the dedicated Thai export on the same path consumed by
# scripts/build_player_pool.py so ``--update-backend`` can discover it without
# a manual copy/rename step.
DEFAULT_OUT_DIR = BASE_DIR / "output_thaileague"
DEFAULT_CACHE_DIR = BASE_DIR / ".fotmob_cache"

SEARCH_URL = "https://www.fotmob.com/api/data/search/suggest"
PLAYER_DATA_URL = "https://www.fotmob.com/api/data/playerData"
PLAYER_STATS_URL = "https://www.fotmob.com/api/data/playerStats"

USER_AGENT = "Mozilla/5.0"

# ฤดูกาลปัจจุบันที่ต้องการดึง
CURRENT_SEASON = "2025/2026"

# ลีกที่คาดหวาน (สำหรับเลือก tournament เมื่อนักเตะอยู่หลายทัวร์นาเมนต์)
EXPECTED_LEAGUE = "Thai League"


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
    return str(value).strip().replace("-", "/")


def to_iso_date(value: Any) -> str | None:
    if not value:
        return None
    text = str(value)
    try:
        text = text.replace("Z", "+00:00")
        return datetime.fromisoformat(text).date().isoformat()
    except ValueError:
        return str(value)[:10]


def season_start_year(value: Any) -> int | None:
    match = re.search(r"\d{4}", str(value or ""))
    return int(match.group(0)) if match else None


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
# ดึง metadata พื้นฐานของนักเตะ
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


def get_player_position(player_data: dict[str, Any]) -> str | None:
    """ตำแหน่งหลักจาก positionDescription.primaryPosition.label."""
    pos = player_data.get("positionDescription") or {}
    if isinstance(pos, dict):
        primary = pos.get("primaryPosition") or {}
        if isinstance(primary, dict) and primary.get("label"):
            return primary.get("label")
    if isinstance(pos, str):
        return pos
    return None


def get_player_all_positions(player_data: dict[str, Any]) -> list[str]:
    """ตำแหน่งทั้งหมดที่เคยเล่น (จาก positions[]) — เอาแค่ label."""
    pos = player_data.get("positionDescription") or {}
    if not isinstance(pos, dict):
        return []
    out: list[str] = []
    for p in pos.get("positions", []) or []:
        label = (p.get("strPos") or {}).get("label")
        if label and label not in out:
            out.append(label)
    return out


# ---------------------------------------------------------------------------
# ดึง profile นักเตะ (ส่วนสูง/อายุ/วันเกิด/เท้า/สัญชาติ/มูลค่า/สัญญา/ตำแหน่ง)
# ---------------------------------------------------------------------------

def get_player_height(player_data: dict[str, Any]) -> Any:
    """คืนค่าส่วนสูงเป็น cm (number) หรือ None."""
    for item in player_data.get("playerInformation", []) or []:
        if item.get("translationKey") == "height_sentencecase" or item.get("title") == "Height":
            value = item.get("value") or {}
            number = value.get("numberValue")
            if number is not None:
                return number
    return None


def get_player_preferred_foot(player_data: dict[str, Any]) -> str | None:
    for item in player_data.get("playerInformation", []) or []:
        if item.get("translationKey") == "preferred_foot" or item.get("title") == "Preferred foot":
            value = item.get("value") or {}
            return value.get("fallback") or value.get("key")
    return None


def get_market_value(player_data: dict[str, Any]) -> dict[str, Any]:
    """มูลค่าตัวล่าสุดจาก marketValues.values[-1] + คำอธิบายจาก playerInformation."""
    out: dict[str, Any] = {
        "market_value_eur": None,
        "market_value_text": None,
        "market_value_lower": None,
        "market_value_upper": None,
        "market_value_date": None,
    }
    # คำอธิบายสวยงาม เช่น "€1.1m"
    for item in player_data.get("playerInformation", []) or []:
        if item.get("translationKey") == "transfer_value" or item.get("title") == "Market value":
            value = item.get("value") or {}
            out["market_value_text"] = value.get("fallback")
            break
    # ตัวเลข + ช่วง + วันที่
    values = (player_data.get("marketValues") or {}).get("values") or []
    if values:
        latest = values[-1]
        out["market_value_eur"] = latest.get("value")
        out["market_value_lower"] = latest.get("lowerBound")
        out["market_value_upper"] = latest.get("upperBound")
        out["market_value_date"] = to_iso_date(latest.get("date"))
    return out


def get_contract_end(player_data: dict[str, Any]) -> str | None:
    """วันหมดสัญญา — ดูจาก playerInformation ก่อน ถ้าไม่มีค่อยดู contractEnd ระดับบน."""
    for item in player_data.get("playerInformation", []) or []:
        if item.get("translationKey") == "contract_end" or item.get("title") == "Contract end":
            value = item.get("value") or {}
            date_value = value.get("dateValue")
            if date_value:
                return to_iso_date(date_value)
            fallback = value.get("fallback")
            if isinstance(fallback, dict):
                return to_iso_date(fallback.get("utcTime"))
            return to_iso_date(fallback)
    contract_end = player_data.get("contractEnd")
    if isinstance(contract_end, dict):
        return to_iso_date(contract_end.get("utcTime"))
    return None


def get_birth_date(player_data: dict[str, Any]) -> str | None:
    birth = player_data.get("birthDate")
    if isinstance(birth, dict):
        return to_iso_date(birth.get("utcTime"))
    return to_iso_date(birth)


def extract_profile(player_data: dict[str, Any]) -> dict[str, Any]:
    """รวบข้อมูล profile ทั้งหมดที่ต้องการเป็น dict เดียว."""
    country_name, country_code = get_player_country(player_data)
    primary_team = (player_data.get("primaryTeam") or {}).get("teamName")
    market = get_market_value(player_data)
    profile = {
        "player_name": player_data.get("name"),
        "team": primary_team,
        "height_cm": get_player_height(player_data),
        "age": get_player_age(player_data),
        "birth_date": get_birth_date(player_data),
        "preferred_foot": get_player_preferred_foot(player_data),
        "nationality": country_name,
        "nationality_code": country_code,
        "position": get_player_position(player_data),
        "all_positions": ", ".join(get_player_all_positions(player_data)) or None,
        "contract_end": get_contract_end(player_data),
        "fotmob_player_id": player_data.get("id"),
    }
    profile.update(market)
    return profile


# ---------------------------------------------------------------------------
# ให้คะแนน Candidate — เน้น ชื่อ + ทีม(club) + สัญชาติ + อายุ + ตำแหน่ง
# ---------------------------------------------------------------------------

def nationality_similarity(input_nationality: Any, fotmob_country: Any) -> float:
    """รองรับสัญชาติคู่ เช่น 'Ghana,Germany' — เอาค่าดีสุดของแต่ละฝั่ง."""
    if not input_nationality or not fotmob_country:
        return 0.0
    input_parts = [p.strip() for p in re.split(r"[,;]", str(input_nationality)) if p.strip()]
    fm_parts = [p.strip() for p in re.split(r"[,;]", str(fotmob_country)) if p.strip()]
    if not input_parts or not fm_parts:
        return 0.0
    best = 0.0
    for ip in input_parts:
        for fp in fm_parts:
            best = max(best, similarity(ip, fp))
    return best


def score_candidate(
    row: pd.Series,
    candidate: dict[str, Any],
    player_data: dict[str, Any],
) -> dict[str, Any]:
    input_name = row.get("player")
    input_club = row.get("club")
    input_nationality = row.get("nationality")
    input_age = row.get("age")
    input_position = row.get("position")

    country_name, country_code = get_player_country(player_data)
    player_age = get_player_age(player_data)
    player_position = get_player_position(player_data)
    primary_team = (player_data.get("primaryTeam") or {}).get("teamName")

    name_score = similarity(input_name, player_data.get("name") or candidate.get("name"))
    club_score = similarity(input_club, primary_team)
    country_score = nationality_similarity(input_nationality, country_name)
    position_score = similarity(input_position, player_position)

    # น้ำหนัก: ชื่อ > ทีม > สัญชาติ > ตำแหน่ง > อายุ
    score = 0.0
    score += name_score * 42
    score += club_score * 30
    score += country_score * 14
    score += position_score * 8

    if pd.notna(input_age) and player_age is not None:
        age_diff = abs(float(input_age) - player_age)
        if age_diff <= 1:
            score += 6
        elif age_diff <= 2:
            score += 3
        elif age_diff <= 3:
            score += 1

    # โบนัส: มีฤดูกาล 2025/2026 อยู่จริง
    seasons = {clean_season(s.get("seasonName")) for s in player_data.get("statSeasons", []) or []}
    if CURRENT_SEASON in seasons:
        score += 5

    return {
        "score": round(score, 2),
        "name_score": round(name_score, 3),
        "club_score": round(club_score, 3),
        "nationality_score": round(country_score, 3),
        "position_score": round(position_score, 3),
        "age_score": (
            round(float(input_age) - player_age, 1)
            if (pd.notna(input_age) and player_age is not None)
            else None
        ),
        "fotmob_player_id": player_data.get("id"),
        "fotmob_player_name": player_data.get("name"),
        "fotmob_country": country_name,
        "fotmob_country_code": country_code,
        "fotmob_primary_team": primary_team,
        "fotmob_age": player_age,
        "fotmob_position": player_position,
        "has_current_season": CURRENT_SEASON in seasons,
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
        str(row.get("player") or ""),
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
# เลือกฤดูกาล 2025/2026 + tournament หลัก (Thai League)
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


# คำที่บอกว่าเป็นการแข่งขันระดับทวีป/ถ้วย (ควรเลือกลีกในประเทศก่อนเสมอ)
NON_LEAGUE_KEYWORDS = ("champions league", "championship", "cup", "asean", "afcon", "europa")


# ---------------------------------------------------------------------------
# ดึง country จาก FotMob team page / league page
# ---------------------------------------------------------------------------

def get_country_from_fotmob_html(html: str) -> str | None:
    """Parse country code 3 ตัว เช่น "BRA", "IDN" จาก HTML ของ FotMob team/league page."""
    m = re.search(r'"country":"([A-Z]{3})"', html)
    if m:
        return m.group(1)
    return None


def _fetch_page_html(url: str, cache_dir: Path) -> str:
    """GET FotMob page HTML (ใช้ curl เหมือนสคริปต์เดิม) พร้อม cache."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(url.encode("utf-8")).hexdigest()
    cache_path = cache_dir / f"page_{key}.html"

    if cache_path.exists():
        return cache_path.read_text(encoding="utf-8")

    curl = shutil.which("curl.exe") or shutil.which("curl")
    if not curl:
        raise RuntimeError("ไม่พบ curl")

    result = subprocess.run(
        [curl, "-L", "-s", "--compressed",
         "-H", "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
               "AppleWebKit/537.36 (KHTML, like Gecko) "
               "Chrome/124.0.0.0 Safari/537.36",
         url],
        check=True, capture_output=True, timeout=30,
    )
    html = result.stdout.decode("utf-8", "replace")
    cache_path.write_text(html, encoding="utf-8")
    return html


def resolve_country_from_fotmob(
    team_id: int | str | None,
    league_id: int | str | None,
    cache_dir: Path,
) -> str | None:
    """
    ดึงชื่อประเทศจาก FotMob โดยลอง 2 วิธี:

    1. team page: /teams/{team_id}/x  → "country":"BRA"
    2. league page fallback: /leagues/{league_id}/x  → "country":"IDN"

    คืนชื่อประเทศ Opta (เช่น "Brazil", "Indonesia") หรือ None
    """
    # ลอง team page ก่อน (วิธีที่แม่นที่สุด)
    if team_id and str(team_id) != "-1":
        try:
            url = f"https://www.fotmob.com/teams/{team_id}/table/x"
            html = _fetch_page_html(url, cache_dir)
            cc = get_country_from_fotmob_html(html)
            if cc:
                country = iso3_to_country(cc)
                if country:
                    return country
        except Exception:  # noqa: BLE001
            pass

    # Fallback: league page
    if league_id and str(league_id) != "-1":
        try:
            url = f"https://www.fotmob.com/leagues/{league_id}/x/overview"
            html = _fetch_page_html(url, cache_dir)
            cc = get_country_from_fotmob_html(html)
            if cc:
                country = iso3_to_country(cc)
                if country:
                    return country
        except Exception:  # noqa: BLE001
            pass

    return None


# ---------------------------------------------------------------------------
# ดึงทีมก่อนหน้าจาก careerHistory
# ---------------------------------------------------------------------------

def extract_previous_club(player_data: dict[str, Any]) -> dict[str, Any] | None:
    """
    หาทีมก่อนหน้าทีมปัจจุบันจาก careerHistory.careerItems.senior.teamEntries

    Logic:
        - เรียง teamEntries ตาม startDate ล่าสุดก่อน
        - ทีม active:true = ทีมปัจจุบัน
        - ทีมก่อนหน้า = ทีมแรกที่ active:false และไม่ใช่ "back from loan"
        - กรอง transferType เป็น on_loan ด้วย (ยืมตัวไม่นับเป็นทีมก่อนหน้าจริง)

    คืน {old_club, old_team_id, old_start_date, old_end_date, old_transfer_type}
    หรือ None ถ้าไม่มีทีมก่อนหน้า
    """
    ch = player_data.get("careerHistory", {})
    items = ch.get("careerItems", {})
    senior = items.get("senior", {})
    entries = senior.get("teamEntries") or []

    if not entries:
        return None

    # เรียงตาม startDate ล่าสุดก่อน
    sorted_entries = sorted(
        entries,
        key=lambda e: e.get("startDate") or "",
        reverse=True,
    )

    # หาทีมก่อนหน้า — ข้าม active และ "back from loan"
    for entry in sorted_entries:
        if entry.get("active"):
            continue  # ข้ามทีมปัจจุบัน
        transfer = entry.get("transferType") or {}
        loc_key = transfer.get("localizationKey") or ""
        # ข้าม: ยืมตัวกลับ / ยืมตัว
        if loc_key in ("transfer_type_back_from_loan", "on_loan"):
            continue
        return {
            "old_club": entry.get("team"),
            "old_team_id": entry.get("teamId"),
            "old_start_date": entry.get("startDate"),
            "old_end_date": entry.get("endDate"),
            "old_transfer_type": transfer.get("text"),
        }

    return None


def is_likely_domestic_league(tournament_name: str) -> bool:
    name = norm_text(tournament_name)
    if not name:
        return False
    return not any(kw in name for kw in NON_LEAGUE_KEYWORDS)


def extract_old_league(
    player_data: dict[str, Any],
    old_team_name: str | None,
    old_team_id: int | str | None,
) -> dict[str, Any] | None:
    """
    หาชื่อลีกของทีมก่อนหน้าจาก seasonEntries

    Logic:
        - หา seasonEntries ที่ team ตรงกับ old_team_name หรือ old_team_id
        - เลือกฤดูกาลล่าสุด
        - จาก tournamentStats เลือกลีกในประเทศ (กรอง cup/CL ออก)

    คืน {old_league, old_league_id, old_tournament_id, old_season}
    """
    if not old_team_name and old_team_id is None:
        return None

    ch = player_data.get("careerHistory", {})
    items = ch.get("careerItems", {})
    senior = items.get("senior", {})
    season_entries = senior.get("seasonEntries") or []

    if not season_entries:
        return None

    # กรอง seasonEntries ที่ตรงกับทีมก่อนหน้า
    matching = []
    for se in season_entries:
        se_team = se.get("team") or ""
        se_team_id = str(se.get("teamId", ""))
        match_by_name = old_team_name and norm_text(old_team_name) == norm_text(se_team)
        match_by_id = old_team_id and str(old_team_id) != "-1" and se_team_id == str(old_team_id)
        if match_by_name or match_by_id:
            matching.append(se)

    if not matching:
        return None

    # เลือกฤดูกาลล่าสุด
    matching.sort(key=lambda s: s.get("seasonName") or "", reverse=True)
    best = matching[0]

    # เลือกลีกในประเทศจาก tournamentStats (กรอง cup/continental ออก)
    tournament_stats = best.get("tournamentStats") or []
    domestic = [
        ts for ts in tournament_stats
        if is_likely_domestic_league(ts.get("leagueName") or "")
    ]

    chosen = domestic[0] if domestic else (tournament_stats[0] if tournament_stats else None)

    if not chosen:
        return None

    return {
        "old_league": chosen.get("leagueName"),
        "old_league_id": chosen.get("leagueId"),
        "old_tournament_id": chosen.get("tournamentId"),
        "old_season": best.get("seasonName"),
    }


def resolve_old_league_info(
    player_data: dict[str, Any],
    cache_dir: Path,
    opta_csv: str | Path | None = None,
) -> dict[str, Any]:
    """
    รวมทุกอย่าง: หาทีมก่อนหน้า → หาลีก → หา country → lookup ค่าลีก

    คืน dict ที่มี:
        old_club, old_team_id, old_league, old_league_id, old_country,
        old_league_rating, old_league_tier, old_league_global_rank
    ทุกฟิลด์เป็น None ถ้าหาไม่ได้
    """
    result = {
        "old_club": None,
        "old_team_id": None,
        "old_league": None,
        "old_league_id": None,
        "old_country": None,
        "old_league_rating": None,
        "old_league_tier": None,
        "old_league_global_rank": None,
    }

    # Step 1: หาทีมก่อนหน้า
    prev = extract_previous_club(player_data)
    if not prev:
        return result

    result["old_club"] = prev["old_club"]
    result["old_team_id"] = prev["old_team_id"]

    # Step 2: หาลีกของทีมก่อนหน้า
    league_info = extract_old_league(
        player_data,
        prev["old_club"],
        prev["old_team_id"],
    )
    if not league_info:
        return result

    result["old_league"] = league_info["old_league"]
    result["old_league_id"] = league_info["old_league_id"]

    # Step 3: หา country จาก FotMob (team page ก่อน, แล้ว league page)
    country = resolve_country_from_fotmob(
        prev["old_team_id"],
        league_info["old_league_id"],
        cache_dir,
    )
    result["old_country"] = country

    # Step 4: lookup ค่าลีกจาก Opta
    if league_info["old_league"] and country:
        info = get_league_info(league_info["old_league"], country, csv_path=opta_csv)
        if info:
            result["old_league_rating"] = info["rating"]
            result["old_league_tier"] = info["tier"]
            result["old_league_global_rank"] = info["rank"]

    return result


def choose_tournament(
    season_group: dict[str, Any] | None,
    expected_league: Any = EXPECTED_LEAGUE,
) -> tuple[dict[str, Any] | None, float]:
    """เลือก tournament สำหรับดึงสถิติ — ลำดับความสำคัญ:
       1) ลีกในประเทศที่ชื่อคล้าย expected_league (Thai League) และมี deep stats
       2) ลีกในประเทศอื่นที่มี deep stats
       3) tournament แรกที่มี deep stats
       4) tournament แรกสุด (fallback สุดท้าย)
    """
    if not season_group:
        return None, 0.0
    tournaments = season_group.get("tournaments") or []
    if not tournaments:
        return None, 0.0

    best_match: dict[str, Any] | None = None
    best_match_score = 0.0

    if expected_league:
        # หา tournament ที่เป็นลีกในประเทศ และชื่อคล้าย Thai League มากสุด
        candidates = [
            (similarity(expected_league, t.get("name")), t)
            for t in tournaments
            if is_likely_domestic_league(t.get("name") or "")
        ]
        candidates.sort(key=lambda item: item[0], reverse=True)
        if candidates:
            best_match_score, best_match = candidates[0]

    if best_match and best_match_score >= 0.35:
        return best_match, best_match_score

    # fallback: tournament แรกที่มี deep stats (ตามลำดับในรายการ)
    for t in tournaments:
        if t.get("hasDeepStats"):
            return t, similarity(expected_league, t.get("name")) if expected_league else 0.0

    # fallback สุดท้าย: tournament แรกสุด
    return tournaments[0], similarity(expected_league, tournaments[0].get("name")) if expected_league else 0.0


def choose_current_season(player_data: dict[str, Any]) -> dict[str, Any]:
    """เลือกฤดูกาล 2025/2026 — ถ้าไม่มี fallback ไปฤดูกาลล่าสุดที่มี (index 0)."""
    groups = season_groups(player_data)
    index, group = find_season_group(groups, CURRENT_SEASON)
    fallback_reason = None

    if group is None and groups:
        index = 0
        group = groups[0]
        fallback_reason = "latest_available_season"

    tournament, tournament_score = choose_tournament(group)
    return {
        "requested_season": CURRENT_SEASON,
        "season_index": index,
        "season_name": clean_season(group.get("seasonName")) if group else None,
        "season_found": group is not None,
        "season_exact": clean_season(group.get("seasonName")) == CURRENT_SEASON if group else False,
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
    """firstSeasonStats == ฤดูกาลปัจจุบัน league หลัก; ถ้า tournament ไม่ใช่ league แรก เรียก playerStats."""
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
# Flatten stats -> แมปตามฟิลด์ที่ต้องการ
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


# แมป "ชื่อที่ผู้ใช้ต้องการ" -> ชื่อ FotMob จริงใน payload
FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    # General
    "minutes_played": ("Minutes",),
    "matches": ("Matches",),
    "started": ("Started",),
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

STAT_COLUMN_ORDER: list[str] = [
    # General
    "minutes_played",
    "matches",
    "started",
    # Shooting
    "goals", "expected_goals_xg", "xg_on_target_xgot", "non_penalty_xg",
    "shots", "shots_on_target", "headed_shots",
    # Passing
    "assists", "expected_assists_xa", "successful_passes", "successful_passes_pct",
    "accurate_long_balls", "accurate_long_balls_pct", "chances_created",
    "big_chances_created", "successful_crosses", "successful_crosses_pct",
    # Possession
    "successful_dribbles", "successful_dribbles_pct", "duels_won", "duels_won_pct",
    "aerial_duels_won", "aerial_duels_won_pct", "touches",
    "touches_in_opposition_box", "dispossessed", "fouls_won",
    # Defending
    "defensive_contributions", "tackles", "interceptions", "blocked_shots",
    "fouls_committed", "recoveries", "dribbled_past", "clearances",
    "clean_sheets", "goals_conceded_while_on_pitch", "xg_against_while_on_pitch",
    # Discipline
    "yellow_cards", "red_cards",
]


def flatten_stats(payload: dict[str, Any] | None) -> dict[str, Any]:
    """แปลง payload ให้เป็น dict ตาม schema ที่ผู้ใช้กำหนด."""
    if not payload:
        return {col: None for col in STAT_COLUMN_ORDER}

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

# ลำดับคอลัมน์ profile ในผลลัพธ์
PROFILE_COLUMN_ORDER: list[str] = [
    "player_name",
    "team",
    "position",
    "all_positions",
    "age",
    "birth_date",
    "height_cm",
    "preferred_foot",
    "nationality",
    "market_value_text",
    "market_value_eur",
    "market_value_date",
    "contract_end",
    # --- ข้อมูลทีมเก่า / ลีกเก่า ---
    "old_club",
    "old_team_id",
    "old_league",
    "old_league_id",
    "old_country",
    "old_league_rating",
    "old_league_tier",
    "old_league_global_rank",
]


def build_output_row(
    player_data: dict[str, Any],
    selection: dict[str, Any],
    stats_payload: dict[str, Any] | None,
    stats_source: str,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    opta_csv: str | Path | None = None,
) -> dict[str, Any]:
    """สร้างแถวผลลัพธ์: profile + stats + career/league info."""
    profile = extract_profile(player_data)
    row: dict[str, Any] = {}

    # เรียง profile ตาม PROFILE_COLUMN_ORDER
    for col in PROFILE_COLUMN_ORDER:
        row[col] = profile.get(col)

    # stats เรียงตาม STAT_COLUMN_ORDER
    row.update(flatten_stats(stats_payload))

    # ดึงข้อมูลทีมเก่า / ลีกเก่า / ค่าลีก
    career = resolve_old_league_info(player_data, cache_dir, opta_csv)
    for col in [
        "old_club", "old_team_id", "old_league", "old_league_id", "old_country",
        "old_league_rating", "old_league_tier", "old_league_global_rank",
    ]:
        row[col] = career.get(col)

    return row


# ---------------------------------------------------------------------------
# Main loop
# ---------------------------------------------------------------------------

def process_rows(args: argparse.Namespace) -> pd.DataFrame:
    source = pd.read_csv(args.input)
    if args.limit is not None:
        source = source.iloc[args.start : args.start + args.limit]
    elif args.start:
        source = source.iloc[args.start :]

    out_rows: list[dict[str, Any]] = []

    total = len(source)
    for source_index, row in source.iterrows():
        print(f"[{source_index + 1}/{total}] {row.get('player')} -> search", flush=True)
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

            selection = choose_current_season(player_data)
            stats_payload, stats_source = get_stats_payload_for_selection(
                player_data,
                selection,
                args.cache_dir,
                not args.no_cache,
                args.sleep,
            )
            out_row = build_output_row(
                player_data, selection, stats_payload, stats_source,
                cache_dir=args.cache_dir,
                opta_csv=args.opta_csv,
            )
            out_rows.append(out_row)

            season_label = selection.get("season_name") or "?"
            tm = (selection.get("tournament") or {}).get("name") or "?"
            pname = player_data.get("name") or "?"
            old_info = (
                f" | from {out_row.get('old_club') or '?'} "
                f"({out_row.get('old_league') or '?'}, "
                f"{out_row.get('old_country') or '?'})"
                if out_row.get("old_club")
                else ""
            )
            print(
                f"  OK  -> {pname} | {player_data.get('primaryTeam', {}).get('teamName')} "
                f"| season {season_label} | {tm} | via {stats_source}"
                f"{old_info}",
                flush=True,
            )
        except Exception as exc:  # noqa: BLE001 - report and continue list
            error_row = {"player_name": row.get("player"), "team": row.get("club")}
            for col in PROFILE_COLUMN_ORDER:
                if col not in error_row:
                    error_row[col] = None
            for col in STAT_COLUMN_ORDER:
                error_row[col] = None
            error_row["error"] = str(exc)
            # career columns
            for col in [
                "old_club", "old_team_id", "old_league", "old_league_id", "old_country",
                "old_league_rating", "old_league_tier", "old_league_global_rank",
            ]:
                if col not in error_row:
                    error_row[col] = None
            out_rows.append(error_row)
            print(f"  ERROR: {exc}", file=sys.stderr, flush=True)

    return pd.DataFrame(out_rows)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="ดึงสถิตินักเตะ FotMob ฤดูกาล 2025/2026 จาก thai_league_attackers_2025.csv",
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
    parser.add_argument(
        "--opta-csv",
        type=Path,
        default=None,
        help="path ไฟล์ Opta league meta CSV (default: auto-detect)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)

    out_df = process_rows(args)

    out_path = args.out_dir / "thaileague_player_current_season_stats.csv"
    out_df.to_csv(out_path, index=False, encoding="utf-8-sig")

    print(f"saved: {out_path}")
    print(f"rows: {len(out_df)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
