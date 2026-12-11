import { useState } from "react";
import type { ApiError } from "../data/dryadApi";
import type { ScenarioInput } from "../data/types";

const ZERO: ScenarioInput = { delta_temp_c: 0, delta_wind_pct: 0, delta_precip_pct: 0 };
const PRESETS: { label: string; value: ScenarioInput }[] = [
  { label: "Baseline", value: ZERO },
  { label: "Warmer", value: { delta_temp_c: 5, delta_wind_pct: 0, delta_precip_pct: 0 } },
  { label: "Windier", value: { delta_temp_c: 0, delta_wind_pct: 50, delta_precip_pct: 0 } },
  { label: "Hot, windy, drier", value: { delta_temp_c: 5, delta_wind_pct: 50, delta_precip_pct: -50 } },
];

const signed = (n: number) => (n > 0 ? `+${n}` : String(n));
const same = (a: ScenarioInput, b: ScenarioInput) =>
  a.delta_temp_c === b.delta_temp_c && a.delta_wind_pct === b.delta_wind_pct && a.delta_precip_pct === b.delta_precip_pct;

interface Props {
  active: boolean;
  busy: boolean;
  error: ApiError | null;
  onApply: (s: ScenarioInput) => void;
  onReset: () => void;
}

export default function ScenarioPanel(p: Props) {
  const [s, setS] = useState<ScenarioInput>(ZERO);
  const set = (k: keyof ScenarioInput, v: number) => setS((c) => ({ ...c, [k]: v }));

  return (
    <div className="stack" style={{ marginTop: 14 }}>
      <div className="label">What-if weather</div>
      <div className="seg">
        {PRESETS.map((preset) => (
          <button key={preset.label} className={same(s, preset.value) ? "on" : ""} onClick={() => setS(preset.value)}>
            {preset.label}
          </button>
        ))}
      </div>
      <label className="check">Temperature {signed(s.delta_temp_c)} °C
        <input type="range" min={-10} max={10} step={0.5} value={s.delta_temp_c} onChange={(e) => set("delta_temp_c", Number(e.target.value))} />
      </label>
      <label className="check">Wind {signed(s.delta_wind_pct)}%
        <input type="range" min={-50} max={100} step={5} value={s.delta_wind_pct} onChange={(e) => set("delta_wind_pct", Number(e.target.value))} />
      </label>
      <label className="check">Precipitation {signed(s.delta_precip_pct)}%
        <input type="range" min={-100} max={100} step={5} value={s.delta_precip_pct} onChange={(e) => set("delta_precip_pct", Number(e.target.value))} />
      </label>
      <div style={{ display: "flex", gap: 8 }}>
        <button className="btn" disabled={p.busy} onClick={() => p.onApply({ ...s })}>{p.busy ? "Computing…" : "Apply scenario"}</button>
        <button className="btn" disabled={p.busy} onClick={() => { setS(ZERO); p.onReset(); }}>Reset</button>
      </div>
      {p.error && <div className="note">{p.error.detail}</div>}
      <div className="note">
        {p.active
          ? "Showing scenario scores. Switch to Risk change to see how each patch moved."
          : "Estimate only. Vapour pressure stays at baseline while temperature changes, and VPD is recomputed."}
      </div>
    </div>
  );
}
