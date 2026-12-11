"""
inspect_m2.py -- summarises the M2 vegetation layer so the frontend can be matched to the real data.
    python -m scripts.inspect_m2
"""
import collections
import json

from fastapi.testclient import TestClient

from backend.app.main import app

r = TestClient(app).get("/api/v1/layers/vegetation")
print("status:", r.status_code)
if r.status_code != 200:
    print(r.text[:500])
    raise SystemExit
props = [f["properties"] for f in r.json()["features"]]
print("features:", len(props), "| size KB:", len(r.content) // 1024)
print("\nproperty keys:", sorted(props[0].keys()))
print("\ndetection_status:", dict(collections.Counter(p.get("detection_status") for p in props)))
print("burn_status:", dict(collections.Counter(p.get("burn_status") for p in props)))
print("data_quality:", dict(collections.Counter(p.get("data_quality") for p in props)))
cls = collections.Counter(p.get("vegetation_class") for p in props)
print(f"\nvegetation classes ({len(cls)}):")
for k, v in cls.most_common(15):
    print(f"  {v:5d}  {k}")
print()
for k in ("ndvi_anomaly", "ndmi_anomaly", "NDVI", "NDMI", "ndvi_threshold", "ndmi_threshold"):
    vals = sorted(p[k] for p in props if isinstance(p.get(k), (int, float)))
    if vals:
        print(f"{k}: n={len(vals)} min={vals[0]:.3f} p5={vals[int(.05 * len(vals))]:.3f} "
              f"median={vals[len(vals) // 2]:.3f} p95={vals[max(0, int(.95 * len(vals)) - 1)]:.3f} max={vals[-1]:.3f}")
    else:
        print(f"{k}: no numeric values")
for status in ("negative_change_flagged", "not_flagged", "not_evaluated"):
    ex = next((p for p in props if p.get("detection_status") == status), None)
    if ex:
        print(f"\nexample ({status}):")
        print(json.dumps(ex, indent=1, default=str)[:1800])