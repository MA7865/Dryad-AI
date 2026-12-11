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
