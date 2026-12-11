"""Count NOAA-20 standard-processing detections for one year in two regions.

Run from the repository root after setting FIRMS_MAP_KEY in the local .env:
    python -m scripts.m3_firms_pilot

The original box is downloaded once; the Sierra Nevada EPA Level III ecoregion
is counted by filtering those returned rows. Output is written beneath ignored
data/training/. The FIRMS key and FIRMS request URLs are never printed or saved.
"""
from datetime import date
import json
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import requests
from pyproj import Geod
from shapely.geometry import Point, box, shape
from shapely.geometry.base import BaseGeometry
from shapely.prepared import prep

from modules.fire_monitoring.active_fire import filter_confidence
from modules.fire_monitoring.firms_client import date_chunks, fetch_detections

ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "data" / "training" / "m3_pilot"
START = date(2025, 1, 1)
END = date(2025, 12, 31)
SOURCE = "VIIRS_NOAA20_SP"
ORIGINAL_BBOX = (-121.5, 35.0, -118.0, 40.5)
EPA_ECOREGION_URL = (
    "https://services2.arcgis.com/FiaPA4ga0iQKduv3/arcgis/rest/services/"
    "EPA_Level_III_Ecoregions/FeatureServer/0/query"
)


def _output_reference(path: Path) -> str:
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return path.name


def load_sierra_geometry(output_dir: Path) -> tuple[BaseGeometry, bool]:
    """Load EPA's Sierra Nevada Level III polygon, caching its GeoJSON locally."""
    cache_path = Path(output_dir) / "epa_sierra_nevada_l3.geojson"
    if cache_path.exists():
        document = json.loads(cache_path.read_text(encoding="utf-8"))
        cache_hit = True
    else:
        response = requests.get(
            EPA_ECOREGION_URL,
            params={
                "where": "NA_L3NAME='Sierra Nevada'",
                "outFields": "NA_L3NAME",
                "returnGeometry": "true",
                "outSR": "4326",
                "f": "geojson",
            },
            timeout=60,
        )
        if response.status_code != 200:
            raise RuntimeError(f"EPA ecoregion request failed with HTTP {response.status_code}")
        try:
            document = response.json()
        except ValueError as exc:
            raise RuntimeError("EPA ecoregion service returned invalid JSON") from exc
        cache_hit = False

    features = document.get("features") or []
    matching = [
        feature for feature in features
        if (feature.get("properties") or {}).get("NA_L3NAME") == "Sierra Nevada"
    ]
    if len(matching) != 1 or not matching[0].get("geometry"):
        raise RuntimeError("EPA response did not contain exactly one Sierra Nevada polygon")
    geometry = shape(matching[0]["geometry"])
    if geometry.is_empty or not geometry.is_valid:
        raise RuntimeError("EPA Sierra Nevada polygon is empty or invalid")
    if not cache_hit:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps({
            "type": "FeatureCollection",
            "features": matching,
        }), encoding="utf-8")
    return geometry, cache_hit


def bbox_subset(detections: pd.DataFrame, bbox: tuple[float, float, float, float]) -> pd.DataFrame:
    """Return records inside an inclusive (west, south, east, north) box."""
    west, south, east, north = bbox
    if detections.empty:
        return detections.copy()
    required = {"latitude", "longitude"}
    if not required.issubset(detections.columns):
        raise ValueError(f"FIRMS response is missing columns: {sorted(required - set(detections.columns))}")
    lat = pd.to_numeric(detections["latitude"], errors="coerce")
    lon = pd.to_numeric(detections["longitude"], errors="coerce")
    mask = lat.between(south, north) & lon.between(west, east)
    return detections.loc[mask].copy()


def sierra_subset(detections: pd.DataFrame, geometry: BaseGeometry) -> pd.DataFrame:
    """Select detections covered by the EPA Sierra polygon."""
    if detections.empty:
        return detections.copy()
    required = {"latitude", "longitude"}
    if not required.issubset(detections.columns):
        raise ValueError(f"FIRMS response is missing columns: {sorted(required - set(detections.columns))}")
    lat = pd.to_numeric(detections["latitude"], errors="coerce")
    lon = pd.to_numeric(detections["longitude"], errors="coerce")
    region = prep(geometry)
    mask = [
        region.covers(Point(float(x), float(y))) if pd.notna(x) and pd.notna(y) else False
        for x, y in zip(lon, lat)
    ]
    return detections.loc[mask].copy()


