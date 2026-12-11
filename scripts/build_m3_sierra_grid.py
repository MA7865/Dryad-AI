"""Build a Sierra-wide 500 m EPSG:32611 lattice without changing Shaver IDs.

The output is a separate training grid under data/training; this script never
rewrites data/grid.geojson. Shaver cells retain their original patch_id values.
Other Sierra cells receive stable IDs based on their UTM lattice indices.
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely.geometry import box
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MASK = ROOT / "data" / "training" / "m3_pilot" / "epa_sierra_nevada_l3.geojson"
SHAVER_GRID = ROOT / "data" / "grid.geojson"
OUTPUT = ROOT / "data" / "training" / "sierra_500m_grid.geojson"
CRS_METRIC = "EPSG:32611"
CRS_OUT = "EPSG:4326"
CELL_M = 500


def build_sierra_grid(
    mask_path: Path = DEFAULT_MASK,
    shaver_grid_path: Path = SHAVER_GRID,
) -> gpd.GeoDataFrame:
    if not Path(mask_path).exists():
        raise FileNotFoundError(f"Sierra mask not found: {mask_path}")
    if not Path(shaver_grid_path).exists():
        raise FileNotFoundError(f"Existing Shaver grid not found: {shaver_grid_path}")

    mask_frame = gpd.read_file(mask_path)
    if mask_frame.empty or mask_frame.crs is None:
        raise ValueError("Sierra mask must contain geometry and declare its CRS")
    mask_geometry = unary_union(mask_frame.to_crs(CRS_METRIC).geometry)
    if mask_geometry.is_empty or not mask_geometry.is_valid:
        raise ValueError("Sierra mask is empty or invalid")

    shaver = gpd.read_file(shaver_grid_path)
    required = {"patch_id", "row", "col", "geometry"}
    if not required.issubset(shaver.columns) or shaver.crs is None:
        raise ValueError("Shaver grid must have patch_id, row, col, geometry, and a CRS")
    shaver_metric = shaver.to_crs(CRS_METRIC)
    shaver_by_index = {}
    shaver_lattice_by_id = {}
    for feature in shaver_metric.itertuples(index=False):
        cx, cy = feature.geometry.centroid.coords[0]
        index = (math.floor(cx / CELL_M), math.floor(cy / CELL_M))
        if index in shaver_by_index:
            raise ValueError(f"Multiple Shaver cells map to UTM lattice index {index}")
        shaver_by_index[index] = str(feature.patch_id)
        shaver_lattice_by_id[str(feature.patch_id)] = index

    minx, miny, maxx, maxy = mask_geometry.bounds
    min_col = math.floor(minx / CELL_M)
    max_col = math.ceil(maxx / CELL_M)
    min_row = math.floor(miny / CELL_M)
    max_row = math.ceil(maxy / CELL_M)
    shaver_output = shaver.to_crs(CRS_OUT)
    records = []
    for _, feature in shaver_output.iterrows():
        lattice_col, lattice_row = shaver_lattice_by_id[str(feature["patch_id"])]
        properties = feature.drop(labels="geometry").to_dict()
        properties.update({
            "patch_id": str(feature["patch_id"]),
            "is_shaver": True,
            "lattice_easting": lattice_col,
            "lattice_northing": lattice_row,
        })
        records.append({**properties, "geometry": feature.geometry})

    for lattice_row in range(min_row, max_row):
        for lattice_col in range(min_col, max_col):
            if (lattice_col, lattice_row) in shaver_by_index:
                continue
            cell = box(
                lattice_col * CELL_M,
                lattice_row * CELL_M,
                (lattice_col + 1) * CELL_M,
                (lattice_row + 1) * CELL_M,
            )
            if not mask_geometry.intersects(cell):
                continue
            center = cell.centroid
            records.append({
                "patch_id": f"SN11_E{lattice_col}_N{lattice_row}",
                "row": lattice_row - min_row,
                "col": lattice_col - min_col,
                "is_shaver": False,
                "lattice_easting": lattice_col,
                "lattice_northing": lattice_row,
                "center_lon": gpd.GeoSeries([center], crs=CRS_METRIC).to_crs(CRS_OUT).x.iloc[0],
                "center_lat": gpd.GeoSeries([center], crs=CRS_METRIC).to_crs(CRS_OUT).y.iloc[0],
                "geometry": cell,
            })

    shaver_records = [record for record in records if record["is_shaver"]]
    new_records = [record for record in records if not record["is_shaver"]]
    new_metric = gpd.GeoDataFrame(new_records, geometry="geometry", crs=CRS_METRIC)
    new_out = new_metric.to_crs(CRS_OUT)
    shaver_out = gpd.GeoDataFrame(shaver_records, geometry="geometry", crs=CRS_OUT)
    grid = gpd.GeoDataFrame(
        pd.concat([shaver_out, new_out], ignore_index=True),
        geometry="geometry",
        crs=CRS_OUT,
    )
    if grid["patch_id"].duplicated().any():
        duplicates = grid.loc[grid["patch_id"].duplicated(), "patch_id"].tolist()
        raise ValueError(f"Generated duplicate patch IDs: {duplicates[:5]}")
    center_points = gpd.GeoSeries(
        grid.to_crs(CRS_METRIC).geometry.centroid,
        crs=CRS_METRIC,
    ).to_crs(CRS_OUT)
    grid["center_lon"] = grid["center_lon"].fillna(center_points.x.round(6))
    grid["center_lat"] = grid["center_lat"].fillna(center_points.y.round(6))
    return grid.sort_values(["lattice_northing", "lattice_easting"]).reset_index(drop=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mask", type=Path, default=DEFAULT_MASK)
    parser.add_argument("--shaver-grid", type=Path, default=SHAVER_GRID)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    grid = build_sierra_grid(args.mask, args.shaver_grid)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    grid.to_file(args.output, driver="GeoJSON")
    print(f"Wrote {len(grid)} cells to {args.output}")


if __name__ == "__main__":
    main()
