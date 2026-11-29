"""Stage-B-only ERA5/archive daily weather fetch for M3 via Open-Meteo.

Uses Open-Meteo Archive API. Daily variables only: 2 m mean temperature,
2 m mean relative humidity, max wind gust, max wind speed, and precipitation
sum. VPD is derived locally from mean temperature and mean RH. Calls are
resumable and cached. This script makes no network request unless invoked.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from datetime import date
from pathlib import Path

import pandas as pd
import requests

from scripts.m3_weather_call_budget import weighted_api_calls

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
START = date(2018, 4, 1)
END = date(2026, 7, 31)
DEFAULT_CACHE = Path("data/training/m3_weather_history")
DAILY_VARIABLES = [
    "temperature_2m_mean",
    "relative_humidity_2m_mean",
    "wind_speed_10m_max",
    "wind_gusts_10m_max",
    "precipitation_sum",
]
RATE_LIMITS = {"per_minute": 600, "per_hour": 5000, "per_day": 10000}


def derive_vpd(temp_c: pd.Series, rh_pct: pd.Series) -> pd.Series:
    es_kpa = 0.6108 * ((17.27 * temp_c) / (temp_c + 237.3)).map(__import__("math").exp)
    return es_kpa * (1.0 - rh_pct.clip(0, 100) / 100.0)


def cache_key(lat: float, lon: float, start: date, end: date) -> str:
    payload = json.dumps([round(lat, 5), round(lon, 5), start.isoformat(), end.isoformat()])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:20]


def fetch_resumable(
    *,
    points_csv: Path,
    cache_dir: Path = DEFAULT_CACHE,
    start: date = START,
    end: date = END,
    max_weight_per_request: float = 10000.0,
    min_delay_seconds: float = 0.11,
) -> tuple[pd.DataFrame, dict]:
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    points = pd.read_csv(points_csv)
    required = {"latitude", "longitude"}
    if not required.issubset(points.columns):
        raise ValueError(f"points CSV missing columns: {sorted(required - set(points.columns))}")

    frames = []
    unique_points = points.drop_duplicates(["latitude", "longitude"])
    estimated_weight = weighted_api_calls(
        len(unique_points),
        len(DAILY_VARIABLES),
        (end - start).days + 1,
    )
    if estimated_weight > RATE_LIMITS["per_day"]:
        raise RuntimeError(
            f"Estimated {estimated_weight:.2f} weighted calls exceeds the "
            f"{RATE_LIMITS['per_day']}/day limit"
        )

    fetched = cached = 0
    weighted_calls = 0.0
    for row in unique_points.itertuples(index=False):
        key = cache_key(row.latitude, row.longitude, start, end)
        path = cache_dir / f"{key}.json"
        if path.exists():
            payload = json.loads(path.read_text(encoding="utf-8"))
            cached += 1
        else:
            weight = weighted_api_calls(1, len(DAILY_VARIABLES), (end - start).days + 1)
            if weight > max_weight_per_request:
                raise RuntimeError(
                    f"Daily point weight {weight:.2f} exceeds configured request weight limit "
                    f"{max_weight_per_request:.2f}"
                )
            response = requests.get(
                ARCHIVE_URL,
                params={
                    "latitude": row.latitude,
                    "longitude": row.longitude,
                    "start_date": start.isoformat(),
                    "end_date": end.isoformat(),
                    "daily": ",".join(DAILY_VARIABLES),
                    "timezone": "UTC",
                },
                timeout=60,
            )
            response.raise_for_status()
            payload = response.json()
            path.write_text(json.dumps(payload), encoding="utf-8")
            fetched += 1
            weighted_calls += weight
            delay = max(min_delay_seconds, weight / (RATE_LIMITS["per_minute"] / 60.0))
            time.sleep(delay)
        daily = payload.get("daily") or {}
        if not daily:
            continue
        frame = pd.DataFrame(daily)
        frame["latitude"] = row.latitude
        frame["longitude"] = row.longitude
        frames.append(frame)

    weather = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    if not weather.empty:
        weather["vpd_kpa"] = derive_vpd(
            weather["temperature_2m_mean"], weather["relative_humidity_2m_mean"]
        )
        weather.to_csv(cache_dir / "sierra_daily_weather.csv", index=False)

    report = {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "daily_variables": DAILY_VARIABLES,
        "derived_vpd": "vpd_kpa",
        "points": int(len(points)),
        "calls_fetched": fetched,
        "calls_cached": cached,
        "archive_weighted_calls_fetched": round(weighted_calls, 2),
        "rate_limits": RATE_LIMITS,
        "pace_seconds_per_request": min_delay_seconds,
        "cache_dir": str(cache_dir),
    }
    (cache_dir / "fetch_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return weather, report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--points-csv", type=Path, required=True)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--start", type=date.fromisoformat, default=START)
    parser.add_argument("--end", type=date.fromisoformat, default=END)
    parser.add_argument("--pause", type=float, default=0.11)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.dry_run:
        points = pd.read_csv(args.points_csv)
        days = (args.end - args.start).days + 1
        weight = weighted_api_calls(
            len(points.drop_duplicates(["latitude", "longitude"])),
            len(DAILY_VARIABLES),
            days,
        )
        print(json.dumps({"points": len(points), "days": days,
                          "weighted_calls": round(weight, 2), "network": "disabled"}))
        return
    weather, report = fetch_resumable(
        points_csv=args.points_csv,
        cache_dir=args.cache_dir,
        start=args.start,
        end=args.end,
        min_delay_seconds=args.pause,
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
