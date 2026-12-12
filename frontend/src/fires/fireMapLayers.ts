import maplibregl from "maplibre-gl";
import type { ActiveFireProps, FireKind, GeoCollection, PerimeterProps, SpreadProps } from "./fireTypes";

type AnyCollection = GeoCollection<ActiveFireProps> | GeoCollection<PerimeterProps> | GeoCollection<SpreadProps>;
type SourceData = Parameters<maplibregl.GeoJSONSource["setData"]>[0];

/** Colours are fixed per data kind so an observation is never mistaken for a simulation. */
export const FIRE_COLORS = {
  activeHigh: "#C62828", // detection, high confidence
  activeNominal: "#F57C00", // detection, nominal confidence
  perimeter: "#B58863", // observed historical perimeter (solid tan-brown, readable on dark and light basemaps)
  spread: "#8E24AA", // simulated spread (purple, dashed outline)
} as const;

const SRC = { active: "m4-active", perimeters: "m4-perimeters", spread: "m4-spread", ignition: "m4-spread-ignition" } as const;
const LAYERS: Record<FireKind, string[]> = {
  perimeters: ["m4-perimeters-fill", "m4-perimeters-line"],
  spread: ["m4-spread-fill", "m4-spread-line", "m4-spread-ignition-pt"],
  active: ["m4-active-halo", "m4-active-points"],
};
const ALL_LAYER_IDS = [...LAYERS.perimeters, ...LAYERS.spread, ...LAYERS.active]; // drawing order, bottom to top
const EMPTY = { type: "FeatureCollection", features: [] } as unknown as SourceData;

const CONF_COLOR = ["match", ["to-string", ["get", "confidence"]], "h", FIRE_COLORS.activeHigh, FIRE_COLORS.activeNominal];

// Base opacity of every paint property; the user's opacity slider multiplies these.
const BASE: Array<[string, string, number]> = [
  ["m4-active-halo", "circle-opacity", 0.25],
  ["m4-active-points", "circle-opacity", 0.95],
  ["m4-perimeters-fill", "fill-opacity", 0.2],
  ["m4-perimeters-line", "line-opacity", 0.95],
  ["m4-spread-line", "line-opacity", 0.95],
  ["m4-spread-ignition-pt", "circle-opacity", 1],
];
// Simulated patches get darker the more of the patch burned.
const SPREAD_FILL = ["interpolate", ["linear"], ["coalesce", ["get", "burned_fraction"], 1], 0, 0.15, 1, 0.6];

const NO_DATA = "Data unavailable";
const present = (v: unknown): boolean => v !== null && v !== undefined && v !== "";
const text = (v: unknown): string => (present(v) ? String(v) : NO_DATA);

function utc(iso: unknown): string {
  if (!present(iso)) return NO_DATA;
  const d = new Date(String(iso));
  return Number.isNaN(d.getTime()) ? String(iso) : `${d.toISOString().slice(0, 16).replace("T", " ")} UTC`;
}

function row(label: string, value: string): HTMLElement {
  const el = document.createElement("div");
  const b = document.createElement("b");
  b.textContent = `${label}: `;
  el.append(b, document.createTextNode(value));
  return el;
}

function popupBody(title: string, rows: Array<[string, string]>, note: string, tag?: string): HTMLElement {
  const box = document.createElement("div");
  box.className = "m4-popup";
  const h = document.createElement("div");
  h.className = "m4-popup-title";
  h.textContent = title;
  if (tag) {
    const t = document.createElement("span");
    t.className = "m4-tag m4-tag-sim";
    t.textContent = tag;
    h.append(" ", t);
  }
  box.append(h, ...rows.map(([l, v]) => row(l, v)));
  const n = document.createElement("div");
  n.className = "m4-popup-note";
  n.textContent = note;
  box.append(n);
  return box;
}

