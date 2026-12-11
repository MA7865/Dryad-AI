"""M3 training table, step 2: weather + sampled negatives + positives -> one table.

Run only after the weather download has finished and m3_build_positives has run.
Run: python -m scripts.m3_build_training_table
"""
from __future__ import annotations

import numpy as np
import pandas as pd

WEATHER = "data/training/m3_weather_history/sierra_seasonal_daily_weather.csv"
ASSIGN = "data/training/m3_weather_point_assignments.csv"
STATIC = "data/training/m3_usable_static_features.csv"
POSITIVES = "data/training/m3_positives.csv"
DETECTIONS = "data/training/m3_detection_cell_days.csv"
OUT = "data/training/m3_training_table.csv"
SPLIT_BY_YEAR = {
    2018: "train", 2019: "train", 2020: "train", 2021: "train", 2022: "train",
    2023: "validation", 2024: "test", 2025: "test",
}
MIN_BURNABLE = 0.5
P_ORDINARY = 1 / 500   # share of ordinary negative cell-days kept
P_HARD = 1 / 100       # share kept on the driest days (top 10% VPD in training years)
HARD_QUANTILE = 0.90
SEED = 20261129
DAYS_PER_POINT_YEAR = 183  # 1 Apr - 30 Sep
WEATHER_FEATURES = ["vpd_kpa", "temp_c", "rh_pct", "wind_speed_ms", "wind_gust_ms",
                    "precip_prev_1d", "precip_prev_7d", "precip_prev_30d"]
STATIC_FEATURES = ["elev_m", "slope_deg", "aspect_deg", "fuel_group", "burnable_frac"]


def load_weather(n_points: int) -> pd.DataFrame:
    w = pd.read_csv(WEATHER)
    need = {"time", "weather_point_id", "temperature_2m_max", "relative_humidity_2m_min",
            "wind_speed_10m_max", "wind_gusts_10m_max", "precipitation_sum", "vpd_kpa"}
    missing = sorted(need - set(w.columns))
    if missing:
        raise SystemExit(f"Weather file is missing columns {missing}. Stop and paste this.")
    w["date"] = pd.to_datetime(w["time"])
    w["year"] = w["date"].dt.year
    sizes = w.groupby(["weather_point_id", "year"]).size()
    expected = n_points * len(SPLIT_BY_YEAR)
    if len(sizes) != expected or (sizes != DAYS_PER_POINT_YEAR).any():
        raise SystemExit(f"Weather is incomplete: {len(sizes)} point-years found, expected "
                         f"{expected} with 183 days each. Let the download finish, then rerun.")
    w = w.sort_values(["weather_point_id", "date"]).reset_index(drop=True)
    w["temp_c"] = w["temperature_2m_max"]
    w["rh_pct"] = w["relative_humidity_2m_min"]
    w["wind_speed_ms"] = w["wind_speed_10m_max"] / 3.6   # the file is in km/h
    w["wind_gust_ms"] = w["wind_gusts_10m_max"] / 3.6
    # rain from the days BEFORE the day, so rain after the detection time cannot leak in
    keys = ["weather_point_id", "year"]
    w["_rain_before"] = w.groupby(keys)["precipitation_sum"].shift(1)
    w["precip_prev_1d"] = w["_rain_before"]
    by = w.groupby(keys)["_rain_before"]
    w["precip_prev_7d"] = by.transform(lambda s: s.rolling(7, min_periods=7).sum())
    w["precip_prev_30d"] = by.transform(lambda s: s.rolling(30, min_periods=30).sum())
    w = w[w["date"].dt.month >= 5].reset_index(drop=True)  # May-Sep; April was only lead-in
    cut = w.loc[w["year"] <= 2022, "vpd_kpa"].quantile(HARD_QUANTILE)
    w["hard"] = w["vpd_kpa"] >= cut
    print(f"hard-negative VPD cut (top 10% of training years): {cut:.2f} kPa")
    return w


def _key(cx, cy, day):
    cx, cy, day = (np.asarray(a, dtype=np.int64) for a in (cx, cy, day))
    return (cx * 20000 + cy) * 20000 + day


def _days(dates: pd.Series) -> np.ndarray:
    return (dates - pd.Timestamp("2018-01-01")).dt.days.to_numpy()


def burning_nearby(cx, cy, day, det_keys) -> np.ndarray:
    """True if the cell had a detection that day, or it or a neighbour had one in the prior 3 days."""
    hit = np.isin(_key(cx, cy, day), det_keys)
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for lag in (1, 2, 3):
                hit |= np.isin(_key(cx + dx, cy + dy, day - lag), det_keys)
    return hit


