"""Compatibility report for M3 cell-day labels.

Use scripts/m3_training_label.py for reusable label logic. This report remains
available for the existing pilot CSV and supports both season windows.
"""
from pathlib import Path

import pandas as pd

from scripts.m3_training_label import (
    APR_OCT_SENSITIVITY,
    DEFAULT_SEASON,
    build_cell_day_labels,
)


PATH = Path(
    "data/training/m3_pilot/"
    "firms_viirs_noaa20_sp_2025-01-01_2025-12-31_sierra.csv"
)


def season_report(path: Path = PATH) -> pd.DataFrame:
    detections = pd.read_csv(path)
    rows = []
    for season in (DEFAULT_SEASON, APR_OCT_SENSITIVITY):
        labels = build_cell_day_labels(detections, season=season)
        positives = labels.loc[labels["positive"]]
        rows.append({
            "season": season.name,
            "positive_cell_days": int(len(positives)),
            "distinct_positive_days": int(positives["date"].nunique()),
            "median_positive_frp": float(positives["max_frp"].median())
            if not positives.empty else None,
        })
    return pd.DataFrame(rows)


if __name__ == "__main__":
    print(season_report().to_string(index=False))