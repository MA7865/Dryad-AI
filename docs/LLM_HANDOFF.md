# DRYAD AI: LLM Handoff

## Why this file exists

Use this as the repository handoff before making changes. It summarizes the
current architecture, the frontend, and M1-M4 plus patch-based routing. It is
based on source, the latest `origin/main` commit (`bea1596`), and workspace
status inspected on 2026-12-12. The product name is **DRYAD AI**; the GitHub
repository slug remains `MA7865/Dryad-AI`. **Check the worktree before editing
and preserve all changes you did not make.**

This is a research/demo application, not an emergency-alert system. Never
describe an estimate as a warning, verified incident, or guarantee.

## Important current-state caveats

- `README.md` now contains Windows setup/run instructions, local URLs, and
  optional API-key guidance.
- `docs/API_CONTRACT.md` contains literal Git merge-conflict markers. Do not
  treat it as a clean, authoritative contract or silently resolve the conflict.
- M3 remains a rule-based, untrained and uncalibrated index. Older readiness
  docs may still call it a stub; source code and this handoff describe current
  behavior.
- `docs/module_readiness/M4_STATUS_FOR_M3.md` predates the current M3 scoring
  and frontend route work. `docs/module_readiness/m4_fire_monitoring.md` calls
  routing an unstarted OSM-road stretch goal; the implemented router instead
  uses the shared patch grid. It is **not** an OSM road router.
- The frontend now has M1 and M2 map layers, M3 risk/rank/change layers and
  scenario controls, M4 active-fire/perimeter overlays, and a separate
  patch-based Safe Route panel. Fire-spread simulation is an API capability,
  not a general frontend map layer.
- Latest `origin/main` is `bea1596`. It restores the M3/M4 data hooks that a
  later M2 frontend change had dropped. The current local checkout may be on a
  different branch; check status and branch before assuming its files match
  `origin/main`.

## Start here

1. Inspect `git status --short --branch` before editing. The workspace checked
   for this handoff has local changes in the sample GeoJSON, this handoff,
   model-evaluation docs, the frontend lockfile, and an untracked `cache/`.
   Preserve these; see **Worktree preservation** below.
2. Read this file, then the specific module source and tests you need. Treat
   `docs/FRONTEND_SPEC.md` as a product target, not proof that all listed
   features exist.
3. Keep changes scoped. Do not regenerate or renumber `data/grid.geojson`.
   Do not modify M1/M2/M3/M4 implementation outside the user's requested
   scope.
4. Do not run network downloads, model training, live APIs, or long tests
   unless explicitly requested.

### Local development commands

Run from the repository root:

```powershell
.venv\Scripts\python.exe -m uvicorn backend.app.main:app --reload
```

FastAPI docs are at `http://127.0.0.1:8000/docs`.

Run the frontend in another terminal:

```powershell
Set-Location frontend
npm.cmd install
npm.cmd run dev
```

Open the Vite URL (normally `http://localhost:5173/`). API-backed layers also
need the backend running at `http://127.0.0.1:8000`. See `README.md` for the
full Windows quick start and environment setup.

Frontend scripts in `frontend/package.json`:

- `npm.cmd run dev` — Vite development server (port 5173).
- `npm.cmd run typecheck` — TypeScript check.
- `npm.cmd run build` — typecheck and production Vite build.
- `npm.cmd run preview` — preview a built frontend.

Vite proxies `/api` to `DEV_API_TARGET`, defaulting to
`http://127.0.0.1:8000`. Set `DEV_API_TARGET` in the frontend environment to
change the development API target. For a separately hosted frontend, set
`VITE_API_BASE_URL`.

`backend/app/main.py` registers routers and configures gzip and CORS.
`CORS_ORIGINS` is a comma-separated environment variable; its default is `*`.
The backend dependencies are listed in `requirements.txt`; the frontend
dependencies and scripts are in `frontend/package.json`.

## Project layout and request flow

