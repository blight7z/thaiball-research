from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pandas as pd


LEAGUE_URL = (
    "https://www.fotmob.com/en/leagues/8984/stats/thai-league/teams"
    "?season=2022-2023"
)
OUT_WIDE = "fotmob_thai_league_teams_2022-2023.csv"
OUT_LONG = "fotmob_thai_league_team_stats_long_2022-2023.csv"


def get_text(url: str) -> str:
    """Use curl because FotMob's data CDN returns compressed content on Windows."""
    curl = shutil.which("curl.exe") or shutil.which("curl")
    if not curl:
        raise RuntimeError("ไม่พบ curl/curl.exe ในเครื่อง")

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
        text=True,
        encoding="utf-8",
    )
    return result.stdout


def load_next_data(url: str) -> dict[str, Any]:
    page = get_text(url)
    match = re.search(
        r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>',
        page,
        re.S,
    )
    if not match:
        raise RuntimeError("หา __NEXT_DATA__ ในหน้า FotMob ไม่เจอ")
    return json.loads(html.unescape(match.group(1)))


def read_stat_url(url: str) -> dict[str, Any]:
    return json.loads(get_text(url))


def normalize_col(name: str) -> str:
    name = name.strip().lower()
    name = re.sub(r"[^0-9a-zA-Z]+", "_", name)
    return re.sub(r"_+", "_", name).strip("_")


def collect_team_stats(league_url: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    next_data = load_next_data(league_url)
    page_props = next_data["props"]["pageProps"]
    team_stats = page_props["stats"]["teams"]

    rows: list[dict[str, Any]] = []

    for stat_meta in team_stats:
        stat_payload = read_stat_url(stat_meta["fetchAllUrl"])
        top_list = stat_payload["TopLists"][0]

        stat_name = top_list["StatName"]
        stat_title = top_list["Title"]
        stat_col = normalize_col(stat_title or stat_name)

        for item in top_list["StatList"]:
            rows.append(
                {
                    "league": stat_payload.get("LeagueName", "Thai League"),
                    "season": "2025-2026",
                    "stat_name": stat_name,
                    "stat_title": stat_title,
                    "stat_col": stat_col,
                    "category": top_list.get("Category"),
                    "team_id": item.get("TeamId"),
                    "team_name": item.get("ParticipantName"),
                    "team_color": item.get("TeamColor"),
                    "rank": item.get("Rank"),
                    "stat_value": item.get("StatValue"),
                    "sub_stat_value": item.get("SubStatValue"),
                    "matches_played": item.get("MatchesPlayed"),
                    "stat_value_count": item.get("StatValueCount"),
                }
            )

    long_df = pd.DataFrame(rows)
    if long_df.empty:
        return long_df, long_df

    base_df = (
        long_df.sort_values(["team_id", "team_name"])
        .drop_duplicates("team_id")[
            ["team_id", "team_name", "team_color", "league", "season", "matches_played"]
        ]
        .reset_index(drop=True)
    )

    value_df = long_df.pivot_table(
        index="team_id",
        columns="stat_col",
        values="stat_value",
        aggfunc="first",
    )
    rank_df = long_df.pivot_table(
        index="team_id",
        columns="stat_col",
        values="rank",
        aggfunc="first",
    ).add_suffix("_rank")

    wide_df = (
        base_df.set_index("team_id")
        .join(value_df)
        .join(rank_df)
        .reset_index()
        .sort_values(["fotmob_rating_rank", "team_name"], na_position="last")
    )

    return wide_df, long_df


def main() -> int:
    parser = argparse.ArgumentParser(description="ดึงข้อมูลสถิติทีม Thai League จาก FotMob")
    parser.add_argument("--url", default=LEAGUE_URL, help="FotMob league team stats URL")
    parser.add_argument("--out-dir", default=Path(__file__).resolve().parent)
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    wide_df, long_df = collect_team_stats(args.url)

    wide_path = out_dir / OUT_WIDE
    long_path = out_dir / OUT_LONG
    wide_df.to_csv(wide_path, index=False, encoding="utf-8-sig")
    long_df.to_csv(long_path, index=False, encoding="utf-8-sig")

    print(f"saved: {wide_path}")
    print(f"saved: {long_path}")
    print(f"teams: {wide_df['team_id'].nunique()}")
    print(f"stats: {long_df['stat_name'].nunique()}")
    print(wide_df[["team_id", "team_name", "fotmob_rating"]].head(20).to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
