"""A* route search over weighted patch edges."""
from __future__ import annotations

import heapq
import math
from time import perf_counter


def astar(
    graph: dict,
    start_patch_id: str,
    end_patch_id: str,
    risk: dict[str, float],
    burned_fraction: dict[str, float] | None = None,
    blocked: set[str] | None = None,
    a: float = 12.0,
    b: float = 2.0,
    dijkstra: bool = False,
) -> dict:
    started_at = perf_counter()
    centroids = graph["centroids"]
    neighbors = graph["neighbors"]
    if start_patch_id not in centroids or end_patch_id not in centroids:
        raise ValueError("Unknown start or end patch_id")
    blocked = blocked or set()
    if start_patch_id in blocked or end_patch_id in blocked:
        raise ValueError("Start or end patch is blocked by an active fire")
    if any(not math.isfinite(float(value)) for value in (a, b)) or a < 0 or b < 0:
        raise ValueError("Risk and burned-fraction weights must be finite and non-negative")
    if b > 0 and burned_fraction is None:
        raise ValueError("Burned-fraction data is required when b is greater than zero")
    burned_fraction = burned_fraction or {}
    if risk.get(start_patch_id) is None or not math.isfinite(float(risk[start_patch_id])):
        raise ValueError(f"Risk score unavailable for patch_id: {start_patch_id}")

    def heuristic(patch_id: str) -> float:
        if dijkstra:
            return 0.0
        x1, y1 = centroids[patch_id]
        x2, y2 = centroids[end_patch_id]
        return math.hypot(x2 - x1, y2 - y1)

    frontier = [(heuristic(start_patch_id), 0.0, start_patch_id)]
    previous: dict[str, str] = {}
    best_cost = {start_patch_id: 0.0}
    nodes_expanded = 0

    while frontier:
        _, cost_so_far, current = heapq.heappop(frontier)
        if cost_so_far != best_cost.get(current):
            continue
        nodes_expanded += 1
        if current == end_patch_id:
            break
        for edge in neighbors[current]:
            neighbor = edge["patch_id"]
            if neighbor in blocked:
                continue
            risk_value = risk.get(neighbor)
            if risk_value is None or not math.isfinite(float(risk_value)):
                raise ValueError(f"Risk score unavailable for patch_id: {neighbor}")
            burned_value = 0.0
            if b > 0:
                burned_value = burned_fraction.get(neighbor)
                if burned_value is None or not math.isfinite(float(burned_value)):
                    raise ValueError(f"Burned fraction unavailable for patch_id: {neighbor}")
            step_cost = float(edge["distance_m"]) * (
                1.0 + a * float(risk_value) ** 2 + b * float(burned_value)
            )
            new_cost = cost_so_far + step_cost
            if new_cost < best_cost.get(neighbor, math.inf):
                best_cost[neighbor] = new_cost
                previous[neighbor] = current
                heapq.heappush(
                    frontier,
                    (new_cost + heuristic(neighbor), new_cost, neighbor),
                )

    if end_patch_id not in best_cost:
        raise ValueError("No route found without crossing an active-fire patch")

    path = [end_patch_id]
    while path[-1] != start_patch_id:
        path.append(previous[path[-1]])
    path.reverse()
    risks = [float(risk[patch_id]) for patch_id in path]
    distance_m = sum(
        next(edge["distance_m"] for edge in neighbors[left] if edge["patch_id"] == right)
        for left, right in zip(path, path[1:])
    )
    return {
        "patch_ids": path,
        "distance_m": distance_m,
        "mean_risk": sum(risks) / len(risks),
        "weighted_cost": best_cost[end_patch_id],
        "nodes_expanded": nodes_expanded,
        "runtime_ms": (perf_counter() - started_at) * 1000.0,
    }