def _summary(detections: pd.DataFrame, subset, path: Path) -> dict:
    inside = subset(detections)
    if inside.empty:
        confidence_counts = {}
        accepted = inside
    else:
        if "confidence" not in inside.columns:
            raise ValueError("FIRMS response is missing the confidence column")
        confidence_counts = {
            str(key).lower(): int(value)
            for key, value in inside["confidence"].astype(str).str.lower().value_counts().items()
        }
        accepted = filter_confidence(inside)
    inside.to_csv(path, index=False)
    return {
        "records_after_client_deduplication": int(len(inside)),
        "confidence_counts": confidence_counts,
        "accepted_n_h_records": int(len(accepted)),
        "serialized_csv_bytes": int(path.stat().st_size),
        "file": _output_reference(path),
    }


def run_pilot(
    *,
    fetcher=fetch_detections,
    geometry_loader=load_sierra_geometry,
    output_dir: Path = OUTPUT_DIR,
    start: date = START,
    end: date = END,
) -> dict:
    """Fetch once for the larger box and report its count and the Sierra ecoregion count."""
    if start > end:
        raise ValueError("start must not be after end")

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    sierra_geometry, boundary_cache_hit = geometry_loader(output_dir)
    original_geometry = box(*ORIGINAL_BBOX)
    sierra_geometry = sierra_geometry.intersection(original_geometry)
    if sierra_geometry.is_empty:
        raise RuntimeError("EPA Sierra Nevada polygon does not intersect the requested FIRMS box")

    geod = Geod(ellps="WGS84")
    sierra_area, _ = geod.geometry_area_perimeter(sierra_geometry)
    original_area, _ = geod.geometry_area_perimeter(original_geometry)
    area_fraction = abs(sierra_area) / abs(original_area)

    expected_chunks = len(date_chunks(start, end))
    http_attempts = 0
    original_get = requests.get

    def counted_get(*args, **kwargs):
        nonlocal http_attempts
        http_attempts += 1
        return original_get(*args, **kwargs)

    with patch.object(requests, "get", side_effect=counted_get):
        detections = fetcher(ORIGINAL_BBOX, start, end, SOURCE)

    original_path = output_dir / f"firms_{SOURCE.lower()}_{start}_{end}_original.csv"
    sierra_path = output_dir / f"firms_{SOURCE.lower()}_{start}_{end}_sierra.csv"
    report_path = output_dir / f"firms_{SOURCE.lower()}_{start}_{end}_counts.json"
    original_summary = _summary(
        detections,
        lambda frame: bbox_subset(frame, ORIGINAL_BBOX),
        original_path,
    )
    sierra_summary = _summary(
        detections,
        lambda frame: sierra_subset(bbox_subset(frame, ORIGINAL_BBOX), sierra_geometry),
        sierra_path,
    )

    report = {
        "source": SOURCE,
        "start_utc": start.isoformat(),
        "end_utc": end.isoformat(),
        "confidence_filter": ["n", "h"],
        "requested_bbox": list(ORIGINAL_BBOX),
        "sierra_region": "EPA Level III Ecoregion: Sierra Nevada, clipped to requested_bbox",
        "sierra_area_fraction_of_original_bbox": round(area_fraction, 4),
        "ecoregion_boundary_source": EPA_ECOREGION_URL,
        "ecoregion_boundary_cache_hit": boundary_cache_hit,
        "ecoregion_boundary_http_requests": 0 if boundary_cache_hit else 1,
        "date_chunks_of_at_most_five_days": expected_chunks,
        "actual_http_attempts_including_retries": http_attempts,
        "estimated_retry_attempts": max(0, http_attempts - expected_chunks),
        "regions": {
            "original": original_summary,
            "sierra": sierra_summary,
        },
        "report_file": _output_reference(report_path),
    }
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> None:
    report = run_pilot()
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
