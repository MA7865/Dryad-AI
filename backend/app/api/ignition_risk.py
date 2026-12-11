from fastapi import APIRouter, HTTPException
import math

from backend.app.schemas.ignition_risk import (
    RiskFeatureCollection,
    RiskFeatureProperties,
    RiskStatus,
    ScenarioInput,
)
from modules.ignition_risk import interface
from modules.shared.weather import WeatherError

router = APIRouter(prefix="/api/v1", tags=["ignition-risk"])


def _validate_scenario(body: ScenarioInput) -> None:
    values = (body.delta_temp_c, body.delta_wind_pct, body.delta_precip_pct)
    if not all(math.isfinite(value) for value in values):
        raise HTTPException(status_code=422, detail="scenario values must be finite numbers")
    if not -10 <= body.delta_temp_c <= 10:
        raise HTTPException(status_code=422, detail="delta_temp_c must be between -10 and 10")
    if not -50 <= body.delta_wind_pct <= 100:
        raise HTTPException(status_code=422, detail="delta_wind_pct must be between -50 and 100")
    if not -100 <= body.delta_precip_pct <= 100:
        raise HTTPException(status_code=422, detail="delta_precip_pct must be between -100 and 100")


@router.get(
    "/layers/ignition-risk",
    response_model=RiskFeatureCollection,
    summary="Get the M3 rule-based ignition-risk layer",
)
def ignition_risk_layer(valid_at: str | None = None) -> dict:
    try:
        return interface.get_risk_layer(valid_at)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except WeatherError as exc:
        raise HTTPException(status_code=503, detail=str(exc), headers={"Retry-After": "60"}) from exc


@router.get(
    "/layers/ignition-risk/status",
    response_model=RiskStatus,
    summary="Get M3 ignition-risk status",
)
def ignition_risk_status() -> dict:
    return interface.get_status()


@router.get(
    "/layers/ignition-risk/model-card",
    summary="Get M3 rule-based ignition-risk model card",
)
def ignition_risk_model_card() -> dict:
    return interface.get_model_card()


@router.get(
    "/patches/{patch_id}/ignition-risk",
    response_model=RiskFeatureProperties,
    summary="Get one patch's M3 ignition-risk score",
)
def ignition_risk_patch(patch_id: str, valid_at: str | None = None) -> dict:
    try:
        result = interface.get_patch_risk(patch_id, valid_at)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except WeatherError as exc:
        raise HTTPException(status_code=503, detail=str(exc), headers={"Retry-After": "60"}) from exc
    if result is None:
        raise HTTPException(status_code=404, detail=f"Unknown patch_id: {patch_id}")
    return result


@router.post(
    "/simulations/weather",
    response_model=RiskFeatureCollection,
    summary="Run a weather what-if scenario",
)
def weather_scenario(body: ScenarioInput) -> dict:
    _validate_scenario(body)
    try:
        return interface.run_scenario(
            body.delta_temp_c,
            body.delta_wind_pct,
            body.delta_precip_pct,
            body.valid_at,
            body.patch_ids,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except WeatherError as exc:
        raise HTTPException(status_code=503, detail=str(exc), headers={"Retry-After": "60"}) from exc
