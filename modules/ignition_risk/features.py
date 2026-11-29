"""Transparent rule-based M3 score features; this is not a trained model."""
from __future__ import annotations

import math
from typing import Any


RULE_CONFIG: dict[str, Any] = {
    "weights": {
        "vpd_kpa": 0.35,
        "wind_speed_ms": 0.20,
        "fuel_group": 0.15,
        "burnable_frac": 0.20,
        "slope_deg": 0.10,
    },
    "normalization_max": {
        "vpd_kpa": 5.0,
        "wind_speed_ms": 20.0,
        "slope_deg": 45.0,
    },
    "fuel_group_score": {
        "grass": 0.90,
        "grass_shrub": 0.88,
        "shrub": 0.84,
        "timber_understory": 0.76,
        "timber_litter": 0.68,
        "slash": 0.70,
        "urban_or_nonburnable": 0.0,
    },
    "season_factor_by_month": {
        5: 0.75,
        6: 0.90,
        7: 1.0,
        8: 1.0,
        9: 0.85,
    },
    "training_elevation_min_m": 600.0,
    "risk_band_thresholds": (0.25, 0.50, 0.75),
    "model_version": "m3-rule-based-v1",
}

FUEL_GROUP_RANGES = (
    (91, 99, "slash"),
    (101, 109, "grass"),
    (121, 124, "grass_shrub"),
    (141, 149, "shrub"),
    (161, 165, "timber_understory"),
    (181, 189, "timber_litter"),
    (201, 204, "urban_or_nonburnable"),
)


def fuel_group_for_model(fuel_model: float | int | None) -> str | None:
    if fuel_model is None:
        return None
    try:
        code = int(fuel_model)
    except (TypeError, ValueError, OverflowError):
        return None
    for lower, upper, group in FUEL_GROUP_RANGES:
        if lower <= code <= upper:
            return group
    return None


def saturation_vapor_pressure_kpa(temp_c: float) -> float:
    return 0.6108 * math.exp((17.27 * temp_c) / (temp_c + 237.3))


def vpd_from_temperature_humidity(temp_c: float, rh_pct: float) -> float:
    return saturation_vapor_pressure_kpa(temp_c) * (1.0 - min(100.0, max(0.0, rh_pct)) / 100.0)


def risk_band(score: float | None) -> str:
    if score is None:
        return "not_scored"
    low, moderate, high = RULE_CONFIG["risk_band_thresholds"]
    if score < low:
        return "low"
    if score < moderate:
        return "moderate"
    if score < high:
        return "high"
    return "extreme"


def score_features(features: dict, month: int) -> tuple[float | None, list[str]]:
    """Return weighted, season-adjusted rule score and its top three drivers."""
    weights = RULE_CONFIG["weights"]
    numeric_features = ("vpd_kpa", "wind_speed_ms", "burnable_frac", "slope_deg")
    if any(features.get(name) is None for name in (*numeric_features, "fuel_group")):
        return None, []

    try:
        values = {name: float(features[name]) for name in numeric_features}
    except (TypeError, ValueError, OverflowError):
        return None, []
    if not all(math.isfinite(value) for value in values.values()):
        return None, []
    group = str(features["fuel_group"])
    if group not in RULE_CONFIG["fuel_group_score"]:
        return None, []

    normalized = {
        "vpd_kpa": min(1.0, max(0.0, values["vpd_kpa"] / RULE_CONFIG["normalization_max"]["vpd_kpa"])),
        "wind_speed_ms": min(1.0, max(0.0, values["wind_speed_ms"] / RULE_CONFIG["normalization_max"]["wind_speed_ms"])),
        "fuel_group": RULE_CONFIG["fuel_group_score"][group],
        "burnable_frac": min(1.0, max(0.0, values["burnable_frac"])),
        "slope_deg": min(1.0, max(0.0, values["slope_deg"] / RULE_CONFIG["normalization_max"]["slope_deg"])),
    }
    season_factor = RULE_CONFIG["season_factor_by_month"].get(month)
    if season_factor is None:
        return None, []
    contributions = {
        name: weights[name] * normalized[name] * season_factor
        for name in weights
    }
    score = min(1.0, max(0.0, sum(contributions.values())))
    drivers = sorted(contributions, key=contributions.get, reverse=True)[:3]
    return round(score, 6), drivers
