import { useState, type ReactNode } from "react";
import type { FireLayersApi, Slice } from "./useFireLayers";
import { FIRE_COLORS } from "./fireMapLayers";
import { STUDY_BOUNDS } from "./fireTypes";
import "./fire.css";

const clock = (d: Date | null): string => (d ? d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "");

function Row(p: { title: string; tag: "Observed" | "Simulation"; info: string; checked: boolean; onToggle: () => void; children?: ReactNode }) {
  return (
    <div className="m4-row">
      <label className="m4-head">
        <input type="checkbox" checked={p.checked} onChange={p.onToggle} />
        <span className="m4-title">{p.title}</span>
        <span className={`m4-tag ${p.tag === "Observed" ? "m4-tag-obs" : "m4-tag-sim"}`}>{p.tag}</span>
        <span className="i" title={p.info}>i</span>
      </label>
      {p.checked && <div className="m4-body">{p.children}</div>}
    </div>
  );
}

function Status<P>(p: { slice: Slice<P>; what: string; empty: string; onRetry?: () => void }) {
  const { slice } = p;
  if (slice.status === "loading" && !slice.data) return <div className="m4-note">Loading {p.what}…</div>;
  if (slice.status === "error" && !slice.data) {
    return (
      <div className="m4-error" role="alert">
        {slice.error ?? "Could not load this layer."}
        {p.onRetry && <button className="m4-link" onClick={p.onRetry}>Retry</button>}
      </div>
    );
  }
  if (slice.data && slice.data.features.length === 0) return <div className="m4-note">{p.empty}</div>;
  return null;
}

const num = (s: string): number => (s.trim() === "" ? NaN : Number(s));

