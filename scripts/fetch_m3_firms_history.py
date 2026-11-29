"""Stage-B-only NOAA-20 FIRMS history fetch for M3.

NO NETWORK IS RUN by this module until the user explicitly invokes main.
It downloads 2018-04-01 through 2026-07-31 in 5-day Area API chunks,
filters to confidence n/h and the EPA Sierra Nevada ecoregion, caches chunk
results resumably, and never logs MAP_KEY or FIRMS URLs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests

from modules.fire_monitoring.active_fire import filter_confidence
from modules.fire_monitoring.firms_client import MAX_DAYS_PER_REQUEST, date_chunks, fetch_detections
from scripts.m3_firms_pilot import (
    EPA_ECOREGION_URL,
    ORIGINAL_BBOX,
    SOURCE,
    load_sierra_geometry,
    sierra_subset,
)

START = date(2018, 4, 1)
END = date(2026, 7, 31)
DEFAULT_CACHE = Path("data/training/m3_firms_history")


def cache_key(bbox, first_day: date, n_days: int) -> str:
    payload = json.dumps([bbox, first_day.isoformat(), n_days, SOURCE], separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:20]


def fetch_resumable(
    *,
    cache_dir: Path = DEFAULT_CACHE,
    bbox=ORIGINAL_BBOX,
    start: date = START,
    end: date = END,
    pause: float = 0.5,
) -> tuple[pd.DataFrame, dict]:
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    chunks = date_chunks(start, end)
    frames = []
    fetched, cached, retries = 0, 0, 0

    geometry, _ = load_sierra_geometry(cache_dir)
    for first_day, n_days in chunks:
        key = cache_key(bbox, first_day, n_days)
        cache_path = cache_dir / f"{key}.csv"
        if cache_path.exists():
            frames.append(pd.read_csv(cache_path))
            cached += 1
            continue
        frame = fetch_detections(bbox, first_day, first_day + timedelta(days=n_days - 1), SOURCE)
        frame.to_csv(cache_path, index=False)
        frames.append(frame)
        fetched += 1
        time.sleep(pause)

    detections = pd.concat(frames, ignore_index=True).drop_duplicates() if frames else pd.DataFrame()
    detections = sierra_subset(detections, geometry)
    detections = filter_confidence(detections)
    result_path = cache_dir / "sierra_viirs_noaa20_nh_2018-2026.csv"
    detections.to_csv(result_path, index=False)
    report = {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "date_chunks": len(chunks),
        "max_days_per_chunk": MAX_DAYS_PER_REQUEST,
        "chunks_fetched": fetched,
        "chunks_cached": cached,
        "accepted_n_h_records": int(len(detections)),
        "result_csv": str(result_path),
        "cache_dir": str(cache_dir),
    }
    (cache_dir / "fetch_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return detections, report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--pause", type=float, default=0.5)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.dry_run:
        print(json.dumps({
            "start": START.isoformat(),
            "end": END.isoformat(),
            "date_chunks": len(date_chunks(START, END)),
            "network": "disabled",
        }))
        return
    detections, report = fetch_resumable(cache_dir=args.cache_dir, pause=args.pause)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
