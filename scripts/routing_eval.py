"""Evaluate risk-aware routing against local ignition-risk data without a server."""
from __future__ import annotations

import csv
from datetime import datetime, timezone
import math
from pathlib import Path
import random
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from modules.ignition_risk import interface as ignition_interface
from modules.routing.astar import astar
from modules.routing.compare import compare_routes
from modules.routing.graph import load_graph

SEED = 2025
SCENARIOS = (
    ("baseline", 0.0, 0.0, 0.0),
    ("warmer", 2.0, 0.0, 0.0),
    ("windier", 0.0, 20.0, 0.0),
    ("hot-windy-drier", 3.0, 20.0, -30.0),
)
WEIGHTS = (0.0, 3.0, 12.0, 30.0)


def percentile(sorted_values: list[float], fraction: float) -> float:
    position = (len(sorted_values) - 1) * fraction
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return sorted_values[lower]
    return sorted_values[lower] * (upper - position) + sorted_values[upper] * (position - lower)


def select_pairs(centroids: dict[str, tuple[float, float]]) -> list[tuple[str, str]]:
    rng = random.Random(SEED)
    ids = list(centroids)
    sampled: dict[tuple[str, str], float] = {}
    for _ in range(50000):
        start, end = rng.sample(ids, 2)
        key = tuple(sorted((start, end)))
        if key in sampled:
            continue
        x1, y1 = centroids[start]
        x2, y2 = centroids[end]
        sampled[key] = math.hypot(float(x2) - float(x1), float(y2) - float(y1))

    distances = sorted(sampled.values())
    if len(distances) < 10:
        raise RuntimeError("Not enough distinct patch pairs to evaluate routing")
    threshold = percentile(distances, 0.8)
    candidates = [pair for pair, distance in sampled.items() if distance >= threshold]
    rng.shuffle(candidates)
    return candidates[:10]


def read_risk(temp: float, wind: float, precip: float, patch_ids: set[str]) -> dict[str, float]:
    result = ignition_interface.run_scenario(temp, wind, precip, None)
    risk = {
        feature["properties"]["patch_id"]: float(feature["properties"]["risk_score"])
        for feature in result["features"]
        if feature["properties"].get("risk_score") is not None
    }
    missing = patch_ids - risk.keys()
    if missing:
        raise RuntimeError(f"Ignition-risk data is missing {len(missing)} routing patches")
    return risk


def route_metrics(
    graph: dict,
    start: str,
    end: str,
    raw_risk: dict[str, float],
    normalized_risk: dict[str, float],
    weight: float,
) -> tuple[dict, float]:
    result = compare_routes(
        graph, start, end, normalized_risk, blocked=set(), a=weight, b=0.0,
    )
    shortest_ids = result["shortest"]["patch_ids"]
    safest_ids = result["safest"]["patch_ids"]
    shortest_risk = statistics.mean(raw_risk[patch_id] for patch_id in shortest_ids)
    safest_risk = statistics.mean(raw_risk[patch_id] for patch_id in safest_ids)
    reduction = (shortest_risk - safest_risk) / shortest_risk * 100 if shortest_risk > 0 else 0.0
    return result, reduction


def save_table(directory: Path, stamp: str, suffix: str, headers: list[str], rows: list[list[object]]) -> Path:
    path = directory / f"routing_eval_{stamp}_{suffix}.csv"
    with path.open("x", newline="", encoding="utf-8") as output:
        writer = csv.writer(output)
        writer.writerow(headers)
        writer.writerows(rows)
    return path


def print_table(title: str, headers: list[str], rows: list[list[object]]) -> None:
    print(title)
    widths = [
        max(len(header), *(len(str(row[index])) for row in rows))
        for index, header in enumerate(headers)
    ]
    print(" | ".join(header.ljust(widths[index]) for index, header in enumerate(headers)))
    print("-+-".join("-" * width for width in widths))
    for row in rows:
        print(" | ".join(str(value).ljust(widths[index]) for index, value in enumerate(row)))
    print()