```text
backend/app/
  main.py                 FastAPI app and router registration
  api/                    Thin route handlers
  schemas/                Pydantic request/response types
modules/
  forest_health/          M1 features, data services and scoring
  vegetation/             M2 precomputed vegetation/anomaly interface
  ignition_risk/          M3 rule index, scenarios and weather interface
  fire_monitoring/        M4 FIRMS, perimeters and spread simulation
  routing/                A* routing over the permanent patch grid
  shared/                 Shared M3/M4 grid and weather helpers
frontend/src/
  App.tsx                 Main React screen/state
  map/ForestMap.tsx       MapLibre map and map layers
  data/dryadApi.ts        Fetch wrapper and endpoint methods
  layers/                 M1/M2/M3 layer styling and controls
  patches/                Selected-patch details
  timeline/               M1 historical timeline controls
  routing/                SafeRoutePanel
  styles.css              App-wide styling
```

Normal flow: React component -> `frontend/src/data/dryadApi.ts` -> FastAPI
router in `backend/app/api/` -> module interface in `modules/` -> data/model.
Keep business logic out of route handlers and frontend-only prediction logic.

## Shared study area, data and API rules

Source of truth: `docs/STUDY_AREA.md` and `data/grid.geojson`.

- Study area: Shaver Lake, California; bounding box west/south/east/north:
  `-119.50, 37.00, -119.25, 37.20`.
- Permanent grid: 2,061 patches, nominally 500 m square, IDs such as
  `P_r012_c034`. Edge patches can extend outside the bounding box.
- Load the committed grid. Never recreate, renumber, or substitute another
  grid for API output.
- API/GeoJSON: EPSG:4326, coordinates in longitude/latitude order.
- Distance, area and grid calculations: EPSG:32611 (UTM zone 11N), metres.
- Timestamps: UTC ISO-8601, normally ending in `Z`.
- Missing information: JSON `null` / Python `None`, never zero or NaN as a
  stand-in.
- GeoJSON features use the established properties such as `feature_id`,
  `patch_id`, `layer_type`, `observed_at`, `generated_at`, `model_version`,
  `source`, `data_quality`, and `data_kind`.
- Use `data_kind` honestly: `observed`, `derived`, `predicted`, `scenario`, or
  `simulated`.
- Keep FastAPI errors in the normal `{"detail": "..."}` shape. Do not add a
  custom `code` field without an agreed contract change.
- Wind crossing module/API boundaries is FROM, 0° north clockwise. M4's
  spread wrapper converts FROM to TOWARD internally.

Keep raw downloads, secrets, and generated caches out of commits unless
explicitly requested. `.env` and `data/raw/` are local-only; `data/training/`
is also intended for local training data.

## Backend modules

### M1 — Forest Health

Main code is in `modules/forest_health/`; routes are in
`backend/app/api/forest_health.py`. M1 has a summer history layer and a
satellite-derived live layer, a per-patch detail endpoint, status, and model
card. It uses Google Earth Engine/Sentinel-2, WorldCover, MODIS burn context,
terrain/climate and a trained scikit-learn HistGradientBoosting model for
mortality likelihood.

Primary endpoints:

- `GET /api/v1/layers/forest-health` (summer default; live via
  `?period=live`)
- `GET /api/v1/layers/forest-health/status`
- `GET /api/v1/layers/forest-health/model-card`
- `GET /api/v1/patches/{patch_id}/forest-health`

The mortality score is relative to surveyed Sierra Nevada forest, not a
real-world probability or diagnosis. About 60% of Shaver patches may be
excluded as burned/not scoreable. Trend is context, not a damage warning.
M1 live mode depends on its Earth Engine setup and may return 503 while
refreshing.

### M2 — Vegetation Intelligence

Route: `backend/app/api/vegetation.py`. Interface:
`modules/vegetation/vegetation.py`. The route serves precomputed GeoJSON; it
does not call Earth Engine on every request.

- `GET /api/v1/layers/vegetation`
- Optional repeated `patch_id` query parameters filter patches.
- `as_of` currently supports only `2026`.
- Source output is expected at
  `data/processed/vegetation/vegetation.geojson`, built by
  `scripts/m2_build_vegetation_layer.py`.
