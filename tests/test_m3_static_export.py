import numpy as np
from shapely.geometry import box

from scripts.export_m3_static_features_colab import (
    _static_row,
    outside_raster_mask,
)


def test_cells_without_positive_area_raster_overlap_are_flagged():
    footprint = box(0, 0, 10, 10)
    cells = [
        box(1, 1, 2, 2),
        box(10, 2, 11, 3),
        box(11, 2, 12, 3),
    ]

    assert outside_raster_mask(cells, footprint).tolist() == [False, True, True]


def test_outside_raster_row_has_empty_static_values():
    row = _static_row("outside-cell", outside_raster=True)

    assert row["outside_raster"] is True
    for column in (
        "elev_m",
        "slope_deg",
        "aspect_deg",
        "fuel_model",
        "fuel_group",
        "burnable_frac",
        "fuel_source",
    ):
        assert np.isnan(row[column])