def main() -> None:
    graph = load_graph()
    pair_keys = select_pairs(graph["centroids"])
    pairs = [(start, end) for start, end in pair_keys]
    patch_ids = set(graph["centroids"])

    scenario_risks = {
        name: read_risk(temp, wind, precip, patch_ids)
        for name, temp, wind, precip in SCENARIOS
    }
    baseline_scores = sorted(scenario_risks["baseline"].values())
    p5, p95 = percentile(baseline_scores, 0.05), percentile(baseline_scores, 0.95)
    if p95 <= p5:
        raise RuntimeError("Baseline ignition-risk reference range is invalid")
    normalized_risks = {
        name: {
            patch_id: min(1.5, max(0.0, (score - p5) / (p95 - p5)))
            for patch_id, score in risk.items()
        }
        for name, risk in scenario_risks.items()
    }

    scenario_rows: list[list[object]] = []
    baseline_paths: dict[tuple[str, str], list[str]] = {}
    for name, _, _, _ in SCENARIOS:
        extra, reduction, changed = [], [], []
        for start, end in pairs:
            result, risk_reduction = route_metrics(
                graph, start, end, scenario_risks[name], normalized_risks[name], 12.0,
            )
            extra.append(result["extra_distance_pct"])
            reduction.append(risk_reduction)
            path = result["safest"]["patch_ids"]
            if name == "baseline":
                baseline_paths[(start, end)] = path
            else:
                changed.append(path != baseline_paths[(start, end)])
        scenario_rows.append([
            name,
            f"{statistics.mean(extra):.2f}",
            f"{statistics.mean(reduction):.2f}",
            f"{sum(changed) / len(changed) * 100:.1f}%" if changed else "0.0%",
        ])

    weight_rows: list[list[object]] = []
    for weight in WEIGHTS:
        extra, reduction = [], []
        for start, end in pairs:
            result, risk_reduction = route_metrics(
                graph, start, end, scenario_risks["baseline"], normalized_risks["baseline"], weight,
            )
            extra.append(result["extra_distance_pct"])
            reduction.append(risk_reduction)
        weight_rows.append([f"{weight:g}", f"{statistics.mean(extra):.2f}", f"{statistics.mean(reduction):.2f}"])

    astar_nodes, dijkstra_nodes = [], []
    for start, end in pairs:
        a_star = astar(graph, start, end, normalized_risks["baseline"], a=12.0, b=0.0)
        dijkstra = astar(graph, start, end, normalized_risks["baseline"], a=12.0, b=0.0, dijkstra=True)
        if not math.isclose(a_star["weighted_cost"], dijkstra["weighted_cost"], rel_tol=1e-12, abs_tol=1e-9):
            raise RuntimeError(f"A* and Dijkstra costs differ for {start} -> {end}")
        astar_nodes.append(a_star["nodes_expanded"])
        dijkstra_nodes.append(dijkstra["nodes_expanded"])
    search_rows = [
        ["A*", f"{statistics.mean(astar_nodes):.1f}"],
        ["Dijkstra", f"{statistics.mean(dijkstra_nodes):.1f}"],
    ]

    print_table(
        "Scenario comparison (a=12, 10 far-apart pairs)",
        ["Scenario", "Mean extra distance %", "Mean risk reduction %", "Safest path changed"],
        scenario_rows,
    )
    print_table(
        "Weight sensitivity (baseline)",
        ["a", "Mean extra distance %", "Mean risk reduction %"],
        weight_rows,
    )
    print_table("Search expansion (baseline, a=12)", ["Algorithm", "Mean nodes expanded"], search_rows)

    output_dir = ROOT / "data" / "eval"
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    outputs = [
        save_table(output_dir, stamp, "scenarios", ["scenario", "mean_extra_distance_pct", "mean_risk_reduction_pct", "safest_path_changed_pct"], scenario_rows),
        save_table(output_dir, stamp, "weights", ["a", "mean_extra_distance_pct", "mean_risk_reduction_pct"], weight_rows),
        save_table(output_dir, stamp, "search", ["algorithm", "mean_nodes_expanded"], search_rows),
    ]
    print("CSV outputs:")
    for path in outputs:
        print(path.relative_to(ROOT))


if __name__ == "__main__":
    main()
