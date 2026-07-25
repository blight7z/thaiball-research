import requests
from bs4 import BeautifulSoup
import pandas as pd
import time
import re
import os
from datetime import datetime
from rapidfuzz import process, fuzz
from collections import defaultdict

# ─────────────────────────────────────────────
# CONFIG — แก้ตรงนี้อย่างเดียว
# ─────────────────────────────────────────────

SEASONS = [2020,2021,2022,2023,2024,2025]

TARGET_POSITIONS = [
    "Centre-Forward",
    "Attacking Midfield",
    "Right Winger",
    "Left Winger",
    "Second Striker",
]

OUTPUT_BASE = "data-J1"

# ─────────────────────────────────────────────
# CONSTANTS
# ─────────────────────────────────────────────

BASE = "https://www.transfermarkt.com"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Referer": "https://www.transfermarkt.com/",
}

ASEAN_COUNTRIES = {
    "Thailand", "Vietnam", "Indonesia", "Malaysia", "Philippines",
    "Singapore", "Myanmar", "Cambodia", "Laos", "Brunei", "Timor-Leste",
}

# ─────────────────────────────────────────────
# OPTA LEAGUE STRENGTH
# ─────────────────────────────────────────────

OPTA_CSV_PATH = "League_rank/opta_league_meta - opta_league_meta.csv"

def _build_league_map(csv_path: str, thai_ref_name: str = "Thai League 1"):
    """
    อ่าน Opta CSV แล้ว build LEAGUE_MAP แบบ auto
    key รองรับสองรูปแบบ:
      1. lowercase leagueName เฉยๆ     (ใช้ได้ถ้า name unique)
      2. "leaguename (countryname)"     (ใช้เสมอ — สำหรับ disambiguation)
    """
    df = pd.read_csv(csv_path)

    # หา Thai League 1 rating เป็น reference
    ref_rows = df[df["leagueName"].str.strip() == thai_ref_name]
    if ref_rows.empty:
        raise ValueError(f"[Opta] ไม่พบ '{thai_ref_name}' ใน {csv_path}")
    thai_ref = float(ref_rows.iloc[0]["seasonAverageRating"])

    # หา leagueName ที่ซ้ำกัน → ต้องใช้ "name (country)" เท่านั้น
    name_lower = df["leagueName"].str.lower().str.strip()
    dupe_names = set(name_lower[name_lower.duplicated(keep=False)])

    league_map: dict = {}
    for _, row in df.iterrows():
        raw_name    = str(row["leagueName"]).strip()
        country     = str(row["countryName"]).strip()
        rating      = float(row["seasonAverageRating"])

        entry = {
            "rating":        rating,
            "tier":          round(rating / thai_ref, 4),
            "country":       country,
            "rank":          int(row["globalRank"]),
            "confederation": str(row["confederationName"]).strip(),
        }

        key_simple  = raw_name.lower()
        key_country = f"{raw_name.lower()} ({country.lower()})"

        # key แบบ "name (country)" ใส่เสมอ
        league_map[key_country] = entry

        # key แบบ simple ใส่ได้ก็ต่อเมื่อไม่ซ้ำกัน
        if key_simple not in dupe_names:
            league_map[key_simple] = entry

    return league_map, thai_ref


LEAGUE_MAP, THAI_LEAGUE_REF = _build_league_map(OPTA_CSV_PATH)
for k in LEAGUE_MAP.keys():
    if "super" in k:
        print(k)

COUNTRY_LEAGUES = defaultdict(list)

IGNORE_LEAGUES = {
        "regional leagues",
        "reserve league",
        "youth league",
    }

seen = set()

for key, info in LEAGUE_MAP.items():

    country = info["country"]

    simple_name = key.split(" (")[0]

    if simple_name.lower() in IGNORE_LEAGUES:
        continue

    unique_key = (
        country.lower(),
        simple_name.lower()
    )

    if unique_key in seen:
        continue

    seen.add(unique_key)

    COUNTRY_LEAGUES[country.lower()].append({
        "name": simple_name,
        "info": info,
        "map_key": key
    })

# ─────────────────────────────────────────────
# COUNTRY NAME NORMALIZER  (Transfermarkt → Opta)
# ─────────────────────────────────────────────
# Transfermarkt กับ Opta ใช้ชื่อประเทศต่างกันในบางกรณี

