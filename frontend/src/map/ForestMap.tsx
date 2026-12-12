import { useEffect, useRef, useState } from "react";
import maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import type { PatchCollection } from "../data/types";
import { FireMapLayers } from "../fires/fireMapLayers";
const CARTO_API_KEY = import.meta.env.VITE_CARTO_API_KEY;
const BOUNDS: [[number, number], [number, number]] = [[-119.53, 36.98], [-119.22, 37.22]];

interface Props {
  geometry: PatchCollection;
  colorOf: (id: string) => string;
  viewKey: string;
  opacity: number;
  basemap: "dark" | "satellite" | "streets";
  showBurned: boolean;
  selectedId: string | null;
  onSelect: (id: string | null) => void;
  onMap?: (map: maplibregl.Map | null) => void; // hands the map to other modules (M4 fire layers)
}

export default function ForestMap(p: Props) {
  const box = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const active = useRef<"a" | "b">("a");
  const ids = useRef<string[]>(p.geometry.features.map((f) => f.properties.patch_id));
  const onSelectRef = useRef(p.onSelect);
  onSelectRef.current = p.onSelect;
  const onMapRef = useRef(p.onMap);
  onMapRef.current = p.onMap;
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
            tiles: ["a", "b", "c"].map((s) => `https://basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}.png?key=cb1_5hjv_1_12532b4f7631c49c40b35f9c`),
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
      map.addLayer({
        id: "selected", type: "line", source: "patches",
        filter: ["==", ["get", "patch_id"], ""],
        paint: { "line-color": "#5cffc8", "line-width": 2.5 },
      });
      setReady(true);
      onMapRef.current?.(map); // after the patch layers, so the fire layers are added on top
    });

    map.on("click", (e) => {
      if (FireMapLayers.isPicking()) return; // the user is choosing an ignition point, not a patch
      const f = map.queryRenderedFeatures(e.point, { layers: ["fill-a", "fill-b"] })[0];
      onSelectRef.current(f ? String(f.properties?.patch_id ?? f.id) : null);
    });
    map.on("mousemove", (e) => {
      const hit = map.queryRenderedFeatures(e.point, { layers: ["fill-a", "fill-b"] }).length > 0;
      map.getCanvas().style.cursor = hit ? "pointer" : "";
    });

    mapRef.current = map;
    return () => {
      onMapRef.current?.(null);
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

  return <div ref={box} className="map" />;
}