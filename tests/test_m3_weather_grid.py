import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import box

from scripts.fetch_m3_weather_history import (
    DAILY_VARIABLES,
    derive_vpd,
    rate_limit_wait_seconds,
    season_period,
    weighted_budget,
)
from scripts.make_m3_weather_grid import create_weather_grid


def test_weather_grid_is_quarter_degree_and_assigns_each_usable_patch():
    mask = gpd.GeoDataFrame(
        geometry=[box(-120.0, 37.0, -119.5, 37.5)],
        crs="EPSG:4326",
    )
    points = gpd.GeoDataFrame(
        geometry=[
            box(-119.99, 37.01, -119.98, 37.02),
            box(-119.52, 37.48, -119.51, 37.49),
        ],
        crs="EPSG:4326",
    )
    points["patch_id"] = ["near_southwest", "near_northeast"]
    points["center_lat"] = [37.015, 37.485]
    points["center_lon"] = [-119.985, -119.515]

    weather_points, assignments = create_weather_grid(
        mask, points, set(points["patch_id"])
    )

    assert len(weather_points) == 2
    assert set(assignments["patch_id"]) == set(points["patch_id"])
    assert set(assignments["weather_point_id"]) == set(weather_points["weather_point_id"])
    assert np.allclose(weather_points["latitude"] * 4, np.round(weather_points["latitude"] * 4))
    assert np.allclose(weather_points["longitude"] * 4, np.round(weather_points["longitude"] * 4))


def test_weather_year_window_includes_30_day_rain_lead_in():
    start, end = season_period(2020)
    assert start.isoformat() == "2020-04-01"
    assert end.isoformat() == "2020-09-30"
    assert (end - start).days + 1 == 183


def test_weather_fetch_uses_daily_maximum_temperature_and_minimum_humidity():
    assert DAILY_VARIABLES == [
        "temperature_2m_max",
        "relative_humidity_2m_min",
        "wind_speed_10m_max",
        "wind_gusts_10m_max",
        "precipitation_sum",
    ]
    result = derive_vpd(pd.Series([30.0]), pd.Series([20.0]))
    expected = 0.6108 * np.exp((17.27 * 30.0) / (30.0 + 237.3)) * 0.8
    assert result.iloc[0] == pytest.approx(expected)


@pytest.mark.parametrize(
    "point_count,expected_weight,expected_hours",
    [
        (100, 5228.571428571428, 1.0457142857142858),
        (150, 7842.857142857143, 1.5685714285714287),
    ],
)
def test_eight_year_weather_call_budget(point_count, expected_weight, expected_hours):
    budget = weighted_budget(point_count)
    assert budget["point_year_requests"] == point_count * 8
    assert budget["total_weighted_calls"] == pytest.approx(expected_weight)
    assert budget["estimated_days_at_daily_limit"] == 1
    assert budget["estimated_pacing_hours"] == pytest.approx(expected_hours)


def test_rate_limiter_waits_until_minute_window_has_capacity():
    now = 1000.0
    entries = [
        {"timestamp": now - 30, "weight": 250},
        {"timestamp": now - 20, "weight": 350},
    ]
    assert rate_limit_wait_seconds(entries, cost=10, now=now) == pytest.approx(30)