- Missing built data is a 503; unknown IDs/unsupported year are errors.

Layer data includes LANDFIRE vegetation classes, Sentinel-2 measurements,
burn context and exploratory statistical anomaly results. The anomaly flag is
not a confirmed disease/disturbance diagnosis. The frontend exposes vegetation
class, anomaly flag, NDVI-change and NDMI-change layers. Data is precomputed;
the endpoint does not call Earth Engine for every request.

### M3 — Ignition Risk and Weather

Main files:

- `modules/ignition_risk/interface.py`
- `modules/ignition_risk/features.py`
- `modules/ignition_risk/scenario.py`
- `modules/ignition_risk/weather_provider.py`
- `modules/shared/grid.py`
- `modules/shared/weather.py`
- `backend/app/api/ignition_risk.py`
- `backend/app/api/weather.py`
- `backend/app/schemas/ignition_risk.py`

Current M3 status is important: the risk score is a **rule-based index, not a
trained model**. `interface.py` builds a layer over the permanent patches,
joins terrain/static features, gets weather from the configured provider and
scores valid in-season rows. `features.py` defines weights, normalization,
fuel groups, seasonal factors, risk bands and VPD helpers. The weights and
normalization are provisional and the result is not calibrated.

`interface.py` selects the weather provider with `M3_WEATHER_SOURCE`. The
default is `fixture`, using illustrative offline data from
`data/fixtures/ignition_risk_baseline.json`. Setting
`M3_WEATHER_SOURCE=forecast` opts into Open-Meteo hourly forecasts; forecast
requests are cached for 30 minutes and summarized over 24 hours. Open-Meteo
requires no API key. Provider failures return HTTP 503; the API does not
silently fall back to fixture values. The separate
`GET /api/v1/weather/forecast` endpoint returns hourly forecast data.

The serving API always reads the Shaver-specific
`data/processed/patch_static_features.csv`; it never prefers the
Sierra-wide `data/training/m3_static_features.csv`. Missing or invalid
processed static data can make M3 unavailable.

Risk features currently use VPD, wind speed, terrain slope, fuel group,
burnable fraction and month/season. Missing terrain/weather and out-of-season
rows are not scored. `risk_score` is an uncalibrated index; use its
`model_note`, `model_status`, `data_quality`, and provenance when displaying
it. Do not call it a probability or warning.

The frontend displays continuous 0-1 score colors, Shaver-relative risk rank,
risk change, and weather scenarios. When all patches share a risk band, the
legend directs users to Risk rank for within-area comparison. This visualization
does not make the underlying heuristic calibrated.

Weather what-if inputs:

- `delta_temp_c`: -10 to 10
- `delta_wind_pct`: -50 to 100
- `delta_precip_pct`: -100 to 100

Scenario calculations preserve baseline vapour pressure while updating
temperature/humidity and recompute VPD. Wind and precipitation are
non-negative after applying percentage deltas.

Current endpoints:

- `GET /api/v1/layers/ignition-risk`
- `GET /api/v1/layers/ignition-risk/status`
- `GET /api/v1/layers/ignition-risk/model-card`
- `GET /api/v1/patches/{patch_id}/ignition-risk`
- `GET /api/v1/weather/forecast?hours=48`
- `POST /api/v1/simulations/weather`

M3 is not yet a trained-model serving pipeline. A regional point-day experiment
is documented in `docs/MODEL_EVALUATION.md`; it did not meet its calibration
gate (calibration ratio 2.39 and bin-ranking score 0.59). It is not the model
served by the API. The serving API remains the rule-based index. Point-day
scripts/data may be local or branch-specific; inspect `git status` before
touching them.

### M4 — Fire Monitoring and Spread

Main files:

- `modules/fire_monitoring/firms_client.py`
- `modules/fire_monitoring/active_fire.py`
- `modules/fire_monitoring/perimeters.py`
- `modules/fire_monitoring/fire_spread.py`
- `modules/fire_monitoring/spread_v0.py`
- `backend/app/api/fires.py`

