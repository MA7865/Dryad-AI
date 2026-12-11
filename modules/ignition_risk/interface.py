"""M3 rule-based ignition-risk API interface."""
from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
import math
from pathlib import Path

import numpy as np
import pandas as pd

from modules.ignition_risk.features import (
    RULE_CONFIG,
    fuel_group_for_model,
    risk_band,
    score_features,
)
from modules.ignition_risk.scenario import apply_weather_deltas
from modules.ignition_risk.weather_provider import WeatherProvider, create_weather_provider
from modules.shared import weather as weather_client
from modules.shared.grid import load_grid, reload_data as reload_grid

ROOT = Path(__file__).resolve().parents[2]
SHAVER_STATIC_PATH = ROOT / "data" / "processed" / "patch_static_features.csv"
MODEL_NOTE = (
    "Relative estimated chance of a new satellite-detected fire in a 500 m "
    "patch in the next 24 h; not a warning and not a calibrated probability."
)
MODEL_CARD = {
    "model_name": "M3 ignition-risk rule-based index",
    "status": "rule-based index, not trained",
    "meaning": MODEL_NOTE,
    "score_range": [0.0, 1.0],
    "risk_bands": {
        "low": "0.00-0.24",
        "moderate": "0.25-0.49",
        "high": "0.50-0.74",
        "extreme": "0.75-1.00",
    },
    "known_limitations": [
        "The score is an uncalibrated heuristic, not a probability or warning.",
        "Fixture mode uses illustrative August weather; forecast mode uses Open-Meteo hourly forecasts.",
        "The rule weights and normalization ranges are provisional and have not been trained or validated.",
        "Fuel group and burnable fraction fall back to a binary proxy when only the Shaver static table is available.",
        "Foothill warnings use a provisional 600 m elevation floor until training data establishes its observed range.",
        "Satellite-detected fire labels can include prescribed burns and omit small or obscured fires.",
    ],
    "rule_config": RULE_CONFIG,
}

WEATHER_PROVIDER: WeatherProvider = create_weather_provider()


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _has_finite_weather_values(weather: dict, fields: tuple[str, ...]) -> bool:
    try:
        return all(
            weather.get(field) is not None
            and math.isfinite(float(weather[field]))
            for field in fields
        )
    except (TypeError, ValueError, OverflowError):
        return False


def _valid_at(value: str | datetime | None) -> str:
    if value is None:
        return WEATHER_PROVIDER.default_valid_at()
    if isinstance(value, datetime):
        parsed = value
    else:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@lru_cache(maxsize=1)
def _load_static_features() -> pd.DataFrame:
    source = SHAVER_STATIC_PATH
    if not source.exists():
        raise FileNotFoundError(f"M3 static features not found: {source}")
    table = pd.read_csv(source)
    required = {"patch_id", "elev_m", "slope_deg", "fuel_model"}
    missing = required - set(table.columns)
    if missing:
        raise ValueError(f"M3 static feature table missing columns: {sorted(missing)}")
    if table["patch_id"].duplicated().any():
        raise ValueError(f"M3 static feature table has duplicate patch IDs: {source}")
    if "fuel_group" not in table.columns:
        table["fuel_group"] = table["fuel_model"].map(fuel_group_for_model)
    if "burnable_frac" not in table.columns:
        table["burnable_frac"] = table["fuel_group"].map(
            lambda group: 0.0 if group == "urban_or_nonburnable" else 1.0 if pd.notna(group) else np.nan
        )
    return table


def _patch_table() -> pd.DataFrame:
    grid = load_grid().copy()
    static = _load_static_features()
    columns = [
        column for column in (
            "patch_id", "elev_m", "slope_deg", "fuel_model",
            "fuel_group", "burnable_frac", "outside_raster",
        )
        if column in static.columns
    ]
    return grid.merge(
        static[columns],
        on="patch_id",
        how="left",
        validate="one_to_one",
    ).sort_values("patch_id").reset_index(drop=True)


def _terrain_for_patch(patch: pd.Series) -> dict:
    return {
        "elev_m": patch.get("elev_m"),
        "slope_deg": patch.get("slope_deg"),
        "fuel_model": patch.get("fuel_model"),
        "fuel_group": patch.get("fuel_group"),
        "burnable_frac": patch.get("burnable_frac"),
    }


