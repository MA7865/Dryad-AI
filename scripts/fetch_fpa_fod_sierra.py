"""Download FPA FOD (7th edition, 1992-2024) records inside the Sierra box.

Saves raw pages so a dropped connection resumes.
Run:  python -m scripts.fetch_fpa_fod_sierra
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import pandas as pd
import requests

URL = ("https://apps.fs.usda.gov/ArcX/rest/services/EDW/"
       "EDW_FireOccurrenceCurrentEdition_01/MapServer/0/query")
BOX = "-121.5,35.0,-118.0,40.5"          # W,S,E,N, same box as the FIRMS download
OUT_DIR = Path("data/training/external/fpa_fod")
PAGE_DIR = OUT_DIR / "pages"
BATCH = 300


def post(data: dict, tries: int = 6) -> dict:
    for attempt in range(tries):
        try:
            r = requests.post(URL, data=data, timeout=120)
            r.raise_for_status()
            payload = r.json()
            if "error" in payload:
                raise RuntimeError(payload["error"])
            return payload
        except Exception as exc:            # dropped connection, busy server
            wait = 5 * 2 ** attempt
            print(f"  retry {attempt + 1}/{tries} in {wait}s ({type(exc).__name__}: {exc})")
            time.sleep(wait)
    raise SystemExit("Giving up after repeated failures. Run again to resume.")


def main() -> None:
    PAGE_DIR.mkdir(parents=True, exist_ok=True)
    spatial = {"geometry": BOX, "geometryType": "esriGeometryEnvelope", "inSR": 4326,
               "spatialRel": "esriSpatialRelIntersects", "where": "1=1"}
    ids = post({**spatial, "returnIdsOnly": "true", "f": "json"})
    oids = sorted(ids.get("objectIds") or [])
    print(f"{len(oids)} records in the Sierra box; id field: {ids.get('objectIdFieldName')}")
    total_pages = (len(oids) + BATCH - 1) // BATCH
    for n, start in enumerate(range(0, len(oids), BATCH)):
        path = PAGE_DIR / f"page_{n:05d}.json"
        if path.exists():
            continue
        batch = oids[start:start + BATCH]
        payload = post({"objectIds": ",".join(map(str, batch)), "outFields": "*",
                        "returnGeometry": "true", "outSR": 4326, "f": "json"})
        path.write_text(json.dumps(payload), encoding="utf-8")
        if n % 20 == 0:
            print(f"page {n} of {total_pages}")
        time.sleep(0.5)

    rows = []
    for path in sorted(PAGE_DIR.glob("page_*.json")):
        for feat in json.loads(path.read_text(encoding="utf-8")).get("features", []):
            row = dict(feat["attributes"])
            geom = feat.get("geometry") or {}
            row["geom_x"], row["geom_y"] = geom.get("x"), geom.get("y")
            rows.append(row)
    df = pd.DataFrame(rows)
    out = OUT_DIR / "fpa_fod_sierra_box_raw.csv"
    df.to_csv(out, index=False)
    print(f"wrote {out}: {len(df)} rows")
    print("columns: " + ", ".join(df.columns))


if __name__ == "__main__":
    main()