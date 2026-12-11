import { useEffect, useRef, useState } from "react";
import maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import type { OverlayCollection, PatchCollection, RouteWaypoint, RoutingResult } from "../data/types";
const CARTO_API_KEY = import.meta.env.VITE_CARTO_API_KEY;
const BOUNDS: [[number, number], [number, number]] = [[-119.53, 36.98], [-119.22, 37.22]];
const EMPTY: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };

interface Props {
  geometry: PatchCollection;
  colorOf: (id: string) => string;
  viewKey: string;
  opacity: number;
  basemap: "dark" | "satellite" | "streets";
  showBurned: boolean;
  selectedId: string | null;
  onSelect: (id: string | null) => void;
  routingActive: boolean;
  routePoints: { start: RouteWaypoint | null; end: RouteWaypoint | null };
  routeResult: RoutingResult | null;
  onRoutePoint: (lat: number, lon: number) => void;
  // M4 overlays
  perimeters: OverlayCollection | null;
  fires: OverlayCollection | null;
  showPerimeters: boolean;
  showFires: boolean;
  perimFromYear: number;
}

export default function ForestMap(p: Props) {
  const box = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const active = useRef<"a" | "b">("a");
  const ids = useRef<string[]>(p.geometry.features.map((f) => f.properties.patch_id));
  const onSelectRef = useRef(p.onSelect);
  onSelectRef.current = p.onSelect;
  const routingActiveRef = useRef(p.routingActive);
  routingActiveRef.current = p.routingActive;
  const onRoutePointRef = useRef(p.onRoutePoint);
  onRoutePointRef.current = p.onRoutePoint;
  const [ready, setReady] = useState(false);

  // Create the map once.
  useEffect(() => {
    if (!box.current) return;
    const map = new maplibregl.Map({
      container: box.current,
      style: {
        version: 8,
        transition: { duration: 700, delay: 0 },
        sources: {
          dark: {
            type: "raster",
            tiles: [`https://basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}.png${CARTO_API_KEY ? `?key=${encodeURIComponent(CARTO_API_KEY)}` : ""}`],
            tileSize: 256, maxzoom: 19,
            attribution: "&copy; OpenStreetMap contributors &copy; CARTO",
          },
          streets: {
            type: "raster",
            tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
            tileSize: 256, maxzoom: 19, attribution: "&copy; OpenStreetMap contributors",
          },
          satellite: {
            type: "raster",
            tiles: ["https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"],
            tileSize: 256, maxzoom: 19, attribution: "Imagery &copy; Esri, Maxar, Earthstar Geographics",
          },
        },
        layers: [
          { id: "dark", type: "raster", source: "dark" },
          { id: "streets", type: "raster", source: "streets", layout: { visibility: "none" } },
          { id: "satellite", type: "raster", source: "satellite", layout: { visibility: "none" } },
        ],
      } as maplibregl.StyleSpecification,
      bounds: BOUNDS,
      fitBoundsOptions: { padding: 20 },
    });
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    map.addControl(new maplibregl.FullscreenControl(), "top-right");

    map.on("load", () => {
      map.addSource("patches", { type: "geojson", data: p.geometry as any, promoteId: "patch_id" });
      map.addSource("routes", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      map.addSource("route-points", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      map.addSource("perimeters", { type: "geojson", data: EMPTY });
      map.addSource("fires", { type: "geojson", data: EMPTY });
      // Two fill layers take turns: colours are written to the hidden one, then the layers cross-fade.
      for (const k of ["a", "b"] as const) {
        map.addLayer({
          id: `fill-${k}`,
          type: "fill",
          source: "patches",
          paint: {
            "fill-color": ["coalesce", ["feature-state", k], "#BDBDBD"],
            "fill-opacity": 0,
          },
        });
      }
      map.addLayer({
        id: "lines", type: "line", source: "patches",
        paint: { "line-color": "#ffffff", "line-opacity": 0.12, "line-width": 0.4 },
      });
      map.addLayer({
        id: "burned", type: "line", source: "patches",
        filter: ["==", ["get", "burn_status"], "mostly_burned"],
        layout: { visibility: "none" },
        paint: { "line-color": "#35566F", "line-width": 1.2, "line-opacity": 0.9 },
      });
      // M4 historical perimeters: dashed amber outline (historical, observed final burn areas).
      map.addLayer({
        id: "perimeters-fill", type: "fill", source: "perimeters",
        layout: { visibility: "none" },
        paint: { "fill-color": "#e8a33d", "fill-opacity": 0.1 },
      });
      map.addLayer({
        id: "perimeters-line", type: "line", source: "perimeters",
        layout: { visibility: "none" },
        paint: { "line-color": "#e8a33d", "line-width": 1.6, "line-dasharray": [3, 2] },
      });
      // M4 satellite thermal detections: red (observed, not confirmed fires).
      map.addLayer({
        id: "fires-fill", type: "fill", source: "fires",
        layout: { visibility: "none" },
        paint: { "fill-color": "#ff3b30", "fill-opacity": 0.35 },
      });
      map.addLayer({
        id: "fires-point", type: "circle", source: "fires",
        filter: ["==", ["geometry-type"], "Point"],
        layout: { visibility: "none" },
        paint: {
          "circle-radius": 5,
          "circle-color": "#ff3b30",
          "circle-stroke-color": "#ffffff",
          "circle-stroke-width": 1.5,
        },
      });
      map.addLayer({
        id: "selected", type: "line", source: "patches",
        filter: ["==", ["get", "patch_id"], ""],
        paint: { "line-color": "#5cffc8", "line-width": 2.5 },
      });
      map.addLayer({
        id: "route-shortest", type: "line", source: "routes",
        filter: ["==", ["get", "route_type"], "shortest"],
        paint: { "line-color": "#b9c0c5", "line-width": 3, "line-dasharray": [2, 2] },
      });
      map.addLayer({
        id: "route-safest", type: "line", source: "routes",
        filter: ["==", ["get", "route_type"], "safest"],
        paint: { "line-color": "#5cffc8", "line-width": 5 },
      });
      map.addLayer({
        id: "route-markers", type: "circle", source: "route-points",
        paint: {
          "circle-radius": 7,
          "circle-color": ["match", ["get", "role"], "start", "#5cffc8", "end", "#ff8d68", "#ffffff"],
          "circle-stroke-color": "#071014",
          "circle-stroke-width": 2,
        },
      });
      setReady(true);
    });

    map.on("click", (e) => {
      if (routingActiveRef.current) {
        onRoutePointRef.current(e.lngLat.lat, e.lngLat.lng);
        return;
      }
      const f = map.queryRenderedFeatures(e.point, { layers: ["fill-a", "fill-b"] })[0];
      onSelectRef.current(f ? String(f.properties?.patch_id ?? f.id) : null);
    });
    map.on("mousemove", (e) => {
      const hit = map.queryRenderedFeatures(e.point, { layers: ["fill-a", "fill-b"] }).length > 0;
      map.getCanvas().style.cursor = hit ? "pointer" : "";
    });

    mapRef.current = map;
    return () => {
      map.remove();
      mapRef.current = null;
      setReady(false);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // New colours: write them to the hidden layer, then cross-fade.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    const next = active.current === "a" ? "b" : "a";
    for (const id of ids.current) {
      map.setFeatureState({ source: "patches", id }, { [next]: p.colorOf(id) });
    }
    map.setPaintProperty(`fill-${next}`, "fill-opacity", p.opacity);
    map.setPaintProperty(`fill-${active.current}`, "fill-opacity", 0);
    active.current = next;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.viewKey, ready]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    map.setPaintProperty(`fill-${active.current}`, "fill-opacity", p.opacity);
  }, [p.opacity, ready]);

  // Basemap: show the chosen one, hide the other two.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    for (const id of ["dark", "streets", "satellite"]) {
      map.setLayoutProperty(id, "visibility", p.basemap === id ? "visible" : "none");
    }
  }, [p.basemap, ready]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    map.setLayoutProperty("burned", "visibility", p.showBurned ? "visible" : "none");
  }, [p.showBurned, ready]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    map.setFilter("selected", ["==", ["get", "patch_id"], p.selectedId ?? ""]);
  }, [p.selectedId, ready]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    const routeSource = map.getSource("routes") as maplibregl.GeoJSONSource;
    routeSource.setData({
      type: "FeatureCollection",
      features: p.routeResult
        ? [p.routeResult.routes.shortest, p.routeResult.routes.safest] as unknown as GeoJSON.Feature[]
        : [],
    });
    const pointSource = map.getSource("route-points") as maplibregl.GeoJSONSource;
    pointSource.setData({
      type: "FeatureCollection",
      features: (["start", "end"] as const).flatMap((role) => {
        const point = p.routePoints[role];
        return point ? [{
          type: "Feature" as const,
          geometry: { type: "Point" as const, coordinates: [point.center_lon, point.center_lat] },
          properties: { role, patch_id: point.patch_id },
        }] : [];
      }),
    });
  }, [p.routePoints, p.routeResult, ready]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    map.getCanvas().style.cursor = p.routingActive ? "crosshair" : "";
  }, [p.routingActive]);

  // ---- M4 overlays ----
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    const vis = p.showPerimeters ? "visible" : "none";
    for (const id of ["perimeters-fill", "perimeters-line"]) map.setLayoutProperty(id, "visibility", vis);
  }, [p.showPerimeters, ready]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    (map.getSource("perimeters") as maplibregl.GeoJSONSource).setData(
      (p.perimeters ?? EMPTY) as unknown as GeoJSON.FeatureCollection,
    );
  }, [p.perimeters, ready]);

  // Older records can carry placeholder years, so the year filter keeps features with no year only when "all years" is chosen.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    const filter: maplibregl.FilterSpecification = [">=", ["coalesce", ["get", "year"], 0], p.perimFromYear];
    for (const id of ["perimeters-fill", "perimeters-line"]) map.setFilter(id, filter);
  }, [p.perimFromYear, ready]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    const vis = p.showFires ? "visible" : "none";
    for (const id of ["fires-fill", "fires-point"]) map.setLayoutProperty(id, "visibility", vis);
  }, [p.showFires, ready]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    (map.getSource("fires") as maplibregl.GeoJSONSource).setData(
      (p.fires ?? EMPTY) as unknown as GeoJSON.FeatureCollection,
    );
  }, [p.fires, ready]);

  return <div ref={box} className="map" />;
}