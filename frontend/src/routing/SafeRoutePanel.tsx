import { useEffect, useMemo, useRef, useState } from "react";
import { ApiError, api } from "../data/dryadApi";
import type { RouteScenarioId, RouteScenarioLine, RouteWaypoint, RoutingResult } from "../data/types";

interface Scenario {
  id: RouteScenarioId;
  label: string;
  color: string;
  delta_temp_c: number;
  delta_wind_pct: number;
  delta_precip_pct: number;
}

const SCENARIOS: Scenario[] = [
  { id: "baseline", label: "Baseline", color: "#00e5ff", delta_temp_c: 0, delta_wind_pct: 0, delta_precip_pct: 0 },
  { id: "warmer", label: "Warmer", color: "#00e676", delta_temp_c: 2, delta_wind_pct: 0, delta_precip_pct: 0 },
  { id: "windier", label: "Windier", color: "#2979ff", delta_temp_c: 0, delta_wind_pct: 20, delta_precip_pct: 0 },
  { id: "hot-windy-drier", label: "Hot, windy, drier", color: "#263238", delta_temp_c: 3, delta_wind_pct: 20, delta_precip_pct: -30 },
];

interface Props {
  start: RouteWaypoint | null;
  end: RouteWaypoint | null;
  onClear: () => void;
  onClose: () => void;
  onResult: (result: RoutingResult | null) => void;
  onScenarioRoutes: (routes: RouteScenarioLine[] | null) => void;
  simulatedFires: string[];
}

function percentage(value: number): string {
  return `${value >= 0 ? "+" : ""}${value.toFixed(1)}%`;
}

