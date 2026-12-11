import { useEffect, useMemo, useState } from "react";
import { api, useAsync } from "./data/dryadApi";
import { ApiError } from "./data/dryadApi";
import ErrorBox from "./data/ErrorBox";
import type { LayerProps, RiskProps, ScenarioInput, StatusInfo, VegProps } from "./data/types";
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
import OverlayControls from "./overlays/OverlayControls";
import type { RouteWaypoint, RoutingResult } from "./data/types";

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
  const [routeResult, setRouteResult] = useState<RoutingResult | null>(null);
  const [routeSnapError, setRouteSnapError] = useState<string | null>(null);

  // M3 / M4 state
  const [scenario, setScenario] = useState<ScenarioInput | null>(null);
  const [showPerims, setShowPerims] = useState(false);
  const [showFires, setShowFires] = useState(false);
  const [perimFrom, setPerimFrom] = useState(0);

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
  const scen = useAsync(() => api.riskScenario(scenario as ScenarioInput), [scenario], isRisk && scenario !== null);
  const riskData = scenario && !scen.loading && !scen.error && scen.data ? scen.data : risk.data;
  const allOneBand = !!(isRisk && riskData && riskData.features.length > 0 &&
    new Set(riskData.features.map((f) => f.properties.risk_band)).size === 1);
  const legendNote = allOneBand && layer.id === "risk"
    ? layer.legendNote + " Every patch currently falls in the same band; Risk rank shows relative differences."
    : layer.legendNote;

  // M4 overlays, fetched only when switched on.
  const perims = useAsync(() => api.perimeters(), [], showPerims);
  const fires = useAsync(() => api.firesActive(), [], showFires);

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
  const riskById = useMemo(() => {
    const m = new Map<string, RiskProps>();
    riskData?.features.forEach((f) => m.set(f.properties.patch_id, f.properties));
    return m;
  }, [riskData]);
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
  }, [timeline.data, geometry.data, idx, layer, isM2, isRisk, compare, isLive, dimLow, liveById, staticById, riskById, vegById, vegStats]);

  const viewKey = [mode, layer.id, idx, compare.on ? `${compare.a}-${compare.b}` : "", dimLow, live.data ? "L" : "-", riskStamp, veg.data ? "V" : "-"].join("|");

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
      setRouteSnapError(reason instanceof ApiError ? reason.detail : String(reason));
    }
  };

  const clearRoute = () => {
    setRoutePoints({ start: null, end: null });
    setRouteResult(null);
    setRouteSnapError(null);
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
            geometry={geometry.data}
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
            onRoutePoint={onRoutePoint}
            perimeters={perims.data}
            fires={fires.data}
            showPerimeters={showPerims}
            showFires={showFires}
            perimFromYear={perimFrom}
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
          if (opening) setSelectedId(null);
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
        <OverlayControls
          showPerimeters={showPerims}
          onPerimeters={setShowPerims}
          fromYear={perimFrom}
          onFromYear={setPerimFrom}
          perimLoading={perims.loading}
          perimError={perims.error}
          perimCount={perims.data ? perims.data.features.length : null}
          showFires={showFires}
          onFires={setShowFires}
          fireLoading={fires.loading}
          fireError={fires.error}
          fireCount={fires.data ? fires.data.features.length : null}
        />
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
        </aside>
      )}

      {drawer && (
        <ModelCardPanel card={card.data} error={card.error} loading={card.loading} onRetry={card.reload} onClose={() => setDrawer(false)} />
      )}
      {guide && <Guide onClose={() => { localStorage.setItem("dryad_guide_seen", "1"); setGuide(false); }} />}
    </div>
  );
}