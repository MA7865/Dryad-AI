
from pathlib import Path
import pandas as pd
import numpy as np

ROOT = Path(".")
FPA_FILE = ROOT / "data/training/external/fpa_fod/fpa_fod_sierra_box_raw.csv"

# Find the weather-point file without assuming its exact folder.
matches = list(ROOT.rglob("m3_weather_points.csv"))

print("========== WEATHER POINT FILE ==========")
if not matches:
    raise FileNotFoundError(
        "Could not find m3_weather_points.csv. "
        "Check its location and update the script."
    )

POINT_FILE = matches[0]
print("Using:", POINT_FILE)

points = pd.read_csv(POINT_FILE)
print("Shape:", points.shape)
print("Columns:", points.columns.tolist())
print(points.head(3).to_string(index=False))

# Identify coordinate columns.
def find_column(df, candidates):
    lookup = {c.lower(): c for c in df.columns}
    for candidate in candidates:
        if candidate in lookup:
            return lookup[candidate]
    return None

plat = find_column(points, ["latitude", "lat", "y"])
plon = find_column(points, ["longitude", "lon", "long", "x"])

if plat is None or plon is None:
    raise ValueError(
        "Could not identify latitude/longitude columns in weather points. "
        "Inspect the printed columns and update plat/plon."
    )

points[plat] = pd.to_numeric(points[plat], errors="coerce")
points[plon] = pd.to_numeric(points[plon], errors="coerce")
points = points.dropna(subset=[plat, plon]).copy()

print("\nWeather-point coordinate range:")
print("Latitude:", points[plat].min(), "to", points[plat].max())
print("Longitude:", points[plon].min(), "to", points[plon].max())

# Read only the FPA columns needed for this audit.
print("\n========== FPA FOD ==========")

fpa_columns = [
    "fod_id", "fire_year", "discovery_date", "latitude", "longitude",
    "nwcg_cause_classification", "nwcg_general_cause",
    "fire_size", "state", "county", "fips_name"
]

fires = pd.read_csv(
    FPA_FILE,
    usecols=lambda c: c in fpa_columns,
    low_memory=False
)

print("Rows:", len(fires))
print("Columns:", fires.columns.tolist())

fires["latitude"] = pd.to_numeric(fires["latitude"], errors="coerce")
fires["longitude"] = pd.to_numeric(fires["longitude"], errors="coerce")
fires["fire_size"] = pd.to_numeric(fires["fire_size"], errors="coerce")

# FPA CSV dates may be strings or numeric epoch milliseconds.
raw_dates = fires["discovery_date"]

if pd.api.types.is_numeric_dtype(raw_dates):
    fires["date"] = pd.to_datetime(
        raw_dates, unit="ms", errors="coerce"
    )
else:
    fires["date"] = pd.to_datetime(raw_dates, errors="coerce")

print("\nDate coverage:")
print("Valid dates:", fires["date"].notna().sum())
print("Range:", fires["date"].min(), "to", fires["date"].max())

print("\nState counts:")
print(fires["state"].value_counts(dropna=False).head(10).to_string())

print("\nCause counts:")
print(
    fires["nwcg_cause_classification"]
    .value_counts(dropna=False)
    .to_string()
)

print("\nCoordinate validity:")
valid = fires.dropna(subset=["latitude", "longitude", "date"]).copy()
print("Valid coordinate + date records:", len(valid))
print("Invalid/missing:", len(fires) - len(valid))

print("\nFire coordinate range:")
print("Latitude:", valid["latitude"].min(), "to", valid["latitude"].max())
print("Longitude:", valid["longitude"].min(), "to", valid["longitude"].max())

print("\nFire records by year:")
print(valid.groupby(valid["date"].dt.year).size().to_string())

print("\nTop counties:")
print(valid["fips_name"].value_counts().head(15).to_string())

print("\nFire size summary (acres):")
print(valid["fire_size"].describe().to_string())

print("\nDuplicate FOD IDs:", valid["fod_id"].duplicated().sum())

# Match each fire to its nearest weather point using haversine distance.
# This is diagnostic only. It does NOT assign labels yet.
print("\n========== NEAREST WEATHER POINT DISTANCE ==========")

fire_coords = np.radians(
    valid[["latitude", "longitude"]].to_numpy(dtype=float)
)
point_coords = np.radians(
    points[[plat, plon]].to_numpy(dtype=float)
)

lat1 = fire_coords[:, 0][:, None]
lon1 = fire_coords[:, 1][:, None]
lat2 = point_coords[:, 0][None, :]
lon2 = point_coords[:, 1][None, :]

dlat = lat2 - lat1
dlon = lon2 - lon1

a = (
    np.sin(dlat / 2) ** 2
    + np.cos(lat1) * np.cos(lat2) * np.sin(dlon / 2) ** 2
)
distances_km = 6371.0 * 2 * np.arcsin(np.sqrt(np.clip(a, 0, 1)))

nearest_km = distances_km.min(axis=1)
valid["nearest_weather_point_km"] = nearest_km

print(valid["nearest_weather_point_km"].describe(
    percentiles=[0.25, 0.5, 0.75, 0.9, 0.95, 0.99]
).to_string())

for radius in [5, 10, 15, 20, 25, 30, 40, 50]:
    count = (nearest_km <= radius).sum()
    print(f"Within {radius:2} km: {count:7} ({count / len(valid):.1%})")

print("\nNearest-distance summary by year:")
print(
    valid.groupby(valid["date"].dt.year)["nearest_weather_point_km"]
    .median()
    .tail(15)
    .to_string()
)

print("\nAudit complete. No source data was modified.")
