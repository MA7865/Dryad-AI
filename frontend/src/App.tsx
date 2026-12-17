import { useEffect, useMemo, useState } from "react";
import { api, useAsync } from "./data/dryadApi";
import { ApiError } from "./data/dryadApi";
import ErrorBox from "./data/ErrorBox";
import type { FireSpreadRequest, LayerProps, OverlayCollection, RiskProps, ScenarioInput, StatusInfo, VegProps } from "./data/types";
import { GREY, LAYERS, computeVegStats, diffColor, mix, valueAt } from "./layers/layerRegistry";
import type { LegendItem } from "./layers/layerRegistry";
import LayerControls from "./layers/LayerControls";
import type { Basemap } from "./layers/LayerControls";
import ForestMap from "./map/ForestMap";
import TimelineControls from "./timeline/TimelineControls";
import type { CompareState } from "./timeline/TimelineControls";
import PatchDetails from "./patches/PatchDetails";
import ModelCardPanel from "./model/ModelCardPanel";
import Guide from "./Guide";

const BURNED_GREY = "#6B8CA6";
import SafeRoutePanel from "./routing/SafeRoutePanel";
import ScenarioPanel from "./risk/ScenarioPanel";
import RiskDetails from "./risk/RiskDetails";
import type { RouteScenarioLine, RouteWaypoint, RoutingResult } from "./data/types";
import ChatbotWidget from "./chatbot/ChatbotWidget";

/** Keep a number inside [min, max]. NaN stays NaN, so the backend still rejects bad input. */
function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

const COMPARE_LEGEND: LegendItem[] = [
  { color: diffColor(-40), label: "Fell" },
  { color: diffColor(0), label: "No change" },
  { color: diffColor(40), label: "Rose" },
  { color: GREY, label: "No data" },
];

const FLAG_LEGEND: LegendItem[] = [
  { color: "#ff6b5a", label: "Negative change flagged" },
  { color: "#3B9E5A", label: "Evaluated, not flagged" },
  { color: BURNED_GREY, label: "Skipped: burned or partly burned" },
  { color: GREY, label: "Not evaluated: other reasons" },
];

const DEFAULT_RISK_CHANGE_SCENARIO: ScenarioInput = {
  delta_temp_c: 5,
  delta_wind_pct: 30,
  delta_precip_pct: 0,
};

function routePatchError(reason: unknown): string {
  return reason instanceof ApiError ? reason.detail : String(reason);
}

function fmtAge(m: number | null | undefined): string {
  if (m == null) return "?";
  if (m < 90) return `${m} MIN`;
  if (m < 2880) return `${Math.round(m / 60)} H`;
  return `${(m / 1440).toFixed(1)} D`;
}

function statusChip(s: StatusInfo | null, err: ApiError | null): { text: string; title: string; tone: string } {
  if (err) return { text: "API OFFLINE", title: `API unreachable (${err.status || "no response"}): ${err.detail}`, tone: "bad" };
  if (!s) return { text: "CONNECTING", title: "Connecting to the backend", tone: "warn" };
  const ls = s.live_status;
  if (s.live) {
    const age = ls.age_minutes ?? 0;
    if (ls.refreshing) {
      return { text: `UPDATING · DATA ${fmtAge(age)} OLD`, title: "The backend is refreshing the live layer from Earth Engine. Showing the last saved copy meanwhile.", tone: "warn" };
    }
    if (age > 360) {
      return { text: `STALE · ${fmtAge(age)} OLD`, title: "The live layer is older than 6 hours. A refresh runs when the backend next checks.", tone: "warn" };
    }
    return {
      text: `LIVE · ${fmtAge(age)}`,
      title: `Live layer refreshed ${fmtAge(age)} ago. Newest satellite scene ${s.live.newest_scene}.`,
      tone: ls.error ? "warn" : "ok",
    };
  }
  if (ls.error) return { text: "LIVE UNAVAILABLE", title: ls.error, tone: "warn" };
  if (!ls.enabled) return { text: "LIVE OFF", title: "Live refresh is disabled on the backend", tone: "warn" };
  return { text: "LIVE COMPUTING", title: "The live layer is being computed from Earth Engine", tone: "warn" };
}

