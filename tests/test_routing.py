from modules.routing.astar import astar
from modules.routing.compare import compare_routes


def make_graph():
    return {
        "centroids": {
            "start": [0.0, 0.0],
            "north": [1.0, 1.0],
            "south": [1.0, -1.0],
            "end": [2.0, 0.0],
        },
        "neighbors": {
            "start": [
                {"patch_id": "north", "distance_m": 1.414},
                {"patch_id": "south", "distance_m": 1.414},
            ],
            "north": [
                {"patch_id": "start", "distance_m": 1.414},
                {"patch_id": "end", "distance_m": 1.414},
            ],
            "south": [
                {"patch_id": "start", "distance_m": 1.414},
                {"patch_id": "end", "distance_m": 1.414},
            ],
            "end": [
                {"patch_id": "north", "distance_m": 1.414},
                {"patch_id": "south", "distance_m": 1.414},
            ],
        },
    }


def test_zero_weights_match_shortest_path():
    graph = make_graph()
    risk = {patch_id: 0.5 for patch_id in graph["centroids"]}
    shortest = astar(graph, "start", "end", risk, a=0, b=0)
    comparison = compare_routes(graph, "start", "end", risk, a=3, b=0)
    assert shortest["distance_m"] == comparison["shortest"]["distance_m"]
    assert astar(graph, "start", "end", risk, a=0, b=0)["patch_ids"] == shortest["patch_ids"]


def test_blocked_patch_is_avoided():
    graph = make_graph()
    result = astar(
        graph,
        "start",
        "end",
        {patch_id: 0.5 for patch_id in graph["centroids"]},
        blocked={"north"},
        a=0,
        b=0,
    )
    assert "north" not in result["patch_ids"]
    assert result["patch_ids"] == ["start", "south", "end"]


def test_safest_route_has_no_greater_mean_risk():
    graph = make_graph()
    result = compare_routes(
        graph,
        "start",
        "end",
        {"start": 0.0, "north": 0.9, "south": 0.1, "end": 0.0},
        burned_fraction={patch_id: 0.0 for patch_id in graph["centroids"]},
    )
    assert result["safest"]["mean_risk"] <= result["shortest"]["mean_risk"]
    assert "south" in result["safest"]["patch_ids"]


def test_farthest_patch_pair_changes_with_hot_windy_scenario(monkeypatch):
    import math
    from itertools import combinations

    from backend.app.api import routing
    from backend.app.schemas.ignition_risk import ScenarioInput
    from modules.routing.graph import load_graph

    graph = load_graph()
    (start_id, _), (end_id, _) = max(
        combinations(graph["centroids"].items(), 2),
        key=lambda pair: math.dist(pair[0][1], pair[1][1]),
    )
    x_values = [center[0] for center in graph["centroids"].values()]
    x_min, x_range = min(x_values), max(x_values) - min(x_values)

    def fake_scenario(delta_temp_c, delta_wind_pct, delta_precip_pct, valid_at):
        offset = 0.05 if delta_temp_c or delta_wind_pct else 0.0
        return {
            "features": [
                {
                    "properties": {
                        "patch_id": patch_id,
                        "risk_score": 0.2 + 0.25 * ((center[0] - x_min) / x_range) + offset,
                    }
                }
                for patch_id, center in graph["centroids"].items()
            ]
        }

    monkeypatch.setattr(routing.ignition_interface, "run_scenario", fake_scenario)
    monkeypatch.setattr(routing, "get_active_fires", lambda: {"features": []})
    routing._baseline_risk_range.cache_clear()
    try:
        baseline = routing.route(routing.RoutingRequest(
            start_patch_id=start_id,
            end_patch_id=end_id,
            scenario=ScenarioInput(delta_temp_c=0, delta_wind_pct=0, delta_precip_pct=0),
        ))
        hot_windy = routing.route(routing.RoutingRequest(
            start_patch_id=start_id,
            end_patch_id=end_id,
            scenario=ScenarioInput(delta_temp_c=3, delta_wind_pct=20, delta_precip_pct=-30),
        ))
    finally:
        routing._baseline_risk_range.cache_clear()

    assert (
        baseline["routes"]["safest"]["properties"]["patch_ids"]
        != hot_windy["routes"]["safest"]["properties"]["patch_ids"]
        or baseline["comparison"]["safest_mean_risk"]
        != hot_windy["comparison"]["safest_mean_risk"]
    )
