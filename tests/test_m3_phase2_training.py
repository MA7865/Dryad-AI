import numpy as np
import pandas as pd

from scripts.m3_bootstrap import episode_bootstrap_indices
from scripts.m3_training_label import (
    APR_OCT_SENSITIVITY,
    DEFAULT_SEASON,
    assign_fire_episodes,
    build_cell_day_labels,
    positive_days_by_split,
    season_mask,
)


def _firms_row(month, day, cx=None, cy=None, confidence="h", kind=0):
    # Approximate Sierra coordinates to avoid requiring a live FIRMS download.
    lat = 37.0 + (cy or 0) * 0.0001
    lon = -119.5 + (cx or 0) * 0.0001
    return {
        "latitude": lat,
        "longitude": lon,
        "confidence": confidence,
        "acq_date": f"2025-{month:02d}-{day:02d}",
        "frp": 4.0,
        "type": kind,
    }


def test_season_windows_are_configurable():
    dates = pd.to_datetime(["2025-04-30", "2025-05-01", "2025-09-30", "2025-10-01", "2025-10-31"])
    assert season_mask(dates, DEFAULT_SEASON).tolist() == [False, True, True, False, False]
    assert season_mask(dates, APR_OCT_SENSITIVITY).tolist() == [True, True, True, True, True]


def test_label_counts_once_per_cell_day_and_excludes_three_neighbor_days():
    detections = pd.DataFrame([
        _firms_row(5, 1, cx=10, cy=10),
        _firms_row(5, 1, cx=10, cy=10),
        _firms_row(5, 2, cx=11, cy=10),
        _firms_row(5, 5, cx=10, cy=10),
        _firms_row(5, 10, cx=20, cy=20),
    ])
    labels = build_cell_day_labels(detections)
    assert len(labels) == 4
    assert int(labels["positive"].sum()) == 2
    assert labels.loc[labels["positive"], "date"].nunique() == 2


def test_confidence_and_land_filters():
    detections = pd.DataFrame([
        _firms_row(5, 1, confidence="h"),
        _firms_row(5, 2, confidence="n"),
        _firms_row(5, 3, confidence="l"),
        _firms_row(5, 4, confidence="n", kind=1),
    ])
    labels = build_cell_day_labels(detections)
    assert len(labels) == 2


def test_burnable_mask_hook_filters_before_cell_day_labels():
    detections = pd.DataFrame([
        _firms_row(5, 1, cx=10, cy=10),
        _firms_row(5, 2, cx=20, cy=20),
    ])
    labels = build_cell_day_labels(
        detections,
        burnable_mask=lambda frame: frame["longitude"] < -119.4985,
    )
    assert len(labels) == 1


def test_positive_days_are_reported_per_split():
    labels = pd.DataFrame({
        "date": pd.to_datetime(["2023-05-01", "2023-05-01", "2024-06-01"]),
        "positive": [True, True, True],
        "episode_id": [1, 1, 2],
    })
    report = positive_days_by_split(labels, {2023: "train", 2024: "test"})
    assert report.loc[report["year"] == 2023, "distinct_positive_days"].iloc[0] == 1
    assert report.loc[report["year"] == 2024, "distinct_positive_days"].iloc[0] == 1


def test_fire_episode_assignment_connects_neighbors_across_days():
    positive = pd.DataFrame({
        "cx": [10, 11, 30],
        "cy": [10, 10, 30],
        "date": pd.to_datetime(["2025-05-01", "2025-05-02", "2025-05-10"]),
    })
    episode = assign_fire_episodes(positive)
    assert episode.nunique() == 2
    assert episode.iloc[0] == episode.iloc[1]
    assert episode.iloc[2] != episode.iloc[0]


def test_bootstrap_resamples_episodes_not_cells():
    frame = pd.DataFrame({
        "cx": [1, 1, 2, 2, 3],
        "cy": [1, 1, 2, 2, 3],
        "date": pd.to_datetime(["2025-05-01"] * 5),
        "positive": [True, True, True, False, False],
        "episode_id": [10, 10, 11, None, None],
        "spatial_block": [1, 1, 2, 1, 2],
    })
    rng = np.random.default_rng(123)
    indices = episode_bootstrap_indices(frame, rng)
    assert len(indices) > 0
