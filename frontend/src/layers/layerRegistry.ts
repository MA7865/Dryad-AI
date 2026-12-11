import type { LayerProps, PatchSeries, RiskProps, VegProps } from "../data/types";

export const GREY = "#BDBDBD";
const OTHER = "#7f918a";

export const BAND_COLORS: Record<string, string> = {
  Healthy: "#3B9E5A",
  "Moderate stress": "#E0A526",
  "High stress": "#C8452F",
  "Post-fire recovery": "#6B8CA6",
  "Not scored": GREY,
};
export const TREND_COLORS: Record<string, string> = {
  "Improving vs peers": "#2E7D32",
  "Stable vs peers": "#7A7A7A",
  "Declining vs peers": "#E0A526",
  Recovering: "#4A7FB5",
  "Not enough data": GREY,
};
export const RAMP = ["#FAEEDA", "#FAC775", "#EF9F27", "#BA7517", "#854F0B"];

// M3 risk bands as returned by the API (risk_band). Unknown bands fall back to grey.
export const RISK_COLORS: Record<string, string> = {
  low: "#3B9E5A",
  moderate: "#E0A526",
  high: "#C8452F",
  very_high: "#7B1E1E",
  extreme: "#7B1E1E",
  not_scored: GREY,
};

function rgb(hex: string): [number, number, number] {
  const n = parseInt(hex.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

export function mix(a: string, b: string, t: number): string {
  const [r1, g1, b1] = rgb(a);
  const [r2, g2, b2] = rgb(b);
  const m = (x: number, y: number) => Math.round(x + (y - x) * t).toString(16).padStart(2, "0");
  return `#${m(r1, r2)}${m(g1, g2)}${m(b1, b2)}`;
}

export function rampColor(p: number | null | undefined): string {
  if (p == null) return GREY;
  return RAMP[Math.min(4, Math.max(0, Math.ceil(p / 20) - 1))];
}

function scoreColor(score: number | null | undefined): string {
  if (score == null) return GREY;
  const position = Math.max(0, Math.min(1, score)) * (RAMP.length - 1);
  const lower = Math.floor(position);
  return mix(RAMP[lower], RAMP[Math.min(lower + 1, RAMP.length - 1)], position - lower);
}

function riskChangeColor(delta: number | null, scale = 1): string {
  if (delta == null) return GREY;
  const t = scale > 0 ? Math.max(-1, Math.min(1, delta / scale)) : 0;
  return t < 0
    ? mix("#ffffff", "#2166ac", -t)
    : mix("#ffffff", "#d73027", t);
}

export function diffColor(delta: number | null, scale = 40): string {
  if (delta == null) return GREY;
  const t = Math.max(-1, Math.min(1, delta / scale));
  return t < 0 ? mix("#E6E6E6", "#C8452F", -t) : mix("#E6E6E6", "#3B9E5A", t);
}

// ---- M2 vegetation helpers (palette and ranges are worked out from the data) ----
const CLASS_PALETTE = [
  "#5cffc8", "#4fa3ff", "#ffc857", "#ff8a5c", "#b48cff", "#7be37b",
  "#ff6bb5", "#3fd0d9", "#c9d65a", "#e07a7a", "#8fb0c9", "#d9a46c",
];

export interface VegStats {
  classes: { name: string; count: number; color: string }[];
  colorOf: (name: string | null | undefined) => string;
  ndviRange: number;
  ndmiRange: number;
}

export function computeVegStats(features: { properties: VegProps }[]): VegStats {
  const counts = new Map<string, number>();
  const nd: number[] = [];
  const nm: number[] = [];
  for (const f of features) {
    const p = f.properties;
    if (p.vegetation_class) counts.set(p.vegetation_class, (counts.get(p.vegetation_class) ?? 0) + 1);
    if (typeof p.ndvi_anomaly === "number") nd.push(Math.abs(p.ndvi_anomaly));
    if (typeof p.ndmi_anomaly === "number") nm.push(Math.abs(p.ndmi_anomaly));
  }
  const sorted = [...counts.entries()].sort((a, b) => b[1] - a[1]);
  const colors = new Map<string, string>();
  sorted.forEach(([name], i) => colors.set(name, i < CLASS_PALETTE.length ? CLASS_PALETTE[i] : OTHER));
  const p95 = (a: number[]) => {
    if (!a.length) return 0.1;
    a.sort((x, y) => x - y);
    return Math.max(1e-6, a[Math.floor(0.95 * (a.length - 1))]);
  };
  return {
    classes: sorted.map(([name, count]) => ({ name, count, color: colors.get(name) ?? OTHER })),
    colorOf: (n) => (n ? colors.get(n) ?? OTHER : GREY),
    ndviRange: p95(nd),
    ndmiRange: p95(nm),
  };
}

// Percentiles from the API are already 0-100.
function pct100(p: number | null | undefined): number | null {
  return p ?? null;
}

export interface ColorCtx {
  frameIndex: number;
  series?: PatchSeries;
  liveProps?: LayerProps;
  staticProps?: LayerProps;
  riskProps?: RiskProps;
  riskChangeScale?: number;
  live: boolean;
  veg?: VegProps;
  vegStats?: VegStats;
}
type Key = "health_band" | "health_index" | "mortality_percentile" | "mortality_likelihood" | "data_quality";

export function valueAt(c: ColorCtx, key: Key): string | number | null {
  const v = c.live
    ? (c.liveProps as unknown as Record<string, string | number | null | undefined> | undefined)?.[key]
    : (c.series?.[key] as (string | number | null)[] | undefined)?.[c.frameIndex];
  return v ?? null;
}

export interface LegendItem {
  color: string;
  label: string;
}
export interface LayerDef {
  id: string;
  module: "M1" | "M2" | "M3" | "M4";
  label: string;
  short?: string;
  blurb: string;
  legend: LegendItem[];
  legendFor?: (s?: VegStats) => LegendItem[];
  legendNote: string;
  color: (c: ColorCtx) => string;
}

const cut = (s: string, n = 28) => (s.length > n ? `${s.slice(0, n - 1)}…` : s);

const FLAG_COLORS: Record<string, string> = {
  negative_change_flagged: "#ff6b5a",
  not_flagged: "#3B9E5A",
  not_evaluated: GREY,
};

function divLegend(range?: number): LegendItem[] {
  const r = range && range > 0 ? range : 0.1;
  return [
    { color: diffColor(-r, r), label: `Falling (${(-r).toFixed(2)} or lower)` },
    { color: diffColor(0, r), label: "No change" },
    { color: diffColor(r, r), label: `Rising (+${r.toFixed(2)} or higher)` },
    { color: GREY, label: "Not evaluated" },
  ];
}

export const M1_LAYERS: LayerDef[] = [
  {
    id: "condition",
    module: "M1",
    label: "Condition index (relative)",
    short: "Condition",
    blurb: "Greenness and moisture compared with unburned forest in the area (0-100). Not a damage warning.",
    legend: Object.entries(BAND_COLORS).map(([label, color]) => ({ label, color })),
    legendNote: "Summer frames share one fixed scale. Autumn, winter and spring frames are relative to the same season.",
    color: (c) => BAND_COLORS[String(valueAt(c, "health_band") ?? "Not scored")] ?? GREY,
  },
  {
    id: "mortality",
    module: "M1",
    label: "Mortality likelihood (model)",
    short: "Mortality",
    blurb: "Relative likelihood that USFS aerial surveys would map tree mortality here. Summer frames only.",
    legend: [
      ...RAMP.map((color, i) => ({
        color,
        label: ["Lowest fifth", "Second fifth", "Middle fifth", "Fourth fifth", "Highest fifth"][i],
      })),
      { color: GREY, label: "Burned or not scored" },
    ],
    legendNote: "Colour is the rank within Shaver Lake, not absolute risk. The darkest fifth is still below the Sierra-wide Elevated cutoff.",
    color: (c) => rampColor(valueAt(c, "mortality_percentile") as number | null),
  },
  {
    id: "trend",
    module: "M1",
    label: "5-summer trend",
    short: "Trend",
    blurb: "Greenness trend 2022-2026 relative to similar patches. Context only.",
    legend: Object.entries(TREND_COLORS).map(([label, color]) => ({ label, color })),
    legendNote: "Not a damage warning. Refreshed once a year.",
    color: (c) => TREND_COLORS[String(c.series?.trend_label ?? c.staticProps?.trend_label ?? "Not enough data")] ?? GREY,
  },
];

const RISK_NOTE =
  "Rule-based index, not a trained model. Weights are provisional and uncalibrated. Not a probability and not a warning.";

export const M3_LAYERS: LayerDef[] = [
  {
    id: "risk",
    module: "M3",
    label: "Ignition risk index (rule-based)",
    short: "Ignition risk",
    blurb: "Relative index of a new satellite-detected fire in a 500 m patch over the next 24 h. Not a warning.",
    legend: [],
    legendNote: "Colors show rank within this area, not absolute probability.",
    color: (c) => scoreColor(c.riskProps?.risk_score),
  },
  {
    id: "risk-rank",
    module: "M3",
    label: "Risk rank within Shaver Lake",
    short: "Risk rank",
    blurb: "Rank of each scored patch among all scored patches. Shows differences when most patches share one band.",
    legend: [
      ...RAMP.map((color, i) => ({
        color,
        label: ["Lowest fifth", "Second fifth", "Middle fifth", "Fourth fifth", "Highest fifth"][i],
      })),
      { color: GREY, label: "Not scored" },
    ],
    legendNote: "Colour is rank, not absolute risk. " + RISK_NOTE,
    color: (c) => rampColor(pct100(c.riskProps?.risk_percentile)),
  },
  {
    id: "risk-change",
    module: "M3",
    label: "Risk change vs baseline",
    short: "Risk change",
    blurb: "How the weather scenario moves each patch's index relative to baseline.",
    legend: [
      { color: riskChangeColor(-1), label: "Risk decreased" },
      { color: riskChangeColor(0), label: "No change" },
      { color: riskChangeColor(1), label: "Risk increased" },
      { color: GREY, label: "Not scored" },
    ],
    legendNote: "Changes compare the selected weather scenario with baseline. A scenario is an estimate, not a forecast. " + RISK_NOTE,
    color: (c) => riskChangeColor(c.riskProps?.risk_change ?? null, c.riskChangeScale),
  },
];

export const M2_LAYERS: LayerDef[] = [
  {
    id: "veg_class",
    module: "M2",
    label: "Vegetation class (LANDFIRE)",
    short: "Vegetation",
    blurb: "LANDFIRE existing vegetation type of each patch. Reference data, not a prediction.",
    legend: [],
    legendFor: (s) => [
      ...(s?.classes.slice(0, 8).map((c) => ({ color: c.color, label: cut(c.name) })) ?? []),
      ...((s?.classes.length ?? 0) > 8 ? [{ color: OTHER, label: "Other classes" }] : []),
      { color: GREY, label: "No data" },
    ],
    legendNote: "LANDFIRE vegetation reference map. Eight most common classes shown.",
    color: (c) => c.vegStats?.colorOf(c.veg?.vegetation_class) ?? GREY,
  },
  {
    id: "veg_flag",
    module: "M2",
    label: "Anomaly flag (statistical)",
    short: "Anomaly flag",
    blurb: "Patches whose NDVI or NDMI fell unusually far below their vegetation class's history. A flag, not a diagnosis.",
    legend: [
      { color: FLAG_COLORS.negative_change_flagged, label: "Negative change flagged" },
      { color: FLAG_COLORS.not_flagged, label: "Evaluated, not flagged" },
      { color: GREY, label: "Not evaluated" },
    ],
    legendNote: "Exploratory statistical detector with provisional 5th-percentile thresholds, not validated against confirmed disturbance. Not a disease diagnosis.",
    color: (c) => FLAG_COLORS[c.veg?.detection_status ?? "not_evaluated"] ?? GREY,
  },
  {
    id: "veg_ndvi",
    module: "M2",
    label: "NDVI change vs history",
    short: "NDVI change",
    blurb: "Adjusted NDVI change relative to earlier summers. Negative means less green than expected.",
    legend: [],
    legendFor: (s) => divLegend(s?.ndviRange),
    legendNote: "Colour scale is set from the data (95th percentile of absolute change). Only eligible patches have a value.",
    color: (c) => {
      const v = c.veg?.ndvi_anomaly;
      return typeof v === "number" ? diffColor(v, c.vegStats?.ndviRange ?? 0.1) : GREY;
    },
  },
  {
    id: "veg_ndmi",
    module: "M2",
    label: "NDMI change vs history",
    short: "NDMI change",
    blurb: "Adjusted NDMI (moisture) change relative to earlier summers. Negative means drier than expected.",
    legend: [],
    legendFor: (s) => divLegend(s?.ndmiRange),
    legendNote: "Colour scale is set from the data (95th percentile of absolute change). Only eligible patches have a value.",
    color: (c) => {
      const v = c.veg?.ndmi_anomaly;
      return typeof v === "number" ? diffColor(v, c.vegStats?.ndmiRange ?? 0.1) : GREY;
    },
  },
];

export const LAYERS: LayerDef[] = [...M1_LAYERS, ...M2_LAYERS, ...M3_LAYERS];
export const GROUP_TITLES: Record<string, string> = {
  M1: "Forest health",
  M2: "Vegetation",
  M3: "Ignition risk",
  M4: "Fire monitoring",
};
export const PLACEHOLDERS: { module: string; label: string }[] = [];