def _build_layer(
    valid_at: str | datetime | None,
    *,
    data_kind: str = "predicted",
    deltas: tuple[float, float, float] = (0.0, 0.0, 0.0),
    patch_ids: list[str] | None = None,
) -> dict:
    valid = _valid_at(valid_at)
    parsed = datetime.fromisoformat(valid.replace("Z", "+00:00"))
    in_season = parsed.month in RULE_CONFIG["season_factor_by_month"]
    table = _patch_table()
    feature_rows = []
    scores: list[float | None] = []
    weather_used_at = None

    for _, patch in table.iterrows():
        terrain = _terrain_for_patch(patch)
        warnings = []
        elevation = terrain["elev_m"]
        if pd.notna(elevation) and float(elevation) < RULE_CONFIG["training_elevation_min_m"]:
            warnings.append("outside_training_range")

        weather = None
        if in_season:
            weather = WEATHER_PROVIDER.get_weather(
                float(patch["center_lat"]),
                float(patch["center_lon"]),
                valid,
            )
        if weather is not None:
            weather_used_at = weather.get("weather_used_at", weather_used_at)
            if deltas != (0.0, 0.0, 0.0):
                scenario_fields = (
                    "temperature_2m_max_c",
                    "relative_humidity_2m_min_pct",
                    "wind_speed_ms",
                    "precipitation_mm",
                )
                if not _has_finite_weather_values(weather, scenario_fields):
                    weather = None
                else:
                    weather = apply_weather_deltas(weather, *deltas)
            if weather is not None and not _has_finite_weather_values(
                weather, ("vpd_kpa", "wind_speed_ms")
            ):
                weather = None

        if not in_season:
            model_status = "out_of_season"
            score, drivers = None, []
            warnings.append("out_of_season")
        elif weather is None:
            model_status = "missing_weather"
            score, drivers = None, []
            warnings.append("missing_weather")
        elif (
            pd.isna(terrain["elev_m"])
            or pd.isna(terrain["slope_deg"])
            or pd.isna(terrain["fuel_group"])
            or pd.isna(terrain["burnable_frac"])
            or bool(patch.get("outside_raster", False))
        ):
            model_status = "missing_terrain"
            score, drivers = None, []
            warnings.append("missing_terrain")
        else:
            model_status = "not_trained"
            score, drivers = score_features({
                **terrain,
                "vpd_kpa": weather["vpd_kpa"],
                "wind_speed_ms": weather["wind_speed_ms"],
            }, parsed.month)
            if score is None:
                model_status = "missing_terrain"
                warnings.append("missing_terrain")

        scores.append(score)
        feature_rows.append({
            "type": "Feature",
            "geometry": patch["geometry"].__geo_interface__,
            "properties": {
                "feature_id": f"ignition_risk:{patch['patch_id']}",
                "patch_id": str(patch["patch_id"]),
                "row": int(patch["row"]),
                "col": int(patch["col"]),
                "center_lon": round(float(patch["center_lon"]), 6),
                "center_lat": round(float(patch["center_lat"]), 6),
                "layer_type": "ignition_risk",
                "valid_at": valid,
                "window_hours": 24,
                "observed_at": weather.get("weather_used_at") if weather else None,
                "generated_at": _utc_now(),
                "risk_score": score,
                "risk_percentile": None,
                "risk_band": risk_band(score),
                "top_drivers": drivers,
                "model_status": model_status,
                "model_note": MODEL_NOTE,
                "model_version": RULE_CONFIG["model_version"],
                "source": (weather.get("source") or "weather provider")
                if weather
                else "no in-season weather",
                "data_kind": data_kind,
                "data_quality": "illustrative_rule_based",
                "warnings": warnings,
                "vpd_kpa": weather.get("vpd_kpa") if weather else None,
                "wind_speed_ms": weather.get("wind_speed_ms") if weather else None,
            },
        })

    valid_scores = [(index, score) for index, score in enumerate(scores) if score is not None]
    if valid_scores:
        rank = pd.Series(
            [score for _, score in valid_scores],
            index=[index for index, _ in valid_scores],
        ).rank(method="average", pct=True) * 100.0
        for index, percentile in rank.items():
            feature_rows[index]["properties"]["risk_percentile"] = round(float(percentile), 2)

    if patch_ids is not None:
        requested = set(patch_ids)
        feature_rows = [
            feature for feature in feature_rows
            if feature["properties"]["patch_id"] in requested
        ]
    return {"type": "FeatureCollection", "features": feature_rows}


def get_risk_layer(valid_at: str | datetime | None = None) -> dict:
    return _build_layer(valid_at)


def get_patch_risk(patch_id: str, valid_at: str | datetime | None = None) -> dict | None:
    layer = _build_layer(valid_at)
    for feature in layer["features"]:
        if feature["properties"]["patch_id"] == patch_id:
            return feature["properties"]
    return None


def run_scenario(
    delta_temp_c: float,
    delta_wind_pct: float,
    delta_precip_pct: float,
    valid_at: str | datetime | None = None,
    patch_ids: list[str] | None = None,
) -> dict:
    baseline = _build_layer(valid_at)
    scenario = _build_layer(
        valid_at,
        data_kind="scenario",
        deltas=(delta_temp_c, delta_wind_pct, delta_precip_pct),
    )
    baseline_by_id = {
        feature["properties"]["patch_id"]: feature["properties"]
        for feature in baseline["features"]
    }
    for feature in scenario["features"]:
        props = feature["properties"]
        baseline_score = baseline_by_id[props["patch_id"]]["risk_score"]
        props["baseline_risk_score"] = baseline_score
        props["risk_change"] = (
            round(props["risk_score"] - baseline_score, 6)
            if props["risk_score"] is not None and baseline_score is not None
            else None
        )
        props["scenario"] = {
            "delta_temp_c": delta_temp_c,
            "delta_wind_pct": delta_wind_pct,
            "delta_precip_pct": delta_precip_pct,
        }
    if patch_ids is not None:
        requested = set(patch_ids)
        scenario["features"] = [
            feature for feature in scenario["features"]
            if feature["properties"]["patch_id"] in requested
        ]
    return scenario


def get_status() -> dict:
    valid = _valid_at(None)
    return {
        "valid_at": valid,
        "weather_used_at": WEATHER_PROVIDER.default_valid_at(),
        "generated_at": _utc_now(),
        "model_version": RULE_CONFIG["model_version"],
        "model_status": "not_trained",
        "error": None,
        "data_source": WEATHER_PROVIDER.source,
        "status": "rule-based index, not trained",
    }


def get_forecast(hours: int) -> dict:
    rows = weather_client.get_forecast([(37.08, -119.38)], hours)
    return {
        "data_kind": "forecast",
        "source": "Open-Meteo",
        "generated_at": _utc_now(),
        "timezone": "UTC",
        "hourly": rows,
    }


def get_model_card() -> dict:
    return MODEL_CARD


def reload_data() -> None:
    _load_static_features.cache_clear()
    reload_grid()
