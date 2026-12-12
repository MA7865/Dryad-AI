import type { ActiveFireProps, GeoCollection, PerimeterProps, SpreadProps, SpreadRequest } from "./fireTypes";

// In development the Vite proxy forwards /api to the backend, so the base is empty.
// For a separate deployment set VITE_API_BASE_URL (for example https://api.example.org).
const BASE = ((import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "").replace(/\/$/, "");

export class FireApiError extends Error {
  readonly status?: number;
  constructor(message: string, status?: number) {
    super(message);
    this.name = "FireApiError";
    this.status = status;
  }
}

/** Turns FastAPI error bodies ({"detail": "..."} or a list of validation errors) into one readable line. */
function detailOf(body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const msgs = detail.map((d) => (d as { msg?: unknown })?.msg).filter((m): m is string => typeof m === "string");
    if (msgs.length) return msgs.join("; ");
  }
  return "";
}

async function request<T>(path: string, init?: RequestInit, timeoutMs = 30000): Promise<T> {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeoutMs);
  try {
    const res = await fetch(`${BASE}${path}`, {
      ...init,
      signal: ctl.signal,
      headers: { Accept: "application/json", ...(init?.headers ?? {}) },
    });
    if (!res.ok) {
      let detail = "";
      try {
        detail = detailOf(await res.json());
      } catch {
        /* body was not JSON */
      }
      throw new FireApiError(detail || `The server answered with an error (${res.status}).`, res.status);
    }
    return (await res.json()) as T;
  } catch (e) {
    if (e instanceof FireApiError) throw e;
    if (e instanceof DOMException && e.name === "AbortError") {
      throw new FireApiError("The request timed out. Try again.");
    }
    throw new FireApiError("Could not reach the server. Check that the backend is running.");
  } finally {
    clearTimeout(timer);
  }
}

/** Live satellite detections for the study area. No dates = the backend default (yesterday to today). */
export function fetchActiveFires(): Promise<GeoCollection<ActiveFireProps>> {
  return request("/api/v1/fires/active");
}

/** Historical CAL FIRE perimeters that overlap the study area. */
export function fetchPerimeters(): Promise<GeoCollection<PerimeterProps>> {
  return request("/api/v1/fires/perimeters");
}

/** A simulated fire footprint (a what-if, not a forecast). */
export function postFireSpread(body: SpreadRequest): Promise<GeoCollection<SpreadProps>> {
  return request(
    "/api/v1/simulations/fire-spread",
    { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) },
    60000,
  );
}
