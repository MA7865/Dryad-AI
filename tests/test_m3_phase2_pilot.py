import pandas as pd
import pytest
from shapely.geometry import box

from modules.fire_monitoring.firms_client import date_chunks
from scripts.m3_firms_pilot import (
    END,
    ORIGINAL_BBOX,
    SOURCE,
    START,
    bbox_subset,
    run_pilot,
)
from scripts.m3_weather_call_budget import weighted_api_calls


def test_one_year_firms_pilot_uses_expected_source_box_and_date_chunks(tmp_path):
    rows = pd.DataFrame(
        [
            {"latitude": 37.1, "longitude": -119.4, "confidence": "h"},
            {"latitude": 37.1, "longitude": -120.9, "confidence": "n"},
            {"latitude": 37.1, "longitude": -119.3, "confidence": "l"},
        ]
    )
    called = {}

    def fake_fetcher(bbox, start, end, source):
        called.update(bbox=bbox, start=start, end=end, source=source)
        return rows

    def fake_geometry_loader(_output_dir):
        return box(-119.8, 36.0, -119.0, 38.0), False

    result = run_pilot(
        fetcher=fake_fetcher,
        geometry_loader=fake_geometry_loader,
        output_dir=tmp_path,
    )

    assert called == {
        "bbox": ORIGINAL_BBOX,
        "start": START,
        "end": END,
        "source": SOURCE,
    }
    assert len(date_chunks(START, END)) == 73
    assert result["date_chunks_of_at_most_five_days"] == 73
    assert result["actual_http_attempts_including_retries"] == 0
    assert result["ecoregion_boundary_http_requests"] == 1
    assert result["regions"]["original"]["records_after_client_deduplication"] == 3
    assert result["regions"]["original"]["accepted_n_h_records"] == 2
    assert result["regions"]["sierra"]["records_after_client_deduplication"] == 2
    assert result["regions"]["sierra"]["accepted_n_h_records"] == 1
    assert (tmp_path / result["report_file"]).exists()


def test_bbox_subset_includes_boundaries_and_excludes_outside_points():
    rows = pd.DataFrame(
        [
            {"latitude": ORIGINAL_BBOX[1], "longitude": ORIGINAL_BBOX[0]},
            {"latitude": ORIGINAL_BBOX[3], "longitude": ORIGINAL_BBOX[2]},
            {"latitude": ORIGINAL_BBOX[3] + 0.01, "longitude": ORIGINAL_BBOX[2]},
        ]
    )
    assert len(bbox_subset(rows, ORIGINAL_BBOX)) == 2


@pytest.mark.parametrize(
    "locations,variables,days,models,expected",
    [
        (3, 15, 7, 1, 4.5),
        (1, 10, 28, 1, 2.0),
        (100, 5, 365, 1, 1303.5714285714287),
        (2, 5, 14, 2, 2.0),
    ],
)
def test_open_meteo_weighted_call_formula(locations, variables, days, models, expected):
    assert weighted_api_calls(locations, variables, days, models) == pytest.approx(expected)


def test_open_meteo_weight_rejects_invalid_dimensions():
    with pytest.raises(ValueError, match="must be positive"):
        weighted_api_calls(0, 5, 365)
