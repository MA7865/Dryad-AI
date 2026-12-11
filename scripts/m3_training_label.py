"""Offline utilities for M3 500 m fire-start labels.

This module has no network or raster dependencies. It consumes a FIRMS CSV
and returns one row per 500 m cell/day. A positive is a n/h confidence,
land-only NOAA-20 detection that has no detection in the same or 8-neighbor
cell during the previous 1, 2, or 3 days.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import pandas as pd
from pyproj import Transformer


@dataclass(frozen=True)
class SeasonWindow:
    name: str
    start_month: int
    start_day: int
    end_month: int
    end_day: int


DEFAULT_SEASON = SeasonWindow("May-Sep", 5, 1, 9, 30)
APR_OCT_SENSITIVITY = SeasonWindow("Apr-Oct", 4, 1, 10, 31)
SEASONS = (DEFAULT_SEASON, APR_OCT_SENSITIVITY)
EPSG_UTM = 32611
CELL_SIZE_M = 500


def season_mask(dates: pd.Series, season: SeasonWindow) -> pd.Series:
    """Return True for dates inside a fixed calendar-year season window."""
    dt = pd.Series(pd.to_datetime(dates), index=getattr(dates, "index", None))
    if getattr(dates, "index", None) is None:
        dt = pd.Series(pd.to_datetime(dates))
    start = pd.to_datetime(
        pd.DataFrame({"year": dt.dt.year, "month": season.start_month,
                      "day": season.start_day})
    )
    end = pd.to_datetime(
        pd.DataFrame({"year": dt.dt.year, "month": season.end_month,
                      "day": season.end_day})
    )
    return dt.between(start, end)


def build_cell_day_labels(
    detections: pd.DataFrame,
    *,
    season: SeasonWindow = DEFAULT_SEASON,
    neighbor_days: int = 3,
    burnable_mask: Callable[[pd.DataFrame], pd.Series] | None = None,
) -> pd.DataFrame:
    if neighbor_days < 1:
        raise ValueError("neighbor_days must be positive")
    required = {"latitude", "longitude", "confidence", "acq_date", "frp", "type"}
    missing = sorted(required - set(detections.columns))
    if missing:
        raise ValueError(f"FIRMS CSV missing columns: {missing}")

    keep = detections["confidence"].astype(str).str.lower().isin(["n", "h"])
    keep &= pd.to_numeric(detections["type"], errors="coerce").eq(0)
    frame = detections.loc[keep].copy()
    if burnable_mask is not None:
        frame = frame.loc[burnable_mask(frame)].copy()
    if frame.empty:
        return pd.DataFrame(columns=["cx", "cy", "date", "positive", "max_frp", "episode_id"])

    frame["date"] = pd.to_datetime(frame["acq_date"], errors="coerce")
    frame = frame.loc[
        frame["date"].notna() & season_mask(frame["date"], season)
    ].copy()
    if frame.empty:
        return pd.DataFrame(columns=["cx", "cy", "date", "positive", "max_frp", "episode_id"])

    transformer = Transformer.from_crs(4326, EPSG_UTM, always_xy=True)
    x, y = transformer.transform(frame.longitude.values, frame.latitude.values)
    frame["cx"] = (x // CELL_SIZE_M).astype(int)
    frame["cy"] = (y // CELL_SIZE_M).astype(int)

    cell_days = (
        frame.groupby(["cx", "cy", "date"], as_index=False)
        .agg(max_frp=("frp", "max"))
    )
    detection_keys = set(zip(cell_days["cx"], cell_days["cy"], cell_days["date"]))

    positive = []
    for row in cell_days.itertuples(index=False):
        prior = any(
            (row.cx + dx, row.cy + dy, row.date - pd.Timedelta(days=lag)) in detection_keys
            for dx in (-1, 0, 1)
            for dy in (-1, 0, 1)
            for lag in range(1, neighbor_days + 1)
        )
        positive.append(not prior)

    cell_days["positive"] = positive
    cell_days["episode_id"] = assign_fire_episodes(cell_days.loc[cell_days["positive"]])
    return cell_days


def assign_fire_episodes(positive: pd.DataFrame) -> pd.Series:
    """Assign 8-neighbor/1-day connected positive cell-days to episodes."""
    if positive.empty:
        return pd.Series(index=positive.index, dtype="string")

    points = {(row.cx, row.cy, row.date): None for _, row in positive.iterrows()}
    parent = {point: point for point in points}

    def find(point):
        while parent[point] != point:
            parent[point] = parent[parent[point]]
            point = parent[point]
        return point

    def union(left, right):
        left_root, right_root = find(left), find(right)
        if left_root != right_root:
            parent[right_root] = left_root

    for point in points:
        cx, cy, dt = point
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                neighbor = (cx + dx, cy + dy, dt - pd.Timedelta(days=1))
                if neighbor in points:
                    union(point, neighbor)

    roots = {find(point): i + 1 for i, point in enumerate(points)}
    episode_numbers = {}
    for point in points:
        episode_numbers[point] = roots[find(point)]
    episodes = pd.Series(
        [episode_numbers[(row.cx, row.cy, row.date)] for row in positive.itertuples(index=False)],
        index=positive.index,
        dtype="Int64",
    )
    return episodes


def positive_days_by_split(labels: pd.DataFrame, split_by_year: dict[int, str]) -> pd.DataFrame:
    rows = []
    positive = labels.loc[labels["positive"]]
    for year, split in split_by_year.items():
        subset = positive.loc[positive["date"].dt.year == year]
        rows.append({
            "year": year,
            "split": split,
            "distinct_positive_days": int(subset["date"].nunique()),
            "positive_cell_days": int(len(subset)),
            "distinct_episodes": int(subset["episode_id"].nunique()),
        })
    return pd.DataFrame(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_csv", type=Path)
    parser.add_argument("--output-csv", type=Path)
    parser.add_argument("--season", choices=["May-Sep", "Apr-Oct"], default="May-Sep")
    parser.add_argument("--neighbor-days", type=int, default=3)
    args = parser.parse_args()
    season = DEFAULT_SEASON if args.season == "May-Sep" else APR_OCT_SENSITIVITY
    labels = build_cell_day_labels(
        pd.read_csv(args.input_csv),
        season=season,
        neighbor_days=args.neighbor_days,
    )
    if args.output_csv:
        args.output_csv.parent.mkdir(parents=True, exist_ok=True)
        labels.to_csv(args.output_csv, index=False)
    print(f"season={args.season} cell_days={len(labels)} positive={int(labels['positive'].sum())}")


if __name__ == "__main__":
    main()