Endpoints:

- `GET /api/v1/fires/active` — satellite thermal detections (not confirmed
  fires); accepts date range and FIRMS source. The current active-fire layer
  keeps VIIRS confidence `n` and `h`, drops `l`, and assigns detections to
  patches.
- `GET /api/v1/fires/perimeters` — historical CAL FIRE final-burn-area
  polygons, optionally filtered by year. The processed file is expected at
  `data/processed/fire_perimeters_shaver.geojson`, built from the raw download
  using `scripts/build_perimeters.py`.
- `POST /api/v1/simulations/fire-spread` — simplified area-matched
  simulation. Input includes ignition, target burned area, wind direction FROM,
  wind strength, and seed.

The FIRMS client needs a local `FIRMS_MAP_KEY` in `.env` for live/history
requests; never print or commit it. An empty detection collection can be a
valid quiet period; a source failure is not an empty period.

Spread internals use a stochastic 90 m cellular automaton in EPSG:32611 and
aggregate burned cells onto the 500 m patches. The wrapper's output is
`data_kind: simulated` and includes `simulation_step` and approximate
`burned_fraction`. A simulation step is not elapsed time. The wrapper uses
the supplied final area, so it models approximate shape/location, not fire
size, timing, or a validated forecast. Internal `spread_v0` also contains
optional hourly-wind/slope machinery; that does not mean those inputs are
exposed by the current API wrapper. No fuel/moisture model is wired into the
API.

Evaluation details and limitations are in `docs/MODEL_EVALUATION.md`. The
multi-fire results are modest and inconsistent compared with a same-area round
baseline. Do not promote the single-fire Goose result as validated accuracy.
Keep observed detections, historical perimeters and simulated spread visually
distinct.

### Patch-based risk-aware routing

This was added after the original M3/M4 readiness documents. It is a patch
graph route planner, **not** road routing and not an evacuation route.

Files:

- `modules/routing/graph.py` — reads `data/grid.geojson`, projects to
  EPSG:32611, creates 8-connected adjacency from Shapely `touches`, and stores
  centroid-to-centroid edge distances in metres. `load_graph()` lazily caches
  the graph in `data/patch_neighbors.json`.
- `modules/routing/astar.py` — A* with straight-line projected-centroid
  heuristic; step cost is
  `distance_m * (1 + a*risk + b*burned_fraction)`. Defaults are `a=3`, `b=2`.
- `modules/routing/compare.py` — compares shortest and weighted routes,
  producing distance overhead, risk reduction and whether active detections
  forced the shortest viable path to detour.
- `backend/app/api/routing.py` — API adapter; registered in
  `backend/app/main.py`.
- `tests/test_routing.py` — three focused algorithm tests.

Endpoints:

- `GET /api/v1/routing/patch?lat=<lat>&lon=<lon>` — resolves a point to the
  patch under it; edge ties resolve alphabetically. Also returns patch-center
  coordinates for UI markers.
- `POST /api/v1/routing/route` — body contains `start_patch_id`,
  `end_patch_id`, and nested `scenario` with M3 delta fields (the scenario
  model also accepts `valid_at`). Response contains shortest/safest
  GeoJSON LineString features, distances, mean risks and comparison metrics.

The endpoint calls M3 `run_scenario()` and M4 `get_active_fires()`. It blocks
patches containing current FIRMS detections. As the current M4 interface does
not provide a route-wide burned-fraction cost map, the endpoint sets `b=0`;
do not silently claim burned-area avoidance. The A* API still supports
`b>0` when a complete burned-fraction map is supplied. The route request can
fail if M3 risk is unavailable or FIRMS cannot be reached; errors are
intentional rather than silently treating missing risk as safe.

Frontend implementation:

- `frontend/src/routing/SafeRoutePanel.tsx` provides scenario presets, route
  request, metrics, and clear action.
- `frontend/src/App.tsx` opens the panel and stores snapped endpoints/result.
- `frontend/src/map/ForestMap.tsx` uses two map clicks, requests patch snapping,
  draws start/end markers, a grey dashed shortest route and a teal safest
  route.
