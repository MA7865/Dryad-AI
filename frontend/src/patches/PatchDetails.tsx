import { useState } from "react";
import ErrorBox from "../data/ErrorBox";
import type { ApiError } from "../data/dryadApi";
import type { Frame, PatchDetail, PatchSeries, VegProps } from "../data/types";
import { BAND_COLORS } from "../layers/layerRegistry";

interface Props {
  patchId: string;
  detail: PatchDetail | null;
  error: ApiError | null;
  onRetry: () => void;
  series?: PatchSeries;
  frames: Frame[];
  frameIndex: number;
  cutoffs?: { elevated: number; high: number };
  veg?: VegProps | null;
  vegState: "idle" | "loading" | "error" | "ready";
  onOpenVeg: () => void;
  onClose: () => void;
}

const SERIES = [
  { key: "health_index", label: "Condition", digits: 0 },
  { key: "ndvi", label: "NDVI", digits: 2 },
  { key: "ndmi", label: "NDMI", digits: 2 },
  { key: "mortality_likelihood", label: "Mortality", digits: 3 },
] as const;

const ARROWS: Record<string, string> = {
  "Improving vs peers": "↑", "Stable vs peers": "→", "Declining vs peers": "↓", Recovering: "↗", "Not enough data": "–",
};
const MORT_COLORS: Record<string, string> = { Lower: "#5cffc8", Elevated: "#ffc857", High: "#ff6b5a" };
const FLAG_TEXT: Record<string, string> = { negative_change_flagged: "Flagged", not_flagged: "Not flagged", not_evaluated: "Not evaluated" };
const FLAG_PILL: Record<string, string> = { negative_change_flagged: "#ff6b5a", not_flagged: "#5cffc8", not_evaluated: "#7f918a" };
const fmt = (v: number | null | undefined, d: number) => (v == null ? "–" : v.toFixed(d));

function mortBand(v: number | null | undefined, cut?: { elevated: number; high: number }) {
  if (v == null || !cut) return null;
  return v >= cut.high ? "High" : v >= cut.elevated ? "Elevated" : "Lower";
}

function Pill({ text, color }: { text: string; color: string }) {
  return <span className="pill" style={{ background: color }}>{text}</span>;
}

