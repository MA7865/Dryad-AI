"""Colab/WSL exporter for M3 static 500 m features.

Uses LF2020 topography and LF2024 FBFM40. Raster windows are processed in
tiles and grid cells are rasterized in batches to avoid a read/mask per square.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from shapely.geometry import box

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_GRID = ROOT / "data" / "training" / "sierra_500m_grid.geojson"
FUEL_CLASS_COUNT = 204 - 91 + 1

# Explicit FBFM40 fuel codes recognised by our fuel_group mapping.
VALID_FUEL_CODES = (
    list(range(91, 100))    # Slash
    + list(range(101, 110)) # Grass
    + list(range(121, 125)) # Grass-shrub
    + list(range(141, 150)) # Shrub
    + list(range(161, 166)) # Timber understory
    + list(range(181, 190)) # Timber litter
    + list(range(201, 205)) # Urban / nonburnable
)

BURNABLE_FUEL_CODES = (
    list(range(91, 100))
    + list(range(101, 110))
    + list(range(121, 125))
    + list(range(141, 150))
    + list(range(161, 166))
    + list(range(181, 190))
)

BURNABLE_FUEL_INDICES = np.array(
    [code - 91 for code in BURNABLE_FUEL_CODES],
    dtype=np.intp,
)
TILE_SIZE = 512
PROGRESS_EVERY = 10000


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


def outside_raster_mask(geometries, raster_footprint) -> np.ndarray:
    return np.fromiter(
        (geometry.intersection(raster_footprint).area <= 0 for geometry in geometries),
        dtype=bool,
        count=len(geometries),
    )


def _static_row(patch_id, *, outside_raster: bool) -> dict:
    return {
        "patch_id": patch_id,
        "elev_m": np.nan,
        "slope_deg": np.nan,
        "aspect_deg": np.nan,
        "fuel_model": np.nan,
        "fuel_group": np.nan,
        "burnable_frac": np.nan,
        "fuel_source": np.nan,
        "outside_raster": outside_raster,
    }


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
        from rasterio.features import rasterize
        from rasterio.transform import array_bounds
        from rasterio.windows import Window, bounds as window_bounds, transform as window_transform
    except ImportError as exc:
        raise RuntimeError("Run this exporter in Colab/WSL with rasterio and geopandas") from exc

    grid = gpd.read_file(grid_geojson)
    if grid.empty:
        raise ValueError("Grid contains no squares")
    if "patch_id" not in grid.columns or grid["patch_id"].duplicated().any():
        raise ValueError("Grid must contain unique patch_id values")
    grid = grid.reset_index(drop=True)

    with rasterio.open(elev_tif) as elev, rasterio.open(slope_tif) as slope, \
         rasterio.open(aspect_tif) as aspect, rasterio.open(fuel_tif) as fuel:
        datasets = (slope, aspect, fuel)
        for dataset in datasets:
            if (
                dataset.crs != elev.crs
                or dataset.width != elev.width
                or dataset.height != elev.height
                or dataset.transform != elev.transform
            ):
                raise RuntimeError("LANDFIRE rasters must share CRS, dimensions, and pixel alignment")

        native = grid.to_crs(elev.crs)
        count = len(native)
        left, bottom, right, top = array_bounds(
            elev.height, elev.width, elev.transform
        )
        outside = outside_raster_mask(native.geometry, box(left, bottom, right, top))
        records = [
            _static_row(patch_id, outside_raster=bool(outside[index]))
            for index, patch_id in enumerate(native["patch_id"])
        ]
        geometries = native.geometry.to_numpy()
        spatial_index = native.sindex

        elev_sum = np.zeros(count + 1, dtype=np.float64)
        elev_count = np.zeros(count + 1, dtype=np.uint64)
        slope_sum = np.zeros(count + 1, dtype=np.float64)
        slope_count = np.zeros(count + 1, dtype=np.uint64)
        aspect_sin = np.zeros(count + 1, dtype=np.float64)
        aspect_cos = np.zeros(count + 1, dtype=np.float64)
        aspect_count = np.zeros(count + 1, dtype=np.uint64)
        fuel_counts = np.zeros((count + 1, FUEL_CLASS_COUNT), dtype=np.uint32)

        seen = outside.copy()
        seen_count = int(seen.sum())
        next_progress = ((seen_count // PROGRESS_EVERY) + 1) * PROGRESS_EVERY

        def accumulate_mean(data, labels, nodata, low, high, sums, counts):
            valid = (labels > 0) & np.isfinite(data)
            if nodata is not None and not np.isnan(nodata):
                valid &= data != nodata
            if low is not None:
                valid &= data >= low
            if high is not None:
                valid &= data <= high
            ids = labels[valid]
            sums[:] += np.bincount(ids, weights=data[valid], minlength=count + 1)
            counts[:] += np.bincount(ids, minlength=count + 1).astype(np.uint64)

        for row_off in range(0, elev.height, TILE_SIZE):
            tile_height = min(TILE_SIZE, elev.height - row_off)
            for col_off in range(0, elev.width, TILE_SIZE):
                tile_width = min(TILE_SIZE, elev.width - col_off)
                window = Window(col_off, row_off, tile_width, tile_height)
                candidates = spatial_index.query(
                    box(*window_bounds(window, elev.transform)),
                    predicate="intersects",
                )
                if not len(candidates):
                    continue
                candidates = np.asarray(candidates, dtype=np.int64)
                fresh = candidates[~seen[candidates]]
                if len(fresh):
                    seen[fresh] = True
                    seen_count += len(fresh)
                    while seen_count >= next_progress:
                        print(f"Processed {next_progress:,}/{count:,} squares", flush=True)
                        next_progress += PROGRESS_EVERY

                shapes = [
                    (geometries[index], int(index) + 1)
                    for index in candidates
                    if not outside[index]
                ]
                if not shapes:
                    continue
                labels = rasterize(
                    shapes,
                    out_shape=(tile_height, tile_width),
                    transform=window_transform(window, elev.transform),
                    fill=0,
                    all_touched=True,
                    dtype="int32",
                )

                elev_data = elev.read(1, window=window).astype(np.float64, copy=False)
                slope_data = slope.read(1, window=window).astype(np.float64, copy=False)
                aspect_data = aspect.read(1, window=window).astype(np.float64, copy=False)
                fuel_data = fuel.read(1, window=window).astype(np.float64, copy=False)

                accumulate_mean(
                    elev_data, labels, elev.nodata, -np.inf, np.inf, elev_sum, elev_count
                )
                accumulate_mean(
                    slope_data, labels, slope.nodata, 0, 90, slope_sum, slope_count
                )

                aspect_valid = (labels > 0) & np.isfinite(aspect_data)
                if aspect.nodata is not None and not np.isnan(aspect.nodata):
                    aspect_valid &= aspect_data != aspect.nodata
                aspect_valid &= (aspect_data >= 0) & (aspect_data <= 359)
                aspect_ids = labels[aspect_valid]
                aspect_radians = np.radians(aspect_data[aspect_valid])
                aspect_sin[:] += np.bincount(
                    aspect_ids, weights=np.sin(aspect_radians), minlength=count + 1
                )
                aspect_cos[:] += np.bincount(
                    aspect_ids, weights=np.cos(aspect_radians), minlength=count + 1
                )
                aspect_count[:] += np.bincount(
                    aspect_ids, minlength=count + 1
                ).astype(np.uint64)

                fuel_valid = (labels > 0) & np.isfinite(fuel_data)

                if fuel.nodata is not None and not np.isnan(fuel.nodata):
                    fuel_valid &= fuel_data != fuel.nodata

                fuel_valid &= np.isin(fuel_data, VALID_FUEL_CODES)
                fuel_ids = labels[fuel_valid]
                fuel_codes = fuel_data[fuel_valid].astype(np.int32) - 91
                pair_keys, pair_counts = np.unique(
                    fuel_ids * FUEL_CLASS_COUNT + fuel_codes,
                    return_counts=True,
                )
                fuel_counts[
                    pair_keys // FUEL_CLASS_COUNT,
                    pair_keys % FUEL_CLASS_COUNT,
                ] += pair_counts.astype(np.uint32)

        for index, record in enumerate(records):
            if outside[index]:
                continue
            cell_id = index + 1
            if elev_count[cell_id]:
                record["elev_m"] = round(elev_sum[cell_id] / elev_count[cell_id], 3)
            if slope_count[cell_id]:
                record["slope_deg"] = round(slope_sum[cell_id] / slope_count[cell_id], 3)
            if aspect_count[cell_id]:
                mean_aspect = np.degrees(np.arctan2(
                    aspect_sin[cell_id] / aspect_count[cell_id],
                    aspect_cos[cell_id] / aspect_count[cell_id],
                )) % 360
                record["aspect_deg"] = round(float(mean_aspect), 3)

            counts = fuel_counts[cell_id]
            fuel_total = int(counts.sum())
            if fuel_total:
                modal_code = int(np.argmax(counts)) + 91
                record["fuel_model"] = modal_code
                record["fuel_group"] = fuel_group(modal_code)
                burnable_total = int(counts[BURNABLE_FUEL_INDICES].sum())

                record["burnable_frac"] = round(
                    burnable_total / fuel_total, 6
                )
                record["fuel_source"] = fuel_tif.name

    table = pd.DataFrame(records)
    print(f"Squares outside raster: {int(outside.sum()):,} / {len(table):,}", flush=True)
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