- API calls/types are in `frontend/src/data/dryadApi.ts` and
  `frontend/src/data/types.ts`; styling is in `frontend/src/styles.css`.

The route scenario dropdown is local presets (baseline, warmer, windier,
hot/windy/drier), because no existing M3 what-if UI control was present. A
successful route response includes a note that spread burned-fraction data is
not used and a note if active-fire detections forced a distance detour.

Recent validation as of 2026-12-12:

- The main-branch M3/M4 hook repair was checked with `npm.cmd run build` in a
  clean worktree. TypeScript and the Vite production build passed; Vite emitted
  a non-blocking large-chunk warning.
- Python syntax checks for the changed M3/API files passed.
- The focused offline M3 pytest selection could not run in the agent
  environment because `pytest` was not installed. No packages were installed
  for that check.
- Earlier routing validation recorded three passing tests, a 2,061-node / 7,974
  undirected-edge graph, and both routing paths in OpenAPI. Re-run these checks
  if routing code changes.

## Frontend details

Technology: React 18, TypeScript, Vite, MapLibre GL JS. Main files:

- `frontend/src/main.tsx` mounts `App` and imports `styles.css`.
- `frontend/src/App.tsx` orchestrates M1/M2/M3 map layers, M3 scenarios, M4
  fire/perimeter overlays, timeline, model card, guide and Safe Route panel.
- `frontend/src/map/ForestMap.tsx` creates the MapLibre map and patch/route
  sources/layers.
- `frontend/src/layers/layerRegistry.ts` contains M1, M2 and M3 layer
  definitions, colors and legends.
- `frontend/src/layers/LayerControls.tsx` controls layer selection, M1
  history/live mode, opacity, basemap and applicable layer options.
- `frontend/src/patches/PatchDetails.tsx` displays patch history and M1/M2
  details. `RiskDetails.tsx` exists, but the latest main App currently renders
  `PatchDetails` for selected patches; verify M3-specific detail presentation
  before relying on `RiskDetails`.
- `frontend/src/timeline/TimelineControls.tsx` controls M1 historical frames
  and comparisons.
- `frontend/src/model/ModelCardPanel.tsx` and `frontend/src/Guide.tsx` provide
  model/intro UI.
- `frontend/src/data/dryadApi.ts` contains shared fetch/error helpers and
  current API functions.

Current UI reality on `origin/main`:

- M1 condition, mortality and trend remain the historical/live foundation.
- M2 exposes vegetation class, anomaly flag, NDVI-change and NDMI-change
  layers; M2 data is precomputed for one summer.
- M3 exposes the continuous rule-based risk index, within-Shaver risk rank,
  risk change and weather scenarios. M3 is still untrained and uncalibrated.
- M4 active-fire detections and historical perimeters are separate overlays.
  Fire-spread simulation is available through the API but is not a general
  frontend layer.
- Safe Route is a separate patch-graph tool; it is not road routing or an
  operational evacuation route.
- `docs/FRONTEND_SPEC.md` remains broader than the implemented UI. Keep nulls
  as unavailable data and do not fabricate predictions in the client.
- Basemaps use external CARTO/OSM/Esri tile sources. The public basemap works
  without a CARTO key. If configured, `VITE_CARTO_API_KEY` belongs in
  `frontend/.env.local` and must be public/restricted because it is exposed to
  the browser.

## Data sources, keys and local-only inputs

See `docs/DATA_SOURCES.md` for current download procedures and attribution.
`README.md` documents the Windows development setup.

- NASA FIRMS VIIRS: M4 live detections and archived detections. Requires
  personal `FIRMS_MAP_KEY` in the repository-root `.env` for API usage; do not
  share/commit it.
- CAL FIRE perimeters: large raw download in `data/raw/`; backend serves the
  smaller processed Shaver file.