function LineChart({ frames, values, current, digits }: { frames: Frame[]; values: (number | null)[]; current: number; digits: number }) {
  const W = 330, H = 130, L = 36, R = 8, T = 10, B = 22;
  const nums = values.filter((v): v is number => v != null);
  if (nums.length === 0) return <p className="muted">No values for this series.</p>;
  let lo = Math.min(...nums), hi = Math.max(...nums);
  if (hi - lo < 1e-9) { lo -= 1; hi += 1; }
  const pad = (hi - lo) * 0.12;
  lo -= pad; hi += pad;
  const n = Math.max(1, frames.length - 1);
  const x = (i: number) => L + (i * (W - L - R)) / n;
  const y = (v: number) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  const paths: string[] = [];
  let cur = "";
  values.forEach((v, i) => {
    if (v == null) { if (cur) paths.push(cur); cur = ""; }
    else cur += `${cur ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
  });
  if (cur) paths.push(cur);
  const txt = { fontSize: 10, fill: "#7f918a", fontFamily: "ui-monospace, Consolas, monospace" };
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label="Series over time">
      <line x1={L} x2={W - R} y1={H - B} y2={H - B} stroke="#24352f" />
      <text x={2} y={T + 8} {...txt}>{hi.toFixed(digits)}</text>
      <text x={2} y={H - B} {...txt}>{lo.toFixed(digits)}</text>
      <text x={L} y={H - 6} {...txt}>{frames[0]?.year}</text>
      <text x={W - R} y={H - 6} textAnchor="end" {...txt}>{frames[frames.length - 1]?.year}</text>
      <line x1={x(current)} x2={x(current)} y1={T} y2={H - B} stroke="#e6f1ec" strokeOpacity="0.6" strokeDasharray="3 3" />
      {paths.map((d, k) => <path key={k} d={d} fill="none" stroke="#5cffc8" strokeWidth="1.5" />)}
      {values.map((v, i) =>
        v == null ? null : (
          <circle key={i} cx={x(i)} cy={y(v)} r={i === current ? 4.5 : 2.5}
            fill={frames[i].season === "summer" ? "#5cffc8" : "#070b0f"} stroke="#5cffc8" strokeWidth="1" />
        ),
      )}
    </svg>
  );
}

function Sparkline({ values }: { values: (number | null)[] }) {
  const nums = values.filter((v): v is number => v != null);
  if (nums.length < 2) return null;
  const lo = Math.min(...nums), span = Math.max(...nums) - lo || 1;
  const pts = values
    .map((v, i) => (v == null ? null : `${4 + (i * 112) / (values.length - 1)},${24 - ((v - lo) / span) * 20}`))
    .filter(Boolean).join(" ");
  return (
    <svg width="120" height="28" viewBox="0 0 120 28" aria-label="Condition index by summer">
      <polyline points={pts} fill="none" stroke="#5cffc8" strokeWidth="1.5" />
    </svg>
  );
}

export default function PatchDetails(p: Props) {
  const [which, setWhich] = useState<(typeof SERIES)[number]["key"]>("health_index");
  const d = p.detail && p.detail.patch_id === p.patchId ? p.detail : null;
  const frame = p.frames[p.frameIndex];
  const s = p.series;
  const lk = s?.mortality_likelihood[p.frameIndex] ?? null;
  const pc = s?.mortality_percentile[p.frameIndex] ?? null;
  const band = mortBand(lk, p.cutoffs);
  const idxNow = s?.health_index[p.frameIndex] ?? null;
  const bandNow = s?.health_band[p.frameIndex] ?? null;
  const chosen = SERIES.find((x) => x.key === which) ?? SERIES[0];
  const live = d?.live ?? null;
  const v = p.veg ?? null;
  const flag = v?.detection_status ?? "not_evaluated";
  const px = (v as unknown as { valid_pixel_count?: number | null } | null)?.valid_pixel_count;

  // Facts that explain a "not evaluated" patch (taken from the fields M2 supplies).
  const reasons: string[] = [];
  if (v && flag === "not_evaluated") {
    if (v.burn_status && v.burn_status !== "unburned") reasons.push(`burn status ${v.burn_status}`);
    if (!v.vegetation_class) reasons.push("no vegetation class");
    else if (v.ndvi_threshold == null) reasons.push("no threshold for its vegetation class");
    if (v.anomaly_eligible === false) reasons.push("not eligible for detection");
  }

  return (
    <div>
      <div className="pd-head">
        <div>
          <div className="label" style={{ margin: 0 }}>Patch</div>
          <div className="mono big">{p.patchId}</div>
        </div>
        <button className="x" onClick={p.onClose} aria-label="Close">×</button>
      </div>

      {p.error && <ErrorBox title="Could not load this patch" error={p.error} onRetry={p.onRetry} />}
      {!d && !p.error && <p className="muted">Loading…</p>}

      {d && (
        <>
          <div className="chips">
            <span className="chip2">{d.burn_status}</span>
            <span className="chip2">quality {d.data_quality}</span>
            {frame && <span className="chip2 acc">{frame.label.replace(/ \(.*\)/, "")}</span>}
            {flag === "negative_change_flagged" && (
              <span className="chip2 warn" title="M2 statistical flag: unusually negative NDVI or NDMI change. Not a diagnosis.">M2 flag</span>
            )}
          </div>

          <div className="stats">
            <div className="stat" title="Relative likelihood that USFS aerial surveys would map tree mortality here. P = rank among Shaver Lake patches.">
              <div className="label">Mortality</div>
              <div className="num">{fmt(lk, 3)}</div>
              <div className="sub">
                {frame?.season !== "summer" ? "summer only"
                  : lk == null ? "not scored"
                  : <>{band && <Pill text={band} color={MORT_COLORS[band]} />}{pc != null && <span className="mono">P{pc.toFixed(0)}</span>}</>}
              </div>
            </div>
            <div className="stat" title="Greenness and moisture compared with unburned forest in the area (0-100).">
              <div className="label">Condition</div>
              <div className="num">{idxNow == null ? "–" : idxNow.toFixed(0)}<small>/100</small></div>
              <div className="sub">{bandNow && <Pill text={bandNow} color={BAND_COLORS[bandNow] ?? "#BDBDBD"} />}</div>
            </div>
            <div className="stat" title="Greenness (vegetation index)">
              <div className="label">NDVI</div>
              <div className="num">{fmt(s?.ndvi[p.frameIndex], 2)}</div>
            </div>
            <div className="stat" title="Canopy moisture index">
              <div className="label">NDMI</div>
              <div className="num">{fmt(s?.ndmi[p.frameIndex], 2)}</div>
            </div>
          </div>

          <div className="trend" title="Greenness trend over five summers relative to similar patches. Context only.">
            <div>
              <div className="label" style={{ margin: 0 }}>5-summer trend</div>
              <div className="mono">{ARROWS[d.trend_label] ?? "–"} {d.trend_label.replace(" vs peers", "")}</div>
              <div className="muted">{d.trend_slope == null ? "" : `${d.trend_slope} pts/yr`}</div>
            </div>
            <Sparkline values={d.history.map((h) => h.health_index)} />
          </div>

          <div className="label">Over time</div>
          <div className="seg" style={{ marginBottom: 6 }}>
            {SERIES.map((x) => (
              <button key={x.key} className={which === x.key ? "on" : ""} onClick={() => setWhich(x.key)}>{x.label}</button>
            ))}
          </div>
          {s ? <LineChart frames={p.frames} values={s[chosen.key]} current={p.frameIndex} digits={chosen.digits} /> : <p className="muted">–</p>}

          <details
            className="more"
            onToggle={(e) => { if ((e.currentTarget as HTMLDetailsElement).open) p.onOpenVeg(); }}
          >
            <summary>VEGETATION · M2</summary>
            {(p.vegState === "loading" || p.vegState === "idle") && <p className="muted">Loading M2 layer…</p>}
            {p.vegState === "error" && <p className="muted">M2 layer unavailable.</p>}
            {p.vegState === "ready" && (v ? (
              <>
                <div className="kv"><span>Class</span><span className="mono">{v.vegetation_class ?? "–"}</span></div>
                <div className="kv"><span>Class evidence</span><span className="mono">{px == null ? "–" : `${px} reference pixel${px === 1 ? "" : "s"}`}</span></div>
                <div className="kv"><span>Anomaly flag</span><span><Pill text={FLAG_TEXT[flag] ?? flag} color={FLAG_PILL[flag] ?? "#7f918a"} /></span></div>
                <div className="kv"><span>NDVI change</span><span className="mono">{fmt(v.ndvi_anomaly, 3)}{v.ndvi_flag ? " ▼" : ""}</span></div>
                <div className="kv"><span>NDMI change</span><span className="mono">{fmt(v.ndmi_anomaly, 3)}{v.ndmi_flag ? " ▼" : ""}</span></div>
                <div className="kv"><span>Summer {v.year ?? ""} NDVI / NDMI</span><span className="mono">{fmt(v.NDVI, 2)} / {fmt(v.NDMI, 2)}</span></div>
                {flag === "not_evaluated" && (
                  <p className="muted">Not evaluated: {reasons.length ? reasons.join("; ") : "reason not provided by M2"}.</p>
                )}
                <p className="muted">Exploratory statistical flag on unusually negative change. Not a diagnosis or confirmed disturbance.</p>
              </>
            ) : <p className="muted">No M2 record for this patch.</p>)}
          </details>

          <details className="more">
            <summary>LIVE WINDOW</summary>
            {live ? (
              <>
                <div className="kv"><span>Window</span><span className="mono">{live.window_start} → {live.window_end}</span></div>
                <div className="kv"><span>Condition</span><span className="mono">{live.health_index ?? "–"} {live.health_band}</span></div>
                <div className="kv"><span>NDVI / NDMI</span><span className="mono">{fmt(live.ndvi, 2)} / {fmt(live.ndmi, 2)}</span></div>
                <div className="kv"><span>Clear obs / quality</span><span className="mono">{live.obs_count ?? "–"} / {live.data_quality}</span></div>
                <div className="kv"><span>Mortality (last summer)</span>
                  <span className="mono">{live.mortality_likelihood == null ? (live.model_status ?? "–") : `${live.mortality_likelihood.toFixed(3)} ${live.mortality_band ?? ""}`}</span></div>
              </>
            ) : <p className="muted">Live values unavailable.</p>}
          </details>

          <details className="more">
            <summary>ABOUT</summary>
            <p style={{ lineHeight: 1.5 }}>{d.explanation}</p>
            <p className="muted">Context, not a diagnosis or damage warning. Mortality is relative to surveyed forest, not a real-world probability.
              {live?.mortality_model_version && ` Model ${live.mortality_model_version}, climate year ${live.mortality_climate_year ?? "–"} (latest available).`}</p>
          </details>
        </>
      )}
    </div>
  );
}