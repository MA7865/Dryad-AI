"""M3 attempt 4, step 1: relabel the point-day table as ignitions only.

Positive: the first day of a fire complex. Days whose new detections are fire growth,
and days with a fire still burning, are dropped (not counted as negatives).
Run:  python -m scripts.m3_relabel_ignition
"""
from __future__ import annotations

import pandas as pd

from scripts.m3_build_training_table import ASSIGN, POSITIVES

TABLE = "data/training/m3_pointday_table_v3.csv"
OUT = "data/training/m3_pointday_table_ign.csv"
KEYS = ["weather_point_id", "date"]


def main() -> None:
    assign = pd.read_csv(ASSIGN)
    pos = pd.read_csv(POSITIVES, parse_dates=["date"]).merge(assign, on="patch_id", how="inner")
    ign = (pos[pos["ignition"]].groupby(KEYS).size()
           .rename("n_ignitions").reset_index())

    table = pd.read_csv(TABLE, parse_dates=["date"])
    old_positive = table["positive"].astype(bool)
    table = table.merge(ign, on=KEYS, how="left")
    table["positive"] = table["n_ignitions"].fillna(0) > 0
    growth_only = old_positive & ~table["positive"]
    print(f"point-days dropped because the new detections were fire growth: {int(growth_only.sum())}")
    table = table[~growth_only].reset_index(drop=True)

    by_year = table.groupby("year")["positive"].agg(["sum", "mean"])
    by_year.columns = ["ignition_point_days", "rate"]
    print(by_year.to_string(float_format=lambda v: f"{v:.4f}"))
    print(f"total: {len(table)} point-days, {int(table['positive'].sum())} ignition point-days")
    table.to_csv(OUT, index=False)
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()