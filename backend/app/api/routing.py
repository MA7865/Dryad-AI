import math
from functools import lru_cache

import geopandas as gpd
from fastapi import APIRouter, HTTPException, Query
import numpy as np
from pydantic import BaseModel, Field
from shapely.geometry import LineString

from backend.app.schemas.ignition_risk import ScenarioInput
from modules.fire_monitoring import FirmsError, get_active_fires
from modules.fire_monitoring.active_fire import load_grid
from modules.ignition_risk import interface as ignition_interface
from modules.routing.compare import compare_routes
from modules.routing.graph import load_graph, patch_at_point

router = APIRouter(prefix="/api/v1/routing", tags=["routing"])


class RoutingRequest(BaseModel):
    start_patch_id: str = Field(min_length=1)
    end_patch_id: str = Field(min_length=1)
    scenario: ScenarioInput = Field(default_factory=ScenarioInput)
    simulated_fires: list[str] = Field(default_factory=list)
    include_search_stats: bool = False


@lru_cache(maxsize=1)
def _baseline_risk_range() -> tuple[float, float]:
    baseline = ignition_interface.run_scenario(0.0, 0.0, 0.0, None)
    scores = np.asarray([
        feature["properties"]["risk_score"]
        for feature in baseline["features"]
        if feature["properties"].get("risk_score") is not None
        and math.isfinite(float(feature["properties"]["risk_score"]))
    ], dtype=float)
    if scores.size == 0:
        raise HTTPException(status_code=503, detail="Baseline ignition-risk scores are unavailable")
    p5, p95 = np.percentile(scores, [5, 95])
    if p95 <= p5:
        raise HTTPException(status_code=503, detail="Baseline ignition-risk reference range is invalid")
    return float(p5), float(p95)


def _validate_scenario(scenario: ScenarioInput) -> None:
    values = (scenario.delta_temp_c, scenario.delta_wind_pct, scenario.delta_precip_pct)
    if not all(math.isfinite(value) for value in values):
        raise HTTPException(status_code=422, detail="scenario values must be finite numbers")
    if not -10 <= scenario.delta_temp_c <= 10:
        raise HTTPException(status_code=422, detail="delta_temp_c must be between -10 and 10")
    if not -50 <= scenario.delta_wind_pct <= 100:
        raise HTTPException(status_code=422, detail="delta_wind_pct must be between -50 and 100")
    if not -100 <= scenario.delta_precip_pct <= 100:
        raise HTTPException(status_code=422, detail="delta_precip_pct must be between -100 and 100")


def _route_feature(route: dict, route_type: str, grid: gpd.GeoDataFrame) -> dict:
    geometries = grid.set_index("patch_id").geometry
    coords = []
    for patch_id in route["patch_ids"]:
        center = geometries[patch_id].centroid
        coords.append([float(center.x), float(center.y)])
    if len(coords) == 1:
        coords.append(coords[0])
    return {
        "type": "Feature",
        "geometry": LineString(coords).__geo_interface__,
        "properties": {
            "route_type": route_type,
            "distance_m": route["distance_m"],
            "mean_risk": route["mean_risk"],
            "total_risk": route.get("total_risk", route["mean_risk"] * len(route["patch_ids"])),
            "patch_ids": route["patch_ids"],
        },
    }


@router.get("/patch", summary="Find the patch under a coordinate")
def routing_patch(
    lat: float = Query(..., ge=-90, le=90),
    lon: float = Query(..., ge=-180, le=180),
) -> dict:
    result = patch_at_point(lat, lon)
    if result is None:
        raise HTTPException(status_code=404, detail="No patch found at this coordinate")
    return result


@router.post("/route", summary="Compare shortest and risk-aware routes")
def route(body: RoutingRequest) -> dict:
    _validate_scenario(body.scenario)
    graph = load_graph()
    if body.start_patch_id not in graph["centroids"] or body.end_patch_id not in graph["centroids"]:
        raise HTTPException(status_code=404, detail="Unknown start or end patch_id")

    try:
        scenario_layer = ignition_interface.run_scenario(
            body.scenario.delta_temp_c,
            body.scenario.delta_wind_pct,
            body.scenario.delta_precip_pct,
            body.scenario.valid_at,
        )
        risk_by_id = {
            feature["properties"]["patch_id"]: feature["properties"]["risk_score"]
            for feature in scenario_layer["features"]
        }
        missing_risk = [patch_id for patch_id in graph["centroids"] if risk_by_id.get(patch_id) is None]
        if missing_risk:
            raise HTTPException(
                status_code=503,
                detail=f"Ignition-risk scores unavailable for {len(missing_risk)} patches",
            )
        active = get_active_fires()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except FirmsError as exc:
        raise HTTPException(status_code=502, detail="NASA FIRMS active-fire data is unavailable") from exc

    fire_patches = {
        feature["properties"]["patch_id"]
        for feature in active.get("features", [])
        if feature.get("properties", {}).get("patch_id")
    }
    unknown_fires = set(body.simulated_fires) - set(graph["centroids"])
    if unknown_fires:
        raise HTTPException(status_code=422, detail=f"Unknown simulated fire patch_id: {min(unknown_fires)}")
    fire_patches.update(body.simulated_fires)
    blocked = set(fire_patches)
    for patch_id in fire_patches:
        blocked.update(edge["patch_id"] for edge in graph["neighbors"].get(patch_id, []))

    p5, p95 = _baseline_risk_range()
    normalized_risk = {
        patch_id: min(1.5, max(0.0, (float(score) - p5) / (p95 - p5)))
        for patch_id, score in risk_by_id.items()
    }
    try:
        comparison = compare_routes(
            graph,
            body.start_patch_id,
            body.end_patch_id,
            normalized_risk,
            blocked=blocked,
            a=12.0,
            b=0.0,
            include_search_stats=body.include_search_stats,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    for route_name in ("shortest", "safest"):
        route = comparison[route_name]
        route["total_risk"] = sum(float(risk_by_id[patch_id]) for patch_id in route["patch_ids"])
        route["mean_risk"] = route["total_risk"] / len(route["patch_ids"])
    shortest_mean = comparison["shortest"]["mean_risk"]
    safest_mean = comparison["safest"]["mean_risk"]
    comparison["risk_reduction_pct"] = (
        (shortest_mean - safest_mean) / shortest_mean * 100.0 if shortest_mean > 0 else 0.0
    )

    grid = load_grid()
    return {
        "type": "FeatureCollection",
        "routes": {
            "shortest": _route_feature(comparison["shortest"], "shortest", grid),
            "safest": _route_feature(comparison["safest"], "safest", grid),
        },
        "comparison": {
            "extra_distance_pct": round(comparison["extra_distance_pct"], 2),
            "risk_reduction_pct": round(comparison["risk_reduction_pct"], 2),
            "shortest_mean_risk": round(comparison["shortest"]["mean_risk"], 4),
            "safest_mean_risk": round(comparison["safest"]["mean_risk"], 4),
            "shortest_distance_m": round(comparison["shortest"]["distance_m"], 1),
            "safest_distance_m": round(comparison["safest"]["distance_m"], 1),
            "active_fire_detour": comparison["active_fire_detour"],
            "search_comparison": comparison.get("search_comparison"),
        },
        "notes": [
            "M4 burned-fraction data is not used (b=0); active and simulated fire patches and their 8 neighbours are blocked.",
            "M3 risk is an uncalibrated rule-based index, not a probability.",
        ],
    }
