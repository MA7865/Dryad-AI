import geopandas as gpd
import pandas as pd
from shapely.geometry import box

from scripts.prepare_m3_training_cells import filter_training_cells


def test_training_filter_drops_invalid_shaver_and_buffer_cells():
    grid = gpd.GeoDataFrame(
        {
            "patch_id": ["shaver", "near", "far", "outside", "missing"],
            "is_shaver": [True, False, False, False, False],
            "center_lat": [37.0] * 5,
            "center_lon": [-119.0] * 5,
        },
        geometry=[
            box(0, 0, 500, 500),
            box(1000, 0, 1500, 500),
            box(3000, 0, 3500, 500),
            box(4000, 0, 4500, 500),
            box(5000, 0, 5500, 500),
        ],
        crs="EPSG:32611",
    )
    static = pd.DataFrame({
        "patch_id": grid["patch_id"],
        "outside_raster": [False, False, False, True, False],
        "fuel_model": [101, 101, 101, 101, None],
        "elev_m": [1000, 1000, 1000, 1000, 1000],
    })

    eligible, report = filter_training_cells(static, grid, buffer_m=2000)

    assert eligible["patch_id"].tolist() == ["far"]
    assert report["outside_raster_rows"] == 1
    assert report["missing_fuel_or_elevation_rows"] == 1
    assert report["shaver_rows_removed"] == 1
    assert report["additional_20km_buffer_rows_removed"] == 1
    assert report["usable_training_rows"] == 1
