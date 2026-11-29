"""Colab/WSL-only exporter for M3 static 500 m features.

Run in Colab or WSL with rasterio. It writes a plain CSV and does not require
rasterio on the Windows host. It uses LF2020 topographic rasters and LF2024 FBFM40,
and adds fuel_group and burnable_frac compatible with patch_static_features.csv.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_GRID = ROOT / "data" / "training" / "sierra_500m_grid.geojson"


def fuel_group(code: float) -> str | None:
    code = int(code)
    if 91 <= code <= 99:
        return "slash"
    if 101 <= code <= 109:
        return "grass"
    if 121 <= code <= 124:
        return "grass_shrub"
    if 141 <= code <= 149:
        return "shrub"
    if 161 <= code <= 165:
        return "timber_understory"
    if 181 <= code <= 189:
        return "timber_litter"
    if 201 <= code <= 204:
        return "urban_or_nonburnable"
    return None


def circular_mean(values: np.ndarray) -> float | None:
    valid = values[(values >= 0) & (values <= 359) & np.isfinite(values)]
    if not len(valid):
        return None
    mean = np.degrees(np.arctan2(np.sin(np.radians(valid)).mean(),
                                 np.cos(np.radians(valid)).mean())) % 360
    return round(float(mean), 3)


def export_static_features(
    *,
    grid_geojson: Path,
    elev_tif: Path,
    slope_tif: Path,
    aspect_tif: Path,
    fuel_tif: Path,
    output_csv: Path,
) -> pd.DataFrame:
    try:
        import rasterio
        import geopandas as gpd
        from rasterio.mask import mask
        from rasterio.warp import transform_bounds
    except ImportError as exc:
        raise RuntimeError("Run this exporter in Colab/WSL with rasterio and geopandas") from exc

    grid = gpd.read_file(grid_geojson)
    with rasterio.open(elev_tif) as elev, rasterio.open(slope_tif) as slope, \
         rasterio.open(aspect_tif) as aspect, rasterio.open(fuel_tif) as fuel:
        target = elev.crs
        if any(ds.crs != target for ds in (slope, aspect, fuel)):
            raise RuntimeError("LANDFIRE rasters do not share the elevation CRS")

        native = grid.to_crs(target)
        rows = []
        for patch in native.itertuples(index=False):
            geom = [patch.geometry.__geo_interface__]

            elev_values = mask(elev, geom, crop=True, all_touched=True)[0][0].astype(float).ravel()
            elev_values = elev_values[np.isfinite(elev_values) & (elev_values != elev.nodata)]

            slope_values = mask(slope, geom, crop=True, all_touched=True)[0][0].astype(float).ravel()
            slope_values = slope_values[np.isfinite(slope_values) & (slope_values >= 0) & (slope_values <= 90)]

            aspect_values = mask(aspect, geom, crop=True, all_touched=True)[0][0].astype(float).ravel()
            aspect_values = aspect_values[np.isfinite(aspect_values) & (aspect_values >= 0)]

            fuel_values = mask(fuel, geom, crop=True, all_touched=True)[0][0].astype(float).ravel()
            fuel_values = fuel_values[np.isfinite(fuel_values)]
            valid_fuel = fuel_values[(fuel_values >= 91) & (fuel_values <= 204)]
            modal = None
            burnable_frac = None
            if valid_fuel.size:
                values, counts = np.unique(valid_fuel.astype(int), return_counts=True)
                modal = int(values[np.argmax(counts)])
                burnable = (valid_fuel >= 101) & (valid_fuel <= 204)
                burnable_frac = round(float(burnable.mean()), 6)

            rows.append({
                "patch_id": getattr(patch, "patch_id"),
                "elev_m": round(float(elev_values.mean()), 3) if elev_values.size else None,
                "slope_deg": round(float(slope_values.mean()), 3) if slope_values.size else None,
                "aspect_deg": circular_mean(aspect_values),
                "fuel_model": modal,
                "fuel_group": fuel_group(modal) if modal is not None else None,
                "burnable_frac": burnable_frac,
                "fuel_source": fuel_tif.name if modal is not None else None,
            })

    table = pd.DataFrame(rows)
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(output_csv, index=False)
    return table


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grid", type=Path, default=DEFAULT_GRID)
    parser.add_argument("--elev", type=Path, required=True)
    parser.add_argument("--slope", type=Path, required=True)
    parser.add_argument("--aspect", type=Path, required=True)
    parser.add_argument("--fuel", type=Path, required=True,
                        help="LANDFIRE LF2024 FBFM40 GeoTIFF")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    table = export_static_features(
        grid_geojson=args.grid,
        elev_tif=args.elev,
        slope_tif=args.slope,
        aspect_tif=args.aspect,
        fuel_tif=args.fuel,
        output_csv=args.output,
    )
    print(json.dumps({"rows": len(table), "output": str(args.output)}))


if __name__ == "__main__":
    main()
