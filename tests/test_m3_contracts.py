import json
import math
from pathlib import Path

import geopandas as gpd
import pytest
import pandas as pd
from fastapi.testclient import TestClient

from backend.app.main import app
from modules.fire_monitoring.active_fire import load_grid as m4_load_grid
from modules.ignition_risk import interface as ignition_risk
from modules.ignition_risk.features import (
    saturation_vapor_pressure_kpa,
    vpd_from_temperature_humidity,
)
from modules.ignition_risk.scenario import apply_weather_deltas
from modules.ignition_risk.weather_provider import (
    FixtureWeatherProvider,
    OpenMeteoWeatherProvider,
    create_weather_provider,
)
from modules.shared import grid as shared_grid
from modules.shared import weather
from scripts.build_patch_static_features import build as build_static

client = TestClient(app)
FIXTURE = Path(__file__).parent / "fixtures" / "open_meteo_forecast.json"


def scored_patch_id():
    features = client.get("/api/v1/layers/ignition-risk").json()["features"]
    return next(
        feature["properties"]["patch_id"]
        for feature in features
        if feature["properties"]["risk_score"] is not None
    )


def test_shared_load_grid_matches_m4():
    shared = shared_grid.load_grid()
    m4 = m4_load_grid()
    assert len(shared) == 2061
    assert shared[["patch_id", "geometry"]].set_index("patch_id").geometry.to_dict() == m4.set_index("patch_id").geometry.to_dict()


@pytest.mark.parametrize("index", [0, 100, 2060])
def test_edge_and_normal_points_match_m4(index):
    grid = shared_grid.load_grid()
    patch = grid.iloc[index]
    lon, lat = patch.geometry.representative_point().x, patch.geometry.representative_point().y
    shared_id = shared_grid.point_to_patch_id(lon, lat)
    assert shared_id == patch["patch_id"]


def test_wind_toward_helper():
    assert weather.wind_toward_deg(270) == 90
    assert weather.wind_toward_deg(350) == 170
    assert weather.wind_toward_deg(None) is None


def test_nearest_point_index():
    points = [(37.0, -119.5), (37.2, -119.25)]
    assert weather.nearest_point_index([(37.01, -119.49), (37.19, -119.26)], points) == [0, 1]


def test_weather_fixture_offline(monkeypatch):
    fixture = json.loads(FIXTURE.read_text())
    monkeypatch.setattr(weather, "_request", lambda *args, **kwargs: fixture)
    rows = weather.get_forecast([(37.08, -119.38)], 2)
    assert len(rows) == 2
    assert rows[0]["wind_dir_deg"] == 270
    assert rows[0]["wind_toward_deg"] == 90
    assert rows[0]["wind_speed_ms"] == 5
    assert rows[0]["time"].endswith("Z")
    assert rows[0]["vpd_kpa"] is not None


def test_weather_provider_defaults_to_fixture(monkeypatch):
    monkeypatch.delenv("M3_WEATHER_SOURCE", raising=False)
    assert isinstance(create_weather_provider(), FixtureWeatherProvider)
    assert isinstance(create_weather_provider("forecast"), OpenMeteoWeatherProvider)
    with pytest.raises(ValueError, match="M3_WEATHER_SOURCE"):
        create_weather_provider("unknown")


