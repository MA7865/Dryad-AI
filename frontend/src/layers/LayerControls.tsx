import type { ReactNode } from "react";
import { useState } from "react";
import type { FireSpreadRequest } from "../data/types";
import { GROUP_TITLES } from "./layerRegistry";
import type { LayerDef, LegendItem } from "./layerRegistry";

export type Basemap = "dark" | "satellite" | "streets";

interface Props {
  layers: LayerDef[];
  layerId: string;
  onLayer: (id: string) => void;
  mode: "history" | "live";
  onMode: (m: "history" | "live") => void;
  showMode?: boolean;
  opacity: number;
  onOpacity: (v: number) => void;
  basemap: Basemap;
  onBasemap: (b: Basemap) => void;
  dimLow: boolean;
  onDimLow: (v: boolean) => void;
  showBurned: boolean;
  onShowBurned: (v: boolean) => void;
  legend: LegendItem[];
  legendNote: string;
  liveNote: ReactNode;
  vegNote: ReactNode;
  staticNote: string | null;
  compareOn: boolean;
  showRiskScoreLegend: boolean;
  riskScoreLegend: { min: number; max: number } | null;
  showRiskChangeLegend: boolean;
  riskChangeLegend: { min: number; max: number; scale: number; allZero: boolean } | null;
  activeFiresOn: boolean;
  onActiveFires: (enabled: boolean) => void;
  activeFiresLoading: boolean;
  activeFiresError: string | null;
  activeFiresCount: number | null;
  activeFiresUpdated: string | null;
  perimetersOn: boolean;
  onPerimeters: (enabled: boolean) => void;
  perimetersLoading: boolean;
  perimetersError: string | null;
  perimetersCount: number | null;
  perimFromYear: number;
  onPerimFromYear: (year: number) => void;
  fireSpreadOn: boolean;
  onFireSpread: (enabled: boolean) => void;
  fireSpreadLoading: boolean;
  fireSpreadError: string | null;
  fireSpreadIgnition: { lat: number; lon: number } | null;
  fireSpreadStep: number;
  fireSpreadMaxStep: number;
  fireSpreadPlaying: boolean;
  fireSpreadSpeed: "slow" | "normal" | "fast";
  fireSpreadPicking: boolean;
  fireSpreadPickingDisabled: boolean;
  onPickFireSpreadIgnition: (picking: boolean) => void;
  onSimulateFireSpread: (request: Omit<FireSpreadRequest, "ignition_lon" | "ignition_lat">) => void;
  onFireSpreadStep: (step: number) => void;
  onFireSpreadPlaying: (playing: boolean) => void;
  onFireSpreadSpeed: (speed: "slow" | "normal" | "fast") => void;
  onFireSpreadRestart: () => void;
  onClearFireSpread: () => void;
}

const SHORT: Record<string, string> = {
  condition: "Condition",
  mortality: "Mortality",
  trend: "Trend",
  risk: "Ignition risk",
  "risk-rank": "Risk rank",
  "risk-change": "Risk change",
};

