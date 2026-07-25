import pandas as pd
from pathlib import Path
from collections import defaultdict

# ==========================
# CONFIG
# ==========================
ROOT_DIR = r"C:\Users\satha\Desktop\Project\Code\RawData\ProfileThaiLeague\TF\data-EPL"  # โฟลเดอร์หลัก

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

df.to_csv(
    "data-EPL.csv",
    index=False,
    encoding="utf-8-sig"
)

print("\nDONE")