def test_open_meteo_provider_aggregates_and_caches_24_hour_forecast(monkeypatch):
    provider = OpenMeteoWeatherProvider()
    start = pd.Timestamp(provider.default_valid_at())
    calls = []

    def fake_forecast(points, hours):
        calls.append((points, hours))
        return [
            {
                "lat": lat,
                "lon": lon,
                "time": (start + pd.Timedelta(hours=hour)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "temp_c": 20.0 + hour / 10,
                "rh_pct": 50.0 - hour / 2,
                "wind_speed_ms": 2.0 + hour / 10,
                "precip_mm": 0.1,
            }
            for lat, lon in points
            for hour in range(hours)
        ]

    monkeypatch.setattr(weather, "get_forecast", fake_forecast)
    result = provider.get_weather(*provider.points[0], provider.default_valid_at())
    assert result is not None
    assert result["temperature_2m_max_c"] == pytest.approx(22.3)
    assert result["relative_humidity_2m_min_pct"] == pytest.approx(38.5)
    assert result["wind_speed_ms"] == pytest.approx(4.3)
    assert result["precipitation_mm"] == pytest.approx(2.4)
    assert result["source"] == "Open-Meteo hourly forecast"
    assert result["weather_used_at"] is None

    assert provider.get_weather(*provider.points[1], provider.default_valid_at()) is not None
    assert len(calls) == 1
    assert calls[0][1] == provider.FORECAST_HOURS


def test_weather_forecast_endpoint_uses_shared_open_meteo_client(monkeypatch):
    fixture = json.loads(FIXTURE.read_text())
    monkeypatch.setattr(weather, "_request", lambda *args, **kwargs: fixture)
    response = client.get("/api/v1/weather/forecast", params={"hours": 2})
    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "Open-Meteo"
    assert body["data_kind"] == "forecast"
    assert len(body["hourly"]) == 2


@pytest.mark.live
def test_live_weather_is_optional():
    rows = weather.get_forecast([(37.08, -119.38)], 1)
    assert rows


def test_rule_based_risk_layer_contract():
    response = client.get("/api/v1/layers/ignition-risk")
    assert response.status_code == 200
    body = response.json()
    assert body["type"] == "FeatureCollection"
    assert len(body["features"]) == 2061

    grid_ids = set(gpd.read_file("data/grid.geojson")["patch_id"])
    for feature in body["features"]:
        props = feature["properties"]
        assert props["patch_id"] in grid_ids
        assert props["layer_type"] == "ignition_risk"
        assert props["data_kind"] == "predicted"
        assert props["risk_score"] is None or 0 <= props["risk_score"] <= 1
        assert props["risk_percentile"] is None or 0 <= props["risk_percentile"] <= 100
        assert props["risk_band"] in {"low", "moderate", "high", "extreme", "not_scored"}
        assert props["model_status"] in {
            "not_trained", "out_of_season", "missing_weather", "missing_terrain"
        }
        assert props["data_quality"] == "illustrative_rule_based"
        assert props["observed_at"] is not None
        assert isinstance(props["top_drivers"], list)
        assert isinstance(props["warnings"], list)
        assert math.isfinite(props["row"]) and math.isfinite(props["col"])


def test_unknown_patch_and_status():
    assert client.get("/api/v1/patches/NOPE/ignition-risk").status_code == 404
    status = client.get("/api/v1/layers/ignition-risk/status")
    assert status.status_code == 200
    assert status.json()["model_status"] == "not_trained"
    card = client.get("/api/v1/layers/ignition-risk/model-card")
    assert card.status_code == 200
    assert card.json()["status"] == "rule-based index, not trained"
    assert card.json()["meaning"] == (
        "Relative estimated chance of a new satellite-detected fire in a 500 m "
        "patch in the next 24 h; not a warning and not a calibrated probability."
    )


@pytest.mark.parametrize(
    "body,detail",
    [
        ({ "delta_temp_c": 11, "delta_wind_pct": 0, "delta_precip_pct": 0 }, "delta_temp_c"),
        ({ "delta_temp_c": 0, "delta_wind_pct": -51, "delta_precip_pct": 0 }, "delta_wind_pct"),
        ({ "delta_temp_c": 0, "delta_wind_pct": 0, "delta_precip_pct": 101 }, "delta_precip_pct"),
    ],
)
def test_scenario_rejects_out_of_range(body, detail):
    response = client.post("/api/v1/simulations/weather", json=body)
    assert response.status_code == 422
    assert detail in str(response.json()["detail"])


def test_scenario_contract():
    known_patch = scored_patch_id()
    response = client.post("/api/v1/simulations/weather", json={
        "delta_temp_c": 3,
        "delta_wind_pct": 20,
        "delta_precip_pct": -40,
        "patch_ids": [known_patch],
    })
    assert response.status_code == 200
    feature = response.json()["features"][0]["properties"]
    assert feature["data_kind"] == "scenario"
    assert feature["risk_score"] is not None
    assert feature["baseline_risk_score"] is not None
    assert feature["risk_change"] is not None
    assert feature["scenario"]["delta_temp_c"] == 3


def test_zero_delta_scenario_matches_baseline_exactly():
    known_patch = scored_patch_id()
    baseline = client.get(f"/api/v1/patches/{known_patch}/ignition-risk").json()
    scenario = client.post("/api/v1/simulations/weather", json={
        "patch_ids": [known_patch],
    }).json()["features"][0]["properties"]
    assert scenario["risk_score"] == baseline["risk_score"]
    assert scenario["baseline_risk_score"] == baseline["risk_score"]
    assert scenario["risk_change"] == 0


def test_temperature_scenario_holds_vapor_pressure_fixed():
    baseline = {
        "temperature_2m_max_c": 30.0,
        "relative_humidity_2m_min_pct": 20.0,
        "wind_speed_ms": 4.0,
        "precipitation_mm": 1.0,
    }
    updated = apply_weather_deltas(baseline, 5, 0, 0)
    original_vapor_pressure = (
        saturation_vapor_pressure_kpa(baseline["temperature_2m_max_c"])
        * baseline["relative_humidity_2m_min_pct"] / 100
    )
    updated_vapor_pressure = (
        saturation_vapor_pressure_kpa(updated["temperature_2m_max_c"])
        * updated["relative_humidity_2m_min_pct"] / 100
    )
    assert updated["relative_humidity_2m_min_pct"] < baseline["relative_humidity_2m_min_pct"]
    assert updated_vapor_pressure == pytest.approx(original_vapor_pressure)
    assert updated["vpd_kpa"] > vpd_from_temperature_humidity(
        baseline["temperature_2m_max_c"],
        baseline["relative_humidity_2m_min_pct"],
    )


def test_patch_endpoint_returns_rule_based_risk():
    known_patch = shared_grid.load_grid().sort_values("patch_id").iloc[0]["patch_id"]
    response = client.get(f"/api/v1/patches/{known_patch}/ignition-risk")
    assert response.status_code == 200
    props = response.json()
    assert props["patch_id"] == known_patch
    assert props["data_kind"] == "predicted"
    assert "warnings" in props


def test_out_of_season_returns_null_risk():
    response = client.get(
        "/api/v1/layers/ignition-risk",
        params={"valid_at": "2026-11-29T12:00:00Z"},
    )
    props = response.json()["features"][0]["properties"]
    assert props["risk_score"] is None
    assert props["model_status"] == "out_of_season"
    assert "out_of_season" in props["warnings"]


def test_missing_weather_returns_null_risk(monkeypatch):
    class MissingWeatherProvider:
        def default_valid_at(self):
            return "2026-08-15T12:00:00Z"

        def get_weather(self, lat, lon, valid_at):
            return None

    monkeypatch.setattr(ignition_risk, "WEATHER_PROVIDER", MissingWeatherProvider())
    patch_id = shared_grid.load_grid().sort_values("patch_id").iloc[0]["patch_id"]
    response = client.get(f"/api/v1/patches/{patch_id}/ignition-risk")
    assert response.status_code == 200
    props = response.json()
    assert props["risk_score"] is None
    assert props["model_status"] == "missing_weather"
    assert "missing_weather" in props["warnings"]


def test_weather_provider_errors_return_service_unavailable(monkeypatch):
    class UnavailableWeatherProvider:
        source = "Open-Meteo hourly forecast"

        def default_valid_at(self):
            return "2026-08-15T12:00:00Z"

        def get_weather(self, lat, lon, valid_at):
            raise weather.WeatherError("forecast service unavailable")

    monkeypatch.setattr(ignition_risk, "WEATHER_PROVIDER", UnavailableWeatherProvider())
    response = client.get("/api/v1/layers/ignition-risk")
    assert response.status_code == 503
    assert response.headers["retry-after"] == "60"
    assert response.json()["detail"] == "forecast service unavailable"


def test_missing_terrain_returns_null_risk(monkeypatch):
    table = ignition_risk._load_static_features().copy()
    patch_id = shared_grid.load_grid().sort_values("patch_id").iloc[0]["patch_id"]
    table.loc[table["patch_id"] == patch_id, "slope_deg"] = float("nan")
    monkeypatch.setattr(ignition_risk, "_load_static_features", lambda: table)
    response = client.get(f"/api/v1/patches/{patch_id}/ignition-risk")
    assert response.status_code == 200
    props = response.json()
    assert props["risk_score"] is None
    assert props["model_status"] == "missing_terrain"
    assert "missing_terrain" in props["warnings"]


def test_scenario_with_incomplete_weather_returns_null_risk(monkeypatch):
    class PartialWeatherProvider:
        def default_valid_at(self):
            return "2026-08-15T12:00:00Z"

        def get_weather(self, lat, lon, valid_at):
            return {"vpd_kpa": 2.0, "wind_speed_ms": 4.0}

    monkeypatch.setattr(ignition_risk, "WEATHER_PROVIDER", PartialWeatherProvider())
    patch_id = scored_patch_id()
    response = client.post("/api/v1/simulations/weather", json={
        "delta_temp_c": 1,
        "patch_ids": [patch_id],
    })
    assert response.status_code == 200
    props = response.json()["features"][0]["properties"]
    assert props["risk_score"] is None
    assert props["model_status"] == "missing_weather"


def test_openapi_documents_m3_response_schemas():
    schema = app.openapi()
    assert "/api/v1/layers/ignition-risk" in schema["paths"]
    assert "/api/v1/layers/ignition-risk/status" in schema["paths"]
    assert "/api/v1/layers/ignition-risk/model-card" in schema["paths"]
    assert "/api/v1/patches/{patch_id}/ignition-risk" in schema["paths"]
    assert "/api/v1/weather/forecast" in schema["paths"]
    assert "/api/v1/simulations/weather" in schema["paths"]

    forecast = schema["paths"]["/api/v1/weather/forecast"]["get"]
    scenario = schema["paths"]["/api/v1/simulations/weather"]["post"]
    assert "response" not in forecast["responses"]["200"] or forecast["responses"]["200"]["description"]
    assert scenario["responses"]["200"]["description"]


def test_static_script_fails_clearly_without_dem(tmp_path):
    with pytest.raises(FileNotFoundError, match="Elevation"):
        build_static(tmp_path / "missing.tif")


def test_patch_static_features_match_grid():
    table = pd.read_csv("data/processed/patch_static_features.csv")
    grid = gpd.read_file("data/grid.geojson")
    assert len(table) == 2061
    assert table["patch_id"].nunique() == 2061
    assert set(table["patch_id"]) == set(grid["patch_id"])
    assert table["slope_deg"].dropna().between(0, 90).all()
    assert table["aspect_deg"].dropna().between(0, 360).all()
    assert not table["elev_m"].isin([-9999, 32767]).any()
    assert not table["slope_deg"].isin([32767, 65535]).any()
    assert not table["aspect_deg"].isin([-1, -9999, 32767]).any()
    assert not table["fuel_model"].isin([-9999, 32767]).any()
