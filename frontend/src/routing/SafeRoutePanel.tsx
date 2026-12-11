import { useEffect, useState } from "react";
import { ApiError, api } from "../data/dryadApi";
import type { RouteWaypoint, RoutingResult } from "../data/types";

interface Scenario {
  label: string;
  delta_temp_c: number;
  delta_wind_pct: number;
  delta_precip_pct: number;
}

const SCENARIOS: Scenario[] = [
  { label: "Baseline weather", delta_temp_c: 0, delta_wind_pct: 0, delta_precip_pct: 0 },
  { label: "Warmer (+2°C)", delta_temp_c: 2, delta_wind_pct: 0, delta_precip_pct: 0 },
  { label: "Windier (+20%)", delta_temp_c: 0, delta_wind_pct: 20, delta_precip_pct: 0 },
  { label: "Hot, windy, drier", delta_temp_c: 3, delta_wind_pct: 20, delta_precip_pct: -30 },
];

interface Props {
  start: RouteWaypoint | null;
  end: RouteWaypoint | null;
  onClear: () => void;
  onClose: () => void;
  onResult: (result: RoutingResult | null) => void;
}

function percentage(value: number): string {
  return `${value >= 0 ? "+" : ""}${value.toFixed(1)}%`;
}

export default function SafeRoutePanel(p: Props) {
  const [scenarioIndex, setScenarioIndex] = useState(0);
  const [result, setResult] = useState<RoutingResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const scenario = SCENARIOS[scenarioIndex];

  useEffect(() => {
    setResult(null);
    setError(null);
  }, [p.start?.patch_id, p.end?.patch_id]);

  const findRoute = async () => {
    if (!p.start || !p.end) return;
    setLoading(true);
    setError(null);
    try {
      const next = await api.route({
        start_patch_id: p.start.patch_id,
        end_patch_id: p.end.patch_id,
        scenario: {
          delta_temp_c: scenario.delta_temp_c,
          delta_wind_pct: scenario.delta_wind_pct,
          delta_precip_pct: scenario.delta_precip_pct,
        },
      });
      setResult(next);
      p.onResult(next);
    } catch (reason) {
      const message = reason instanceof ApiError ? reason.detail : String(reason);
      setError(message);
      setResult(null);
      p.onResult(null);
    } finally {
      setLoading(false);
    }
  };

  const clear = () => {
    setResult(null);
    setError(null);
    p.onResult(null);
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
        {SCENARIOS.map((option, index) => <option key={option.label} value={index}>{option.label}</option>)}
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
          {result.comparison.active_fire_detour && <div className="note">Active-fire detections forced a detour.</div>}
          <div className="note">{result.notes[0]}</div>
        </>
      )}
    </aside>
  );
}