function activePopup(p: ActiveFireProps): HTMLElement {
  const conf = p.confidence === "h" ? "High" : p.confidence === "n" ? "Nominal" : text(p.confidence);
  return popupBody(
    "Satellite heat detection",
    [
      ["Observed", utc(p.observed_at)],
      ["Satellite source", text(p.source)],
      ["Confidence (source-provided)", conf],
      ["Patch", text(p.patch_id)],
      ["Data", p.data_quality === "stale" ? "Stale (the live source was unreachable)" : "Current"],
    ],
    "A heat detection from a satellite pixel (about 375 m). It is not a confirmed fire.",
  );
}

function perimeterPopup(p: PerimeterProps): HTMLElement {
  return popupBody(
    present(p.fire_name) ? String(p.fire_name) : "Unnamed fire",
    [
      ["Year", text(p.year)],
      ["Started", text(p.alarm_date)],
      ["Contained", text(p.containment_date)],
      ["Area", present(p.area_ha) ? `${Number(p.area_ha).toLocaleString(undefined, { maximumFractionDigits: 0 })} ha` : NO_DATA],
      ["Cause (as recorded)", text(p.cause)],
      ["Agency", text(p.agency)],
    ],
    "Final recorded perimeter (CAL FIRE). Observed history, not a forecast.",
  );
}

function spreadPopup(p: SpreadProps): HTMLElement {
  return popupBody(
    "Fire spread",
    [
      ["Patch", text(p.patch_id)],
      ["Reached at step", text(p.simulation_step)],
      ["Share of patch burned", present(p.burned_fraction) ? `${Math.round(Number(p.burned_fraction) * 100)} %` : NO_DATA],
      ["Model", text(p.model_version)],
      ["Generated", utc(p.generated_at)],
    ],
    "Simulated shape and direction, not a forecast. The fire area is chosen by the user, and a step is not real time.",
    "SIMULATION",
  );
}

/** Walks any GeoJSON coordinates and extends the bounds with every position found. */
function extend(b: maplibregl.LngLatBounds, c: unknown): void {
  if (!Array.isArray(c)) return;
  if (typeof c[0] === "number" && typeof c[1] === "number") b.extend([c[0], c[1]]);
  else c.forEach((x) => extend(b, x));
}

/**
 * Owns the M4 map layers: live detections, historical perimeters and the simulated spread.
 * Create it once the map exists. It survives basemap changes (map.setStyle) by re-adding its layers
 * whenever the style changes, so the caller never has to.
 */
export class FireMapLayers {
  private data: Record<FireKind, AnyCollection | null> = { active: null, perimeters: null, spread: null };
  private visible: Record<FireKind, boolean> = { active: false, perimeters: false, spread: false };
  private ignition: [number, number] | null = null;
  private opacity = 0.85;
  private popup: maplibregl.Popup | null = null;
  private pickingUntil: (() => void) | null = null;
  private busy = false;
  private static picking = false;
  private readonly onStyle = () => this.ensure();
  private readonly delegated: Array<["click" | "mouseenter" | "mouseleave", string, (e: maplibregl.MapLayerMouseEvent) => void]> = [];

  /** True while the user is choosing an ignition point on the map. The patch-click handler should ignore clicks then. */
  static isPicking(): boolean {
    return FireMapLayers.picking;
  }

  constructor(private readonly map: maplibregl.Map) {
    this.ensure();
    // 'styledata' also fires for diffed style changes (which 'style.load' does not), so listen to both.
    map.on("styledata", this.onStyle);
    map.on("style.load", this.onStyle);
    this.listen("m4-active-points", (f) => activePopup(f.properties as ActiveFireProps));
    this.listen("m4-perimeters-fill", (f) => perimeterPopup(f.properties as PerimeterProps));
    this.listen("m4-spread-fill", (f) => spreadPopup(f.properties as SpreadProps));
  }

