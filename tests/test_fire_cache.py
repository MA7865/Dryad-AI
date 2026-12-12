"""Tests for the live-fire cache: the cache itself and how /api/v1/fires/active uses it. Run: python -m pytest tests/test_fire_cache.py -v"""
import pytest
from fastapi.testclient import TestClient

from backend.app.api import fires
from backend.app.cache import TTLCache
from backend.app.main import app
from modules.fire_monitoring import FirmsError

client = TestClient(app)
URL = "/api/v1/fires/active"


def collection(n=1):
    return {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [-119.4, 37.1]},
         "properties": {"detection_id": f"d{i}", "data_quality": "ok"}} for i in range(n)]}


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


@pytest.fixture(autouse=True)
def _empty_cache():
    fires._ACTIVE_CACHE.clear()
    yield
    fires._ACTIVE_CACHE.clear()


# ---- the cache itself ---------------------------------------------------------------------------------------
def test_fresh_then_stale_then_gone():
    clock = Clock()
    c = TTLCache(fresh_seconds=10, stale_seconds=100, clock=clock)
    c.put("k", {"a": 1})
    assert c.get_fresh("k") == {"a": 1}
    clock.t = 11
    assert c.get_fresh("k") is None and c.get_stale("k") == {"a": 1}
    clock.t = 101
    assert c.get_stale("k") is None


def test_missing_key_is_none():
    assert TTLCache(1, 2).get_fresh("nope") is None


def test_callers_cannot_change_cached_data():
    c = TTLCache(10, 100)
    c.put("k", {"features": [1]})
    c.get_fresh("k")["features"].append(2)
    assert c.get_fresh("k") == {"features": [1]}


def test_oldest_entry_is_dropped_when_full():
    clock = Clock()
    c = TTLCache(10, 100, clock=clock, max_entries=2)
    for i, k in enumerate("abc"):
        clock.t = i
        c.put(k, i)
    assert c.get_fresh("a") is None and c.get_fresh("b") == 1 and c.get_fresh("c") == 2


def test_stale_window_shorter_than_fresh_is_rejected():
    with pytest.raises(ValueError):
        TTLCache(fresh_seconds=10, stale_seconds=5)


# ---- the endpoint -------------------------------------------------------------------------------------------
def test_second_request_is_served_from_the_cache(monkeypatch):
    calls = []
    monkeypatch.setattr(fires, "get_active_fires", lambda **kw: calls.append(kw) or collection(2))
    a, b = client.get(URL), client.get(URL)
    assert a.status_code == b.status_code == 200 and a.json() == b.json()
    assert len(calls) == 1                       # NASA was asked once, not twice


def test_different_queries_are_cached_separately(monkeypatch):
    calls = []
    monkeypatch.setattr(fires, "get_active_fires", lambda **kw: calls.append(kw) or collection())
    client.get(URL)
    client.get(URL, params={"start": "2016-07-29", "end": "2016-08-02", "source": "VIIRS_SNPP_SP"})
    assert len(calls) == 2


def test_old_data_is_served_and_marked_stale_when_firms_fails(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(fires, "_ACTIVE_CACHE", TTLCache(600, 6 * 3600, clock=clock))
    monkeypatch.setattr(fires, "get_active_fires", lambda **kw: collection(2))
    assert client.get(URL).status_code == 200
    clock.t = 3600                               # one hour later: no longer fresh
    def down(**kw):
        raise FirmsError("down")
    monkeypatch.setattr(fires, "get_active_fires", down)
    r = client.get(URL)
    assert r.status_code == 200
    feats = r.json()["features"]
    assert len(feats) == 2 and all(f["properties"]["data_quality"] == "stale" for f in feats)


def test_failure_with_nothing_cached_is_still_502(monkeypatch):
    def down(**kw):
        raise FirmsError("down")
    monkeypatch.setattr(fires, "get_active_fires", down)
    r = client.get(URL)
    assert r.status_code == 502 and "FIRMS" in r.json()["detail"]


def test_data_older_than_six_hours_is_not_served(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(fires, "_ACTIVE_CACHE", TTLCache(600, 6 * 3600, clock=clock))
    monkeypatch.setattr(fires, "get_active_fires", lambda **kw: collection())
    client.get(URL)
    clock.t = 7 * 3600
    def down(**kw):
        raise FirmsError("down")
    monkeypatch.setattr(fires, "get_active_fires", down)
    assert client.get(URL).status_code == 502


def test_errors_are_not_cached(monkeypatch):
    def bad(**kw):
        raise ValueError("start must not be after end")
    monkeypatch.setattr(fires, "get_active_fires", bad)
    assert client.get(URL, params={"start": "2020-02-02", "end": "2020-01-01"}).status_code == 422
    monkeypatch.setattr(fires, "get_active_fires", lambda **kw: collection())
    assert client.get(URL, params={"start": "2020-02-02", "end": "2020-01-01"}).status_code == 200


def test_cached_stale_marking_does_not_change_the_stored_copy(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(fires, "_ACTIVE_CACHE", TTLCache(600, 6 * 3600, clock=clock))
    monkeypatch.setattr(fires, "get_active_fires", lambda **kw: collection())
    client.get(URL)
    clock.t = 3600
    def down(**kw):
        raise FirmsError("down")
    monkeypatch.setattr(fires, "get_active_fires", down)
    client.get(URL)
    assert fires._ACTIVE_CACHE.get_stale((None, None, "VIIRS_NOAA20_NRT"))["features"][0]["properties"]["data_quality"] == "ok"
