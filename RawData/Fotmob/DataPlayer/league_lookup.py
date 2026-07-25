"""
League strength lookup — ported from tessp.py

ใช้อ่าน Opta league meta CSV เพื่อ lookup ค่าลีก (rating / tier / rank)
สำหรับนักเตะที่ย้ายมาไทยลีก โดยดึงข้อมูลลีกเก่าจาก FotMob career.

Dependencies: pandas
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

import pandas as pd
from rapidfuzz import fuzz, process

# ─────────────────────────────────────────────
# PATH — จุดเดียวที่ต้องแก้ถ้าย้ายไฟล์ Opta CSV
# ─────────────────────────────────────────────

# league_lookup.py อยู่ที่ .../Code/Fotmob/DataPlayer/
# CSV อยู่ที่       .../Code/ProfileThaiLeague/TF/...
# ต้อง parent *3* ครั้งเพื่อกลับไปที่ Code/
DEFAULT_OPTA_CSV = (
    Path(__file__).resolve().parent.parent.parent
    / "ProfileThaiLeague"
    / "TF"
    / "Dataอื่นๆ"
    / "League_rank"
    / "opta_league_meta - opta_league_meta.csv"
)

# ─────────────────────────────────────────────
# ISO 3166-1 alpha-3 → Opta countryName
# (สำหรับแปลง country code 3 ตัวจาก FotMob → ชื่อประเทศ Opta)
# ─────────────────────────────────────────────

ISO3_TO_OPTA_COUNTRY: dict[str, str] = {
    # Europe
    "ENG": "England",
    "SCO": "Scotland",
    "WAL": "Wales",
    "NIR": "Northern Ireland",
    "IRL": "Republic of Ireland",
    "DEU": "Germany",
    "FRA": "France",
    "ITA": "Italy",
    "ESP": "Spain",
    "POR": "Portugal",
    "NLD": "Netherlands",
    "BEL": "Belgium",
    "SUI": "Switzerland",
    "AUT": "Austria",
    "POL": "Poland",
    "CZE": "Czechia",
    "SRB": "Serbia",
    "CRO": "Croatia",
    "ROU": "Romania",
    "GRE": "Greece",
    "TUR": "Türkiye",
    "RUS": "Russia",
    "UKR": "Ukraine",
    "SWE": "Sweden",
    "NOR": "Norway",
    "DEN": "Denmark",
    "FIN": "Finland",
    "HUN": "Hungary",
    "BUL": "Bulgaria",
    "SVK": "Slovakia",
    "SVN": "Slovenia",
    "BIH": "Bosnia and Herzegovina",
    "MKD": "North Macedonia",
    "MNE": "Montenegro",
    "ALB": "Albania",
    "MDA": "Moldova",
    "ISL": "Iceland",
    "EST": "Estonia",
    "LVA": "Latvia",
    "LTU": "Lithuania",
    "LUX": "Luxembourg",
    "CYP": "Cyprus",
    "MLT": "Malta",
    "GEO": "Georgia",
    "ARM": "Armenia",
    "AZE": "Azerbaijan",
    "KAZ": "Kazakhstan",
    "BLR": "Belarus",
    # South America
    "BRA": "Brazil",
    "ARG": "Argentina",
    "COL": "Colombia",
    "CHL": "Chile",
    "URU": "Uruguay",
    "PAR": "Paraguay",
    "ECU": "Ecuador",
    "PER": "Peru",
    "VEN": "Venezuela",
    "BOL": "Bolivia",
    # North / Central America
    "USA": "USA",
    "MEX": "Mexico",
    "CAN": "Canada",
    "GTM": "Guatemala",
    "HND": "Honduras",
    "SLV": "El Salvador",
    "PAN": "Panama",
    "CRI": "Costa Rica",
    "JAM": "Jamaica",
    # Asia
    "JPN": "Japan",
    "KOR": "Korea Republic",
    "PRK": "Korea Republic",
    "CHN": "China PR",
    "TWN": "Chinese Taipei",
    "HKG": "Hong Kong, China",
    "AUS": "Australia",
    "IND": "India",
    "SAU": "Saudi Arabia",
    "UAE": "United Arab Emirates",
    "QAT": "Qatar",
    "IRN": "Iran",
    "IRQ": "Iraq",
    "JOR": "Jordan",
    "UZB": "Uzbekistan",
    "SYR": "Syria",
    "LBN": "Lebanon",
    "KWT": "Kuwait",
    "OMA": "Oman",
    "BGD": "Bangladesh",
    "MMR": "Myanmar",
    "KHM": "Cambodia",
    "LAO": "Laos",
    "VNM": "Vietnam",
    "THA": "Thailand",
    "SGP": "Singapore",
    "MYS": "Malaysia",
    "IDN": "Indonesia",
    "BRN": "Brunei Darussalam",
    "PHL": "Philippines",
    "TLS": "Timor-Leste",
    # Africa
    "EGY": "Egypt",
    "NGA": "Nigeria",
    "GHA": "Ghana",
    "CIV": "Côte d'Ivoire",
    "CMR": "Cameroon",
    "SEN": "Senegal",
    "MLI": "Mali",
    "MAR": "Morocco",
    "TUN": "Tunisia",
    "DZA": "Algeria",
    "ZAF": "South Africa",
    "COD": "Congo DR",
    "COG": "Congo",
    "TZA": "Tanzania",
    "KEN": "Kenya",
    "ETH": "Ethiopia",
}


# ─────────────────────────────────────────────
# LEAGUE ALIAS —  Transfermarkt/FotMob name → Opta key
# ─────────────────────────────────────────────

LEAGUE_ALIAS: dict[str, str] = {
    # ── Thailand ───────────────────────────────
    "thai league":          "thai league 1",
    "thai premier league":  "thai league 1",
    "thai league 1":        "thai league 1",
    "thai league 2":        "thai league 2",
    "thai league 3":        "thai league 3",
    # ── Europe — Top 5 ─────────────────────────
    "english premier league":       "english premier league",
    "1. bundesliga":                "german bundesliga",
    "german bundesliga":            "german bundesliga",
    "la liga":                      "spanish la liga",
    "laliga":                       "spanish la liga",
    "serie a":                      "italian serie a",
    "ligue 1":                      "french ligue 1",
    "french ligue 1":               "french ligue 1",
    "ligue 1 (france)":             "french ligue 1",
    # ── Europe — Second tiers ──────────────────
    "championship":                 "english football league - championship",
    "efl championship":             "english football league - championship",
    "serie b":                      "italian serie b",
    "ligue 2":                      "french ligue 2",
    "la liga2":                     "spanish segunda division",
    "laliga2":                      "spanish segunda division",
    "segunda división":             "spanish segunda division",
    "segunda division":             "spanish segunda division",
    "2. bundesliga":                "german bundesliga zwei",
    "eredivisie":                   "dutch eredivisie",
    # ── Europe — Other ─────────────────────────
    "austrian bundesliga":          "austrian bundesliga",
    "bundesliga (austria)":         "austrian bundesliga",
    "scottish premiership":         "scottish premiership",
    "scottish premiership (scotland)": "scottish premiership",
    "ekstraklasa":                  "polish ekstraklasa",
    "super lig":                    "turkish super lig",
    "süper lig":                    "turkish super lig",
    "allsvenskan":                  "swedish allsvenskan",
    "eliteserien":                  "norwegian eliteserien",
    "superligaen":                  "danish superligaen",
    "primeira liga":                "portuguese primeira liga",
    "liga portugal":                "portuguese primeira liga",
    "pro league":                   "belgian jupiler pro league",
    "jupiler pro league":           "belgian jupiler pro league",
    "russian premier league":       "russian premier league",
    "swiss super league":           "brack super league",
    "super league (switzerland)":   "brack super league",
    "super league (greece)":        "greek super league",
    "greek super league":           "greek super league",
    # ── South America ───────────────────────────
    "liga profesional":             "liga profesional argentina",
    "série a":                      "brazilian serie a",
    "serie a (brazil)":             "brazilian serie a",
    "série b":                      "brazilian serie b",
    "liga mx":                      "liga mx",
    "mls":                          "us major league soccer",
    "major league soccer":          "us major league soccer",
    # ── Asia — Big leagues ──────────────────────
    "j1 league":                    "japanese j1 league",
    "j-league":                     "japanese j1 league",
    "j. league":                    "japanese j1 league",
    "j2 league":                    "japanese j2 league",
    "k league 1":                   "korean k-league 1",
    "k-league 1":                   "korean k-league 1",
    "k league 2":                   "korean k-league 2",
    "k-league 2":                   "korean k-league 2",
    "chinese super league":         "chinese super league",
    "csl":                          "chinese super league",
    "saudi pro league":             "saudi arabian league",
    "saudi professional league":    "saudi arabian league",
    "saudi arabian league":         "saudi arabian league",
    "persian gulf pro league":      "persian gulf pro league",
    "uae pro league":               "uae pro league",
    "qatar stars league":           "qatar stars league",
    "a-league":                     "australian a-league men",
    "a league":                     "australian a-league men",
    "indian super league":          "indian super league",
    "isl":                          "indian super league",
    # ── ASEAN ───────────────────────────────────
    "v.league 1":                   "v.league 1",
    "v-league 1":                   "v.league 1",
    "vietnam league":               "v.league 1",
    "v.league 2":                   "v.league 2",
    "malaysia super league":        "malaysian super league",
    "malaysian super league":       "malaysian super league",
    "singapore premier league":     "singapore premier league",
    "indonesia super league":       "indonesia super league",
    "liga 1":                       "indonesia super league",
    "pfl":                          "pfl",
    "national league (myanmar)":    "national league (myanmar)",
    "national league myanmar":      "national league (myanmar)",
}

# ─────────────────────────────────────────────
# Country-specific league aliases
# (เช่น Bundesliga + Austria = Austrian Bundesliga)
# ─────────────────────────────────────────────

COUNTRY_LEAGUE_ALIAS: dict[str, dict[str, str]] = {
    "austria": {
        "bundesliga": "austrian bundesliga",
    },
    "germany": {
        "bundesliga": "german bundesliga",
        "1. bundesliga": "german bundesliga",
        "2. bundesliga": "german bundesliga zwei",
    },
    "switzerland": {
        "super league": "brack super league",
    },
    "greece": {
        "super league": "greek super league",
    },
    "france": {
        "ligue 1": "french ligue 1",
        "ligue 2": "french ligue 2",
    },
    "belgium": {
        # "First Division A" = ชื่อเก่าของ Jupiler Pro League (ลีกสูงสุด)
        "first division a": "belgian jupiler pro league",
        "jupiler pro league": "belgian jupiler pro league",
        "pro league": "belgian jupiler pro league",
    },
    "cyprus": {
        # "1. Division" ใน FotMob = ลีกสูงสุดไซปรัส = "Cypriot Division 1" ใน Opta
        "1. division": "cypriot division 1",
        "first division": "cypriot division 1",
        "division 1": "cypriot division 1",
    },
    "denmark": {
        # "Superligaen" = ลีกสูงสุดเดนมาร์ก
        "superligaen": "danish superligaen",
        "superliga": "danish superligaen",
    },
    "bulgaria": {
        "first league": "bulgarian first league",
        "a pfg": "bulgarian first league",
    },
}

# ─────────────────────────────────────────────
# COUNTRY ALIAS — FotMob name / ISO name → Opta name
# ─────────────────────────────────────────────

COUNTRY_ALIAS: dict[str, str] = {
    "south korea":              "Korea Republic",
    "korea":                    "Korea Republic",
    "republic of korea":        "Korea Republic",
    "united states":            "USA",
    "united states of america": "USA",
    "czech republic":           "Czechia",
    "china":                    "China PR",
    "china pr":                 "China PR",
    "türkiye":                  "Türkiye",
    "turkey":                   "Türkiye",
    "republic of ireland":      "Republic of Ireland",
    "ireland":                  "Republic of Ireland",
    "ivory coast":              "Côte d'Ivoire",
    "côte d'ivoire":            "Côte d'Ivoire",
    "cote d'ivoire":            "Côte d'Ivoire",
    "dr congo":                 "Congo DR",
    "democratic republic of congo": "Congo DR",
    "north macedonia":          "North Macedonia",
    "macedonia":                "North Macedonia",
    "brunei":                   "Brunei Darussalam",
    "cape verde":               "Cabo Verde",
    "hong kong":                "Hong Kong, China",
    "kyrgyzstan":               "Kyrgyz Republic",
    "eswatini":                 "Eswatini",
    "swaziland":                "Eswatini",
    "england":                  "England",
    "scotland":                 "Scotland",
    "wales":                    "Wales",
    "northern ireland":         "Northern Ireland",
}

# ─────────────────────────────────────────────
# BUILD LEAGUE MAP
# ─────────────────────────────────────────────

IGNORE_LEAGUES = {
    "regional leagues",
    "reserve league",
    "youth league",
}


def _build_league_map(csv_path: str, thai_ref_name: str = "Thai League 1"):
    """อ่าน Opta CSV แล้ว build LEAGUE_MAP"""
    df = pd.read_csv(csv_path)

    ref_rows = df[df["leagueName"].str.strip() == thai_ref_name]
    if ref_rows.empty:
        raise ValueError(f"[Opta] ไม่พบ '{thai_ref_name}' ใน {csv_path}")
    thai_ref = float(ref_rows.iloc[0]["seasonAverageRating"])

    name_lower = df["leagueName"].str.lower().str.strip()
    dupe_names = set(name_lower[name_lower.duplicated(keep=False)])

    league_map: dict = {}
    for _, row in df.iterrows():
        raw_name = str(row["leagueName"]).strip()
        country = str(row["countryName"]).strip()
        rating = float(row["seasonAverageRating"])

        entry = {
            "rating": rating,
            "tier": round(rating / thai_ref, 4),
            "country": country,
            "rank": int(row["globalRank"]),
            "confederation": str(row["confederationName"]).strip(),
        }

        key_simple = raw_name.lower()
        key_country = f"{raw_name.lower()} ({country.lower()})"

        league_map[key_country] = entry
        if key_simple not in dupe_names:
            league_map[key_simple] = entry

    return league_map, thai_ref


def _build_country_leagues(league_map: dict) -> dict[str, list[dict]]:
    """สร้าง COUNTRY_LEAGUES dict จาก LEAGUE_MAP"""
    country_leagues: dict[str, list[dict]] = defaultdict(list)
    seen: set[tuple[str, str]] = set()

    for key, info in league_map.items():
        country = info["country"]
        simple_name = key.split(" (")[0]

        if simple_name.lower() in IGNORE_LEAGUES:
            continue

        unique_key = (country.lower(), simple_name.lower())
        if unique_key in seen:
            continue
        seen.add(unique_key)

        country_leagues[country.lower()].append({
            "name": simple_name,
            "info": info,
            "map_key": key,
        })

    return country_leagues


# Module-level init (lazy: จะ load เฉพาะตอนเรียกใช้首次)
_LEAGUE_MAP: dict | None = None
_COUNTRY_LEAGUES: dict | None = None
_THAI_LEAGUE_REF: float | None = None


def _ensure_loaded(csv_path: str | Path | None = None):
    global _LEAGUE_MAP, _COUNTRY_LEAGUES, _THAI_LEAGUE_REF
    if _LEAGUE_MAP is not None:
        return
    path = csv_path or DEFAULT_OPTA_CSV
    _LEAGUE_MAP, _THAI_LEAGUE_REF = _build_league_map(str(path))
    _COUNTRY_LEAGUES = _build_country_leagues(_LEAGUE_MAP)


def get_league_map(csv_path: str | Path | None = None) -> dict:
    _ensure_loaded(csv_path)
    return _LEAGUE_MAP  # type: ignore


# ─────────────────────────────────────────────
# COUNTRY NAME NORMALIZER
# ─────────────────────────────────────────────

def _normalize_country(country: str | None) -> str | None:
    if not country:
        return None
    return COUNTRY_ALIAS.get(country.lower().strip(), country.strip())


def iso3_to_country(code3: str | None) -> str | None:
    """แปลง ISO 3166-1 alpha-3 → ชื่อประเทศ Opta"""
    if not code3:
        return None
    return ISO3_TO_OPTA_COUNTRY.get(code3.upper().strip())


# ─────────────────────────────────────────────
# LOOKUP FUNCTIONS
# ─────────────────────────────────────────────

def fuzzy_league_lookup(
    league_name: str,
    country: str,
    threshold: int = 50,
    csv_path: str | Path | None = None,
) -> dict | None:
    if not league_name or not country:
        return None

    _ensure_loaded(csv_path)
    country = _normalize_country(country)
    leagues = _COUNTRY_LEAGUES.get(country.lower(), [])
    if not leagues:
        return None

    choices = [x["name"] for x in leagues]
    results = process.extract(
        league_name.lower(), choices, scorer=fuzz.WRatio, limit=2,
    )

    if not results:
        return None

    best_name, best_score, _ = results[0]
    best_row = next(x for x in leagues if x["name"] == best_name)

    if best_score >= 70:
        return best_row["info"]

    if best_score >= 40:
        return best_row["info"]

    return None


def get_league_info(
    league_name: str | None,
    country: str | None = None,
    csv_path: str | Path | None = None,
) -> dict | None:
    """
    Country-aware league lookup — Priority:
        1. raw league + country
        2. country-specific alias
        3. global alias + country
        4. global alias
        5. raw fallback
        6. fuzzy match
    """
    _ensure_loaded(csv_path)

    if not league_name:
        return None

    raw_league = league_name.lower().strip()
    opta_country = _normalize_country(country)
    country_key = opta_country.lower().strip() if opta_country else None

    # 1) exact match: "bundesliga (austria)"
    if country_key:
        info = _LEAGUE_MAP.get(f"{raw_league} ({country_key})")  # type: ignore
        if info:
            return info

    # 2) country specific alias
    if country_key:
        country_aliases = COUNTRY_LEAGUE_ALIAS.get(country_key, {})
        mapped = country_aliases.get(raw_league)
        if mapped:
            info = _LEAGUE_MAP.get(f"{mapped} ({country_key})")  # type: ignore
            if info:
                return info
            info = _LEAGUE_MAP.get(mapped)  # type: ignore
            if info:
                return info

    # 3) global alias + country
    resolved = LEAGUE_ALIAS.get(raw_league, raw_league)
    if country_key:
        info = _LEAGUE_MAP.get(f"{resolved} ({country_key})")  # type: ignore
        if info:
            return info

    # 4) simple alias key (country-safe: ต้องตรง country ที่ขอ ไม่งั้น alias
    #    อาจชนลีกของประเทศอื่น เช่น "serie a" → "italian serie a" ทั้งที่ขอ Brazil)
    info = _LEAGUE_MAP.get(resolved)  # type: ignore
    if info and (not country_key or info.get("country", "").lower() == country_key):
        return info

    # 5) raw fallback (country-safe เช่นกัน)
    info = _LEAGUE_MAP.get(raw_league)  # type: ignore
    if info and (not country_key or info.get("country", "").lower() == country_key):
        return info

    # 6) fuzzy match
    if country:
        info = fuzzy_league_lookup(league_name, country, csv_path=csv_path)
        if info:
            return info

    return None


def get_league_rating(league_name: str | None, country: str | None = None, **kw) -> float | None:
    info = get_league_info(league_name, country, **kw)
    return info["rating"] if info else None


def get_league_tier(league_name: str | None, country: str | None = None, **kw) -> float | None:
    info = get_league_info(league_name, country, **kw)
    return info["tier"] if info else None


def get_league_rank(league_name: str | None, country: str | None = None, **kw) -> int | None:
    info = get_league_info(league_name, country, **kw)
    return info["rank"] if info else None