def add_aspect(df: pd.DataFrame) -> None:
    a = np.deg2rad(df["aspect_deg"].where(df["aspect_deg"] >= 0))
    df["aspect_sin"] = np.sin(a).fillna(0.0)   # flat ground (-1) and gaps count as 0
    df["aspect_cos"] = np.cos(a).fillna(0.0)


def main() -> None:
    assign = pd.read_csv(ASSIGN)
    w = load_weather(assign["weather_point_id"].nunique())
    static = pd.read_csv(
        STATIC, usecols=["patch_id", "lattice_easting", "lattice_northing"] + STATIC_FEATURES
    )
    cells = static.merge(assign, on="patch_id", how="inner")
    cells = cells[cells["burnable_frac"] >= MIN_BURNABLE].reset_index(drop=True)
    cells["cx"], cells["cy"] = cells["lattice_easting"], cells["lattice_northing"]
    print(f"burnable cells with a weather point: {len(cells)}")

    # negatives: sample cell-days, then drop any that are burning or next to a recent detection
    rng = np.random.default_rng(SEED)
    by_point = {pid: g.index.to_numpy() for pid, g in cells.groupby("weather_point_id")}
    cell_pos, w_pos = [], []
    for pid, wp in w.groupby("weather_point_id"):
        idx = by_point.get(pid)
        if idx is None:
            continue
        p = np.where(wp["hard"].to_numpy(), P_HARD, P_ORDINARY)
        for row, k in zip(wp.index.to_numpy(), rng.binomial(len(idx), p)):
            if k:
                cell_pos.append(rng.choice(idx, size=int(k), replace=False))
                w_pos.append(np.full(int(k), row))
    cell_pos, w_pos = np.concatenate(cell_pos), np.concatenate(w_pos)
    neg = pd.concat(
        [cells.loc[cell_pos].reset_index(drop=True),
         w.loc[w_pos, ["date", "year", "hard"] + WEATHER_FEATURES].reset_index(drop=True)],
        axis=1,
    )
    det = pd.read_csv(DETECTIONS, parse_dates=["date"])
    det_keys = np.unique(_key(det["cx"], det["cy"], _days(det["date"])))
    bad = burning_nearby(neg["cx"].to_numpy(), neg["cy"].to_numpy(), _days(neg["date"]), det_keys)
    print(f"sampled negatives: {len(neg)}; dropped {int(bad.sum())} next to a detection")
    neg = neg.loc[~bad].copy()
    neg["positive"] = False
    neg["split"] = neg["year"].map(SPLIT_BY_YEAR)
    neg["sampling_prob"] = np.where(neg["hard"], P_HARD, P_ORDINARY)
    neg["weight"] = 1.0 / neg["sampling_prob"]
    neg["episode_id"] = np.nan

    # positives: attach weather
    pos = pd.read_csv(POSITIVES, parse_dates=["date"]).merge(assign, on="patch_id", how="inner")
    n0 = len(pos)
    pos = pos.merge(w[["weather_point_id", "date", "hard"] + WEATHER_FEATURES],
                    on=["weather_point_id", "date"], how="inner")
    print(f"positives with weather: {len(pos)} of {n0}")
    pos["positive"] = True
    pos["sampling_prob"] = 1.0
    pos["weight"] = pos["positive_weight"]

    keep = ["patch_id", "cx", "cy", "date", "year", "split", "positive", "episode_id", "weight",
            "sampling_prob", "hard"] + WEATHER_FEATURES + STATIC_FEATURES
    table = pd.concat([pos[keep], neg[keep]], ignore_index=True)
    add_aspect(table)
    before = len(table)
    table = table.dropna(subset=WEATHER_FEATURES + ["elev_m", "slope_deg", "burnable_frac", "fuel_group"])
    table = table.reset_index(drop=True)
    print(f"dropped {before - len(table)} rows with missing values")

    for split in ("train", "validation", "test"):
        t = table[table["split"] == split]
        p, n = t[t["positive"]], t[~t["positive"]]
        print(f"{split}: {len(p)} positives ({p['episode_id'].nunique()} episodes, "
              f"{p['date'].nunique()} days), {len(n)} sampled negatives "
              f"(standing in for about {n['weight'].sum():,.0f} cell-days), "
              f"weighted positive share {p['weight'].sum() / t['weight'].sum():.5f}")
    table.to_csv(OUT, index=False)
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()