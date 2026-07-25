import pandas as pd
from pathlib import Path
import re

# ======================
# CONFIG
# ======================
INPUT_FILE = r"/ProfileThaiLeague/TF/After_clean/รายชื่อJsonดึงข้อมูลFootystay/.ดึง/all_players.csv"

OUTPUT_DIR = Path(
    r"/RawData/ProfileThaiLeague\TF\After_clean\รายชื่อJsonดึงข้อมูลFootystay"
)

# ======================
# LOAD DATA
# ======================
df = pd.read_csv(INPUT_FILE)

# ลบแถวที่ไม่มี season หรือ team
df = df.dropna(subset=["season", "new_team"])

print(f"Loaded {len(df):,} rows")

# ======================
# SPLIT BY SEASON + TEAM
# ======================
for season in sorted(df["season"].unique()):

    season_df = df[df["season"] == season]

    # สร้างโฟลเดอร์ season
    season_folder = OUTPUT_DIR / str(season)
    season_folder.mkdir(parents=True, exist_ok=True)

    for team in sorted(season_df["new_team"].dropna().unique()):

        # ข้อมูลทีม
        team_df = season_df[
            season_df["new_team"] == team
        ].copy()

        # ชื่อปลอดภัยสำหรับ Windows
        safe_team = re.sub(
            r'[\\/*?:"<>|]',
            "_",
            str(team)
        ).strip()

        # ======================
        # CREATE TEAM FOLDER
        # ======================
        team_folder = season_folder / safe_team
        team_folder.mkdir(
            parents=True,
            exist_ok=True
        )

        # ======================
        # SAVE CSV
        # ======================
        output_file = (
            team_folder /
            f"{safe_team}.csv"
        )

        team_df.to_csv(
            output_file,
            index=False,
            encoding="utf-8-sig"
        )

        print(
            f"✓ {season} | "
            f"{team} | "
            f"{len(team_df):,} players"
        )

print("\nDone!")