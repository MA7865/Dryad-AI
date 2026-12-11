import pandas as pd
from pyproj import Transformer

PATH = r"data\training\m3_firms_history\sierra_viirs_noaa20_nh_2018-2026.csv"
d = pd.read_csv(PATH)
d = d[d.confidence.isin(["n", "h"]) & (d["type"] == 0)]
x, y = Transformer.from_crs(4326, 32611, always_xy=True).transform(
    d.longitude.values, d.latitude.values)
d["cx"], d["cy"] = (x // 500).astype(int), (y // 500).astype(int)
d["date"] = pd.to_datetime(d.acq_date)
cd = (d.groupby(["cx", "cy", "date"]).frp.max().rename("frp").reset_index())
keys = set(zip(cd.cx, cd.cy, cd.date))

def is_new(cx, cy, dt):
    return not any((cx + a, cy + b, dt - pd.Timedelta(days=k)) in keys
                   for a in (-1, 0, 1) for b in (-1, 0, 1) for k in (1, 2, 3))

cd["new"] = [is_new(r.cx, r.cy, r.date) for r in cd.itertuples()]
n = cd[cd.new].copy()
n["month"], n["year"] = n.date.dt.month, n.date.dt.year

print("detections used:", len(d), "| new-start cell-days:", len(n))
print("\nBy month (all years):")
print(n.groupby("month").agg(cells=("cx", "size"), days=("date", "nunique"),
                             median_frp=("frp", "median")).round(1))
s = n[n.month.between(5, 9)]
print("\nMay-Sep by year:")
print(s.groupby("year").agg(cells=("cx", "size"), fire_days=("date", "nunique")))