COUNTRY_ALIAS: dict[str, str] = {
    # TF name (lower)          : Opta countryName (exact case)
    "south korea":              "Korea Republic",
    "korea":                    "Korea Republic",
    "republic of korea":        "Korea Republic",
    "united states":            "USA",
    "united states of america": "USA",
    "czech republic":           "Czechia",
    "china":                    "China PR",
    "china pr":                 "China PR",
    "iran":                     "Iran",
    "türkiye":                  "Türkiye",
    "turkey":                   "Türkiye",
    "republic of ireland":      "Republic of Ireland",
    "ireland":                  "Republic of Ireland",
    "côte d'ivoire":            "Côte d'Ivoire",
    "ivory coast":              "Côte d'Ivoire",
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


def _normalize_country(country: str | None) -> str | None:
    """แปลง Transfermarkt country name → Opta countryName"""
    if not country:
        return None
    return COUNTRY_ALIAS.get(country.lower().strip(), country.strip())


# ─────────────────────────────────────────────
# OPTA LOOKUP  (country-aware)
# ─────────────────────────────────────────────

def fuzzy_league_lookup(
    league_name,
    country,
    threshold=50
):
    if not league_name or not country:
        return None

    country = _normalize_country(country)

    leagues = COUNTRY_LEAGUES.get(
        country.lower(),
        []
    )
    print("COUNTRY =", country)
    print("FOUND =", len(leagues))

    if not leagues:
        return None

    choices = [
        x["name"]
        for x in leagues
    ]

    results = process.extract(
        league_name.lower(),
        choices,
        scorer=fuzz.WRatio,
        limit=2
    )

    if not results:
        return None

    best_name, best_score, _ = results[0]
    best_row = next(
        x for x in leagues
        if x["name"] == best_name
    )

    # Debug
    print(f"[FUZZY] {league_name}")
    print(f"[BEST ] {best_name} ({best_score})")

    # --------------------
    # Match มั่นใจมาก
    # --------------------
    if best_score >= 70:
        return best_row["info"]

    # --------------------
    # Match แบบคะแนนต่ำ
    # แต่ชนะอันดับ 2 ขาด
    # --------------------
    if best_score >= 40:
        print(
            f"[AUTO MATCH] "
            f"{league_name} -> {best_name}"
        )

        print(
            f"[MAP KEY] {best_row['map_key']}"
        )

        return best_row["info"]

    return None

# --------------------------------------------------
# Country-specific league alias
# --------------------------------------------------

COUNTRY_LEAGUE_ALIAS = {
    "austria": {
        "bundesliga": "austrian bundesliga",
    },

    "england": {
        "premier league": "english premier league",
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
}


def get_league_info(league_name: str | None,
                    country: str | None = None) -> dict | None:
    """
    Country-aware league lookup

    Priority:
        1. raw league + country
        2. country-specific alias
        3. global alias + country
        4. global alias
        5. raw league
    """

    if not league_name:
        return None

    raw_league = league_name.lower().strip()

    # Transfermarkt country -> Opta country
    opta_country = _normalize_country(country)

    country_key = (
        opta_country.lower().strip()
        if opta_country else None
    )

    # --------------------------------------------------
    # 1) exact match: "bundesliga (austria)"
    # --------------------------------------------------

    if country_key:
        key = f"{raw_league} ({country_key})"

        info = LEAGUE_MAP.get(key)
        if info:
            return info

    # --------------------------------------------------
    # 2) country specific alias
    # Bundesliga + Austria
    # => Austrian Bundesliga
    # --------------------------------------------------

    if country_key:

        country_aliases = COUNTRY_LEAGUE_ALIAS.get(
            country_key,
            {}
        )

        mapped = country_aliases.get(raw_league)

        if mapped:

            key_country = f"{mapped} ({country_key})"

            info = LEAGUE_MAP.get(key_country)
            if info:
                return info

            info = LEAGUE_MAP.get(mapped)
            if info:
                return info

    # --------------------------------------------------
    # 3) global alias
    # --------------------------------------------------

    resolved = LEAGUE_ALIAS.get(
        raw_league,
        raw_league
    )

    if country_key:

        key_country = f"{resolved} ({country_key})"

        info = LEAGUE_MAP.get(key_country)
        if info:
            return info

    # --------------------------------------------------
    # 4) simple alias key
    # --------------------------------------------------

    info = LEAGUE_MAP.get(resolved)
    if info:
        return info

    # --------------------------------------------------
    # 5) raw fallback
    # --------------------------------------------------

    info = LEAGUE_MAP.get(raw_league)
    if info:
        return info

    # --------------------------------------------------
    # Fuzzy Match
    # --------------------------------------------------

    if country:

        info = fuzzy_league_lookup(
            league_name,
            country
        )

        if info:
            return info

    return None


# wrapper สั้นๆ ที่เหลือ
def get_league_tier(league_name, country=None):
    info = get_league_info(league_name, country)
    return info["tier"] if info else None

def get_league_rating(league_name, country=None):
    info = get_league_info(league_name, country)
    return info["rating"] if info else None

def get_league_rank(league_name, country=None):
    info = get_league_info(league_name, country)
    return info["rank"] if info else None

def get_league_country(league_name, country=None):
    info = get_league_info(league_name, country)
    return info["country"] if info else None

# ─────────────────────────────────────────────
# LEAGUE_ALIAS  —  Transfermarkt name → Opta key
# ─────────────────────────────────────────────
# Opta ใช้ชื่อที่ต่างจาก Transfermarkt เลยต้องมี mapping นี้
# format: "transfermarkt_name_lower" : "opta_key_lower"
# opta_key ต้องตรงกับ key ใน LEAGUE_MAP (simple หรือ "name (country)")

LEAGUE_ALIAS: dict[str, str] = {

    # ── Thailand ──────────────────────────────────────────────────────
    "thai league":          "thai league 1",
    "thai premier league":  "thai league 1",          # ชื่อเก่า
    "thai league 1":        "thai league 1",
    "thai league 2":        "thai league 2",
    "thai league 3":        "thai league 3",

    # ── Europe — Top 5 ───────────────────────────────────────────────
    "english premier league":       "english premier league",
    "1. bundesliga":                "german bundesliga",
    "german bundesliga":            "german bundesliga",
    "la liga":                      "spanish la liga",
    "laliga":                       "spanish la liga",
    "serie a":                      "italian serie a",
    "ligue 1":                      "french ligue 1",       # ค่า default → Ligue 1 France
    "french ligue 1":               "french ligue 1",
    "ligue 1 (france)":             "french ligue 1",

    # ── Europe — Second tiers ────────────────────────────────────────
    "championship":                 "english football league - championship",
    "efl championship":             "english football league - championship",
    "serie b":                      "italian serie b",
    "ligue 2":                      "french ligue 2",
    "la liga2":                     "spanish segunda division",
    "laliga2":                         "spanish segunda division",
    "segunda división":             "spanish segunda division",
    "segunda division":             "spanish segunda division",
    "2. bundesliga":                "german bundesliga zwei",
    "eredivisie":                   "dutch eredivisie",

    # ── Europe — Other ───────────────────────────────────────────────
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

    # ── South America ────────────────────────────────────────────────
    "liga profesional":             "liga profesional argentina",
    "série a":                      "brazilian serie a",
    "serie a (brazil)":             "brazilian serie a",
    "série b":                      "brazilian serie b",
    "liga mx":                      "liga mx",
    "mls":                          "us major league soccer",
    "major league soccer":          "us major league soccer",

    # ── Asia — Big leagues ───────────────────────────────────────────
    "j1 league":                    "japanese j1 league",
    "j-league":                     "japanese j1 league",
    "j. league":                    "japanese j1 league",
    "j2 league":                    "japanese j2 league",
    "j3 league":                    "japanese j3 league",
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

    # ── ASEAN ────────────────────────────────────────────────────────
    "v.league 1":                   "v.league 1",
    "v-league 1":                   "v.league 1",
    "vietnam league":               "v.league 1",
    "v.league 2":                   "v.league 2",
    "malaysia super league":        "malaysian super league",
    "malaysian super league":       "malaysian super league",
    "singapore premier league":     "singapore premier league",
    "indonesia super league":       "indonesia super league",
    "pfl":                          "pfl",                   # Philippines
    "national league (myanmar)":    "national league (myanmar)",
    "national league myanmar":      "national league (myanmar)",

    # ── เพิ่มทีหลังได้เรื่อยๆ ────────────────────────────────────────
}

# ─────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────

def get_soup(url, retries=3, delay=4):
    """GET → BeautifulSoup  (retry up to `retries` times on failure)"""
    print(f"\nURL: {url}")
    for attempt in range(1, retries + 1):
        try:
            r = requests.get(url, headers=HEADERS, timeout=20)
            if r.status_code == 429:
                wait = delay * attempt * 2
                print(f"  [429] Rate-limited — waiting {wait}s …")
                time.sleep(wait)
                continue
            r.raise_for_status()
            return BeautifulSoup(r.text, "html.parser")
        except Exception as e:
            print(f"  [ERROR] Attempt {attempt}/{retries} — {url}: {e}")
            if attempt < retries:
                time.sleep(delay * attempt)
    return None


def clean_market_value(mv_str):
    """'€1.20m' → 1_200_000  |  '€500k' → 500_000  |  '-' → None"""
    if not mv_str or mv_str.strip() in ["-", "?", ""]:
        return None
    mv_str = mv_str.replace("€", "").replace(",", "").replace(" ", "").strip()
    try:
        s = mv_str.lower()
        if "m" in s:
            return int(float(s.replace("m", "")) * 1_000_000)
        if "k" in s:
            return int(float(s.replace("k", "")) * 1_000)
        return int(float(s))
    except Exception:
        return None


def parse_date(date_str):
    """'Jul 1, 2024' → '2024-07-01'"""
    if not date_str:
        return None
    date_str = re.sub(r"\s*\(\d+\)", "", date_str).strip()
    for fmt in ["%b %d, %Y", "%d/%m/%Y", "%Y-%m-%d"]:
        try:
            return datetime.strptime(date_str, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None

def make_output_path(season, team_name):
    folder = os.path.join(
        OUTPUT_BASE,
        f"{season}-{season + 1}",
        team_name.replace("/", "-").replace("\\", "-"),
    )
    os.makedirs(folder, exist_ok=True)
    return folder


# ─────────────────────────────────────────────
# LEAGUE TEAMS  (returns list of dicts)
# ─────────────────────────────────────────────

def get_league_teams(season):
    """
    Return list of  { name, id, slug }  for every Thai League 1 team
    in the given season.
    """
    url = f"{BASE}/premier-league/startseite/wettbewerb/GB1?saison_id={season}"
    soup = get_soup(url)
    if not soup:
        print(f"  [ERROR] Cannot fetch team list for season {season}")
        return []

    teams = []
    seen_ids = set()

    # ── ลอง selector หลายแบบ ────────────────────────────────────────
    rows = soup.select("table.items tbody tr")
    if not rows:
        # fallback: ทุก <a> ที่ href มี /startseite/verein/
        rows = []

    for row in rows:
        link = row.select_one("td.hauptlink a[href*='/verein/']")
        if not link:
            # บางฤดูกาล hauptlink ไม่มี — ลอง a แรกใน row
            link = row.select_one("a[href*='/startseite/verein/']")
        if not link:
            continue

        href = link.get("href", "")          # e.g. /buriram-united/startseite/verein/25449/saison_id/2020
        m = re.search(r"/verein/(\d+)", href)
        if not m:
            continue
        team_id = int(m.group(1))
        if team_id in seen_ids:
            continue
        seen_ids.add(team_id)

        # slug = ส่วนแรกของ path  →  "buriram-united"
        slug = href.lstrip("/").split("/")[0]
        team_name = link.text.strip()

        teams.append({"name": team_name, "id": team_id, "slug": slug})

    print(f"  ✓ Found {len(teams)} teams in Thai League 1 season {season}")
    return teams


# ─────────────────────────────────────────────
# TRANSFER SCRAPER (per team)
# ─────────────────────────────────────────────

def scrape_team_transfers(team_info, season):
    """
    Scrape INCOMING transfers for one team/season — รองรับหลายหน้า
    """
    team_name = team_info["name"]
    team_id   = team_info["id"]
    slug      = team_info["slug"]

    first_url = (
        f"{BASE}/{slug}/transferrekorde/verein/{team_id}"
        f"/plus/1/galerie/0?saison_id={season}&pos=&detailpos=&altersklasse=&w_s="
    )

    records      = []
    current_url  = first_url
    page_num     = 1

    # ── วนหน้าจนกว่าจะไม่มี next-page link ────────────────────────────
    while current_url:
        print(f"\n  ── Page {page_num} ──")
        soup = get_soup(current_url)
        if not soup:
            break

        # ── ตาราง transfers ────────────────────────────────────────────
        table = soup.select_one("table.items")
        if not table:
            break

        rows = table.select("tbody tr")

        for row in rows:

            if "bg_Extrarow" in row.get("class", []) or not row.find("td"):
                continue

            cols = row.find_all("td")
            if len(cols) < 5:
                continue

            # ── ชื่อผู้เล่น ────────────────────────────────────────────
            player_tag = row.select_one("td.hauptlink a[href*='/profil/spieler/']")
            if not player_tag:
                player_tag = row.select_one("td.hauptlink a")
            if not player_tag:
                continue

            player_name = player_tag.text.strip()
            player_href = player_tag.get("href", "")
            m_pid = re.search(r"/spieler/(\d+)", player_href)
            player_id = m_pid.group(1) if m_pid else player_href.split("/")[-1]

            # ── ตำแหน่ง ───────────────────────────────────────────────
            position = cols[4].get_text(strip=True)
            if position not in TARGET_POSITIONS:
                continue

            # ── อายุ ──────────────────────────────────────────────────
            age = cols[5].get_text(strip=True)

            # ── สัญชาติ ───────────────────────────────────────────────
            flags = row.select("img.flaggenrahmen")
            nationalities = [f.get("title", "").strip() for f in flags if f.get("title")]
            nationality = nationalities[0] if nationalities else None

            # ── Quota ──────────────────────────────────────────────────
            if nationality == "Thailand":
                quota_status = "thai"
            elif nationality in ASEAN_COUNTRIES:
                quota_status = "asean"
            else:
                quota_status = "foreign"

            # ── สโมสรเก่า & ลีกเก่า ───────────────────────────────────
            old_club    = None
            old_league  = None
            old_country = None

            old_cell = cols[9]
            links = [
                a.get("title", "").strip()
                for a in old_cell.select("a[title]")
            ]
            if links:
                old_club   = links[0]
                old_league = links[-1]

            flag = old_cell.select_one("img.flaggenrahmen")
            if flag:
                old_country = flag.get("title")

            print("OLD CLUB  :", old_club)
            print("OLD LEAGUE:", old_league)

            league_info = get_league_info(old_league, old_country)
            if league_info:
                old_league_tier   = league_info["tier"]
                old_league_rating = league_info["rating"]
                old_league_rank   = league_info["rank"]
            else:
                print(f"[NO MATCH] {old_league} ({old_country})")
                old_league_tier   = None
                old_league_rating = None
                old_league_rank   = None

            # ── Market Value & Fee — แยกจาก rechts cells ────────────
            # HTML structure ของ Transfermarkt:
            #   <td class="rechts">€45.00m</td>          ← MV at the time
            #   <td class="rechts hauptlink">€43.70m</td> ← Fee
            # ทั้งคู่มี class "rechts" แต่ Fee จะมี "hauptlink" ด้วย
            rechts_cells = [c for c in cols if "rechts" in (c.get("class") or [])]

            # Fee cell = cell ที่มี "hauptlink" (คอลัมน์สุดท้าย)
            fee_cell = next(
                (c for c in rechts_cells if "hauptlink" in (c.get("class") or [])),
                rechts_cells[-1] if rechts_cells else cols[-1],
            )
            fee_text = fee_cell.get_text(strip=True)

            # MV cell = rechts cell ที่ไม่ใช่ fee_cell (อยู่ก่อน fee)
            mv_cell = next(
                (c for c in rechts_cells if c is not fee_cell),
                None,
            )
            market_value_eur = clean_market_value(mv_cell.get_text(strip=True)) if mv_cell else None

            fee_lower = fee_text.lower()
            if fee_lower in ["free transfer", "ablösefrei", "free"]:
                transfer_type = "free"
                fee_eur = None
            elif "end of loan" in fee_lower:
                transfer_type = "End of loan"
                fee_eur = None
            elif "loan fee" in fee_lower or "leihgebühr" in fee_lower:
                # "Loan fee: €2.00m" → type="Loan Fee", fee=2000000
                transfer_type = "Loan Fee"
                loan_fee_match = re.search(r'€[\d.,]+[mkMK]?', fee_text)
                fee_eur = clean_market_value(loan_fee_match.group()) if loan_fee_match else None
            elif fee_lower in ["loan transfer", "loan", "leihe"]:
                transfer_type = "loan transfer"
                fee_eur = None
            elif "loan" in fee_lower or "leihe" in fee_lower:
                # catch-all สำหรับ loan อื่นๆ ที่ไม่ตรง pattern ข้างบน
                transfer_type = "loan transfer"
                fee_eur = None
            else:
                fee_eur = clean_market_value(fee_text)
                if fee_eur:
                    transfer_type = "Normal"
                else:
                    transfer_type = "unknown"

            # ── Transfer Date ──────────────────────────────────────────
            transfer_date = next(
                (parse_date(c.text.strip()) for c in cols if parse_date(c.text.strip())),
                f"{season}-07-01",
            )

            record = {
                "player_id":              player_id,
                "player_name":            player_name,
                "position":               position,
                "age_at_transfer":        age,
                "nationality":            nationality,
                "quota_status":           quota_status,
                "season":                 f"{season}/{str(season + 1)[-2:]}",
                "source_team":            team_name,
                "source_season":          season,
                "new_team":               team_name,
                "new_league":             "English Premier League",
                "old_club":               old_club,
                "old_country":            old_country,
                "old_league":             old_league,
                "old_league_rating":      old_league_rating,
                "old_league_tier":        old_league_tier,
                "old_league_global_rank": old_league_rank,
                "transfer_date":          transfer_date,
                "transfer_type":          transfer_type,
                "transfer_fee_eur":       fee_eur,
                "market_value_eur":       market_value_eur,
            }
            records.append(record)

            print(
                f"    ✓ {player_name:25s} | {position:20s} | "
                f"{nationality or '?':12s} ({quota_status:7s}) | "
                f"from {str(old_club or '?'):25s} ({old_league or '?'}) | "
                f"MV: {market_value_eur}"
            )

        # ── หา next-page link ──────────────────────────────────────────
        next_a = soup.select_one(
            "li.tm-pagination__list-item--icon-next-page "
            "a.tm-pagination__link[href]"
        )
        if next_a:
            href = next_a["href"]
            current_url = (BASE + href) if href.startswith("/") else href
            page_num   += 1
            time.sleep(2)   #礼貌 delay ระหว่างหน้า
        else:
            current_url = None   # จบแล้ว ออก loop

    return records


# ─────────────────────────────────────────────
# ENTRY POINT
# ─────────────────────────────────────────────

def main():
    total_saved = 0

    for season in SEASONS:
        season_label = f"{season}-{season + 1}"
        print(f"\n{'=' * 70}")
        print(f"  SEASON: {season_label}")
        print(f"{'=' * 70}")

        teams = get_league_teams(season)
        if not teams:
            print("  [SKIP] No teams found — skipping season")
            continue

        for team_info in teams:
            print(f"\n  ▶ {team_info['name']}  (id={team_info['id']}, slug={team_info['slug']})")

            records = scrape_team_transfers(team_info, season)

            if not records:
                print("    — no attacking transfers found")
                time.sleep(2)
                continue

            # ── Save CSV ──────────────────────────────────────────
            out_path = make_output_path(season, team_info["name"])
            filepath = os.path.join(out_path, f"incoming_attackers_{season_label}.csv")

            df = pd.DataFrame(records)
            df.to_csv(filepath, index=False, encoding="utf-8-sig")

            total_saved += len(records)
            print(f"    → Saved {len(records)} records to {filepath}")

            #礼貌 delay — อย่าให้ transfermarkt ban
            time.sleep(3)

    print(f"\n{'=' * 70}")
    print(f"  DONE — total records saved: {total_saved}")
    print(f"{'=' * 70}")
    print(f"Loaded {len(LEAGUE_MAP)} leagues from Opta")

if __name__ == "__main__":
    main()