import { useCallback, useEffect, useRef, useState } from "react";
import type maplibregl from "maplibre-gl";
import { FireApiError, fetchActiveFires, fetchPerimeters, postFireSpread } from "./fireApi";
import { FireMapLayers } from "./fireMapLayers";
import type { ActiveFireProps, FireKind, GeoCollection, PerimeterProps, SpreadProps, SpreadRequest } from "./fireTypes";

/** How often live detections are re-requested while the tab is visible. NASA's near-real-time feed updates every few minutes at most. */
export const LIVE_REFRESH_MS = 10 * 60 * 1000;

export type LoadStatus = "idle" | "loading" | "ready" | "error";

export interface Slice<P> {
  status: LoadStatus;
  data: GeoCollection<P> | null;
  /** Set when the last request failed. If data is also set, the map keeps showing the older data. */
  error: string | null;
  updatedAt: Date | null;
}

const empty = <P,>(): Slice<P> => ({ status: "idle", data: null, error: null, updatedAt: null });
const message = (e: unknown): string => (e instanceof FireApiError ? e.message : "Something went wrong. Try again.");

export interface FireLayersApi {
  enabled: Record<FireKind, boolean>;
  toggle: (kind: FireKind) => void;
  active: Slice<ActiveFireProps>;
  perimeters: Slice<PerimeterProps>;
  spread: Slice<SpreadProps>;
  /** Re-request one layer (the Retry button). */
  reload: (kind: "active" | "perimeters") => void;
  runSpread: (req: SpreadRequest) => Promise<void>;
  clearSpread: () => void;
  pickPoint: () => Promise<[number, number] | null>;
  zoomTo: (kind: FireKind) => void;
  opacity: number;
  setOpacity: (v: number) => void;
}

/**
 * State and map wiring for the three M4 layers.
 * Pass the MapLibre map once it exists (null before that). Live detections are on by default.
 */
export function useFireLayers(map: maplibregl.Map | null): FireLayersApi {
  const [layers, setLayers] = useState<FireMapLayers | null>(null);
  const [enabled, setEnabled] = useState<Record<FireKind, boolean>>({ active: true, perimeters: false, spread: false });
  const [active, setActive] = useState<Slice<ActiveFireProps>>(empty);
  const [perimeters, setPerimeters] = useState<Slice<PerimeterProps>>(empty);
  const [spread, setSpread] = useState<Slice<SpreadProps>>(empty);
  const [opacity, setOpacityState] = useState(0.85);
  const ticket = useRef({ active: 0, perimeters: 0, spread: 0 }); // ignore answers that arrive after a newer request

  // Create and destroy the map layers together with the map.
  useEffect(() => {
    if (!map) {
      setLayers(null);
      return;
    }
    const l = new FireMapLayers(map);
    setLayers(l);
    return () => {
      l.destroy();
      setLayers(null);
    };
  }, [map]);

  const loadActive = useCallback(async () => {
    const id = ++ticket.current.active;
    setActive((s) => ({ ...s, status: s.data ? s.status : "loading", error: null }));
    try {
      const data = await fetchActiveFires();
      if (id !== ticket.current.active) return;
      setActive({ status: "ready", data, error: null, updatedAt: new Date() });
    } catch (e) {
      if (id !== ticket.current.active) return;
      setActive((s) => ({ ...s, status: s.data ? "ready" : "error", error: message(e) }));
    }
  }, []);

  const loadPerimeters = useCallback(async () => {
    const id = ++ticket.current.perimeters;
    setPerimeters((s) => ({ ...s, status: s.data ? s.status : "loading", error: null }));
    try {
      const data = await fetchPerimeters();
      if (id !== ticket.current.perimeters) return;
      setPerimeters({ status: "ready", data, error: null, updatedAt: new Date() });
    } catch (e) {
      if (id !== ticket.current.perimeters) return;
      setPerimeters((s) => ({ ...s, status: s.data ? "ready" : "error", error: message(e) }));
    }
  }, []);

  // Live detections: load when switched on, then refresh every 10 minutes while the tab is visible.
  useEffect(() => {
    if (!enabled.active) return;
    void loadActive();
    const timer = setInterval(() => {
      if (document.visibilityState === "visible") void loadActive();
    }, LIVE_REFRESH_MS);
    return () => clearInterval(timer);
  }, [enabled.active, loadActive]);

  // Historical perimeters never change during a session: load once, on first use.
  useEffect(() => {
    if (enabled.perimeters && perimeters.status === "idle") void loadPerimeters();
  }, [enabled.perimeters, perimeters.status, loadPerimeters]);

  // Push data and visibility to the map. A layer whose data failed to load is never shown as active.
  useEffect(() => {
    layers?.setData("active", active.data);
    layers?.setVisible("active", enabled.active && active.data !== null);
  }, [layers, active.data, enabled.active]);
  useEffect(() => {
    layers?.setData("perimeters", perimeters.data);
    layers?.setVisible("perimeters", enabled.perimeters && perimeters.data !== null);
  }, [layers, perimeters.data, enabled.perimeters]);
  useEffect(() => {
    layers?.setData("spread", spread.data);
    layers?.setVisible("spread", enabled.spread && spread.data !== null);
  }, [layers, spread.data, enabled.spread]);
  useEffect(() => {
    layers?.setOpacity(opacity);
  }, [layers, opacity]);

  const toggle = useCallback((kind: FireKind) => setEnabled((e) => ({ ...e, [kind]: !e[kind] })), []);

  const reload = useCallback(
    (kind: "active" | "perimeters") => void (kind === "active" ? loadActive() : loadPerimeters()),
    [loadActive, loadPerimeters],
  );

  const runSpread = useCallback(
    async (req: SpreadRequest) => {
      const id = ++ticket.current.spread;
      setSpread((s) => ({ ...s, status: "loading", error: null }));
      try {
        const data = await postFireSpread(req);
        if (id !== ticket.current.spread) return;
        setSpread({ status: "ready", data, error: null, updatedAt: new Date() });
        setEnabled((e) => ({ ...e, spread: true }));
        layers?.setIgnition([req.ignition_lon, req.ignition_lat]);
        layers?.setData("spread", data); // so the zoom below sees it
        layers?.zoomTo("spread");
      } catch (e) {
        if (id !== ticket.current.spread) return;
        setSpread((s) => ({ ...s, status: s.data ? "ready" : "error", error: message(e) }));
      }
    },
    [layers],
  );

  const clearSpread = useCallback(() => {
    ticket.current.spread++;
    setSpread(empty());
    layers?.setIgnition(null);
  }, [layers]);

  const pickPoint = useCallback(() => (layers ? layers.pickPoint() : Promise.resolve(null)), [layers]);
  const zoomTo = useCallback((kind: FireKind) => layers?.zoomTo(kind), [layers]);
  const setOpacity = useCallback((v: number) => setOpacityState(v), []);

  return { enabled, toggle, active, perimeters, spread, reload, runSpread, clearSpread, pickPoint, zoomTo, opacity, setOpacity };
}