- LANDFIRE: M3 static table uses LF2020 elevation/slope/aspect and LF2024
  FBFM40. The generated table is `data/processed/patch_static_features.csv`.
  Raw rasters live under ignored `data/raw/landfire/`. Aspect is circular mean
  of directed values; `-1` flat pixels are excluded.
- Open-Meteo: opt-in M3 weather source when `M3_WEATHER_SOURCE=forecast`;
  requires no API key. Credit Open-Meteo where its data/results are displayed.
- CARTO basemap key is optional. If used, `VITE_CARTO_API_KEY` belongs in
  `frontend/.env.local`, not the repository-root `.env`; restrict it because
  Vite exposes it to the browser. The public basemap works without a key.
- M1 live data depends on Google Earth Engine authentication and `EE_PROJECT`;
  this is not a CARTO or FIRMS API key. Without authorization, live M1 may be
  unavailable while other layers still work.
- M2 serves precomputed data under `data/processed/vegetation/`.
- M3 offline weather fixture is under `data/fixtures/`. The API reads Shaver
  static features from `data/processed/patch_static_features.csv`;
  `data/training/m3_static_features.csv` is not used by the serving loader.
- Do not commit `.env`, raw downloads, credentials, or data directories marked
  local-only/ignored.

## Documentation map and known disagreements

- `docs/STUDY_AREA.md` — grid, CRS, study area.
- `README.md` — Windows setup, run commands, checks and optional key setup.
- `docs/DATA_SOURCES.md` — sources, local downloads, and attribution.
- `docs/FRONTEND_SPEC.md` — desired frontend product; some functionality is
  not implemented.
- `docs/MODEL_EVALUATION.md` — M1, M3 and M4 evidence/limitations; read before
  describing model quality.
- `docs/module_readiness/M3_AGENT_BRIEF.md` — M3 ownership and original phase
  requirements; some current source behavior has moved beyond its original
  stub plan.
- `docs/module_readiness/M4_STATUS_FOR_M3.md` and
  `docs/module_readiness/FIRE_SENTINEL_M3_M4_ALIGNMENT.md` — historical
  M3/M4 coordination; confirm against current source.
- `docs/module_readiness/m3.md` — currently stale on stub/model status.
- `docs/module_readiness/m4_fire_monitoring.md` — includes useful evaluation
  and data details but predates patch routing.
- `docs/API_CONTRACT.md` — currently has unresolved Git conflict markers; do
  not treat it as a clean schema reference until the owner resolves it.

## Worktree preservation

At the 2026-12-12 status check, this workspace was on
`m3-phase2-model` at `7de0be2`; `origin/main` was at `bea1596`. The local
workspace had these user changes. Preserve them; do not clean, reset, or
overwrite them without explicit permission:

- Modified: `data/samples/forest_health_sample.geojson`,
  `docs/MODEL_EVALUATION.md`, `frontend/package-lock.json`, and this handoff.
- Untracked: `cache/`.

The current local branch is not necessarily the latest main branch. Main
contains the M3/M4 feature history and the `bea1596` App hook repair. Inspect
both `git status --short --branch` and the target branch before committing or
merging. Do not stage broadly; the local changes above were not included in
the main-branch repair.

## Suggested next LLM instructions

Before any next task, inspect current Git status and follow the user's scope.
Do not assume the current checkout matches `origin/main`. In particular:

1. Preserve current local changes and ignored files; ask before integrating
   exploratory training artifacts into the API/model.
2. Keep M3 explicitly labeled as a rule-based, untrained and uncalibrated
   index; do not describe it as a probability or warning.
3. Keep M4 detections, historical perimeters and simulated spread visually
   distinct. Do not equate simulation steps with elapsed time.
4. Treat patch routing as a research/demo path over 500 m cells, not road
   routing or an operational evacuation route.
5. Check frontend behavior against the actual API and latest `origin/main`;
   the M3-specific selected-patch detail panel is not currently wired on main.
6. Resolve `docs/API_CONTRACT.md` conflict markers only with owner direction;
   do not silently discard either side.
7. Prefer focused offline tests. Do not run training, live APIs or downloads
   unless explicitly requested.