  private listen(layerId: string, body: (f: maplibregl.MapGeoJSONFeature) => HTMLElement): void {
    const click = (e: maplibregl.MapLayerMouseEvent) => {
      if (FireMapLayers.picking) return;
      const f = e.features?.[0];
      if (!f) return;
      this.popup?.remove();
      this.popup = new maplibregl.Popup({ maxWidth: "280px" }).setLngLat(e.lngLat).setDOMContent(body(f)).addTo(this.map);
    };
    const enter = () => {
      if (!FireMapLayers.picking) this.map.getCanvas().style.cursor = "pointer";
    };
    const leave = () => {
      if (!FireMapLayers.picking) this.map.getCanvas().style.cursor = "";
    };
    this.map.on("click", layerId, click);
    this.map.on("mouseenter", layerId, enter);
    this.map.on("mouseleave", layerId, leave);
    this.delegated.push(["click", layerId, click], ["mouseenter", layerId, enter], ["mouseleave", layerId, leave]);
  }

  /** Adds any missing source or layer. Safe to call at any time; does nothing if the style is not ready. */
  private ensure(): void {
    if (this.busy) return; // adding or moving a layer raises style events; the outer call already handles them
    this.busy = true;
    const m = this.map;
    try {
      let added = false;
      const src = (id: string, data: AnyCollection | null) => {
        if (!m.getSource(id)) {
          m.addSource(id, { type: "geojson", data: (data ?? EMPTY) as SourceData });
          added = true;
        }
      };
      src(SRC.active, this.data.active);
      src(SRC.perimeters, this.data.perimeters);
      src(SRC.spread, this.data.spread);
      src(SRC.ignition, null);
      if (added && this.ignition) this.pushIgnition();

      const lay = (spec: maplibregl.LayerSpecification) => {
        if (!m.getLayer(spec.id)) {
          m.addLayer(spec);
          added = true;
        }
      };
      lay({ id: "m4-perimeters-fill", type: "fill", source: SRC.perimeters, paint: { "fill-color": FIRE_COLORS.perimeter, "fill-opacity": 0.2 } });
      lay({ id: "m4-perimeters-line", type: "line", source: SRC.perimeters, paint: { "line-color": FIRE_COLORS.perimeter, "line-width": 1.8, "line-opacity": 0.95 } });
      lay({ id: "m4-spread-fill", type: "fill", source: SRC.spread, paint: { "fill-color": FIRE_COLORS.spread, "fill-opacity": SPREAD_FILL as never } });
      lay({
        id: "m4-spread-line", type: "line", source: SRC.spread,
        paint: { "line-color": "#6A1B9A", "line-width": 1.2, "line-opacity": 0.95, "line-dasharray": [2, 1.5] },
      });
      lay({
        id: "m4-spread-ignition-pt", type: "circle", source: SRC.ignition,
        paint: { "circle-radius": 6, "circle-color": "#6A1B9A", "circle-stroke-color": "#ffffff", "circle-stroke-width": 2 },
      });
      lay({
        id: "m4-active-halo", type: "circle", source: SRC.active,
        paint: { "circle-radius": 12, "circle-color": CONF_COLOR as never, "circle-opacity": 0.25, "circle-blur": 0.6 },
      });
      lay({
        id: "m4-active-points", type: "circle", source: SRC.active,
        paint: { "circle-radius": 5, "circle-color": CONF_COLOR as never, "circle-stroke-color": "#ffffff", "circle-stroke-width": 1.2, "circle-opacity": 0.95 },
      });
      // Keep M4 above every other layer (the patch layers of M1 to M3 are added later and would cover it).
      const stack = m.getStyle().layers;
      if (added || stack[stack.length - 1]?.id !== ALL_LAYER_IDS[ALL_LAYER_IDS.length - 1]) {
        ALL_LAYER_IDS.forEach((id) => m.moveLayer(id));
      }
      if (added) {
        this.syncVisibility();
        this.syncOpacity();
      }
    } catch {
      /* the style is still loading; this runs again on the next style event */
    } finally {
      this.busy = false;
    }
  }

  private syncVisibility(): void {
    (Object.keys(LAYERS) as FireKind[]).forEach((k) =>
      LAYERS[k].forEach((id) => {
        if (this.map.getLayer(id)) this.map.setLayoutProperty(id, "visibility", this.visible[k] ? "visible" : "none");
      }),
    );
  }

