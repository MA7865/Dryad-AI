"""Offline and replaceable weather input provider for M3."""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
from threading import Lock
from time import monotonic
from datetime import datetime, timedelta, timezone
from typing import Protocol

from modules.ignition_risk.features import vpd_from_temperature_humidity
from modules.shared import weather as weather_client

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FIXTURE = ROOT / "data" / "fixtures" / "ignition_risk_baseline.json"


class WeatherProvider(Protocol):
    source: str

    def default_valid_at(self) -> str: ...

    def get_weather(self, latitude: float, longitude: float, valid_at: str) -> dict | None: ...


class FixtureWeatherProvider:
    source = "illustrative offline August baseline fixture"

    def __init__(self, path: Path = DEFAULT_FIXTURE):
        if not path.exists():
            raise FileNotFoundError(f"Baseline weather fixture not found: {path}")
        self.payload = json.loads(path.read_text(encoding="utf-8"))
        points = self.payload.get("points")
        if not points:
            raise ValueError(f"Baseline weather fixture has no points: {path}")
        self.points = points

    def default_valid_at(self) -> str:
        return str(self.payload["valid_at"])

    def get_weather(self, latitude: float, longitude: float, valid_at: str) -> dict | None:
        point = min(
            self.points,
            key=lambda row: _haversine_km(
                latitude, longitude, float(row["latitude"]), float(row["longitude"])
            ),
        )
        result = dict(point)
        result["vpd_kpa"] = vpd_from_temperature_humidity(
            float(result["temperature_2m_max_c"]),
            float(result["relative_humidity_2m_min_pct"]),
        )
        result["valid_at"] = valid_at
        result["weather_used_at"] = self.payload.get("weather_used_at", self.payload["valid_at"])
        result["source"] = self.payload.get("source", "offline fixture")
        return result


class OpenMeteoWeatherProvider:
    """Use cached Open-Meteo forecasts at the fixture's coarse Shaver-area points."""

    source = "Open-Meteo hourly forecast"
    FORECAST_HOURS = 48
    CACHE_SECONDS = 1800

    def __init__(self, path: Path = DEFAULT_FIXTURE):
        fixture = FixtureWeatherProvider(path)
        self.points = [
            (float(point["latitude"]), float(point["longitude"]))
            for point in fixture.points
        ]
        self._lock = Lock()
        self._expires_at = 0.0
        self._rows_by_point: list[list[tuple[datetime, dict]]] = [
            [] for _ in self.points
        ]

    def default_valid_at(self) -> str:
        return datetime.now(timezone.utc).replace(
            minute=0, second=0, microsecond=0
        ).strftime("%Y-%m-%dT%H:%M:%SZ")

    def _forecast_rows(self) -> list[list[tuple[datetime, dict]]]:
        if monotonic() < self._expires_at:
            return self._rows_by_point
        with self._lock:
            if monotonic() < self._expires_at:
                return self._rows_by_point

            rows = weather_client.get_forecast(self.points, self.FORECAST_HOURS)
            grouped: list[list[tuple[datetime, dict]]] = [
                [] for _ in self.points
            ]
            for row in rows:
                try:
                    point_index = min(
                        range(len(self.points)),
                        key=lambda index: _haversine_km(
                            float(row["lat"]),
                            float(row["lon"]),
                            self.points[index][0],
                            self.points[index][1],
                        ),
                    )
                    timestamp = datetime.fromisoformat(
                        str(row["time"]).replace("Z", "+00:00")
                    )
                except (KeyError, TypeError, ValueError) as exc:
                    raise weather_client.WeatherError(
                        "Open-Meteo returned a malformed hourly forecast"
                    ) from exc
                if timestamp.tzinfo is None:
                    timestamp = timestamp.replace(tzinfo=timezone.utc)
                grouped[point_index].append((timestamp.astimezone(timezone.utc), row))

            self._rows_by_point = grouped
            self._expires_at = monotonic() + self.CACHE_SECONDS
            return self._rows_by_point

    def get_weather(self, latitude: float, longitude: float, valid_at: str) -> dict | None:
        point_index = min(
            range(len(self.points)),
            key=lambda index: _haversine_km(
                latitude, longitude, self.points[index][0], self.points[index][1]
            ),
        )
        try:
            start = datetime.fromisoformat(valid_at.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"Invalid forecast valid_at: {valid_at}") from exc
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        start = start.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
        end = start + timedelta(hours=24)
        rows = [
            row for timestamp, row in self._forecast_rows()[point_index]
            if start <= timestamp < end
        ]
        complete = [
            row for row in rows
            if all(row.get(field) is not None for field in (
                "temp_c", "rh_pct", "wind_speed_ms", "precip_mm"
            ))
        ]
        if len(complete) != 24:
            raise weather_client.WeatherError(
                f"Open-Meteo supplied {len(complete)} complete forecast hours; 24 are required."
            )

        temperature = max(float(row["temp_c"]) for row in complete)
        humidity = min(float(row["rh_pct"]) for row in complete)
        return {
            "temperature_2m_max_c": temperature,
            "relative_humidity_2m_min_pct": humidity,
            "wind_speed_ms": max(float(row["wind_speed_ms"]) for row in complete),
            "precipitation_mm": sum(float(row["precip_mm"]) for row in complete),
            "vpd_kpa": vpd_from_temperature_humidity(temperature, humidity),
            "valid_at": valid_at,
            "weather_used_at": None,
            "source": self.source,
        }


def create_weather_provider(source: str | None = None) -> WeatherProvider:
    selected = (source or os.environ.get("M3_WEATHER_SOURCE", "fixture")).strip().lower()
    if selected == "fixture":
        return FixtureWeatherProvider()
    if selected == "forecast":
        return OpenMeteoWeatherProvider()
    raise ValueError("M3_WEATHER_SOURCE must be 'fixture' or 'forecast'")


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius_km = 6371.0088
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = phi2 - phi1
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * radius_km * math.asin(math.sqrt(a))
