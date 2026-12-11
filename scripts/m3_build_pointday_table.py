"""M3 retry, step 1: one row per weather point and day (no sampling).

Label: at least one new-start detection in a burnable cell assigned to the point that day.
Run:  python -m scripts.m3_build_pointday_table
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from scripts.m3_build_training_table import (
    ASSIGN, DETECTIONS, POSITIVES, SPLIT_BY_YEAR, STATIC, load_weather,
)

OUT = "data/training/m3_pointday_table.csv"
MIN_BURNABLE = 0.5
KEYS = ["weather_point_id", "date"]
WEATHER_FEATURES = [
    "vpd_kpa", "temp_c", "rh_pct", "wind_speed_ms", "wind_gust_ms",
    "precip_prev_1d", "precip_prev_7d", "precip_prev_30d",
    "vpd_3d_max", "vpd_7d_mean", "doy",
]


def main() -> None:
    assign = pd.read_csv(ASSIGN)
    w = load_weather(assign["weather_point_id"].nunique())
    by = w.groupby(["weather_point_id", "year"])["vpd_kpa"]
    w["vpd_3d_max"] = by.transform(lambda s: s.rolling(3, min_periods=1).max())
    w["vpd_7d_mean"] = by.transform(lambda s: s.rolling(7, min_periods=1).mean())
    w["doy"] = w["date"].dt.dayofyear
    w["block"] = w["year"] * 100 + w["date"].dt.isocalendar()["week"].astype(int)
    grid = w[KEYS + ["year", "block"] + WEATHER_FEATURES].copy()

    # one summary row per weather point: burnable area, mean terrain, fuel mix
    static = pd.read_csv(
        STATIC,
        usecols=["patch_id", "lattice_easting", "lattice_northing", "elev_m",
                 "slope_deg", "fuel_group", "burnable_frac"],
    )
    cells = static.merge(assign, on="patch_id", how="inner")
    burn = cells[cells["burnable_frac"] >= MIN_BURNABLE]
    pstat = burn.groupby("weather_point_id").agg(
        n_burnable=("patch_id", "size"), mean_elev=("elev_m", "mean"),
        mean_slope=("slope_deg", "mean"),
    )
    pstat["log_n_burnable"] = np.log(pstat.pop("n_burnable"))
    shares = pd.crosstab(burn["weather_point_id"], burn["fuel_group"],
                         normalize="index").add_prefix("fuelshare_")
    pstat = pstat.join(shares).reset_index()

    # labels: new starts per point-day
    pos = pd.read_csv(POSITIVES, parse_dates=["date"]).merge(assign, on="patch_id", how="inner")
    lab = pos.groupby(KEYS).agg(n_new=("patch_id", "size"),
                                episode_id=("episode_id", "min")).reset_index()

    # days when a fire was still burning there but nothing new started are ambiguous: drop them
    det = pd.read_csv(DETECTIONS, parse_dates=["date"])
    is_new = det["positive"].astype(str).str.lower().eq("true")
    cont = det[~is_new].merge(
        cells[["lattice_easting", "lattice_northing", "weather_point_id"]],
        left_on=["cx", "cy"], right_on=["lattice_easting", "lattice_northing"], how="inner",
    )
    cont = cont[KEYS].drop_duplicates().assign(continuing=True)

    table = (grid.merge(lab, on=KEYS, how="left")
                 .merge(cont, on=KEYS, how="left")
                 .merge(pstat, on="weather_point_id", how="left"))
    table["positive"] = table["n_new"].fillna(0) > 0
    table["continuing"] = table["continuing"].fillna(False).astype(bool)
    ambiguous = table["continuing"] & ~table["positive"]
    print(f"point-days dropped (fire still burning, nothing new started): {int(ambiguous.sum())}")
    table = table[~ambiguous].drop(columns=["continuing"])
    before = len(table)
    table = table.dropna(subset=["mean_elev"]).reset_index(drop=True)
    print(f"point-days dropped (point has no burnable cells): {before - len(table)}")
    table["split"] = table["year"].map(SPLIT_BY_YEAR)

    for split in ("train", "validation", "test"):
        t = table[table["split"] == split]
        p = t[t["positive"]]
        print(f"{split}: {len(t)} point-days, {len(p)} with a new start ({len(p) / len(t):.2%}); "
              f"{p['date'].nunique()} distinct days, {p['episode_id'].nunique()} fire episodes")
    table.to_csv(OUT, index=False)
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()