  private syncOpacity(): void {
    const o = this.opacity;
    BASE.forEach(([id, prop, base]) => {
      if (this.map.getLayer(id)) this.map.setPaintProperty(id, prop, base * o);
    });
    if (this.map.getLayer("m4-spread-fill")) {
      this.map.setPaintProperty("m4-spread-fill", "fill-opacity", ["*", o, SPREAD_FILL] as never);
    }
  }

  private pushIgnition(): void {
    const s = this.map.getSource(SRC.ignition) as maplibregl.GeoJSONSource | undefined;
    if (!s) return;
    const features = this.ignition ? [{ type: "Feature", properties: {}, geometry: { type: "Point", coordinates: this.ignition } }] : [];
    s.setData({ type: "FeatureCollection", features } as unknown as SourceData);
  }

  /** Replace the data of one layer (null clears it). */
  setData(kind: FireKind, data: AnyCollection | null): void {
    this.data[kind] = data;
    const s = this.map.getSource(SRC[kind]) as maplibregl.GeoJSONSource | undefined;
    s?.setData((data ?? EMPTY) as SourceData);
  }

  setVisible(kind: FireKind, visible: boolean): void {
    this.visible[kind] = visible;
    this.syncVisibility();
    if (!visible) this.popup?.remove();
  }

  setOpacity(value: number): void {
    this.opacity = Math.max(0.1, Math.min(1, value));
    this.syncOpacity();
  }

  /** Marks the ignition point of the simulated fire (null removes the marker). */
  setIgnition(lonLat: [number, number] | null): void {
    this.ignition = lonLat;
    this.pushIgnition();
  }

  /** Moves the map to show everything in one layer. */
  zoomTo(kind: FireKind): void {
    const d = this.data[kind];
    if (!d || d.features.length === 0) return;
    const b = new maplibregl.LngLatBounds();
    d.features.forEach((f) => extend(b, f.geometry?.coordinates));
    if (!b.isEmpty()) this.map.fitBounds(b, { padding: 60, maxZoom: 13, duration: 600 });
  }

  /** Lets the user click the map once to choose a point. Resolves with [lon, lat], or null if cancelled (Escape). */
  pickPoint(): Promise<[number, number] | null> {
    this.cancelPick();
    return new Promise((resolve) => {
      const canvas = this.map.getCanvas();
      FireMapLayers.picking = true;
      canvas.style.cursor = "crosshair";
      const finish = (value: [number, number] | null) => {
        this.map.off("click", onClick);
        window.removeEventListener("keydown", onKey);
        canvas.style.cursor = "";
        this.pickingUntil = null;
        // Other click handlers on this same click still see "picking"; release it afterwards.
        setTimeout(() => {
          FireMapLayers.picking = false;
        }, 0);
        resolve(value);
      };
      const onClick = (e: maplibregl.MapMouseEvent) => finish([e.lngLat.lng, e.lngLat.lat]);
      const onKey = (e: KeyboardEvent) => {
        if (e.key === "Escape") finish(null);
      };
      this.map.on("click", onClick);
      window.addEventListener("keydown", onKey);
      this.pickingUntil = () => finish(null);
    });
  }

  cancelPick(): void {
    this.pickingUntil?.();
  }

  /** Stops listening and removes the layers. */
  destroy(): void {
    this.cancelPick();
    this.popup?.remove();
    this.map.off("styledata", this.onStyle);
    this.map.off("style.load", this.onStyle);
    this.delegated.forEach(([type, id, fn]) => this.map.off(type, id, fn));
    try {
      ALL_LAYER_IDS.forEach((id) => this.map.getLayer(id) && this.map.removeLayer(id));
      Object.values(SRC).forEach((id) => this.map.getSource(id) && this.map.removeSource(id));
    } catch {
      /* the map is already gone */
    }
  }
}
