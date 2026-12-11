
from pathlib import Path
import pandas as pd
import json

GRIDMET = Path(
    "data/training/external/gridmet/"
    "gridmet_sierra_points_1992_2025.csv.gz"
)

print("\n========== GRIDMET ==========")

df = pd.read_csv(GRIDMET)

print("Shape:", df.shape)
print("Points:", df["weather_point_id"].nunique())
print("Date range:", df["time"].min(), "to", df["time"].max())

print("\nColumns:")
print(df.columns.tolist())

print("\nMissing values:")
print(df.isna().sum().to_string())

print("\nDate coverage per point:")
print(
    df.groupby("weather_point_id")["time"]
    .agg(["min", "max", "count"])
    .describe()
)

print("\nVariable summary:")
print(df.select_dtypes("number").describe().T)

print("\n========== FPA FOD ==========")

root = Path("data/training/external/fpa_fod")

for path in root.iterdir():
    if path.is_file():
        print("File:", path.name, "Size:", path.stat().st_size)

pages = sorted((root / "pages").glob("*.json"))
print("JSON pages:", len(pages))

if pages:
    with open(pages[0], encoding="utf-8") as f:
        sample = json.load(f)

    print("\nFirst page structure:")
    if isinstance(sample, dict):
        print("Keys:", sample.keys())
        features = sample.get("features", [])
        print("Features:", len(features))
        if features:
            print("First feature attributes:")
            print(features[0].get("attributes", {}))
    elif isinstance(sample, list):
        print("Records:", len(sample))
        if sample:
            print("First record:", sample[0])