export default function SafeRoutePanel(p: Props) {
  const [scenarioIndex, setScenarioIndex] = useState(0);
  const [result, setResult] = useState<RoutingResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [compareWeather, setCompareWeather] = useState(false);
  const [comparisonResults, setComparisonResults] = useState<Partial<Record<RouteScenarioId, RoutingResult>>>({});
  const [comparisonLoading, setComparisonLoading] = useState<Partial<Record<RouteScenarioId, boolean>>>({});
  const [comparisonErrors, setComparisonErrors] = useState<Partial<Record<RouteScenarioId, string>>>({});
  const [visibleScenarios, setVisibleScenarios] = useState<Record<RouteScenarioId, boolean>>({
    baseline: true,
    warmer: true,
    windier: true,
    "hot-windy-drier": true,
  });
  const comparisonRun = useRef(0);
  const scenario = SCENARIOS[scenarioIndex];
  const fireKey = p.simulatedFires.join("|");

  const findRoute = async () => {
    if (!p.start || !p.end) return;
    setLoading(true);
    setError(null);
    try {
      const request = {
        start_patch_id: p.start.patch_id,
        end_patch_id: p.end.patch_id,
        scenario: {
          delta_temp_c: scenario.delta_temp_c,
          delta_wind_pct: scenario.delta_wind_pct,
          delta_precip_pct: scenario.delta_precip_pct,
        },
        simulated_fires: p.simulatedFires,
        include_search_stats: true,
      };
      const next = await api.route(request);
      setResult(next);
      p.onResult(next);
      p.onScenarioRoutes(null);
    } catch (reason) {
      const message = reason instanceof ApiError ? reason.detail : String(reason);
      setError(message);
      setResult(null);
      p.onResult(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (compareWeather) return;
    setResult(null);
    setError(null);
    setComparisonResults({});
    setComparisonErrors({});
    setComparisonLoading({});
    p.onResult(null);
    p.onScenarioRoutes(null);
  }, [p.start?.patch_id, p.end?.patch_id]);

  useEffect(() => {
    if (!compareWeather) {
      p.onScenarioRoutes(null);
      return;
    }
    if (!p.start || !p.end) {
      setComparisonResults({});
      setComparisonErrors({});
      setComparisonLoading({});
      p.onScenarioRoutes(null);
      return;
    }

    const runId = ++comparisonRun.current;
    setResult(null);
    setComparisonResults({});
    setComparisonErrors({});
    setComparisonLoading(Object.fromEntries(SCENARIOS.map((item) => [item.id, true])));
    setError(null);
    p.onResult(null);
    p.onScenarioRoutes(null);
    SCENARIOS.forEach((item) => {
      api.route({
        start_patch_id: p.start!.patch_id,
        end_patch_id: p.end!.patch_id,
        scenario: {
          delta_temp_c: item.delta_temp_c,
          delta_wind_pct: item.delta_wind_pct,
          delta_precip_pct: item.delta_precip_pct,
        },
        simulated_fires: p.simulatedFires,
        include_search_stats: item.id === "baseline",
      }).then((next) => {
        if (comparisonRun.current !== runId) return;
        setComparisonResults((current) => ({ ...current, [item.id]: next }));
        setComparisonErrors((current) => {
          const nextErrors = { ...current };
          delete nextErrors[item.id];
          return nextErrors;
        });
        if (item.id === "baseline") {
          setResult(next);
        }
        p.onResult(next);
      }).catch((reason: unknown) => {
        if (comparisonRun.current !== runId) return;
        setComparisonErrors((current) => ({
          ...current,
          [item.id]: reason instanceof ApiError ? reason.detail : String(reason),
        }));
        if (item.id === "baseline") {
          setResult(null);
          p.onResult(null);
        }
      }).finally(() => {
        if (comparisonRun.current !== runId) return;
        setComparisonLoading((current) => ({ ...current, [item.id]: false }));
      });
    });

    return () => {
      if (comparisonRun.current === runId) comparisonRun.current += 1;
    };
  }, [compareWeather, p.start?.patch_id, p.end?.patch_id, fireKey]);

  const lines = useMemo(() => SCENARIOS.flatMap((item) => {
    const scenarioResult = comparisonResults[item.id];
    if (!scenarioResult) return [];
    const baseline = comparisonResults.baseline?.routes.safest.properties.patch_ids;
    const patchIds = scenarioResult.routes.safest.properties.patch_ids;
    const route = scenarioResult.routes.safest;
    return [{
      scenarioId: item.id,
      label: item.label,
      color: item.color,
      route,
      visible: visibleScenarios[item.id],
      extraDistancePct: scenarioResult.comparison.extra_distance_pct,
      riskReductionPct: scenarioResult.comparison.risk_reduction_pct,
      totalDistanceM: scenarioResult.comparison.safest_distance_m,
      meanRisk: scenarioResult.comparison.safest_mean_risk,
      totalRisk: route.properties.total_risk ?? route.properties.mean_risk * route.properties.patch_ids.length,
      samePathAsBaseline: item.id !== "baseline" && !!baseline && patchIds.length === baseline.length && patchIds.every((id, i) => id === baseline[i]),
    }];
  }), [comparisonResults, visibleScenarios]);

  useEffect(() => {
    p.onScenarioRoutes(compareWeather ? lines : null);
  }, [compareWeather, lines, p.onScenarioRoutes]);

  const clear = () => {
    setResult(null);
    setError(null);
    setComparisonResults({});
    p.onResult(null);
    p.onScenarioRoutes(null);
    p.onClear();
  };

  return (
    <aside className="safe-route glass">
      <div className="panel-head">
        <h3>Safe route</h3>
        <button className="x" onClick={p.onClose} aria-label="Close routing panel">×</button>
      </div>
      <p className="muted">Click the map to set a start patch, then an end patch.</p>
      <div className="route-point"><span>START</span>{p.start?.patch_id ?? "Not set"}</div>
      <div className="route-point"><span>END</span>{p.end?.patch_id ?? "Not set"}</div>
      {p.simulatedFires.length > 0 && <div className="note">Orange markers are simulated fires, not observed detections · blockers: {p.simulatedFires.length}</div>}
      <label className="route-compare-toggle">
        <input type="checkbox" checked={compareWeather} onChange={(event) => {
          setCompareWeather(event.target.checked);
          setComparisonResults({});
          setComparisonErrors({});
          setComparisonLoading({});
          p.onScenarioRoutes(null);
          if (!event.target.checked) {
            setResult(null);
            p.onResult(null);
          }
        }} />
        Compare weather
      </label>

      {!compareWeather && (
        <>
          <label className="label" htmlFor="route-scenario">Weather scenario</label>
          <select
            id="route-scenario"
            className="route-select"
            value={scenarioIndex}
            onChange={(event) => {
              setScenarioIndex(Number(event.target.value));
              setResult(null);
              p.onResult(null);
            }}
          >
            {SCENARIOS.map((option, index) => <option key={option.id} value={index}>{option.label}</option>)}
          </select>
          <div className="route-actions">
            <button className="btn primary" disabled={!p.start || !p.end || loading} onClick={findRoute}>
              {loading ? "Finding…" : "Find route"}
            </button>
            <button className="btn" onClick={clear}>Clear</button>
          </div>
          {error && <div className="errorbox">{error}</div>}
          {result && (
            <>
              <div className="stats route-stats">
                <div className="stat"><div className="label">Extra distance</div><div className="route-value">{percentage(result.comparison.extra_distance_pct)}</div></div>
                <div className="stat"><div className="label">Risk reduced</div><div className="route-value">{percentage(result.comparison.risk_reduction_pct)}</div></div>
              </div>
              <div className="route-point"><span>SHORTEST MEAN RISK</span>{result.comparison.shortest_mean_risk.toFixed(3)}</div>
              <div className="route-point"><span>SAFEST MEAN RISK</span>{result.comparison.safest_mean_risk.toFixed(3)}</div>
              {result.comparison.search_comparison && (
                <div className="route-search-evidence">
                  A* expanded {result.comparison.search_comparison.astar_nodes_expanded} nodes vs Dijkstra {result.comparison.search_comparison.dijkstra_nodes_expanded}, {result.comparison.search_comparison.same_cost ? "same cost" : "cost differs"}.
                </div>
              )}
              {result.comparison.active_fire_detour && <div className="note">Fire blockers forced a detour.</div>}
              <div className="note">{result.notes[0]}</div>
            </>
          )}
        </>
      )}

      {compareWeather && (
        <div className="route-comparison">
          {!p.start || !p.end ? <div className="note">Set start and end patches to compare weather scenarios.</div> : null}
          {SCENARIOS.map((item) => {
            const scenarioResult = comparisonResults[item.id];
            const route = scenarioResult?.routes.safest;
            const totalRisk = route ? route.properties.total_risk ?? route.properties.mean_risk * route.properties.patch_ids.length : null;
            const baselineRisk = comparisonResults.baseline?.routes.safest.properties.total_risk
              ?? (comparisonResults.baseline?.routes.safest.properties.mean_risk ?? 0) * (comparisonResults.baseline?.routes.safest.properties.patch_ids.length ?? 0);
            const samePath = !!route && item.id !== "baseline"
              && route.properties.patch_ids.length === (comparisonResults.baseline?.routes.safest.properties.patch_ids.length ?? -1)
              && route.properties.patch_ids.every((id, index) => id === comparisonResults.baseline?.routes.safest.properties.patch_ids[index]);
            return (
              <div className="route-scenario-row" key={item.id}>
                <label className="route-scenario-title">
                  <input
                    type="checkbox"
                    checked={visibleScenarios[item.id]}
                    onChange={(event) => setVisibleScenarios((current) => ({ ...current, [item.id]: event.target.checked }))}
                  />
                  <span className="route-scenario-swatch" style={{ backgroundColor: item.color }} />
                  <strong>{item.label}</strong>
                  {comparisonLoading[item.id] && <span className="muted">Loading…</span>}
                </label>
                {comparisonErrors[item.id] && <div className="route-scenario-error">{comparisonErrors[item.id]}</div>}
                {scenarioResult && route && (
                  <div className="route-scenario-metrics">
                    <span>Extra {percentage(scenarioResult.comparison.extra_distance_pct)}</span>
                    <span>Risk ↓ {percentage(scenarioResult.comparison.risk_reduction_pct)}</span>
                    <span>{(scenarioResult.comparison.safest_distance_m / 1000).toFixed(2)} km</span>
                    <span>Mean {scenarioResult.comparison.safest_mean_risk.toFixed(3)}</span>
                    {item.id !== "baseline" && comparisonResults.baseline && (
                      <span className={samePath ? "route-same-path" : "route-different-path"}>
                        {samePath && totalRisk !== null
                          ? `Same path · Σ risk ${totalRisk.toFixed(3)} vs ${baselineRisk.toFixed(3)} baseline (${totalRisk > baselineRisk ? "higher" : totalRisk < baselineRisk ? "lower" : "same"})`
                          : "Different path from baseline"}
                      </span>
                    )}
                  </div>
                )}
              </div>
            );
          })}
          <div className="route-actions">
            <button className="btn" onClick={clear}>Clear route</button>
          </div>
          {result?.comparison.search_comparison && (
            <div className="route-search-evidence">
              A* expanded {result.comparison.search_comparison.astar_nodes_expanded} nodes vs Dijkstra {result.comparison.search_comparison.dijkstra_nodes_expanded}, {result.comparison.search_comparison.same_cost ? "same cost" : "cost differs"}.
            </div>
          )}
        </div>
      )}
    </aside>
  );
}
