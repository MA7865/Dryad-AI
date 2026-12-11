"""Filter Sierra static cells and make one weather point per usable patch.

Drops cells outside the raster, cells missing fuel or elevation, Shaver cells,
and any remaining cell geometry intersecting the 20 km Shaver buffer.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import geopandas as gpd
from matplotlib.pyplot import grid
import pandas as pd
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_STATIC = ROOT / "data" / "training" / "m3_static_features.csv"
DEFAULT_GRID = ROOT / "data" / "training" / "sierra_500m_grid.geojson"
DEFAULT_OUTPUT_STATIC = ROOT / "data" / "training" / "m3_usable_static_features.csv"
DEFAULT_OUTPUT_POINTS = ROOT / "data" / "training" / "m3_weather_points.csv"
BUFFER_METRES = 20000
METRIC_CRS = "EPSG:32611"


def filter_training_cells(
    static: pd.DataFrame,
    grid: gpd.GeoDataFrame,
    *,
    buffer_m: float = BUFFER_METRES,
) -> tuple[pd.DataFrame, dict]:
    if buffer_m < 0:
        raise ValueError("buffer_m must be non-negative")
    static_required = {"patch_id", "outside_raster", "fuel_model", "elev_m"}
    grid_required = {
        "patch_id", "is_shaver", "center_lat", "center_lon", "geometry",
    }
    if missing := static_required - set(static.columns):
        raise ValueError(f"Static CSV missing columns: {sorted(missing)}")
    if missing := grid_required - set(grid.columns):
        raise ValueError(f"Sierra grid missing columns: {sorted(missing)}")
    if static["patch_id"].duplicated().any() or grid["patch_id"].duplicated().any():
        raise ValueError("patch_id must be unique in static CSV and Sierra grid")
    if grid.crs is None:
        raise ValueError("Sierra grid must declare its CRS")

    merged = grid.merge(
        static,
        on="patch_id",
        how="inner",
        validate="one_to_one",
        suffixes=("_grid", ""),
    )
    outside = merged["outside_raster"].fillna(True).astype(bool)
    missing_features = merged["fuel_model"].isna() | merged["elev_m"].isna()
    usable = merged.loc[~outside & ~missing_features].copy()

    grid_is_shaver = grid["is_shaver"].fillna(False).astype(bool)

    shaver_geometry = unary_union(
    grid.loc[grid_is_shaver].to_crs(METRIC_CRS).geometry
    )
    shaver_buffer = shaver_geometry.buffer(buffer_m)

    is_shaver = usable["is_shaver"].fillna(False).astype(bool)

    metric = usable.to_crs(METRIC_CRS)
    in_buffer = metric.geometry.intersects(shaver_buffer)
    remaining = usable.loc[~is_shaver].copy()
    remaining_indices = remaining.index
    buffer_indices = metric.loc[remaining_indices].index[
        in_buffer.loc[remaining_indices]
    ]
    eligible = remaining.drop(index=buffer_indices).copy()

    report = {
        "input_static_rows": int(len(static)),
        "outside_raster_rows": int(outside.sum()),
        "missing_fuel_or_elevation_rows": int((~outside & missing_features).sum()),
        "usable_before_geographic_holdout": int(len(usable)),
        "shaver_rows_removed": int(is_shaver.sum()),
        "additional_20km_buffer_rows_removed": int(len(buffer_indices)),
        "usable_training_rows": int(len(eligible)),
        "buffer_m": float(buffer_m),
    }
    return eligible, report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--static-features", type=Path, default=DEFAULT_STATIC)
    parser.add_argument("--grid", type=Path, default=DEFAULT_GRID)
    parser.add_argument("--buffer-km", type=float, default=20.0)
    parser.add_argument("--output-static", type=Path, default=DEFAULT_OUTPUT_STATIC)
    parser.add_argument("--output-points", type=Path, default=DEFAULT_OUTPUT_POINTS)
    args = parser.parse_args()

    static = pd.read_csv(args.static_features)
    grid = gpd.read_file(args.grid)
    eligible, report = filter_training_cells(
        static,
        grid,
        buffer_m=args.buffer_km * 1000,
    )
    args.output_static.parent.mkdir(parents=True, exist_ok=True)
    args.output_points.parent.mkdir(parents=True, exist_ok=True)
    eligible.drop(columns="geometry").to_csv(args.output_static, index=False)
    eligible[["patch_id", "center_lat", "center_lon"]].rename(
        columns={"center_lat": "latitude", "center_lon": "longitude"}
    ).to_csv(args.output_points, index=False)
    print(report)
    print(f"Wrote {len(eligible)} eligible cells to {args.output_static}")


if __name__ == "__main__":
    main()
