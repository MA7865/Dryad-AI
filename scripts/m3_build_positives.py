"""M3 training table, step 1: new-start positives joined to static features.

Offline, needs no weather. Run: python -m scripts.m3_build_positives
"""
from __future__ import annotations

import pandas as pd

from scripts.m3_training_label import (
    DEFAULT_SEASON,
    build_cell_day_labels,
    positive_days_by_split,
)

FIRMS = "data/training/m3_firms_history/sierra_viirs_noaa20_nh_2018-2026.csv"
STATIC = "data/training/m3_usable_static_features.csv"
OUT_POSITIVES = "data/training/m3_positives.csv"
OUT_DETECTIONS = "data/training/m3_detection_cell_days.csv"
SPLIT_BY_YEAR = {
    2018: "train", 2019: "train", 2020: "train", 2021: "train", 2022: "train",
    2023: "validation", 2024: "test", 2025: "test",
}
MIN_BURNABLE = 0.5
EPISODE_CAP = 50  # one fire episode's positives weigh at most this much in total

EPISODE_RADIUS_CELLS = 3  # detections within this many cells (500 m each) are one fire
EPISODE_GAP_DAYS = 3      # ... and within this many days


def link_episodes(cells: pd.DataFrame) -> pd.Series:
    """One episode id per detection cell-day (new or burning), by proximity in space and time."""
    day = (cells["date"] - cells["date"].min()).dt.days.to_numpy()
    cx = cells["cx"].to_numpy()
    cy = cells["cy"].to_numpy()
    index = {(int(x), int(y), int(d)): i for i, (x, y, d) in enumerate(zip(cx, cy, day))}
    parent = list(range(len(cells)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    r = EPISODE_RADIUS_CELLS
    for i, (x, y, d) in enumerate(zip(cx, cy, day)):
        x, y, d = int(x), int(y), int(d)
        for back in range(EPISODE_GAP_DAYS + 1):
            for dx in range(-r, r + 1):
                for dy in range(-r, r + 1):
                    j = index.get((x + dx, y + dy, d - back))
                    if j is not None and j != i:
                        ri, rj = find(i), find(j)
                        if ri != rj:
                            parent[rj] = ri
    return pd.Series([find(i) for i in range(len(cells))], index=cells.index)
def main() -> None:
    detections = pd.read_csv(FIRMS)
    labels = build_cell_day_labels(detections, season=DEFAULT_SEASON)
    labels["year"] = labels["date"].dt.year
    labels = labels[labels["year"].isin(SPLIT_BY_YEAR)].copy()
    labels["split"] = labels["year"].map(SPLIT_BY_YEAR)
    labels["episode_id"] = link_episodes(labels)
    first_day = labels.groupby("episode_id")["date"].transform("min")
    labels["ignition"] = labels["positive"] & (labels["date"] == first_day)
    # every cell-day with a detection; step 2 uses this to keep burning cells out of the negatives
    labels[["cx", "cy", "date", "positive", "ignition"]].to_csv(OUT_DETECTIONS, index=False)

    positives = labels[labels["positive"]].copy()
    print(f"new-start positives, May-Sep 2018-2025, before filtering: {len(positives)}")

    static = pd.read_csv(
        STATIC,
        usecols=["patch_id", "lattice_easting", "lattice_northing", "elev_m",
                 "slope_deg", "aspect_deg", "fuel_group", "burnable_frac"],
    )
    if static.duplicated(["lattice_easting", "lattice_northing"]).any():
        raise SystemExit("Duplicate squares in the static file. Stop and paste this.")

    merged = positives.merge(
        static, left_on=["cx", "cy"],
        right_on=["lattice_easting", "lattice_northing"], how="inner",
    )
    print(f"... that land on a usable square: {len(merged)}")
    if len(merged) < 0.1 * len(positives):
        raise SystemExit("Almost nothing matched: cx/cy do not line up with "
                         "lattice_easting/northing. Stop and paste this.")
    merged = merged[merged["burnable_frac"] >= MIN_BURNABLE].copy()
    print(f"... and are burnable (burnable_frac >= {MIN_BURNABLE}): {len(merged)}")

    merged["episode_size"] = merged.groupby("episode_id")["cx"].transform("size")
    merged["positive_weight"] = (EPISODE_CAP / merged["episode_size"]).clip(upper=1.0)

    print(positive_days_by_split(merged, SPLIT_BY_YEAR).to_string(index=False))
    for split, g in merged.groupby("split"):
        biggest = int(g["episode_id"].value_counts().iloc[0])
        print(f"{split}: {len(g)} positive cell-days, {g['episode_id'].nunique()} episodes, "
              f"{g['date'].nunique()} distinct days; biggest episode {biggest} cell-days; "
              f"weight after episode cap {g['positive_weight'].sum():.0f}")

    cols = ["patch_id", "cx", "cy", "date", "year", "split", "max_frp", "episode_id",
            "episode_size", "positive_weight", "elev_m", "slope_deg", "aspect_deg",
            "fuel_group", "burnable_frac", "ignition"]
    merged[cols].to_csv(OUT_POSITIVES, index=False)
    print(f"wrote {OUT_POSITIVES} and {OUT_DETECTIONS}")


if __name__ == "__main__":
    main()