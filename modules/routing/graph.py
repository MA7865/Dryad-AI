"""Build and cache the 8-connected graph for the Shaver Lake patch grid."""
from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path

import geopandas as gpd

ROOT = Path(__file__).resolve().parents[2]
GRID_PATH = ROOT / "data" / "grid.geojson"
GRAPH_CACHE_PATH = ROOT / "data" / "patch_neighbors.json"


def build_graph() -> dict:
    if not GRID_PATH.exists():
        raise FileNotFoundError(f"Patch grid not found: {GRID_PATH}")

    grid = gpd.read_file(GRID_PATH)[["patch_id", "geometry"]].sort_values("patch_id")
    projected = grid.to_crs("EPSG:32611").reset_index(drop=True)
    centers = {
        row.patch_id: [float(row.geometry.centroid.x), float(row.geometry.centroid.y)]
        for row in projected.itertuples()
    }
    neighbors: dict[str, dict[str, float]] = {patch_id: {} for patch_id in centers}
    touching = gpd.sjoin(
        projected[["patch_id", "geometry"]],
        projected[["patch_id", "geometry"]],
        how="inner",
        predicate="touches",
    )
    for row in touching.itertuples():
        left = row.patch_id_left
        right = row.patch_id_right
        if left == right:
            continue
        x1, y1 = centers[left]
        x2, y2 = centers[right]
        distance = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
        neighbors[left][right] = distance
        neighbors[right][left] = distance

    return {
        "centroids": centers,
        "neighbors": {
            patch_id: [
                {"patch_id": neighbor, "distance_m": distance}
                for neighbor, distance in sorted(edges.items())
            ]
            for patch_id, edges in neighbors.items()
        },
    }


@lru_cache(maxsize=1)
def load_graph() -> dict:
    if GRAPH_CACHE_PATH.exists():
        with GRAPH_CACHE_PATH.open(encoding="utf-8") as cache_file:
            return json.load(cache_file)

    graph = build_graph()
    GRAPH_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = GRAPH_CACHE_PATH.with_suffix(".json.tmp")
    with temporary_path.open("w", encoding="utf-8") as cache_file:
        json.dump(graph, cache_file, separators=(",", ":"))
    temporary_path.replace(GRAPH_CACHE_PATH)
    return graph


def patch_at_point(lat: float, lon: float) -> dict | None:
    if not GRID_PATH.exists():
        raise FileNotFoundError(f"Patch grid not found: {GRID_PATH}")
    grid = gpd.read_file(GRID_PATH)[["patch_id", "geometry"]].sort_values("patch_id")
    point = gpd.GeoDataFrame(
        geometry=gpd.points_from_xy([lon], [lat]),
        crs="EPSG:4326",
    )
    match = gpd.sjoin(point, grid, how="left", predicate="intersects")
    matches = match.dropna(subset=["patch_id"]).sort_values("patch_id")
    if matches.empty:
        return None
    patch_id = str(matches.iloc[0]["patch_id"])
    geometry = grid.loc[grid["patch_id"] == patch_id, "geometry"].iloc[0]
    center = geometry.centroid
    return {
        "patch_id": patch_id,
        "center_lon": float(center.x),
        "center_lat": float(center.y),
    }
