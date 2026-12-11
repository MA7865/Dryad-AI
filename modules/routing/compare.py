"""Compare shortest and risk-weighted routes on the patch graph."""
from __future__ import annotations

import math

from modules.routing.astar import astar


def compare_routes(
    graph: dict,
    start_patch_id: str,
    end_patch_id: str,
    risk: dict[str, float],
    blocked: set[str] | None = None,
    burned_fraction: dict[str, float] | None = None,
    a: float = 3.0,
    b: float = 2.0,
    include_search_stats: bool = False,
) -> dict:
    shortest = astar(
        graph, start_patch_id, end_patch_id, risk,
        burned_fraction=burned_fraction, blocked=blocked, a=0.0, b=0.0,
    )
    safest = astar(
        graph, start_patch_id, end_patch_id, risk,
        burned_fraction=burned_fraction, blocked=blocked, a=a, b=b,
    )
    unconstrained = astar(
        graph, start_patch_id, end_patch_id, risk,
        burned_fraction=burned_fraction, blocked=set(), a=0.0, b=0.0,
    ) if blocked else shortest

    extra_distance_pct = (
        (safest["distance_m"] - shortest["distance_m"]) / shortest["distance_m"] * 100.0
        if shortest["distance_m"]
        else 0.0
    )
    risk_reduction_pct = (
        (shortest["mean_risk"] - safest["mean_risk"]) / shortest["mean_risk"] * 100.0
        if shortest["mean_risk"] > 0
        else 0.0
    )
    result = {
        "shortest": shortest,
        "safest": safest,
        "extra_distance_pct": extra_distance_pct,
        "risk_reduction_pct": risk_reduction_pct,
        "active_fire_detour": (
            unconstrained["distance_m"] + 0.01 < shortest["distance_m"]
        ),
    }
    if include_search_stats:
        dijkstra = astar(
            graph, start_patch_id, end_patch_id, risk,
            burned_fraction=burned_fraction, blocked=blocked,
            a=a, b=b, dijkstra=True,
        )
        result["search_comparison"] = {
            "astar_nodes_expanded": safest["nodes_expanded"],
            "dijkstra_nodes_expanded": dijkstra["nodes_expanded"],
            "same_cost": math.isclose(safest["weighted_cost"], dijkstra["weighted_cost"], rel_tol=1e-12, abs_tol=1e-9),
        }
    return result
