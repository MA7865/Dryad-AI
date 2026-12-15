import { useEffect, useRef, useState } from "react";
import maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import type { OverlayCollection, PatchCollection, RouteScenarioLine, RouteWaypoint, RoutingResult } from "../data/types";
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
  routeScenarioLines: RouteScenarioLine[] | null;
  showRiskTooltip: boolean;
  riskScoreRankMode: boolean;
  onRoutePoint: (lat: number, lon: number) => void;
  simulatedFires: RouteWaypoint[];
  onSimulatedFire: (lat: number, lon: number) => void;
  onClearSimulatedFires: () => void;
  // M4 overlays
  perimeters: OverlayCollection | null;
  fires: OverlayCollection | null;
  showPerimeters: boolean;
  showFires: boolean;
  perimFromYear: number;
  showFireSpread: boolean;
  fireSpread: OverlayCollection | null;
  fireSpreadStep: number;
  fireSpreadIgnition: { lat: number; lon: number } | null;
  fireSpreadPicking: boolean;
  onFireSpreadPoint: (lat: number, lon: number) => void;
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
  const onSimulatedFireRef = useRef(p.onSimulatedFire);
  onSimulatedFireRef.current = p.onSimulatedFire;
  const fireSpreadPickingRef = useRef(p.fireSpreadPicking);
  fireSpreadPickingRef.current = p.fireSpreadPicking;
  const onFireSpreadPointRef = useRef(p.onFireSpreadPoint);
  onFireSpreadPointRef.current = p.onFireSpreadPoint;
  const showRiskTooltipRef = useRef(p.showRiskTooltip);
  showRiskTooltipRef.current = p.showRiskTooltip;
  const showFiresRef = useRef(p.showFires);
  showFiresRef.current = p.showFires;
  const [placeFire, setPlaceFire] = useState(false);
  const placeFireRef = useRef(placeFire);
  placeFireRef.current = placeFire;
  const [layersReady, setLayersReady] = useState(0);
  const [terrainEnabled, setTerrainEnabled] = useState(true);
  const terrainEnabledRef = useRef(true);
  const terrainSetupRef = useRef<(() => void) | null>(null);
  const fillOpacity = (opacity: number) => [
    "case",
    ["all", ["boolean", ["feature-state", "risk_score_mode"], false], ["==", ["get", "risk_score"], null]],
    opacity * 0.35,
    opacity,
  ];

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
      center: [-119.31, 37.10],
      zoom: 11.5,
      pitch: 60,
      bearing: -20,
      maxPitch: 80,
    });
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    map.addControl(new maplibregl.FullscreenControl(), "top-right");

    const addTerrain = () => {
      console.info("terrain: start");
      try {
        if (terrainEnabledRef.current) {
          if (!map.getSource("terrain-dem")) {
            map.addSource("terrain-dem", {
              type: "raster-dem",
              tiles: ["https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"],
              encoding: "terrarium",
              tileSize: 256,
              maxzoom: 14,
            });
          }
          map.setTerrain({ source: "terrain-dem", exaggeration: 1.6 });
          console.info("terrain: enabled");
        } else {
          map.setTerrain(null);
        }
      } catch (error) {
        console.warn("terrain: setup failed", error);
      }
    };
    terrainSetupRef.current = addTerrain;

    const ensureLayers = () => {
      if (!map.isStyleLoaded()) return;
      const addSourceIfMissing = (id: string, add: () => void) => {
        if (!map.getSource(id)) add();
      };
      const addLayerIfMissing = (id: string, add: () => void) => {
        if (map.getLayer(id)) return;
        try {
          add();
        } catch (error) {
          console.warn(`Could not add map layer "${id}"; continuing with the remaining layers.`, error);
        }
      };
      addSourceIfMissing("patches", () => map.addSource("patches", { type: "geojson", data: p.geometry as any, promoteId: "patch_id" }));
      addSourceIfMissing("routes", () => map.addSource("routes", { type: "geojson", data: { type: "FeatureCollection", features: [] } }));
      addSourceIfMissing("route-points", () => map.addSource("route-points", { type: "geojson", data: { type: "FeatureCollection", features: [] } }));
      addSourceIfMissing("perimeters", () => map.addSource("perimeters", { type: "geojson", data: EMPTY }));
      addSourceIfMissing("fires", () => map.addSource("fires", { type: "geojson", data: EMPTY }));
      addSourceIfMissing("simulated-fires", () => map.addSource("simulated-fires", { type: "geojson", data: EMPTY }));
      addSourceIfMissing("fire-spread", () => map.addSource("fire-spread", { type: "geojson", data: EMPTY }));
      addSourceIfMissing("spread-ignition", () => map.addSource("spread-ignition", { type: "geojson", data: EMPTY }));
      // Two fill layers take turns: colours are written to the hidden one, then the layers cross-fade.
      for (const k of ["a", "b"] as const) {
        addLayerIfMissing(`fill-${k}`, () => map.addLayer({
          id: `fill-${k}`,
          type: "fill",
          source: "patches",
          paint: {
            "fill-color": [
              "case",
              ["boolean", ["feature-state", "risk_score_mode"], false],
              [
                "case",
                ["==", ["to-number", ["get", "risk_score"], -1], -1],
                [
                  "interpolate", ["linear"], ["get", "risk_rank"],
                    0, "#fcffa4",
                    0.17, "#f3e55d",
                    0.33, "#fbb61a",
                    0.5, "#f2701d",
                    0.67, "#d94a3a",
                    0.83, "#a02e5d",
                    1, "#4a1370",
                ],
                "#8b8b8b",
              ],
              ["coalesce", ["feature-state", k], "#BDBDBD"],
            ],
            "fill-opacity": 0,
          },
        }));
      }
      addLayerIfMissing("lines", () => map.addLayer({
        id: "lines", type: "line", source: "patches",
        paint: { "line-color": "#ffffff", "line-opacity": 0.12, "line-width": 0.4 },
      }));
      addLayerIfMissing("burned", () => map.addLayer({
        id: "burned", type: "line", source: "patches",
        filter: ["==", ["get", "burn_status"], "mostly_burned"],
        layout: { visibility: "none" },
        paint: { "line-color": "#35566F", "line-width": 1.2, "line-opacity": 0.9 },
      }));
      // Historical perimeters are observed boundaries, distinct from active detections.
      addLayerIfMissing("perimeters-fill", () => map.addLayer({
        id: "perimeters-fill", type: "fill", source: "perimeters",
        layout: { visibility: "none" },
        paint: { "fill-color": "#d62828", "fill-opacity": 0.12 },
      }));
      addLayerIfMissing("perimeters-line", () => map.addLayer({
        id: "perimeters-line", type: "line", source: "perimeters",
        layout: { visibility: "none" },
        paint: { "line-color": "#ef4444", "line-width": 1.8 },
      }));
      // Satellite thermal detections are observations, not confirmed fires.
      addLayerIfMissing("fires-fill", () => map.addLayer({
        id: "fires-fill", type: "fill", source: "fires",
        layout: { visibility: "none" },
        paint: { "fill-color": "#ff9d2e", "fill-opacity": 0.35 },
      }));
      addLayerIfMissing("fires-glow", () => map.addLayer({
        id: "fires-glow", type: "circle", source: "fires",
        filter: ["==", ["geometry-type"], "Point"],
        layout: { visibility: "none" },
        paint: {
          "circle-radius": ["interpolate", ["linear"], ["coalesce", ["to-number", ["get", "frp"]], ["to-number", ["get", "FRP"]], 1], 0, 7, 100, 19],
          "circle-color": "#ff9d2e",
          "circle-blur": 0.85,
          "circle-opacity": 0.35,
        },
      }));
      addLayerIfMissing("fires-point", () => map.addLayer({
        id: "fires-point", type: "circle", source: "fires",
        filter: ["==", ["geometry-type"], "Point"],
        layout: { visibility: "none" },
        paint: {
          "circle-radius": ["interpolate", ["linear"], ["coalesce", ["to-number", ["get", "frp"]], ["to-number", ["get", "FRP"]], 1], 0, 3.5, 100, 10],
          "circle-color": "#ff9d2e",
          "circle-stroke-color": "#fff3d4",
          "circle-stroke-width": 1,
        },
      }));
      addLayerIfMissing("fire-spread-fill", () => map.addLayer({
        id: "fire-spread-fill", type: "fill", source: "fire-spread",
        layout: { visibility: "none" },
        paint: {
          "fill-color": ["interpolate", ["linear"], ["coalesce", ["to-number", ["get", "burned_fraction"]], 0],
            0, "#fff176", 0.25, "#ffca28", 0.5, "#f57c00", 1, "#7f0000",
          ],
          "fill-opacity": 0.68,
        },
      }));
      addLayerIfMissing("fire-spread-line", () => map.addLayer({
        id: "fire-spread-line", type: "line", source: "fire-spread",
        layout: { visibility: "none" },
        paint: { "line-color": "#6b2100", "line-width": 0.8, "line-opacity": 0.65 },
      }));
      addLayerIfMissing("fire-spread-current-outline", () => map.addLayer({
        id: "fire-spread-current-outline", type: "line", source: "fire-spread",
        filter: ["==", ["get", "simulation_step"], 0],
        layout: { visibility: "none" },
        paint: { "line-color": "#fff8c4", "line-width": 2.2, "line-opacity": 1 },
      }));
      addLayerIfMissing("spread-ignition-point", () => map.addLayer({
        id: "spread-ignition-point", type: "circle", source: "spread-ignition",
        layout: { visibility: "none" },
        paint: { "circle-radius": 7, "circle-color": "#fff176", "circle-stroke-color": "#7f0000", "circle-stroke-width": 2 },
      }));
      addLayerIfMissing("simulated-fire-points", () => map.addLayer({
        id: "simulated-fire-points", type: "circle", source: "simulated-fires",
        paint: {
          "circle-radius": 13,
          "circle-color": "#ff9f1c",
          "circle-blur": 0.8,
          "circle-opacity": 0.45,
          "circle-pitch-alignment": "map",
        },
      }));
      addLayerIfMissing("simulated-fire-core", () => map.addLayer({
        id: "simulated-fire-core", type: "circle", source: "simulated-fires",
        paint: {
          "circle-radius": 7,
          "circle-color": "#ff9f1c",
          "circle-stroke-color": "#ffffff",
          "circle-stroke-width": 2,
        },
      }));
      addLayerIfMissing("selected", () => map.addLayer({
        id: "selected", type: "line", source: "patches",
        filter: ["==", ["get", "patch_id"], ""],
        paint: { "line-color": "#5cffc8", "line-width": 2.5 },
      }));
      addLayerIfMissing("route-shortest-casing", () => map.addLayer({
        id: "route-shortest-casing", type: "line", source: "routes",
        filter: ["==", ["get", "route_type"], "shortest"],
        paint: { "line-color": "#ffffff", "line-width": 7, "line-opacity": 0.95, "line-dasharray": [2, 2] },
      }));
      addLayerIfMissing("route-shortest", () => map.addLayer({
        id: "route-shortest", type: "line", source: "routes",
        filter: ["==", ["get", "route_type"], "shortest"],
        paint: { "line-color": "#0b1020", "line-width": 4, "line-dasharray": [2, 2] },
      }));
      addLayerIfMissing("route-scenario-outline", () => map.addLayer({
        id: "route-scenario-outline", type: "line", source: "routes",
        filter: ["==", ["get", "route_type"], "scenario-outline"],
        paint: { "line-color": "#ffffff", "line-width": 7, "line-opacity": 0.95 },
      }));
      addLayerIfMissing("route-scenario", () => map.addLayer({
        id: "route-scenario", type: "line", source: "routes",
        filter: ["==", ["get", "route_type"], "scenario"],
        paint: { "line-color": ["get", "color"], "line-width": 4 },
      }));
      addLayerIfMissing("route-safest-casing", () => map.addLayer({
        id: "route-safest-casing", type: "line", source: "routes",
        filter: ["==", ["get", "route_type"], "safest"],
        paint: { "line-color": "#ffffff", "line-width": 7, "line-opacity": 0.95 },
      }));
      addLayerIfMissing("route-safest", () => map.addLayer({
        id: "route-safest", type: "line", source: "routes",
        filter: ["==", ["get", "route_type"], "safest"],
        paint: { "line-color": "#00e5ff", "line-width": 4 },
      }));
      addLayerIfMissing("route-markers", () => map.addLayer({
        id: "route-markers", type: "circle", source: "route-points",
        paint: {
          "circle-radius": 7,
          "circle-color": "#ffffff",
          "circle-stroke-color": "#0b1020",
          "circle-stroke-width": 2,
        },
      }));
      setLayersReady((count) => count + 1);
    };

    const ensureStyle = () => {
      try {
        ensureLayers();
      } catch (error) {
        console.warn("Map layer setup failed; continuing with terrain setup.", error);
      } finally {
        addTerrain();
      }
    };
    map.on("style.load", ensureStyle);
    map.on("load", ensureStyle);
    map.once("idle", ensureStyle);
    if (map.isStyleLoaded()) {
      ensureStyle();
    }

    const popup = new maplibregl.Popup({ closeButton: false, closeOnClick: false, className: "map-tooltip" });
    const showPopup = (lngLat: maplibregl.LngLat, title: string, lines: string[]) => {
      const content = document.createElement("div");
      const heading = document.createElement("strong");
      heading.textContent = title;
      content.appendChild(heading);
      lines.forEach((line) => {
        const row = document.createElement("div");
        row.textContent = line;
        content.appendChild(row);
      });
      popup.setLngLat(lngLat).setDOMContent(content).addTo(map);
    };
    const popupForFeature = (feature: maplibregl.MapGeoJSONFeature, lngLat: maplibregl.LngLat) => {
      const properties = feature.properties ?? {};
      if (feature.layer.id === "fires-point") {
        const date = properties.acq_date ?? properties.acquisition_date ?? properties.acq_datetime ?? "Unknown time";
        const time = properties.acq_time ?? properties.acquisition_time;
        const confidence = properties.confidence ?? properties.confidence_level ?? "Unknown";
        const timeValue = String(time ?? "");
        const formattedTime = /^\d{1,4}$/.test(timeValue)
          ? timeValue.padStart(4, "0").replace(/^(\d{2})(\d{2})$/, "$1:$2")
          : timeValue;
        const timeText = time == null || String(date).includes("T")
          ? `${String(date)} UTC`
          : `${String(date)} ${formattedTime} UTC`;
        showPopup(lngLat, "Satellite detection", [
          `Acquired: ${timeText}`,
          `Confidence: ${String(confidence)}`,
          "Satellite detection, not a confirmed fire.",
        ]);
        return;
      }
      if (!showRiskTooltipRef.current) {
        popup.remove();
        return;
      }
      const score = properties.risk_score;
      const rank = properties.risk_rank;
      showPopup(lngLat, "Ignition risk", [
        `Baseline risk: ${typeof properties.baseline_risk_score === "number" ? properties.baseline_risk_score.toFixed(4) : "Not scored"}`,
        `Scenario risk: ${typeof score === "number" ? score.toFixed(4) : "Not scored"}`,
        `Difference (scenario - baseline): ${typeof properties.risk_change === "number" ? `${properties.risk_change > 0 ? "+" : ""}${properties.risk_change.toFixed(4)}` : "Not scored"}`,
        `Percentile rank: ${typeof rank === "number" ? `${(rank * 100).toFixed(1)}%` : "Not scored"}`,
      ]);
    };
    const queriedLayerIds = () => ["fill-a", "fill-b", ...(showFiresRef.current ? ["fires-point"] : [])]
      .filter((id) => map.getLayer(id));
    const handleClick = (e: maplibregl.MapMouseEvent) => {
      if (placeFireRef.current) {
        if (!map.isStyleLoaded() || !map.getLayer("fill-a") || !map.getLayer("fill-b")) return;
        const feature = map.queryRenderedFeatures(e.point, { layers: ["fill-a", "fill-b"] })[0];
        if (feature) onSimulatedFireRef.current(e.lngLat.lat, e.lngLat.lng);
        return;
      }
      if (routingActiveRef.current) {
        onRoutePointRef.current(e.lngLat.lat, e.lngLat.lng);
        return;
      }
      if (fireSpreadPickingRef.current) {
        onFireSpreadPointRef.current(e.lngLat.lat, e.lngLat.lng);
        return;
      }
      if (!map.isStyleLoaded()) return;
      const layers = queriedLayerIds();
      if (!layers.length) return;
      const features = map.queryRenderedFeatures(e.point, { layers });
      const fire = features.find((feature) => feature.layer.id === "fires-point");
      const patch = features.find((feature) => feature.layer.id === "fill-a" || feature.layer.id === "fill-b");
      if (fire) popupForFeature(fire, e.lngLat);
      else if (patch) popupForFeature(patch, e.lngLat);
      onSelectRef.current(patch ? String(patch.properties?.patch_id ?? patch.id) : null);
    };
    const handleMouseMove = (e: maplibregl.MapMouseEvent) => {
      if (!map.isStyleLoaded()) {
        map.getCanvas().style.cursor = "";
        popup.remove();
        return;
      }
      const layers = queriedLayerIds();
      if (!layers.length) {
        map.getCanvas().style.cursor = "";
        popup.remove();
        return;
      }
      const features = map.queryRenderedFeatures(e.point, { layers });
      const fire = features.find((feature) => feature.layer.id === "fires-point");
      const patch = features.find((feature) => feature.layer.id === "fill-a" || feature.layer.id === "fill-b");
      const hit = !!(fire || patch);
      map.getCanvas().style.cursor = hit ? "pointer" : "";
      if (fire) popupForFeature(fire, e.lngLat);
      else if (patch && showRiskTooltipRef.current) popupForFeature(patch, e.lngLat);
      else popup.remove();
    };
    const handleMouseOut = () => popup.remove();
    map.on("click", handleClick);
    map.on("mousemove", handleMouseMove);
    map.on("mouseout", handleMouseOut);

    mapRef.current = map;
    return () => {
      map.off("style.load", ensureStyle);
      map.off("load", ensureStyle);
      map.off("idle", ensureStyle);
      map.off("click", handleClick);
      map.off("mousemove", handleMouseMove);
      map.off("mouseout", handleMouseOut);
      popup.remove();
      map.remove();
      mapRef.current = null;
      terrainSetupRef.current = null;
      setLayersReady(0);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !layersReady) return;
    (map.getSource("patches") as maplibregl.GeoJSONSource).setData(p.geometry as unknown as GeoJSON.FeatureCollection);
  }, [p.geometry, layersReady]);

  // New colours: write them to the hidden layer, then cross-fade.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !layersReady) return;
    const next = active.current === "a" ? "b" : "a";
    for (const id of ids.current) {
      map.setFeatureState({ source: "patches", id }, {
        [next]: p.colorOf(id),
        risk_score_mode: p.riskScoreRankMode,
      });
    }
    map.setPaintProperty(`fill-${next}`, "fill-opacity", fillOpacity(p.opacity));
    map.setPaintProperty(`fill-${active.current}`, "fill-opacity", fillOpacity(0));
    active.current = next;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.viewKey, layersReady]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !layersReady) return;
    map.setPaintProperty(`fill-${active.current}`, "fill-opacity", fillOpacity(p.opacity));
  }, [p.opacity, layersReady]);

  // Basemap: show the chosen one, hide the other two.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !layersReady) return;
    for (const id of ["dark", "streets", "satellite"]) {
      map.setLayoutProperty(id, "visibility", p.basemap === id ? "visible" : "none");
    }
  }, [p.basemap, layersReady]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !layersReady) return;
    map.setLayoutProperty("burned", "visibility", p.showBurned ? "visible" : "none");
  }, [p.showBurned, layersReady]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !layersReady) return;
    map.setFilter("selected", ["==", ["get", "patch_id"], p.selectedId ?? ""]);
  }, [p.selectedId, layersReady]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !layersReady) return;
    const routeSource = map.getSource("routes") as maplibregl.GeoJSONSource;
    const scenarioFeatures = (p.routeScenarioLines ?? []).flatMap((line) => {
      if (!line.visible) return [];
      return [
        {
          ...line.route,
          properties: { ...line.route.properties, route_type: "scenario-outline" as const, color: line.color },
        },
        {
          ...line.route,
          properties: { ...line.route.properties, route_type: "scenario" as const, color: line.color },
        },
      ];
    });
    routeSource.setData({
      type: "FeatureCollection",
      features: p.routeResult
        ? [p.routeResult.routes.shortest, ...(p.routeScenarioLines ? [] : [p.routeResult.routes.safest]), ...scenarioFeatures] as unknown as GeoJSON.Feature[]
        : scenarioFeatures as unknown as GeoJSON.Feature[],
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
  }, [p.routePoints, p.routeResult, p.routeScenarioLines, layersReady]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !layersReady) return;
    const routes = [
      ...(p.routeResult ? [p.routeResult.routes.shortest] : []),
      ...(p.routeScenarioLines ?? []).map((line) => line.route),
      ...(!p.routeScenarioLines && p.routeResult ? [p.routeResult.routes.safest] : []),
    ];
    const coordinates = routes.flatMap((route) => route.geometry.coordinates);
    if (coordinates.length === 0) return;
    const bounds = coordinates.reduce(
      (result, coordinate) => result.extend(coordinate as [number, number]),
      new maplibregl.LngLatBounds(coordinates[0] as [number, number], coordinates[0] as [number, number]),
    );
    map.fitBounds(bounds, {
      padding: 70,
      maxZoom: 14,
      duration: 700,
      pitch: map.getPitch(),
      bearing: map.getBearing(),
    });
  }, [p.routeResult, p.routeScenarioLines, layersReady]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !layersReady) return;
    (map.getSource("simulated-fires") as maplibregl.GeoJSONSource).setData({
      type: "FeatureCollection",
      features: p.simulatedFires.map((fire) => ({
        type: "Feature",
        geometry: { type: "Point", coordinates: [fire.center_lon, fire.center_lat] },
        properties: { patch_id: fire.patch_id },
      })),
    });
  }, [p.simulatedFires, layersReady]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    map.getCanvas().style.cursor = p.routingActive || placeFire || p.fireSpreadPicking ? "crosshair" : "";
  }, [p.routingActive, placeFire, p.fireSpreadPicking]);

  useEffect(() => {
    if (!p.routingActive) setPlaceFire(false);
  }, [p.routingActive]);

  const toggleTerrain = () => {
    const map = mapRef.current;
    const enabled = !terrainEnabledRef.current;
    terrainEnabledRef.current = enabled;
    setTerrainEnabled(enabled);
    if (!map) return;
    try {
      if (enabled) {
        terrainSetupRef.current?.();
      } else {
        map.setTerrain(null);
      }
      map.easeTo({
        pitch: enabled ? 60 : 0,
        bearing: enabled ? -20 : 0,
        duration: 700,
      });
    } catch (error) {
      console.warn("terrain: toggle failed", error);
    }
  };

  // ---- M4 overlays ----
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !layersReady) return;
    const vis = p.showPerimeters ? "visible" : "none";
    for (const id of ["perimeters-fill", "perimeters-line"]) map.setLayoutProperty(id, "visibility", vis);
  }, [p.showPerimeters, layersReady]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !layersReady) return;
    (map.getSource("perimeters") as maplibregl.GeoJSONSource).setData(
      (p.perimeters ?? EMPTY) as unknown as GeoJSON.FeatureCollection,
    );
  }, [p.perimeters, layersReady]);

  // Older records can carry placeholder years, so the year filter keeps features with no year only when "all years" is chosen.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !layersReady) return;
    const filter: maplibregl.FilterSpecification = [">=", ["coalesce", ["get", "year"], 0], p.perimFromYear];
    for (const id of ["perimeters-fill", "perimeters-line"]) map.setFilter(id, filter);
  }, [p.perimFromYear, layersReady]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !layersReady) return;
    const vis = p.showFires ? "visible" : "none";
    for (const id of ["fires-fill", "fires-glow", "fires-point"]) map.setLayoutProperty(id, "visibility", vis);
  }, [p.showFires, layersReady]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !layersReady) return;
    (map.getSource("fires") as maplibregl.GeoJSONSource).setData(
      (p.fires ?? EMPTY) as unknown as GeoJSON.FeatureCollection,
    );
  }, [p.fires, layersReady]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !layersReady) return;
    const vis = p.showFireSpread ? "visible" : "none";
    for (const id of ["fire-spread-fill", "fire-spread-line", "fire-spread-current-outline", "spread-ignition-point"]) {
      if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", vis);
    }
  }, [p.showFireSpread, layersReady]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !layersReady) return;
    const revealedFilter = ["<=", ["get", "simulation_step"], p.fireSpreadStep] as maplibregl.FilterSpecification;
    const currentStepFilter = ["==", ["get", "simulation_step"], p.fireSpreadStep] as maplibregl.FilterSpecification;
    for (const id of ["fire-spread-fill", "fire-spread-line"]) {
      if (map.getLayer(id)) map.setFilter(id, revealedFilter);
    }
    if (map.getLayer("fire-spread-current-outline")) {
      map.setFilter("fire-spread-current-outline", currentStepFilter);
    }
  }, [p.fireSpreadStep, layersReady]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !layersReady) return;
    (map.getSource("fire-spread") as maplibregl.GeoJSONSource).setData(
      (p.fireSpread ?? EMPTY) as unknown as GeoJSON.FeatureCollection,
    );
  }, [p.fireSpread, layersReady]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !layersReady) return;
    (map.getSource("spread-ignition") as maplibregl.GeoJSONSource).setData({
      type: "FeatureCollection",
      features: p.fireSpreadIgnition ? [{
        type: "Feature",
        geometry: { type: "Point", coordinates: [p.fireSpreadIgnition.lon, p.fireSpreadIgnition.lat] },
        properties: {},
      }] : [],
    });
  }, [p.fireSpreadIgnition, layersReady]);

  return (
    <div style={{ position: "relative", width: "100%", height: "100%" }}>
      <div ref={box} className="map" />
      <div style={{ position: "absolute", top: 12, left: 12, zIndex: 2, display: "flex", gap: 8 }}>
        <button className="btn" aria-pressed={terrainEnabled} onClick={toggleTerrain}>
          {terrainEnabled ? "3D terrain: on" : "3D terrain: off"}
        </button>
        {p.routingActive && (
          <>
            <button className="btn" onClick={() => {
              const map = mapRef.current;
              if (!map) return;
              map.fitBounds(BOUNDS, {
                padding: 20,
                duration: 700,
                pitch: map.getPitch(),
                bearing: map.getBearing(),
              });
            }}>
              Reset view
            </button>
            <button className={`btn${placeFire ? " primary" : ""}`} aria-pressed={placeFire} onClick={() => setPlaceFire((active) => !active)}>
              {placeFire ? "Cancel fire placement" : "Place fire"}
            </button>
            <button className="btn" disabled={p.simulatedFires.length === 0} onClick={p.onClearSimulatedFires}>
              Clear fires ({p.simulatedFires.length})
            </button>
          </>
        )}
      </div>
      {p.fireSpreadPicking && <div className="map-prompt">Click the map to set the fire-spread ignition point.</div>}
      {p.showFireSpread && <div className="map-layer-disclaimer" style={{ top: p.fireSpreadPicking ? 94 : 54 }}>Simulated spread · not a forecast</div>}
    </div>
  );
}