export default function LayerControls(p: Props) {
  const showMode = p.showMode !== false;
  const [targetAreaHa, setTargetAreaHa] = useState("50");
  const [windFrom, setWindFrom] = useState("0");
  const [windStrength, setWindStrength] = useState("3");
  const [seed, setSeed] = useState("42");
  const targetArea = Number(targetAreaHa);
  const direction = Number(windFrom);
  const strength = Number(windStrength);
  const randomSeed = Number(seed);
  return (
    <div className="stack">
      {showMode && (
        <>
          <div className="seg two">
            <button className={p.mode === "history" ? "on" : ""} onClick={() => p.onMode("history")} title="Browse past summers and seasons">History</button>
            <button className={p.mode === "live" ? "on" : ""} onClick={() => p.onMode("live")} title="Latest 30 days of satellite data">Live</button>
          </div>
          {p.staticNote ? <div className="note">{p.staticNote}</div> : p.liveNote}
        </>
      )}

      {(["M1", "M2", "M3"] as const).map((m) => (
        <div key={m}>
          <div className="label">{m} · {GROUP_TITLES[m]}</div>
          <div className="layers">
            {p.layers.filter((l) => l.module === m).map((l) => (
              <button key={l.id} className={`layerbtn ${p.layerId === l.id && !p.compareOn ? "on" : ""}`} onClick={() => p.onLayer(l.id)} title={`${l.module}: ${l.blurb}`}>
                {l.short ?? SHORT[l.id] ?? l.label}
              </button>
            ))}
          </div>
          {m === "M2" && p.vegNote}
        </div>
      ))}

      <div className="label">
        Legend <span className="i" title={p.compareOn ? "Difference in condition index between the two chosen frames" : p.legendNote}>i</span>
      </div>
      {p.showRiskScoreLegend ? (
        <div className="risk-score-legend">
          <div className="risk-score-gradient" />
          <div className="risk-score-extremes"><span>Lowest risk in Shaver Lake</span><span>Highest risk in Shaver Lake</span></div>
          <div className="risk-score-values">
            <span>Min risk_score: {p.riskScoreLegend ? p.riskScoreLegend.min.toFixed(4) : "—"}</span>
            <span>Max risk_score: {p.riskScoreLegend ? p.riskScoreLegend.max.toFixed(4) : "—"}</span>
          </div>
          <div className="note">Colors show rank within this area, not absolute probability.</div>
        </div>
      ) : p.showRiskChangeLegend ? (
        <div className="risk-score-legend">
          <div style={{ height: 12, borderRadius: 4, background: "linear-gradient(90deg, #2166ac, #ffffff 50%, #d73027)" }} />
          <div className="risk-score-values">
            <span>Min change: {p.riskChangeLegend ? p.riskChangeLegend.min.toFixed(4) : "—"}</span>
            <span>Max change: {p.riskChangeLegend ? p.riskChangeLegend.max.toFixed(4) : "—"}</span>
          </div>
          <div className="note">
            Symmetric color range: ±{p.riskChangeLegend ? p.riskChangeLegend.scale.toFixed(4) : "—"}
          </div>
          {p.riskChangeLegend?.allZero && <div className="note">No change under this scenario</div>}
        </div>
      ) : (
        <div className="legend">
          {p.legend.map((i) => (
            <div key={i.label} className="lg"><span className="swatch" style={{ background: i.color }} />{i.label}</div>
          ))}
        </div>
      )}
      {!p.showRiskScoreLegend && p.legendNote && <div className="note">{p.legendNote}</div>}

      <section className="m4-controls">
        <div className="label">M4 · {GROUP_TITLES.M4}</div>
        <label className="check"><input type="checkbox" checked={p.activeFiresOn} onChange={(e) => p.onActiveFires(e.target.checked)} />Active fire detections</label>
        <div className="m4-legend-entry"><span className="swatch fire-detection-swatch" />Satellite detection, not a confirmed fire</div>
        {p.activeFiresLoading && <div className="note">Loading fire detections…</div>}
        {!p.activeFiresLoading && !p.activeFiresError && p.activeFiresCount === 0 && <div className="note">No detections</div>}
        {p.activeFiresError && <div className="errorbox">{p.activeFiresError}</div>}
        {p.activeFiresCount !== null && p.activeFiresCount > 0 && <div className="note">{p.activeFiresCount} detections</div>}
        {p.activeFiresUpdated && <div className="m4-updated">Updated {p.activeFiresUpdated}</div>}

        <label className="check"><input type="checkbox" checked={p.perimetersOn} onChange={(e) => p.onPerimeters(e.target.checked)} />Historical perimeters</label>
        <div className="m4-legend-entry"><span className="swatch perimeter-swatch" />Observed burn perimeter</div>
        <label className="m4-year">From year
          <select value={p.perimFromYear} onChange={(e) => p.onPerimFromYear(Number(e.target.value))}>
            <option value={0}>All years</option>
            {Array.from({ length: 47 }, (_, index) => 1980 + index).map((year) => <option key={year} value={year}>{year} onward</option>)}
          </select>
        </label>
        {p.perimetersLoading && <div className="note">Loading perimeters…</div>}
        {p.perimetersError && <div className="errorbox">{p.perimetersError}</div>}
        {p.perimetersCount !== null && <div className="m4-updated">{p.perimetersCount} perimeters</div>}

        <label className="check"><input type="checkbox" checked={p.fireSpreadOn} onChange={(e) => p.onFireSpread(e.target.checked)} />Fire spread simulation</label>
        <div className="m4-legend-entry"><span className="swatch spread-swatch" />Simulated, not a forecast</div>
        <form className="fire-spread-form" onSubmit={(event) => {
          event.preventDefault();
          if (!p.fireSpreadIgnition) return;
          p.onSimulateFireSpread({
            target_area_km2: Math.min(50, Math.max(Number.MIN_VALUE, targetArea / 100)),
            wind_dir_deg: Math.round(Math.min(359, Math.max(0, direction))),
            wind_k: Math.min(6, Math.max(0, strength)),
            seed: Math.round(Math.min(Number.MAX_SAFE_INTEGER, Math.max(-Number.MAX_SAFE_INTEGER, randomSeed))),
          });
        }}>
          <button type="button" className={`btn${p.fireSpreadPicking ? " primary" : ""}`} disabled={p.fireSpreadPickingDisabled} onClick={() => p.onPickFireSpreadIgnition(!p.fireSpreadPicking)}>
            {p.fireSpreadPickingDisabled ? "Close route to set ignition" : p.fireSpreadPicking ? "Click map to set ignition…" : "Set ignition point"}
          </button>
          <div className="note">
            {p.fireSpreadIgnition
              ? `Ignition: ${p.fireSpreadIgnition.lat.toFixed(4)}, ${p.fireSpreadIgnition.lon.toFixed(4)}`
              : "Choose an ignition point on the map."}
          </div>
          <label>Target area (ha)
            <input type="number" min="1" max="5000" step="1" value={targetAreaHa} onChange={(e) => setTargetAreaHa(e.target.value)} />
          </label>
          <label>Wind FROM (°)
            <input type="number" min="0" max="359" step="1" value={windFrom} onChange={(e) => setWindFrom(e.target.value)} />
          </label>
          <label>Wind strength (0–6)
            <input type="number" min="0" max="6" step="0.1" value={windStrength} onChange={(e) => setWindStrength(e.target.value)} />
          </label>
          <label>Seed
            <input type="number" step="1" value={seed} onChange={(e) => setSeed(e.target.value)} />
          </label>
          <button className="btn primary" type="submit" disabled={!p.fireSpreadIgnition || p.fireSpreadLoading || !Number.isFinite(targetArea) || targetArea < 1 || targetArea > 5000 || !Number.isInteger(direction) || direction < 0 || direction > 359 || !Number.isFinite(strength) || strength < 0 || strength > 6 || !Number.isInteger(randomSeed)}>
            {p.fireSpreadLoading ? "Simulating…" : "Simulate spread"}
          </button>
          <button className="btn" type="button" onClick={p.onClearFireSpread}>Clear</button>
          {p.fireSpreadError && <div className="errorbox">{p.fireSpreadError}</div>}
          {p.fireSpreadOn && p.fireSpreadMaxStep > 0 && (
            <div className="fire-spread-playback">
              <div className="note">simulation steps, not elapsed time · step {Math.min(p.fireSpreadStep, p.fireSpreadMaxStep)} of {p.fireSpreadMaxStep}</div>
              <div className="seg">
                <button type="button" className="btn" onClick={() => p.onFireSpreadPlaying(!p.fireSpreadPlaying)}>{p.fireSpreadPlaying ? "Pause" : "Play"}</button>
                <button type="button" className="btn" onClick={p.onFireSpreadRestart}>Restart</button>
                <select aria-label="Fire spread playback speed" value={p.fireSpreadSpeed} onChange={(e) => {
                  const speed = e.target.value;
                  if (speed === "slow" || speed === "normal" || speed === "fast") p.onFireSpreadSpeed(speed);
                }}>
                  <option value="slow">Slow</option>
                  <option value="normal">Normal</option>
                  <option value="fast">Fast</option>
                </select>
              </div>
              <input
                type="range"
                min={0}
                max={p.fireSpreadMaxStep}
                step={1}
                value={Math.min(p.fireSpreadStep, p.fireSpreadMaxStep)}
                aria-label="Fire spread simulation step"
                onChange={(e) => p.onFireSpreadStep(Number(e.target.value))}
              />
            </div>
          )}
        </form>
      </section>

      <details className="more">
        <summary>DISPLAY</summary>
        <label className="check">Opacity
          <input type="range" min={0.2} max={1} step={0.05} value={p.opacity} onChange={(e) => p.onOpacity(Number(e.target.value))} />
        </label>
        <div className="seg">
          {(["dark", "satellite", "streets"] as Basemap[]).map((b) => (
            <button key={b} className={p.basemap === b ? "on" : ""} onClick={() => p.onBasemap(b)}>{b}</button>
          ))}
        </div>
        <label className="check"><input type="checkbox" checked={p.showBurned} onChange={(e) => p.onShowBurned(e.target.checked)} />Outline burned patches</label>
        <label className="check" title="Mostly patches with under 50% tree cover"><input type="checkbox" checked={p.dimLow} onChange={(e) => p.onDimLow(e.target.checked)} />Dim low-quality patches (M1 layers)</label>
      </details>

    </div>
  );
}