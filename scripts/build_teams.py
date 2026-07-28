"""
Build api/data/teams.json from the latest Thai League team CSV.

Source: RawData/Fotmob/DataTeam/THAI1/fotmob_thai_league_teams_2025-2026.csv
Output: api/data/teams.json  (list of normalized team dicts)

Run:  python -m scripts.build_teams
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parents[1]
TEAM_CSV = (
    REPO / "RawData" / "Fotmob" / "DataTeam" / "THAI1"
    / "fotmob_thai_league_teams_2025-2026.csv"
)
OUT = REPO / "api" / "data" / "teams.json"

# Team metrics surfaced in the UI / used as model inputs.
METRIC_KEYS = [
    "average_possession", "goals_per_match", "goals_conceded_per_match",
    "big_chances", "big_chances_missed", "expected_goals",
    "fotmob_rating", "shots_on_target_per_match", "accurate_passes_per_match",
    "accurate_crosses_per_match", "accurate_long_balls_per_match",
    "tackles_per_match", "interceptions_per_match",
    "clean_sheets", "corners", "fouls_per_match", "saves_per_match",
    "touches_in_opposition_box", "clearances_per_match", "set_piece_goals",
    "set_piece_goals_conceded", "xg_conceded", "xg_difference",
    "penalties_awarded", "penalties_conceded", "red_cards",
]


def slugify(name: str) -> str:
    return name.lower().replace(" ", "-").replace(".", "").replace("(", "").replace(")", "")


def _num(v):
    try:
        x = float(v)
        return None if pd.isna(x) else x
    except (TypeError, ValueError):
        return None


def _id(v) -> str:
    """Keep FotMob ids stable when pandas reads them as numbers."""
    try:
        return str(int(float(v)))
    except (TypeError, ValueError):
        return str(v).strip()


def build() -> list[dict]:
    if not TEAM_CSV.exists():
        sys.exit(f"ERROR: team CSV not found at {TEAM_CSV}")
    df = pd.read_csv(TEAM_CSV)

    # Normalize column names (strip whitespace/BOM)
    df.columns = [str(c).strip() for c in df.columns]

    teams: list[dict] = []
    for _, row in df.iterrows():
        name = str(row.get("team_name", "")).strip()
        if not name:
            continue
        fotmob_id = _id(row.get("team_id", ""))
        metrics = {k: _num(row.get(k)) for k in METRIC_KEYS}
        teams.append({
            "id": slugify(name),
            "fotmob_id": fotmob_id,
            "name": name,
            "color": str(row.get("team_color", "#1f2937")).strip() or "#1f2937",
            "logo": (
                f"https://images.fotmob.com/image_resources/logo/teamlogo/{fotmob_id}.png"
                if fotmob_id else None
            ),
            "league": str(row.get("league", "Thai League")).strip(),
            "season": str(row.get("season", "")).strip(),
            "matches_played": _num(row.get("matches_played")),
            **metrics,
        })
    return teams


def main() -> None:
    teams = build()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(teams, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {len(teams)} teams -> {OUT.relative_to(REPO)}")


if __name__ == "__main__":
    main()