export default function FireControls({ fire }: { fire: FireLayersApi }) {
  const [lon, setLon] = useState("");
  const [lat, setLat] = useState("");
  const [area, setArea] = useState("5");
  const [useWind, setUseWind] = useState(false);
  const [windFrom, setWindFrom] = useState("270");
  const [windK, setWindK] = useState("1");
  const [formError, setFormError] = useState<string | null>(null);
  const [picking, setPicking] = useState(false);

  const nActive = fire.active.data?.features.length ?? 0;

  async function pick() {
    setPicking(true);
    const p = await fire.pickPoint();
    setPicking(false);
    if (p) {
      setLon(p[0].toFixed(5));
      setLat(p[1].toFixed(5));
      setFormError(null);
    }
  }

  function run() {
    const lo = num(lon), la = num(lat), ar = num(area), wd = num(windFrom), k = num(windK);
    const b = STUDY_BOUNDS;
    if (!Number.isFinite(lo) || !Number.isFinite(la)) return setFormError("Choose an ignition point: click “Pick on map” or type longitude and latitude.");
    if (lo < b.west || lo > b.east || la < b.south || la > b.north) return setFormError("The ignition point must be inside the Shaver Lake study area.");
    if (!Number.isFinite(ar) || ar <= 0 || ar > 50) return setFormError("Fire area must be between 0 and 50 km².");
    if (useWind) {
      if (!Number.isFinite(wd) || wd < 0 || wd > 360) return setFormError("Wind direction must be between 0 and 360 degrees.");
      if (!Number.isFinite(k) || k < 0 || k > 6) return setFormError("Wind strength must be between 0 and 6.");
    }
    setFormError(null);
    void fire.runSpread({
      ignition_lon: lo,
      ignition_lat: la,
      target_area_km2: ar,
      ...(useWind ? { wind_dir_deg: wd, wind_k: k } : {}),
    });
  }

  return (
    <div className="stack m4">
      <div className="label">Fire monitoring (M4)</div>

      <Row
        title="Live heat detections"
        tag="Observed"
        info="Satellite thermal detections (NASA FIRMS, VIIRS, near-real-time). A detection is not a confirmed fire. Data arrives a few hours after each satellite pass."
        checked={fire.enabled.active}
        onToggle={() => fire.toggle("active")}
      >
        <Status slice={fire.active} what="detections" onRetry={() => fire.reload("active")}
          empty="No satellite heat detections in the study area since yesterday (UTC). That is normal in quiet periods." />
        {fire.active.data && (
          <div className="m4-note">
            {nActive} detection{nActive === 1 ? "" : "s"} · updated {clock(fire.active.updatedAt)} · refreshes every 10 min
            {fire.active.data.features.some((f) => f.properties.data_quality === "stale") && " · showing stale data"}
          </div>
        )}
        {fire.active.data && fire.active.error && (
          <div className="m4-error" role="alert">
            Refresh failed: {fire.active.error} Showing data from {clock(fire.active.updatedAt)}.
            <button className="m4-link" onClick={() => fire.reload("active")}>Retry</button>
          </div>
        )}
        {nActive > 0 && <button className="m4-link" onClick={() => fire.zoomTo("active")}>Zoom to detections</button>}
        <div className="legend">
          <div className="lg"><span className="swatch m4-dot" style={{ background: FIRE_COLORS.activeHigh }} />High confidence</div>
          <div className="lg"><span className="swatch m4-dot" style={{ background: FIRE_COLORS.activeNominal }} />Nominal confidence</div>
        </div>
      </Row>

      <Row
        title="Historical fire perimeters"
        tag="Observed"
        info="Final recorded perimeters of past fires (CAL FIRE) that overlap the study area. History, not a forecast."
        checked={fire.enabled.perimeters}
        onToggle={() => fire.toggle("perimeters")}
      >
        <Status slice={fire.perimeters} what="perimeters" onRetry={() => fire.reload("perimeters")}
          empty="No recorded fire perimeters overlap the study area." />
        {fire.perimeters.data && fire.perimeters.data.features.length > 0 && (
          <div className="m4-note">{fire.perimeters.data.features.length} past fires · click one for details</div>
        )}
        <div className="legend">
          <div className="lg"><span className="swatch" style={{ background: FIRE_COLORS.perimeter }} />Recorded perimeter</div>
        </div>
      </Row>

      <Row
        title="Simulated fire spread"
        tag="Simulation"
        info="A what-if: a simplified model grows a fire of the area you choose from the ignition point you choose, optionally with wind. It shows shape and direction only. It is not a forecast and does not predict size or timing."
        checked={fire.enabled.spread}
        onToggle={() => fire.toggle("spread")}
      >
        <div className="m4-warn">SIMULATION · what-if, not a forecast. Tested on 12 past fires: wind adds only a modest, inconsistent gain over a round fire.</div>
        <div className="m4-form">
          <div className="m4-two">
            <label>Longitude<input inputMode="decimal" value={lon} onChange={(e) => setLon(e.target.value)} placeholder="-119.37" /></label>
            <label>Latitude<input inputMode="decimal" value={lat} onChange={(e) => setLat(e.target.value)} placeholder="37.10" /></label>
          </div>
          <button className="m4-btn" onClick={() => void pick()} disabled={picking}>
            {picking ? "Click the map… (Esc cancels)" : "Pick on map"}
          </button>
          <label>Fire area (km², you choose it)
            <input inputMode="decimal" value={area} onChange={(e) => setArea(e.target.value)} />
          </label>
          <label className="check"><input type="checkbox" checked={useWind} onChange={(e) => setUseWind(e.target.checked)} />Add wind</label>
          {useWind && (
            <div className="m4-two">
              <label>Wind from (°)<input inputMode="decimal" value={windFrom} onChange={(e) => setWindFrom(e.target.value)} title="Direction the wind blows FROM: 0 north, 90 east, 180 south, 270 west" /></label>
              <label>Strength (0–6)<input inputMode="decimal" value={windK} onChange={(e) => setWindK(e.target.value)} title="1 was the best setting on the 12-fire tune set" /></label>
            </div>
          )}
          {formError && <div className="m4-error" role="alert">{formError}</div>}
          <div className="m4-actions">
            <button className="m4-btn m4-primary" onClick={run} disabled={fire.spread.status === "loading"}>
              {fire.spread.status === "loading" ? "Running…" : "Run simulation"}
            </button>
            <button className="m4-btn" onClick={fire.clearSpread} disabled={!fire.spread.data && fire.spread.status !== "error"}>Clear</button>
          </div>
        </div>
        {fire.spread.status === "error" && !fire.spread.data && <div className="m4-error" role="alert">{fire.spread.error}</div>}
        {fire.spread.data && (
          <div className="m4-note">
            {fire.spread.data.features.length} patches reached · darker = more of the patch burned · a step is not real time
          </div>
        )}
        <div className="legend">
          <div className="lg"><span className="swatch m4-sim" style={{ background: FIRE_COLORS.spread }} />Simulated spread (dashed outline)</div>
        </div>
      </Row>

      <label className="check">Fire layer opacity
        <input type="range" min={0.2} max={1} step={0.05} value={fire.opacity} onChange={(e) => fire.setOpacity(Number(e.target.value))} />
      </label>
    </div>
  );
}
