import pandas as pd
from pathlib import Path
from collections import defaultdict

# ==========================
# CONFIG
# ==========================
ROOT_DIR = r"/ProfileThaiLeague/TF/data-T2"  # โฟลเดอร์หลัก

# ==========================
# LOAD ALL CSV
# ==========================
all_data = []

for csv_file in Path(ROOT_DIR).rglob("*.csv"):
    try:
        df = pd.read_csv(csv_file)

        df.columns = [c.strip().lower() for c in df.columns]

        season = csv_file.parents[1].name
        team = csv_file.parents[0].name

        df["season"] = season
        df["team_folder"] = team
        df["source_file"] = csv_file.name

        all_data.append(df)

    except Exception as e:
        print(f"ERROR: {csv_file}")
        print(e)

if not all_data:
    raise Exception("ไม่พบไฟล์ CSV")

df = pd.concat(all_data, ignore_index=True)

print(f"Loaded {len(df):,} rows")

# ==========================
# CLEAN
# ==========================
required_cols = [
    "player_id",
    "player_name",
    "position"
]

for col in required_cols:
    if col not in df.columns:
        raise Exception(f"ไม่พบคอลัมน์ {col}")

df["player_id"] = df["player_id"].astype(str)

# ==========================
# 1) PLAYER TRANSFER COUNT
# ==========================
player_transfer_summary = (
    df.groupby(
        ["player_id", "player_name"],
        dropna=False
    )
    .size()
    .reset_index(name="transfer_count")
    .sort_values(
        "transfer_count",
        ascending=False
    )
)

player_transfer_summary.to_csv(
    "player_transfer_count.csv",
    index=False,
    encoding="utf-8-sig"
)

print("✓ player_transfer_count.csv")

# ==========================
# 2) PLAYERS MOVED MULTIPLE TIMES
# ==========================
multi_transfer_players = player_transfer_summary[
    player_transfer_summary["transfer_count"] > 1
].copy()

multi_transfer_players.to_csv(
    "players_multiple_transfers.csv",
    index=False,
    encoding="utf-8-sig"
)

print("✓ players_multiple_transfers.csv")

# ==========================
# 3) TEAM SUMMARY
# ==========================
team_position_summary = (
    df.groupby(
        ["team_folder", "position"],
        dropna=False
    )
    .size()
    .reset_index(name="count")
    .sort_values(
        ["team_folder", "count"],
        ascending=[True, False]
    )
)

team_position_summary.to_csv(
    "team_position_summary.csv",
    index=False,
    encoding="utf-8-sig"
)

print("✓ team_position_summary.csv")

# ==========================
# 4) TEAM TOTAL TRANSFERS
# ==========================
team_total_transfers = (
    df.groupby("team_folder")
    .size()
    .reset_index(name="total_transfers")
    .sort_values(
        "total_transfers",
        ascending=False
    )
)

team_total_transfers.to_csv(
    "team_transfer_totals.csv",
    index=False,
    encoding="utf-8-sig"
)

print("✓ team_transfer_totals.csv")

# ==========================
# 5) DETAIL OF REPEAT TRANSFERS
# ==========================
repeat_ids = set(
    multi_transfer_players["player_id"]
)

repeat_detail = df[
    df["player_id"].isin(repeat_ids)
].sort_values(
    ["player_id", "season"]
)

repeat_detail.to_csv(
    "repeat_transfer_details.csv",
    index=False,
    encoding="utf-8-sig"
)

overall_summary = pd.DataFrame({
    "Metric": [
        "Total Transfers",
        "Unique Players"
    ],
    "Value": [
        len(df),
        df["player_id"].nunique()
    ]
})

overall_summary.to_csv(
    "overall_summary.csv",
    index=False,
    encoding="utf-8-sig"
)

print("✓ repeat_transfer_details.csv")

# ==========================
# UNIQUE PLAYERS (ALL COLUMNS)
# ==========================

unique_players = (
    df.sort_values(["player_id"])
      .drop_duplicates(
          subset=["player_id"],
          keep="first"
      )
)

unique_players.to_csv(
    "unique_players.csv",
    index=False,
    encoding="utf-8-sig"
)

df.to_csv(
    "all_in.csv",
    index=False,
    encoding="utf-8-sig"
)

print(f"✓ unique_players.csv ({len(unique_players):,} players)")

print("\nDONE")