"""Offline and replaceable weather input provider for M3."""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Protocol

from modules.ignition_risk.features import vpd_from_temperature_humidity

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FIXTURE = ROOT / "data" / "fixtures" / "ignition_risk_baseline.json"


class WeatherProvider(Protocol):
    def default_valid_at(self) -> str: ...

    def get_weather(self, latitude: float, longitude: float, valid_at: str) -> dict | None: ...


class FixtureWeatherProvider:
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


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius_km = 6371.0088
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = phi2 - phi1
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * radius_km * math.asin(math.sqrt(a))
