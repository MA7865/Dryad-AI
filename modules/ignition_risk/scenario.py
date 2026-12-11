"""Weather scenario transformations for the M3 rule-based index."""
from __future__ import annotations

from modules.ignition_risk.features import (
    saturation_vapor_pressure_kpa,
    vpd_from_temperature_humidity,
)


def apply_weather_deltas(
    baseline: dict,
    delta_temp_c: float,
    delta_wind_pct: float,
    delta_precip_pct: float,
) -> dict:
    if delta_temp_c == 0 and delta_wind_pct == 0 and delta_precip_pct == 0:
        return dict(baseline)

    updated = dict(baseline)
    temperature = float(baseline["temperature_2m_max_c"])
    humidity = float(baseline["relative_humidity_2m_min_pct"])
    vapor_pressure = saturation_vapor_pressure_kpa(temperature) * humidity / 100.0
    new_temperature = temperature + delta_temp_c
    new_saturation = saturation_vapor_pressure_kpa(new_temperature)
    new_humidity = min(100.0, max(0.0, 100.0 * vapor_pressure / new_saturation))

    updated["temperature_2m_max_c"] = new_temperature
    updated["relative_humidity_2m_min_pct"] = new_humidity
    updated["vpd_kpa"] = vpd_from_temperature_humidity(new_temperature, new_humidity)
    updated["wind_speed_ms"] = max(
        0.0,
        float(baseline["wind_speed_ms"]) * (1.0 + delta_wind_pct / 100.0),
    )
    updated["precipitation_mm"] = max(
        0.0,
        float(baseline["precipitation_mm"]) * (1.0 + delta_precip_pct / 100.0),
    )
    return updated
