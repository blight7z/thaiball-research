import requests
import pandas as pd

url = "https://dataviz.theanalyst.com/opta-power-rankings/league-meta.json"

headers = {
    "User-Agent": "Mozilla/5.0"
}

data = requests.get(url, headers=headers).json()

print(type(data))

# แปลงเป็น DataFrame
df = pd.json_normalize(data)

print(df.head())
print(df.columns.tolist())

df.to_csv(
    "opta_league_meta.csv",
    index=False,
    encoding="utf-8-sig"
)

print(f"Saved {len(df)} rows")