export default function App() {
  const geometry = useAsync(() => api.layerSummer(), []);
  const timeline = useAsync(() => api.timeline(), []);
  const status = useAsync(() => api.status(), []);
  const card = useAsync(() => api.modelCard(), []);

  const [mode, setMode] = useState<"history" | "live">("history");
  const [layerId, setLayerId] = useState("condition");
  const [frameIdx, setFrameIdx] = useState<number | null>(null);
  const [playing, setPlaying] = useState(false);
  const [speedMs, setSpeedMs] = useState(1200);
  const [compare, setCompare] = useState<CompareState>({ on: false, a: 0, b: 0 });
  const [opacity, setOpacity] = useState(0.75);
  const [basemap, setBasemap] = useState<Basemap>("dark");
  const [dimLow, setDimLow] = useState(false);
  const [showBurned, setShowBurned] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [drawer, setDrawer] = useState(false);
  const [menu, setMenu] = useState(false);
  const [guide, setGuide] = useState(() => localStorage.getItem("dryad_guide_seen") !== "1");
  const [routingOpen, setRoutingOpen] = useState(false);
  const [routePoints, setRoutePoints] = useState<{ start: RouteWaypoint | null; end: RouteWaypoint | null }>({ start: null, end: null });
  const [simulatedFires, setSimulatedFires] = useState<RouteWaypoint[]>([]);
  const [routeResult, setRouteResult] = useState<RoutingResult | null>(null);
  const [routeScenarioLines, setRouteScenarioLines] = useState<RouteScenarioLine[] | null>(null);
  const [routeSnapError, setRouteSnapError] = useState<string | null>(null);

  // M3 / M4 state
  const [scenario, setScenario] = useState<ScenarioInput | null>(null);
  const [showPerims, setShowPerims] = useState(false);
  const [showFires, setShowFires] = useState(false);
  const [perimFrom, setPerimFrom] = useState(0);
  const [firesUpdatedAt, setFiresUpdatedAt] = useState<Date | null>(null);
  const [showFireSpread, setShowFireSpread] = useState(false);
  const [fireSpread, setFireSpread] = useState<OverlayCollection | null>(null);
  const [fireSpreadError, setFireSpreadError] = useState<string | null>(null);
  const [fireSpreadLoading, setFireSpreadLoading] = useState(false);
  const [fireSpreadIgnition, setFireSpreadIgnition] = useState<{ lat: number; lon: number } | null>(null);
  const [pickingSpreadIgnition, setPickingSpreadIgnition] = useState(false);
  const [fireSpreadStep, setFireSpreadStep] = useState(0);
  const [fireSpreadPlaying, setFireSpreadPlaying] = useState(false);
  const [fireSpreadSpeed, setFireSpreadSpeed] = useState<"slow" | "normal" | "fast">("normal");

  const [vegWanted, setVegWanted] = useState(false);

  const layer = LAYERS.find((l) => l.id === layerId) ?? LAYERS[0];
  const isM2 = layer.module === "M2";
  const isRisk = layer.module === "M3";
  const isLive = mode === "live";

  const live = useAsync(() => api.layerLive(), [], mode === "live");
  const detail = useAsync(() => api.patch(selectedId as string), [selectedId], selectedId !== null && !isRisk);
  const veg = useAsync(() => api.vegetation(), [], vegWanted);

  // M3 baseline layer, then the what-if scenario on top of it.
  const risk = useAsync(() => api.risk(), [], isRisk);
  const riskScenarioInput = scenario ?? (layer.id === "risk-change" ? DEFAULT_RISK_CHANGE_SCENARIO : null);
  const scen = useAsync(
    () => api.riskScenario(riskScenarioInput as ScenarioInput),
    [riskScenarioInput],
    isRisk && riskScenarioInput !== null,
  );
  const scenarioReady = !!riskScenarioInput && !scen.loading && !scen.error && !!scen.data;
  const riskData = scenarioReady ? scen.data : risk.data;
  const allOneBand = !!(isRisk && riskData && riskData.features.length > 0 &&
    new Set(riskData.features.map((f) => f.properties.risk_band)).size === 1);
  const legendNote = isRisk && layer.id === "risk-change" && scenario === null
    ? `Change vs baseline under +5 C, +30% wind.${scen.error ? ` Scenario request failed: ${scen.error.detail}.` : ""} ${layer.legendNote}`
    : allOneBand && layer.id === "risk"
    ? layer.legendNote + " Every patch currently falls in the same band; Risk rank shows relative differences."
    : layer.legendNote;

  // M4 overlays, fetched only when switched on.
  const perims = useAsync(() => api.perimeters(), [], showPerims);
  const fires = useAsync(() => api.firesActive(), [], showFires);
  useEffect(() => {
    if (fires.data) setFiresUpdatedAt(new Date());
  }, [fires.data]);
  useEffect(() => {
    if (!showFires) return;
    const timer = window.setInterval(fires.reload, 10 * 60 * 1000);
    return () => window.clearInterval(timer);
  }, [showFires, fires.reload]);

  useEffect(() => {
    if (isM2) setVegWanted(true);
  }, [isM2]);

  const frames = timeline.data?.frames ?? [];
  const firstSummer = Math.max(0, frames.findIndex((f) => f.season === "summer"));
  const lastSummer = useMemo(() => {
    let k = 0;
    (timeline.data?.frames ?? []).forEach((f, i) => { if (f.season === "summer") k = i; });
    return k;
  }, [timeline.data]);
  const idx = frameIdx ?? lastSummer;

  useEffect(() => {
    const t = setInterval(status.reload, 60000);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // When the backend finishes a refresh (new build time), reload the live layer if it is on screen.
  const liveStamp = status.data?.live?.generated_at;
  useEffect(() => {
    if (mode === "live" && liveStamp) live.reload();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [liveStamp]);

  // The live layer answers 503 while it is first computed: retry every 20 seconds.
  useEffect(() => {
    if (mode === "live" && live.error?.status === 503) {
      const t = setTimeout(live.reload, 20000);
      return () => clearTimeout(t);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode, live.error]);

  useEffect(() => {
    if (!playing || compare.on || mode === "live" || isM2 || frames.length === 0) return;
    const t = setInterval(() => setFrameIdx((i) => ((i ?? lastSummer) + 1) % frames.length), speedMs);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [playing, speedMs, compare.on, mode, isM2, frames.length, lastSummer]);

  const fireSpreadMaxStep = useMemo(() => {
    const steps = (fireSpread?.features ?? [])
      .map((feature) => feature?.properties?.simulation_step)
      .filter((step): step is number => typeof step === "number" && Number.isFinite(step));
    return steps.length ? Math.max(0, ...steps) : 0;
  }, [fireSpread]);
  const fireSpreadIntervalMs = fireSpreadSpeed === "slow" ? 300 : fireSpreadSpeed === "fast" ? 75 : 150;
  useEffect(() => {
    if (fireSpreadStep >= fireSpreadMaxStep) setFireSpreadPlaying(false);
  }, [fireSpreadStep, fireSpreadMaxStep]);
  useEffect(() => {
    if (!fireSpreadPlaying || !showFireSpread || fireSpreadMaxStep <= 0) return;
    const timer = window.setInterval(
      () => setFireSpreadStep((step) => Math.min(step + 1, fireSpreadMaxStep)),
      fireSpreadIntervalMs,
    );
    return () => window.clearInterval(timer);
  }, [fireSpreadPlaying, showFireSpread, fireSpreadMaxStep, fireSpreadIntervalMs]);

  const staticById = useMemo(() => {
    const m = new Map<string, LayerProps>();
    geometry.data?.features.forEach((f) => m.set(f.properties.patch_id, f.properties));
    return m;
  }, [geometry.data]);
  const liveById = useMemo(() => {
    const m = new Map<string, LayerProps>();
    live.data?.features.forEach((f) => m.set(f.properties.patch_id, f.properties));
    return m;
  }, [live.data]);
  const baselineRiskById = useMemo(() => {
    const m = new Map<string, RiskProps>();
    risk.data?.features.forEach((f) => m.set(f.properties.patch_id, f.properties));
    return m;
  }, [risk.data]);
  const riskById = useMemo(() => {
    const m = new Map<string, RiskProps>();
    riskData?.features.forEach((f) => {
      const properties = f.properties;
      const baselineRisk = baselineRiskById.get(properties.patch_id)?.risk_score
        ?? properties.baseline_risk_score;
      const change = typeof properties.risk_score === "number"
        && typeof baselineRisk === "number"
        ? properties.risk_score - baselineRisk
        : properties.risk_change;
      m.set(properties.patch_id, {
        ...properties,
        baseline_risk_score: baselineRisk ?? null,
        risk_change: change,
      });
    });
    return m;
  }, [riskData, baselineRiskById]);
  const riskRanks = useMemo(() => {
    const scores = (riskData?.features ?? [])
      .flatMap((feature) => {
        const score = feature.properties.risk_score;
        return typeof score === "number" && Number.isFinite(score)
          ? [{ id: feature.properties.patch_id, score }]
          : [];
      })
      .sort((a, b) => a.score - b.score);
    const ranks = new Map<string, number>();
    for (let start = 0; start < scores.length;) {
      let end = start;
      while (end + 1 < scores.length && scores[end + 1].score === scores[start].score) end += 1;
      const rank = scores.length <= 1 ? 0.5 : ((start + end) / 2) / (scores.length - 1);
      for (let index = start; index <= end; index += 1) ranks.set(scores[index].id, rank);
      start = end + 1;
    }
    return ranks;
  }, [riskData]);
  const riskScoreRange = useMemo(() => {
    const scores = (riskData?.features ?? [])
      .map((feature) => feature.properties.risk_score)
      .filter((score): score is number => typeof score === "number" && Number.isFinite(score))
      .sort((a, b) => a - b);
    return scores.length ? { min: scores[0], max: scores[scores.length - 1] } : null;
  }, [riskData]);
  const riskChangeRange = useMemo(() => {
    if (isRisk && layer.id === "risk-change" && riskScenarioInput && !scenarioReady) return null;
    const changes = [...riskById.values()]
      .map((properties) => properties.risk_change)
      .filter((change): change is number => typeof change === "number" && Number.isFinite(change));
    if (!changes.length) return null;
    const absolute = changes.map(Math.abs).sort((a, b) => a - b);
    return {
      min: Math.min(...changes),
      max: Math.max(...changes),
      scale: absolute[Math.floor(0.95 * (absolute.length - 1))],
      allZero: changes.every((change) => change === 0),
    };
  }, [riskById, isRisk, layer.id, riskScenarioInput, scenarioReady]);
  const mapGeometry = useMemo(() => {
    if (!geometry.data) return null;
    return {
      ...geometry.data,
      features: geometry.data.features.map((feature) => {
        const riskProps = riskById.get(feature.properties.patch_id);
        return {
          ...feature,
          properties: {
            ...feature.properties,
            risk_score: riskProps?.risk_score ?? null,
            risk_percentile: riskProps?.risk_percentile ?? null,
            risk_rank: riskRanks.get(feature.properties.patch_id) ?? null,
            baseline_risk_score: riskProps?.baseline_risk_score
              ?? (riskProps?.risk_change == null ? riskProps?.risk_score : null),
            risk_change: riskProps?.risk_change ?? null,
          },
        };
      }),
    };
  }, [geometry.data, riskById, riskRanks]);

  const [riskStamp, setRiskStamp] = useState(0);
  useEffect(() => {
    setRiskStamp((stamp) => stamp + 1);
  }, [riskData]);

  const vegById = useMemo(() => {
    const m = new Map<string, VegProps>();
    veg.data?.features.forEach((f) => m.set(f.properties.patch_id, f.properties));
    return m;
  }, [veg.data]);
  const vegStats = useMemo(() => (veg.data ? computeVegStats(veg.data.features) : undefined), [veg.data]);

  const liveFirst = live.data?.features[0]?.properties;
  const vegFirst = veg.data?.features[0]?.properties;

  const colorOf = useMemo(() => {
    const tl = timeline.data;
    if (!tl || !geometry.data) return null;
    return (id: string): string => {
      const series = tl.patches[id];
      const ctx = {
        frameIndex: idx,
        series,
        liveProps: liveById.get(id),
        staticProps: staticById.get(id),
        riskProps: riskById.get(id),
        riskChangeScale: riskChangeRange?.scale ?? 0,
        live: !isRisk && isLive && layer.id !== "trend",
        veg: vegById.get(id),
        vegStats,
      };
      if (isM2) {
        const v = ctx.veg;
        if (layer.id === "veg_flag" && v?.detection_status === "not_evaluated" && v.burn_status && v.burn_status !== "unburned") {
          return BURNED_GREY;
        }
        return layer.color(ctx);
      }
      let color: string;
      if (isRisk) {
        color = layer.color(ctx);
      } else if (compare.on && !isLive) {
        const a = series?.health_index[compare.a] ?? null;
        const b = series?.health_index[compare.b] ?? null;
        color = diffColor(a == null || b == null ? null : b - a);
      } else {
        color = layer.color(ctx);
      }
      if (!isRisk && !isM2 && dimLow && valueAt(ctx, "data_quality") === "limited") color = mix(color, "#FFFFFF", 0.55);
      return color;
    };
  }, [timeline.data, geometry.data, idx, layer, isM2, isRisk, compare, isLive, dimLow, liveById, staticById, riskById, riskChangeRange, vegById, vegStats]);

  const viewKey = [mode, layer.id, idx, compare.on ? `${compare.a}-${compare.b}` : "", dimLow, live.data ? "L" : "-", riskStamp, riskChangeRange?.scale ?? "-", veg.data ? "V" : "-"].join("|");

  const windowText = isM2
    ? vegFirst ? `${vegFirst.window_start ?? ""} → ${vegFirst.window_end ?? ""}` : ""
    : isLive
    ? liveFirst ? `${liveFirst.window_start} → ${liveFirst.window_end}` : ""
    : compare.on ? `${frames[compare.a]?.label ?? ""} → ${frames[compare.b]?.label ?? ""}`
    : frames[idx] ? `${frames[idx].window[0]} → ${frames[idx].window[1]}` : "";

  const onCompare = (c: CompareState) => {
    if (c.on && !compare.on) setCompare({ on: true, a: firstSummer, b: lastSummer });
    else setCompare(c);
    if (c.on) setPlaying(false);
  };

  const onRoutePoint = async (lat: number, lon: number) => {
    try {
      const point = await api.routingPatch(lat, lon);
      setRouteSnapError(null);
      setRouteResult(null);
      setRoutePoints((current) => {
        if (!current.start || current.end) return { start: point, end: null };
        return { ...current, end: point };
      });
    } catch (reason) {
      setRouteSnapError(routePatchError(reason));
    }
  };

  const onSimulatedFire = async (lat: number, lon: number) => {
    try {
      const point = await api.routingPatch(lat, lon);
      setRouteSnapError(null);
      setSimulatedFires((current) => current.some((fire) => fire.patch_id === point.patch_id)
        ? current
        : [...current, point]);
    } catch (reason) {
      setRouteSnapError(routePatchError(reason));
    }
  };

  const clearSimulatedFires = () => setSimulatedFires([]);

  const onFireSpreadPoint = (lat: number, lon: number) => {
    setFireSpreadIgnition({ lat, lon });
    setPickingSpreadIgnition(false);
    setFireSpreadError(null);
  };

  const runFireSpread = async (
    parameters: Omit<FireSpreadRequest, "ignition_lon" | "ignition_lat">,
  ) => {
    if (!fireSpreadIgnition) return;
    setFireSpreadLoading(true);
    setFireSpreadPlaying(false);
    setFireSpreadError(null);
    setFireSpread(null);
    setShowFireSpread(false);
    try {
      const result = await api.simulateFireSpread({
        target_area_km2: clamp(parameters.target_area_km2, Number.MIN_VALUE, 50),
        wind_dir_deg: Math.round(clamp(parameters.wind_dir_deg, 0, 359)),
        wind_k: clamp(parameters.wind_k, 0, 6),
        seed: Math.round(clamp(parameters.seed, -Number.MAX_SAFE_INTEGER, Number.MAX_SAFE_INTEGER)),
        ignition_lon: clamp(fireSpreadIgnition.lon, -119.50, -119.25),
        ignition_lat: clamp(fireSpreadIgnition.lat, 37.00, 37.20),
      });
      setFireSpread(result);
      setFireSpreadStep(0);
      setShowFireSpread(true);
      setFireSpreadPlaying(true);
    } catch (reason) {
      setFireSpreadError(reason instanceof ApiError ? reason.detail : String(reason));
    } finally {
      setFireSpreadLoading(false);
    }
  };

  const clearFireSpread = () => {
    setFireSpread(null);
    setFireSpreadError(null);
    setShowFireSpread(false);
    setFireSpreadPlaying(false);
    setFireSpreadStep(0);
    setFireSpreadIgnition(null);
    setPickingSpreadIgnition(false);
  };

  const clearRoute = () => {
    setRoutePoints({ start: null, end: null });
    setRouteResult(null);
    setRouteScenarioLines(null);
    setRouteSnapError(null);
    clearSimulatedFires();
  };

  const liveNote = isLive ? (
    live.loading && !live.data ? <div className="note">Loading live layer…</div>
    : live.error ? (
      live.error.status === 503
        ? <div className="note">Computing live layer… retrying. <button className="btn" onClick={live.reload}>now</button></div>
        : <ErrorBox title="Live layer failed" error={live.error} onRetry={live.reload} />
    ) : <div className="note" title="Condition is relative to unburned patches in the same window. The mortality score applies to the latest completed summer.">{windowText}</div>
  ) : null;

  const vegNote = isM2 ? (
    veg.loading && !veg.data ? <div className="note">Loading M2 layer…</div>
    : veg.error ? <ErrorBox title="M2 layer failed" error={veg.error} onRetry={veg.reload} />
    : null
  ) : null;

  const legendItems =
    isM2 && layer.id === "veg_flag" ? FLAG_LEGEND
    : compare.on && !isLive && !isM2 ? COMPARE_LEGEND
    : layer.legendFor ? layer.legendFor(vegStats)
    : layer.legend;
  const chip = statusChip(status.data, status.error);
  const cutoffs = card.data?.bands ? { elevated: card.data.bands.elevated, high: card.data.bands.high } : undefined;
  const vegState = veg.error ? "error" : veg.data ? "ready" : vegWanted ? "loading" : "idle";

  return (
    <div className="app">
      <div className="center">
        {geometry.error ? (
          <div style={{ padding: 70 }}>
            <ErrorBox title="Could not load the patch grid" error={geometry.error} onRetry={geometry.reload} />
          </div>
        ) : geometry.data && colorOf ? (
          <ForestMap
            geometry={mapGeometry ?? geometry.data}
            colorOf={colorOf}
            viewKey={viewKey}
            opacity={opacity}
            basemap={basemap}
            showBurned={showBurned}
            selectedId={selectedId}
            onSelect={setSelectedId}
            routingActive={routingOpen}
            routePoints={routePoints}
            routeResult={routeResult}
            routeScenarioLines={routeScenarioLines}
            onRoutePoint={onRoutePoint}
            simulatedFires={simulatedFires}
            onSimulatedFire={onSimulatedFire}
            onClearSimulatedFires={clearSimulatedFires}
            perimeters={perims.data}
            fires={fires.error ? null : fires.data}
            showPerimeters={showPerims}
            showFires={showFires}
            perimFromYear={perimFrom}
            showRiskTooltip={isRisk}
            riskScoreRankMode={isRisk && layer.id === "risk"}
            showFireSpread={showFireSpread}
            fireSpread={fireSpread}
            fireSpreadStep={fireSpreadStep}
            fireSpreadIgnition={fireSpreadIgnition}
            fireSpreadPicking={pickingSpreadIgnition}
            onFireSpreadPoint={onFireSpreadPoint}
          />
        ) : (
          <div className="loading">LOADING PATCHES…</div>
        )}
      </div>

      <div className="hud-top">
        <button className="ghost menu-btn" onClick={() => setMenu(!menu)}>Layers</button>
        <div className="brand"><span className="logo" />DRYAD AI<span className="sub">/ SHAVER LAKE · {layer.module}</span></div>
        <span className="spacer" />
        <span className={`dot ${chip.tone}`} title={chip.title} />
        <span className="mono small" title={chip.title}>{chip.text}</span>
        <button className="ghost" onClick={() => setDrawer(true)} title="How the scores were built and tested">Model</button>
        <button className={`ghost ${routingOpen ? "on" : ""}`} onClick={() => {
          const opening = !routingOpen;
          setRoutingOpen(opening);
          if (opening) {
            setSelectedId(null);
            setPickingSpreadIgnition(false);
          }
          else clearRoute();
        }} title="Plan a risk-aware route">Route</button>
        <button className="ghost" onClick={() => setGuide(true)} title="Quick tour">?</button>
      </div>

      {routingOpen && (
        <SafeRoutePanel
          start={routePoints.start}
          end={routePoints.end}
          onClear={clearRoute}
          onClose={() => { setRoutingOpen(false); clearRoute(); }}
          onResult={setRouteResult}
          onScenarioRoutes={setRouteScenarioLines}
          simulatedFires={simulatedFires.map((fire) => fire.patch_id)}
        />
      )}
      {routingOpen && routeSnapError && <div className="safe-route-error errorbox">{routeSnapError}</div>}

      <aside className={`left glass ${menu ? "open" : ""}`}>
        <LayerControls
          layers={LAYERS}
          layerId={layerId}
          onLayer={setLayerId}
          mode={mode}
          onMode={(m) => { setMode(m); if (m === "live") setPlaying(false); }}
          showMode={!isRisk}
          opacity={opacity}
          onOpacity={setOpacity}
          basemap={basemap}
          onBasemap={setBasemap}
          dimLow={dimLow}
          onDimLow={setDimLow}
          showBurned={showBurned}
          onShowBurned={setShowBurned}
          legend={legendItems}
          legendNote={legendNote}
          liveNote={isRisk ? null : liveNote}
          vegNote={vegNote}
          staticNote={isM2 ? "M2 layers show one summer only" : null}
          compareOn={compare.on && !isLive && !isM2 && !isRisk}
          showRiskScoreLegend={isRisk && layer.id === "risk"}
          activeFiresOn={showFires}
          onActiveFires={setShowFires}
          activeFiresLoading={fires.loading}
          activeFiresError={fires.error?.detail ?? null}
          activeFiresCount={fires.error ? null : fires.data?.features.length ?? null}
          activeFiresUpdated={firesUpdatedAt?.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false }) ?? null}
          perimetersOn={showPerims}
          onPerimeters={setShowPerims}
          perimetersLoading={perims.loading}
          perimetersError={perims.error?.detail ?? null}
          perimetersCount={perims.data?.features.length ?? null}
          perimFromYear={perimFrom}
          onPerimFromYear={setPerimFrom}
          fireSpreadOn={showFireSpread}
          onFireSpread={(enabled) => {
            setShowFireSpread(enabled);
            if (!enabled) setPickingSpreadIgnition(false);
          }}
          fireSpreadLoading={fireSpreadLoading}
          fireSpreadError={fireSpreadError}
          fireSpreadIgnition={fireSpreadIgnition}
          fireSpreadPicking={pickingSpreadIgnition}
          fireSpreadPickingDisabled={routingOpen}
          onPickFireSpreadIgnition={setPickingSpreadIgnition}
          onSimulateFireSpread={runFireSpread}
          onClearFireSpread={clearFireSpread}
          riskScoreLegend={isRisk && layer.id === "risk" ? riskScoreRange : null}
          showRiskChangeLegend={isRisk && layer.id === "risk-change"}
          riskChangeLegend={isRisk && layer.id === "risk-change" ? riskChangeRange : null}
          fireSpreadStep={fireSpreadStep}
          fireSpreadMaxStep={fireSpreadMaxStep}
          fireSpreadPlaying={fireSpreadPlaying}
          fireSpreadSpeed={fireSpreadSpeed}
          onFireSpreadStep={(step) => {
            setFireSpreadPlaying(false);
            setFireSpreadStep(step);
          }}
          onFireSpreadPlaying={(playing) => {
            if (playing && fireSpreadStep >= fireSpreadMaxStep) setFireSpreadStep(0);
            setFireSpreadPlaying(playing);
          }}
          onFireSpreadSpeed={setFireSpreadSpeed}
          onFireSpreadRestart={() => {
            setFireSpreadStep(0);
            setFireSpreadPlaying(true);
          }}
        />
        {isRisk && risk.error && <ErrorBox title="Could not load ignition risk" error={risk.error} onRetry={risk.reload} />}
        {isRisk && (
          <ScenarioPanel
            active={scenario !== null && !scen.error && !!scen.data}
            busy={scenario !== null && scen.loading}
            error={scen.error}
            onApply={setScenario}
            onReset={() => setScenario(null)}
          />
        )}
      </aside>

      {!isRisk && (
        <div className={`bottom glass ${selectedId ? "shift" : ""}`}>
          {isM2 ? (
            <div className="tl">
              <span className="frame">M2 · SUMMER {vegFirst?.year ?? ""}</span>
              <span className="muted mono">{windowText}</span>
              <span className="exp" title="M2 layers are precomputed for one summer. The anomaly flag is an exploratory statistical detector, not a diagnosis.">EXP</span>
            </div>
          ) : timeline.error ? (
            <ErrorBox title="Could not load the timeline" error={timeline.error} onRetry={timeline.reload} />
          ) : timeline.data ? (
            <TimelineControls
              frames={frames}
              index={idx}
              onIndex={setFrameIdx}
              playing={playing}
              onPlaying={setPlaying}
              speedMs={speedMs}
              onSpeed={setSpeedMs}
              compare={compare}
              onCompare={onCompare}
              notes={timeline.data.notes}
              windowText={windowText}
              live={isLive}
            />
          ) : (
            <span className="muted mono">LOADING TIMELINE…</span>
          )}
        </div>
      )}

      {selectedId && (
        <aside className="right glass">
          {isRisk ? (
            <RiskDetails
              patchId={selectedId}
              props={riskById.get(selectedId) ?? null}
              loading={risk.loading || (!!riskScenarioInput && scen.loading)}
              onClose={() => setSelectedId(null)}
            />
          ) : (
            <PatchDetails
              patchId={selectedId}
              detail={detail.data}
              error={detail.error}
              onRetry={detail.reload}
              series={timeline.data?.patches[selectedId]}
              frames={frames}
              frameIndex={idx}
              cutoffs={cutoffs}
              veg={vegById.get(selectedId)}
              vegState={vegState}
              onOpenVeg={() => setVegWanted(true)}
              onClose={() => setSelectedId(null)}
            />
          )}
        </aside>
      )}

      {drawer && (
        <ModelCardPanel card={card.data} error={card.error} loading={card.loading} onRetry={card.reload} onClose={() => setDrawer(false)} />
      )}
      {guide && <Guide onClose={() => { localStorage.setItem("dryad_guide_seen", "1"); setGuide(false); }} />}
      <ChatbotWidget />
    </div>
  );
}
