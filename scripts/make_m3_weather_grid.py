"""Create a 0.25-degree ERA5 weather grid and nearest-cell assignments."""
from __future__ import annotations

import argparse
import math
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import Point
from shapely.ops import unary_union

from scripts.m3_weather_call_budget import weighted_api_calls

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MASK = ROOT / "data" / "training" / "m3_pilot" / "epa_sierra_nevada_l3.geojson"
DEFAULT_STATIC = ROOT / "data" / "training" / "m3_usable_static_features.csv"
DEFAULT_GRID = ROOT / "data" / "training" / "sierra_500m_grid.geojson"
DEFAULT_POINTS = ROOT / "data" / "training" / "m3_weather_points.csv"
DEFAULT_ASSIGNMENTS = ROOT / "data" / "training" / "m3_weather_point_assignments.csv"
WEATHER_CRS = "EPSG:32611"
SPACING_DEGREES = 0.25
WEATHER_VARIABLES = 5
PERIOD_DAYS = 183
YEARS = 8


def create_weather_grid(
    mask: gpd.GeoDataFrame,
    usable_grid: gpd.GeoDataFrame,
    usable_patch_ids: set[str],
    *,
    spacing_degrees: float = SPACING_DEGREES,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    if spacing_degrees <= 0:
        raise ValueError("spacing_degrees must be positive")
    if mask.empty or mask.crs is None or usable_grid.crs is None:
        raise ValueError("Mask and usable grid must be non-empty and have declared CRSs")
    if "patch_id" not in usable_grid or not {"center_lat", "center_lon"}.issubset(usable_grid):
        raise ValueError("Grid requires patch_id, center_lat, and center_lon")

    mask_wgs84 = mask.to_crs("EPSG:4326")
    mask_geometry = unary_union(mask_wgs84.geometry)
    west, south, east, north = mask_geometry.bounds
    scale = 1.0 / spacing_degrees
    longitudes = np.arange(
        math.ceil(west * scale - 1e-10),
        math.floor(east * scale + 1e-10) + 1,
    ) / scale
    latitudes = np.arange(
        math.ceil(south * scale - 1e-10),
        math.floor(north * scale + 1e-10) + 1,
    ) / scale
    coordinates = [
        (float(lon), float(lat))
        for lat in latitudes
        for lon in longitudes
        if mask_geometry.covers(Point(float(lon), float(lat)))
    ]
    if not coordinates:
        raise ValueError("No 0.25-degree weather points fall inside the Sierra mask")

    points = gpd.GeoDataFrame(
        {
            "weather_point_id": [f"ERA5_{i:04d}" for i in range(len(coordinates))],
            "longitude": [coord[0] for coord in coordinates],
            "latitude": [coord[1] for coord in coordinates],
        },
        geometry=[Point(lon, lat) for lon, lat in coordinates],
        crs="EPSG:4326",
    )
    cells = usable_grid.loc[
        usable_grid["patch_id"].astype(str).isin(usable_patch_ids)
    ].copy()
    if cells.empty:
        raise ValueError("No usable patches matched the Sierra grid")
    cell_xy = np.column_stack(
        [cells.to_crs(WEATHER_CRS).geometry.centroid.x,
         cells.to_crs(WEATHER_CRS).geometry.centroid.y]
    )
    point_metric = points.to_crs(WEATHER_CRS)
    point_xy = np.column_stack([point_metric.geometry.x, point_metric.geometry.y])

    nearest = np.empty(len(cells), dtype=np.int64)
    chunk_size = 10000
    for start in range(0, len(cells), chunk_size):
        stop = min(start + chunk_size, len(cells))
        differences = cell_xy[start:stop, None, :] - point_xy[None, :, :]
        distances_squared = np.einsum("ijk,ijk->ij", differences, differences)
        nearest[start:stop] = distances_squared.argmin(axis=1)

    assignments = pd.DataFrame({
        "patch_id": cells["patch_id"].astype(str).to_numpy(),
        "weather_point_id": points.iloc[nearest]["weather_point_id"].to_numpy(),
    })
    assigned_ids = set(assignments["weather_point_id"])
    points = points.loc[points["weather_point_id"].isin(assigned_ids)].drop(columns="geometry")
    assignments = assignments.merge(points[["weather_point_id"]], on="weather_point_id", how="inner")
    return points.reset_index(drop=True), assignments.reset_index(drop=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mask", type=Path, default=DEFAULT_MASK)
    parser.add_argument("--usable-static", type=Path, default=DEFAULT_STATIC)
    parser.add_argument("--grid", type=Path, default=DEFAULT_GRID)
    parser.add_argument("--points-output", type=Path, default=DEFAULT_POINTS)
    parser.add_argument("--assignments-output", type=Path, default=DEFAULT_ASSIGNMENTS)
    parser.add_argument("--spacing-degrees", type=float, default=SPACING_DEGREES)
    args = parser.parse_args()

    mask = gpd.read_file(args.mask)
    static = pd.read_csv(args.usable_static)
    grid = gpd.read_file(args.grid)
    points, assignments = create_weather_grid(
        mask,
        grid,
        set(static["patch_id"].astype(str)),
        spacing_degrees=args.spacing_degrees,
    )
    args.points_output.parent.mkdir(parents=True, exist_ok=True)
    args.assignments_output.parent.mkdir(parents=True, exist_ok=True)
    points.to_csv(args.points_output, index=False)
    assignments.to_csv(args.assignments_output, index=False)
    weight_per_point = weighted_api_calls(1, WEATHER_VARIABLES, PERIOD_DAYS)
    total_weight = weight_per_point * len(points) * YEARS
    print({
        "weather_points": len(points),
        "usable_square_assignments": len(assignments),
        "years": YEARS,
        "requests": len(points) * YEARS,
        "weighted_calls": round(total_weight, 2),
        "estimated_days_at_10000_daily_limit": math.ceil(total_weight / 10000),
    })


if __name__ == "__main__":
    main()
