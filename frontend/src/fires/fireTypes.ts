// Types for the M4 fire layers. Property names follow docs/module_readiness/m4_fire_monitoring.md and
// docs/API_CONTRACT.md. Every property is optional on purpose: a missing value is shown as
// "Data unavailable", never as zero.

export type FireKind = "active" | "perimeters" | "spread";

export interface GeoFeature<P> {
  type: "Feature";
  geometry: { type: string; coordinates: unknown } | null;
  properties: P;
}
export interface GeoCollection<P> {
  type: "FeatureCollection";
  features: GeoFeature<P>[];
}

/** One satellite heat detection (NASA FIRMS VIIRS pixel, about 375 m wide). data_kind = "observed". */
export interface ActiveFireProps {
  detection_id?: string | null;
  patch_id?: string | null;
  observed_at?: string | null;
  source?: string | null;
  confidence?: string | null; // "n" nominal, "h" high (low is dropped by the backend)
  data_quality?: string | null; // "ok" | "stale"
  data_kind?: string | null;
}

/** One historical CAL FIRE perimeter. data_kind = "observed". */
export interface PerimeterProps {
  fire_name?: string | null;
  year?: number | null;
  alarm_date?: string | null;
  containment_date?: string | null;
  area_ha?: number | null;
  cause?: string | number | null;
  agency?: string | null;
  data_kind?: string | null;
}

/** One 500 m patch reached by the simulated fire. data_kind = "simulated". */
export interface SpreadProps {
  patch_id?: string | null;
  simulation_step?: number | null;
  burned_fraction?: number | null;
  generated_at?: string | null;
  model_version?: string | null;
  data_kind?: string | null;
}

/** Body of POST /api/v1/simulations/fire-spread. wind_dir_deg is the direction the wind blows FROM. */
export interface SpreadRequest {
  ignition_lon: number;
  ignition_lat: number;
  target_area_km2: number;
  wind_dir_deg?: number | null;
  wind_k?: number;
  seed?: number;
}

/** The study area, same box as docs/STUDY_AREA.md. The backend rejects ignition points outside it. */
export const STUDY_BOUNDS = { west: -119.5, south: 37.0, east: -119.25, north: 37.2 } as const;
