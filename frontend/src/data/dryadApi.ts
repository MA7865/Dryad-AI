import { useCallback, useEffect, useState } from "react";
import type {
  ModelCard,
  OverlayCollection,
  PatchCollection,
  PatchDetail,
  RiskCollection,
  RouteWaypoint,
  RoutingResult,
  ScenarioInput,
  StatusInfo,
  Timeline,
  VegCollection,
} from "./types";

const BASE = ((import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "").replace(/\/$/, "");

export class ApiError extends Error {
  endpoint: string;
  status: number;
  detail: string;
  constructor(endpoint: string, status: number, detail: string) {
    super(`${status} ${endpoint}: ${detail}`);
    this.endpoint = endpoint;
    this.status = status;
    this.detail = detail;
  }
}

async function getJson<T>(path: string): Promise<T> {
  let res: Response;
  try {
    res = await fetch(BASE + path, { headers: { Accept: "application/json" } });
  } catch {
    throw new ApiError(path, 0, "Cannot reach the API. Is the backend running (uvicorn backend.app.main:app --reload)?");
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? body);
    } catch {
      /* keep the status text */
    }
    throw new ApiError(path, res.status, detail);
  }
  return (await res.json()) as T;
}

async function postJson<T>(path: string, body: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(BASE + path, {
      method: "POST",
      headers: { Accept: "application/json", "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
    throw new ApiError(path, 0, "Cannot reach the API. Is the backend running (uvicorn backend.app.main:app --reload)?");
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const responseBody = await res.json();
      detail = typeof responseBody.detail === "string" ? responseBody.detail : JSON.stringify(responseBody.detail ?? responseBody);
    } catch {
      /* keep the status text */
    }
    throw new ApiError(path, res.status, detail);
  }
  return (await res.json()) as T;
}

export const api = {
  layerSummer: () => getJson<PatchCollection>("/api/v1/layers/forest-health"),
  layerLive: () => getJson<PatchCollection>("/api/v1/layers/forest-health?period=live&geometry=false"),
  timeline: () => getJson<Timeline>("/api/v1/layers/forest-health/timeline"),
  status: () => getJson<StatusInfo>("/api/v1/layers/forest-health/status"),
  modelCard: () => getJson<ModelCard>("/api/v1/layers/forest-health/model-card"),
  patch: (id: string) => getJson<PatchDetail>(`/api/v1/patches/${encodeURIComponent(id)}/forest-health`),
  routingPatch: (lat: number, lon: number) =>
    getJson<RouteWaypoint>(`/api/v1/routing/patch?lat=${encodeURIComponent(lat)}&lon=${encodeURIComponent(lon)}`),
  route: (body: {
    start_patch_id: string;
    end_patch_id: string;
    scenario: { delta_temp_c: number; delta_wind_pct: number; delta_precip_pct: number };
  }) => postJson<RoutingResult>("/api/v1/routing/route", body),

  // M3: rule-based ignition risk index and what-if scenario
  risk: () => getJson<RiskCollection>("/api/v1/layers/ignition-risk"),
  riskScenario: (scenario: ScenarioInput) => postJson<RiskCollection>("/api/v1/simulations/weather", scenario),

  // M4: observed detections and historical perimeters
  firesActive: () => getJson<OverlayCollection>("/api/v1/fires/active"),
  perimeters: () => getJson<OverlayCollection>("/api/v1/fires/perimeters"),
  vegetation: () => getJson<VegCollection>("/api/v1/layers/vegetation"),
};

export interface AsyncState<T> {
  data: T | null;
  error: ApiError | null;
  loading: boolean;
  reload: () => void;
}

export function useAsync<T>(fn: () => Promise<T>, deps: unknown[], enabled = true): AsyncState<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(enabled);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    if (!enabled) {
      setLoading(false);
      return;
    }
    let alive = true;
    setLoading(true);
    setError(null);
    fn()
      .then((d) => {
        if (alive) {
          setData(d);
          setLoading(false);
        }
      })
      .catch((e) => {
        if (alive) {
          setError(e instanceof ApiError ? e : new ApiError("unknown", 0, String(e)));
          setLoading(false);
        }
      });
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, enabled, tick]);

  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { data, error, loading, reload };
}