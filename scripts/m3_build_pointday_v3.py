"""M3 attempt 3, step 1: add antecedent-weather features to the point-day table.

Run:  python -m scripts.m3_build_pointday_v3
"""
from __future__ import annotations

import numpy as np
import pandas as pd

WEATHER = "data/training/m3_weather_history/sierra_seasonal_daily_weather.csv"
TABLE = "data/training/m3_pointday_table.csv"
OUT = "data/training/m3_pointday_table_v3.csv"
KEYS = ["weather_point_id", "date"]
EXTRA = ["vpd_14d_mean", "temp_7d_mean", "wind_3d_max", "dry_days"]


def dry_days(precip: pd.Series) -> pd.Series:
    """Consecutive days before today with under 1 mm of rain (counting starts at 1 April)."""
    wet_yesterday = (precip.shift(1).fillna(0) >= 1.0).to_numpy()
    out = np.zeros(len(wet_yesterday))
    run = 0.0
    for i, wet in enumerate(wet_yesterday):
        run = 0.0 if wet else run + 1.0
        out[i] = run
    return pd.Series(out, index=precip.index)


def main() -> None:
    w = pd.read_csv(
        WEATHER,
        usecols=["time", "weather_point_id", "temperature_2m_max",
                 "wind_speed_10m_max", "precipitation_sum", "vpd_kpa"],
    )
    w["date"] = pd.to_datetime(w["time"])
    w["year"] = w["date"].dt.year
    w = w.sort_values(["weather_point_id", "date"]).reset_index(drop=True)
    g = w.groupby(["weather_point_id", "year"])
    # the April lead-in is still here, so early-May values use real history
    w["vpd_14d_mean"] = g["vpd_kpa"].transform(lambda s: s.rolling(14, min_periods=7).mean())
    w["temp_7d_mean"] = g["temperature_2m_max"].transform(lambda s: s.rolling(7, min_periods=3).mean())
    w["wind_3d_max"] = g["wind_speed_10m_max"].transform(
        lambda s: s.rolling(3, min_periods=1).max()) / 3.6          # km/h to m/s
    w["dry_days"] = g["precipitation_sum"].transform(dry_days).clip(upper=60)

    table = pd.read_csv(TABLE, parse_dates=["date"])
    table = table.merge(w[KEYS + EXTRA], on=KEYS, how="left")
    before = len(table)
    table = table.dropna(subset=EXTRA).reset_index(drop=True)
    print(f"rows dropped for missing new features: {before - len(table)} of {before}")
    table.to_csv(OUT, index=False)
    print(f"wrote {OUT} with {len(table)} rows")


if __name__ == "__main__":
    main()