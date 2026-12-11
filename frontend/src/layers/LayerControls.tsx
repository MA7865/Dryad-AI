import type { ReactNode } from "react";
import { GROUP_TITLES, PLACEHOLDERS } from "./layerRegistry";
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
      <div className="legend">
        {p.legend.map((i) => (
          <div key={i.label} className="lg"><span className="swatch" style={{ background: i.color }} />{i.label}</div>
        ))}
      </div>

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

      <div className="soon">{PLACEHOLDERS.filter((x) => x.module === "M4").map((x) => x.module).join(" · ")} <span>soon</span></div>
    </div>
  );
}