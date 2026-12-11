"""Quota-aware ERA5/archive daily weather fetch via Open-Meteo.

Fetches April 1 through September 30 for each year 2018-2025: May-September
features plus the preceding 30 days for antecedent precipitation. Successful
point-year responses are cached, so a daily-quota pause resumes from cache.
Daily variables use maximum temperature, minimum relative humidity, maximum
wind speed/gust, and precipitation; VPD is derived from maximum temperature
and minimum relative humidity as a daily fire-weather stress proxy.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from scripts.m3_weather_call_budget import weighted_api_calls

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
DEFAULT_CACHE = Path("data/training/m3_weather_history")
DAILY_VARIABLES = [
    "temperature_2m_max",
    "relative_humidity_2m_min",
    "wind_speed_10m_max",
    "wind_gusts_10m_max",
    "precipitation_sum",
]
RATE_LIMITS = {"per_minute": 600.0, "per_hour": 5000.0, "per_day": 10000.0}
DAILY_SAFETY_LIMIT = 9000.0
START_YEAR = 2018
END_YEAR = 2025


def season_period(year: int) -> tuple[date, date]:
    return date(year, 4, 1), date(year, 9, 30)


def derive_vpd(temp_max_c: pd.Series, rh_min_pct: pd.Series) -> pd.Series:
    """Derive a daily stress-proxy VPD from maximum temperature and minimum RH."""
    es_kpa = 0.6108 * np.exp((17.27 * temp_max_c) / (temp_max_c + 237.3))
    return es_kpa * (1.0 - rh_min_pct.clip(0, 100) / 100.0)


def cache_key(point_id: str, lat: float, lon: float, year: int) -> str:
    payload = json.dumps(
        [point_id, round(lat, 5), round(lon, 5), year, DAILY_VARIABLES],
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:20]


def weighted_budget(point_count: int, start_year: int = START_YEAR,
                    end_year: int = END_YEAR) -> dict:
    if point_count < 1 or start_year > end_year:
        raise ValueError("point_count must be positive and year range ordered")
    start, end = season_period(start_year)
    days = (end - start).days + 1
    years = end_year - start_year + 1
    per_request = weighted_api_calls(1, len(DAILY_VARIABLES), days)
    total = per_request * point_count * years
    return {
        "point_year_requests": point_count * years,
        "days_per_year_request": days,
        "weighted_calls_per_request": per_request,
        "total_weighted_calls": total,
        "estimated_days_at_daily_limit": math.ceil(total / RATE_LIMITS["per_day"]),
        "estimated_days_at_safety_budget": math.ceil(total / DAILY_SAFETY_LIMIT),
        "estimated_pacing_hours": (
            point_count * years
            * per_request / (RATE_LIMITS["per_hour"] / 3600.0)
            / 3600.0
        ),
    }


def _window_wait_seconds(
    entries: list[dict],
    cost: float,
    now: float,
    *,
    window_seconds: int,
    limit: float,
) -> float:
    recent = sorted(
        (
            (float(entry["timestamp"]), float(entry["weight"]))
            for entry in entries
            if now - float(entry["timestamp"]) < window_seconds
        ),
        key=lambda item: item[0],
    )
    used = sum(weight for _, weight in recent)
    if used + cost <= limit:
        return 0.0
    for timestamp, weight in recent:
        used -= weight
        if used + cost <= limit:
            return max(0.0, timestamp + window_seconds - now)
    return float(window_seconds)


def rate_limit_wait_seconds(entries: list[dict], cost: float, now: float) -> float:
    return max(
        _window_wait_seconds(
            entries, cost, now, window_seconds=60, limit=RATE_LIMITS["per_minute"]
        ),
        _window_wait_seconds(
            entries, cost, now, window_seconds=3600, limit=RATE_LIMITS["per_hour"]
        ),
    )


def _load_usage(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _append_usage(path: Path, entry: dict) -> None:
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry) + "\n")


def _today_weight(entries: list[dict], now_utc: datetime) -> float:
    today = now_utc.date()
    return sum(
        float(entry["weight"])
        for entry in entries
        if datetime.fromtimestamp(float(entry["timestamp"]), timezone.utc).date() == today
    )


def _write_weather_cache(
    cache_dir: Path,
    points: pd.DataFrame,
    start_year: int,
    end_year: int,
) -> pd.DataFrame:
    frames = []
    for point in points.itertuples(index=False):
        point_id = str(point.weather_point_id)
        for year in range(start_year, end_year + 1):
            cache_path = cache_dir / f"{cache_key(point_id, point.latitude, point.longitude, year)}.json"
            if not cache_path.exists():
                continue
            payload = json.loads(cache_path.read_text(encoding="utf-8"))
            daily = payload.get("daily") or {}
            if daily:
                frame = pd.DataFrame(daily)
                frame["weather_point_id"] = point_id
                frame["latitude"] = point.latitude
                frame["longitude"] = point.longitude
                frames.append(frame)

    weather = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    if not weather.empty:
        weather["vpd_kpa"] = derive_vpd(
            weather["temperature_2m_max"],
            weather["relative_humidity_2m_min"],
        )
        weather.to_csv(cache_dir / "sierra_seasonal_daily_weather.csv", index=False)
    return weather


def fetch_resumable(
    *,
    points_csv: Path,
    cache_dir: Path = DEFAULT_CACHE,
    start_year: int = START_YEAR,
    end_year: int = END_YEAR,
    min_delay_seconds: float = 0.0,
) -> tuple[pd.DataFrame, dict]:
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    points = pd.read_csv(points_csv)
    required = {"weather_point_id", "latitude", "longitude"}
    if not required.issubset(points.columns):
        raise ValueError(f"weather points CSV missing columns: {sorted(required - set(points.columns))}")
    if points["weather_point_id"].duplicated().any():
        raise ValueError("weather_point_id must be unique")

    start, end = season_period(start_year)
    days = (end - start).days + 1
    expected_weight = weighted_api_calls(1, len(DAILY_VARIABLES), days)
    if expected_weight > DAILY_SAFETY_LIMIT:
        raise RuntimeError("One point-year request exceeds the configured daily safety limit")

    usage_path = cache_dir / "open_meteo_usage.jsonl"
    usage = _load_usage(usage_path)
    fetched = cached = 0
    paused_for_daily_limit = False

    for point in points.itertuples(index=False):
        point_id = str(point.weather_point_id)
        for year in range(start_year, end_year + 1):
            period_start, period_end = season_period(year)
            key = cache_key(point_id, point.latitude, point.longitude, year)
            cache_path = cache_dir / f"{key}.json"
            if cache_path.exists():
                cached += 1
                continue

            now_utc = datetime.now(timezone.utc)
            today_used = _today_weight(usage, now_utc)
            if today_used + expected_weight > DAILY_SAFETY_LIMIT:
                paused_for_daily_limit = True
                break

            wait_seconds = rate_limit_wait_seconds(usage, expected_weight, time.time())
            delay_floor = max(
                min_delay_seconds,
                expected_weight / (RATE_LIMITS["per_minute"] / 60.0),
                expected_weight / (RATE_LIMITS["per_hour"] / 3600.0),
            )
            if usage:
                wait_seconds = max(
                    wait_seconds,
                    float(usage[-1]["timestamp"]) + delay_floor - time.time(),
                )
            if wait_seconds > 0:
                time.sleep(wait_seconds)

            response = requests.get(
                ARCHIVE_URL,
                params={
                    "latitude": point.latitude,
                    "longitude": point.longitude,
                    "start_date": period_start.isoformat(),
                    "end_date": period_end.isoformat(),
                    "daily": ",".join(DAILY_VARIABLES),
                    "timezone": "UTC",
                },
                timeout=60,
            )
            response.raise_for_status()
            payload = response.json()
            cache_path.write_text(json.dumps(payload), encoding="utf-8")
            actual_weight = float(
                response.headers.get("X-RateLimit-Cost", expected_weight)
            )
            entry = {
                "timestamp": time.time(),
                "weight": actual_weight,
                "weather_point_id": point_id,
                "year": year,
            }
            _append_usage(usage_path, entry)
            usage.append(entry)
            fetched += 1

            remaining_day = response.headers.get("X-RateLimit-Remaining-Day")
            if remaining_day is not None:
                try:
                    if float(remaining_day) <= expected_weight:
                        paused_for_daily_limit = True
                        break
                except ValueError:
                    pass
        if paused_for_daily_limit:
            break

    weather = _write_weather_cache(cache_dir, points, start_year, end_year)
    budget = weighted_budget(len(points), start_year, end_year)
    report = {
        **budget,
        "start_year": start_year,
        "end_year": end_year,
        "daily_variables": DAILY_VARIABLES,
        "fetched_point_year_requests": fetched,
        "cached_point_year_requests_seen": cached,
        "paused_for_daily_limit": paused_for_daily_limit,
        "local_weight_used_today": round(_today_weight(usage, datetime.now(timezone.utc)), 2),
        "daily_safety_limit": DAILY_SAFETY_LIMIT,
        "rate_limits": RATE_LIMITS,
        "cache_dir": str(cache_dir),
        "weather_rows_cached": int(len(weather)),
    }
    (cache_dir / "fetch_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return weather, report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--points-csv", type=Path, required=True)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--start-year", type=int, default=START_YEAR)
    parser.add_argument("--end-year", type=int, default=END_YEAR)
    parser.add_argument("--min-delay", type=float, default=0.0)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.dry_run:
        points = pd.read_csv(args.points_csv)
        print(json.dumps(weighted_budget(
            points["weather_point_id"].nunique(),
            args.start_year,
            args.end_year,
        ), indent=2))
        return
    _, report = fetch_resumable(
        points_csv=args.points_csv,
        cache_dir=args.cache_dir,
        start_year=args.start_year,
        end_year=args.end_year,
        min_delay_seconds=args.min_delay,
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
