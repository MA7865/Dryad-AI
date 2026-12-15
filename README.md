# DRYAD AI

### Demo video (Eiman Fatima -543105 & Romaisa Kashif - 552737) - https://youtu.be/uxSBLyB8aq4
### Demo video (Arham Nabi - 545094 & Maryam Amir - 550843) - https://youtu.be/JO3X9TZxyjI

DRYAD AI is a research and demonstration application for exploring forest
health, vegetation composition, historical vegetation changes, statistical
anomalies, ignition risk, weather scenarios, live and historical fire
activity, what-if fire-spread simulation, and risk-aware routing around
Shaver Lake, California.

The application also integrates Ask Dryad, an AI chatbot
that allows users to explore patch-level information, project methodology,
model results, and data sources through natural-language questions.

It is not an operational emergency-alert system, and its simulations
are not forecasts.

## Problem

Residents, researchers, and land managers need a single, understandable view of
forest condition, vegetation anomalies, ignition risk, active fire detections,
historical fire boundaries, and possible fire-spread behavior around Shaver
Lake. These data are distributed across several agencies and formats, and raw
outputs are difficult to compare or interpret.

DRYAD AI addresses this by combining those inputs into a shared 500 m grid and
an interactive map. It helps users explore where forest stress or ignition risk
may be higher, inspect observed fire activity, compare a what-if spread
scenario, and identify routes that avoid high-risk or actively burning patches.
The system is a research and educational tool, not an emergency-alert,
evacuation, or operational fire-management system.

## AI Techniques

The project applies several course-relevant AI and computational techniques:

- **Classification:** M1 trains a HistGradientBoosting
  classifier to rank forest patches by mortality likelihood. It is evaluated
  with AUC and calibration rather than treated as a probability of an
  operational outcome.
- **Statistical anomaly detection:** M2 compares each patch's NDVI and
  NDMI against its historical summer baseline from 2022–2025, correcting
  for regional changes using unburned reference forests. Vegetation-specific
  thresholds are calibrated using historical backtests from 2024 and 2025.
  Patches exhibiting unusually negative greenness or moisture changes
  are flagged for further investigation.
- **Rule-based inference:** M3 uses a transparent weighted rule index for
  ignition risk because it is explainable and works without a large,
  location-specific labeled dataset. A trained model was also evaluated, but
  the rule-based index is shipped because its validation gain was uncertain.
- **Search:** M3 uses A* search over an 8-connected patch graph. Its cost
  penalizes risky patches, while a straight-line heuristic keeps the search
  efficient. A shortest-path route with no risk penalty is the baseline.
- **Stochastic simulation:** M4 uses a cellular automaton to model fire spread.
  Downwind neighbours have higher ignition probabilities, and a seeded random
  process makes repeated runs reproducible.
- **Retrieval-assisted NLP:** M2 implements Ask Dryad, an integrated
  AI chatbot that retrieves relevant project documentation and
  uses an LLM to answer user questions grounded in that retrieved context.

These techniques were selected to match each problem: classification for
labelled forest damage, anomaly detection for departures from normal
vegetation, explainable rules for sparse ignition labels, search for routing, retrieval-assisted NLP for accessing technical and geospatial information and a spatial simulation for what-if fire shape.

## Data and Environment

The project uses a self-developed 500 m study-area grid and the following named
datasets. The committed `data/grid.geojson` is the common spatial environment;
raw data that is too large or requires credentials is not committed.

| Component | Dataset or service | Source | License or access terms |
|---|---|---|---|
| M1 forest health / M2 vegetation | Sentinel-2 Surface Reflectance (`COPERNICUS/S2_SR_HARMONIZED`) | Copernicus / ESA via Google Earth Engine | Copernicus Sentinel data; free and open use with attribution |
| M1 forest health | ESA WorldCover v200 tree mask | ESA WorldCover | CC BY 4.0 |
| M1 forest health | MODIS MCD64A1 burned area | NASA LP DAAC | NASA EOSDIS data-use terms; public scientific use |
| M1 forest health | SRTMGL1 elevation | NASA / USGS | Public-domain USGS data |
| M1 forest health | TerraClimate | University of California Merced | CC BY 4.0 |
| M1 forest health | USFS Insect and Disease Survey | U.S. Forest Service | Public U.S. government data; attribution is recommended |
| M2 vegetation | LANDFIRE LF2024 Existing Vegetation Type (EVT), 30 m | [USGS / LANDFIRE](https://landfire.gov/vegetation/evt) | Publicly available reference data; see LF2024 product metadata for usage terms |
| M2 anomaly detection | Derived historical NDVI and NDMI features, summers 2022–2026 | M1 processed Sentinel-2 feature tables | Project-generated features derived from Copernicus Sentinel data |
| M2 chatbot | Project knowledge snapshot: 2,061 patch records, 38 FAQs, model cards, methodology and source metadata | Project-generated JSON knowledge base | Project license and applicable upstream data terms |
| M2 chatbot | Groq API, `openai/gpt-oss-120b` | Groq / OpenAI | Hosted inference subject to Groq service terms and the underlying model license |
| M3 terrain and fuel | LANDFIRE 2020 elevation, slope, aspect and LANDFIRE 2024 FBFM40 | USGS / LANDFIRE | No use constraints are stated for the LF2020 products; the downloaded LF2024 metadata supplies its terms |
| M3 weather | Open-Meteo forecast and historical weather | Open-Meteo | CC BY 4.0; attribution required |
| M4 active fires | NASA FIRMS VIIRS detections | NASA LANCE / FIRMS | FIRMS terms require acknowledgement; detections are not confirmed fires |
| M4 historical fires | CAL FIRE fire perimeters | California Open Data / CAL FIRE | Public California open data; the source does not provide a separate license identifier |
| M4 spread validation | CAL FIRE perimeters plus Open-Meteo historical wind | CAL FIRE and Open-Meteo | See the two source rows above |

The complete provenance, download instructions, caveats, and acknowledgements
are in [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md). The study-area and grid
rules are in [docs/STUDY_AREA.md](docs/STUDY_AREA.md).

## Working Implementation

The implementation is a Python FastAPI backend, a TypeScript/React frontend,
and reusable Python modules. It runs locally with Python 3.11 or newer and
Node.js 20 or newer. The backend exposes the model, simulation, data, and
routing APIs; the frontend presents them on an interactive map.

Key implementation locations:

- `backend/app/main.py` and `backend/app/api/` - API application and routes.
- `modules/forest_health/` - forest-health features, model service, and outputs.
- `modules/vegetation/` - vegetation preprocessing, anomaly detection.
- `modules/chatbot/` - knowledge retrieval, prompt construction,
  and LLM integration.
- `modules/ignition_risk/` and `modules/routing/` - risk scoring and A* routing.
- `modules/fire_monitoring/` - FIRMS access, perimeters, caching, and spread
  simulation.
- `frontend/src/` - React map, controls, detail panels, and API integration.
- `tests/` - offline contract, API, model, routing, and simulation tests.

## Run locally (Windows / PowerShell)

Use two terminals from the repository root.

### 1. Set up and start the backend

Create a Python environment and install the repository dependencies once:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Start the API:

```powershell
python -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
```

The API is at `http://127.0.0.1:8000`; interactive API documentation is at
`http://127.0.0.1:8000/docs`.

### 2. Set up and start the frontend

In the second terminal:

```powershell
Set-Location frontend
npm.cmd install
npm.cmd run dev
```

Open the local URL printed by Vite (normally `http://127.0.0.1:5173/`). Keep
both terminals running while using the app.

### Linux / macOS

The same steps in bash:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn backend.app.main:app --reload            # terminal 1, repository root

cd frontend && npm install && npm run dev        # terminal 2
```

The offline fixture data and committed outputs allow the application to start
without API credentials. Optional live services are described below.

## API keys and optional services

The app can start without an API key:

- **CARTO basemap (optional):** set `VITE_CARTO_API_KEY` in
  `frontend/.env.local`. Start from `frontend/.env.example`; this key is
  exposed to the browser, so use only a public/restricted key. The current
  public basemap works without it.
- **NASA FIRMS fire detections (optional):** set `FIRMS_MAP_KEY` in a
  repository-root `.env` file. Create it from the example only if you do not
  already have one:

  ```powershell
  if (-not (Test-Path .env)) { Copy-Item .env.example .env }
  ```

  Never commit the local `.env` file. A free MAP_KEY can be requested from the
  NASA FIRMS website. Without it, `/api/v1/fires/active` returns an error (not
  an empty list); the rest of the app still runs.
- **M1 live Earth Engine data:** this uses Earth Engine authentication and an
  `EE_PROJECT`, not a CARTO or FIRMS key. Without Earth Engine authorization,
  live M1 data can report unavailable; the rest of the app can still run.
- **M3 weather:** fixture data is the default and needs no key. To opt in to
  Open-Meteo, set `$env:M3_WEATHER_SOURCE = "forecast"` in the backend
  terminal before starting the API. Open-Meteo does not require an API key.
- **M2 Ask Dryad chatbot:** the chatbot uses
  the Groq API. The configured model is `openai/gpt-oss-120b`.
  Obtain an API key from the Groq website. Set `$env:GROQ_API_KEY = "your_groq_api_key"`
  in the backend terminal before starting the FastAPI server.
  
Restart the relevant dev server after changing environment variables.

## Checks

```powershell
# Backend tests (offline tests are the default; live tests are skipped)
python -m pytest -q

# M2 vegetation, anomaly detection and API contract tests
python -m pytest tests/test_m2_vegetation.py tests/test_m2_detection.py tests/test_m2_api_contract.py -q

# M2 chatbot tests (external Groq requests are mocked)
python -m pytest tests/test_m2_chatbot.py -q

# Frontend type check
Set-Location frontend
npm.cmd run typecheck

# Focused offline M3 tests (from the repository root)
Set-Location ..
python -m pytest tests/test_m3_contracts.py -m "not live" -k "weather_provider or weather_forecast_endpoint" -q

# M4 fire tests (offline; FIRMS calls are mocked)
python -m pytest tests/test_active_fire.py tests/test_fire_api.py tests/test_fire_cache.py tests/test_perimeters.py tests/test_fire_spread.py tests/test_spread_v0.py tests/test_slope.py -q
```

## Evaluation

TThe project uses task-specific quantitative evaluation, including
held-out model testing, baseline comparisons, historical backtesting,
data-coverage analysis, retrieval testing, and software verification.

| Component | Metric and protocol | Result | Baseline |
|---|---|---|---|
| M1 forest-health classifier | AUC on whole 20 km blocks held out from training, plus unseen Shaver Lake patches | 0.78 on held-out blocks; 0.71 at Shaver Lake | Environment-only model: 0.764 AUC on held-out blocks |
| M2 anomaly detection | Historical backtesting and vegetation-specific threshold calibration | 2,172 backtest records across 2024–2026; 1,448 calibration records across six vegetation groups | Historical patch mean with regional reference correction |
| M3 ignition-risk model | PR-AUC on a locked 2024-2025 test of 749 ignition point-days | 5.5% above the VPD-only baseline, but the confidence interval crosses zero | VPD-only risk score |
| M3 safe routing | Mean extra distance and risk reduction over the evaluation scenarios in `data/eval/` | 9.93% longer on the baseline scenario and 2.34% lower route risk; A* expanded 862.7 nodes versus 1,380.5 for Dijkstra | Shortest path with no risk penalty |
| M4 fire-spread simulation | Mean IoU against CAL FIRE final outlines on 12 held-out fires | 0.40 with wind; 0.37 for the round baseline | A round fire of the same area and ignition point |

The M1 model also reports calibration and damage capture in the top risk bands.
The M3 rule-based index is the shipped implementation because the experimental
trained model's improvement was not robust enough. M4's held-out result is a
modest improvement and is not consistent across every fire.

Full protocols, tables, and interpretation are in
[docs/MODEL_EVALUATION.md](docs/MODEL_EVALUATION.md). The M1 model card is in
[docs/M1_MODEL_CARD.md](docs/M1_MODEL_CARD.md).

## Analysis

### Successes

- A common spatial grid lets independent modules produce comparable patch-level
  outputs.
- M1 identifies a useful ranking of damaged patches and has a reproducible,
  spatially held-out evaluation.
- M2 
- M3 gives explainable ignition-risk scores and uses A* to make a concrete
  risk-aware routing decision.
- M4 clearly separates observed detections and perimeters from simulated
  output, and uses a deterministic seed for reproducible scenarios.
- The application can run offline with committed fixtures and tests.

### Failures and limitations

- M1's satellite features add only a small amount of AUC, and the strictest
  new-place/new-year test does not demonstrate a reliable gain.
- M2 anomaly thresholds currently support six vegetation groups and
  have not been independently validated against confirmed disturbance
  observations. The current vegetation layer is a prepared summer
  2026 snapshot.
- M3's trained ignition-risk model is not sufficiently robust to replace the
  transparent rule index. Its scores are relative, not probabilities or alerts.
- M4's simulation is given the final burned area, so it predicts shape rather
  than fire size or timing. It lacks fuel moisture, spotting, water barriers,
  and a real clock, and coarse wind data causes large direction errors.
- Ask Dryad uses a static project knowledge snapshot and an external
  Groq-hosted language model. Retrieval tests have been conducted,
  but generated-answer accuracy requires further evaluation..
- The study area is limited to Shaver Lake and nearby Sierra Nevada conditions;
  the models should not be assumed to transfer to other regions.

### Possible improvements

- Add larger and more spatially diverse training data, stronger temporal
  holdouts, and uncertainty estimates.
- Calibrate M3 risk scores with more ignition labels and test them across
  seasons and locations.
- Add fuel, moisture, terrain, and high-resolution weather to M4; predict burn
  extent and timing; and evaluate with confidence intervals over more fires.
- Add automated end-to-end browser tests and a CI workflow that runs the fresh
  installation, backend tests, frontend type check, and production build.
- Expand the chatbot knowledge base, introduce semantic retrieval,
  improve evidence-grounding evaluation, and automate knowledge
  snapshot updates.

## M1 - Forest health

Condition index, mortality likelihood (trained model) and five-summer trend for the 2,061 Shaver Lake patches, with a 19-frame time series and a live layer from Google Earth Engine.

- Run: `python -m modules.forest_health.build_outputs`, then `uvicorn backend.app.main:app --reload --reload-dir backend --reload-dir modules`, then open `/docs`.
- Live data needs Earth Engine access (see the module README). Without it the API still works, minus the live layer.
- Endpoints: `/api/v1/layers/forest-health` (summer, live, `frame` or `year`), `/timeline`, `/status`, `/model-card`, `/api/v1/patches/{patch_id}/forest-health`.
- Key result: AUC 0.78 on map blocks the model had not seen, 0.71 at Shaver Lake (never used in training). Scores are relative, not probabilities.
- Details: `modules/forest_health/README.md`, `docs/M1_MODEL_CARD.md`, `docs/module_readiness/m1.md`, `docs/API_CONTRACT.md`.

## M2 - Vegetation, anomaly detection and AI chatbot

Vegetation mapping, historical NDVI/NDMI change analysis, vegetation-specific anomaly detection and a retrieval-assisted AI chatbot (Ask Dryad) across the 2,061 Shaver Lake patches.

- **Vegetation mapping:** LANDFIRE LF2024 Existing Vegetation Type (EVT) data at 30 m resolution is aggregated into the shared 500 m grid, identifying dominant vegetation classes, class proportions, supporting pixel counts and data coverage. The layer contains 45 reported vegetation classes.

- **Satellite features:** Sentinel-2 imagery is processed using Google Earth Engine, cloud masking, median summer composites and patch-level aggregation to extract NDVI and NDMI.

- **Anomaly detection:** Compares summer 2026 vegetation indices against each patch's 2022–2025 historical baseline, correcting for regional changes using unburned reference forests. Vegetation-specific thresholds are calibrated using the lower 5th percentile of historical changes from 2024–2025. A patch is flagged when either adjusted index falls below its corresponding threshold.

- **Ask Dryad chatbot:** Retrieval-assisted NLP using exact patch-ID matching and keyword retrieval from a local knowledge base containing 2,061 patch records, 38 FAQs and project documentation. Retrieved context is passed to the Groq-hosted `openai/gpt-oss-120b` model to generate answers.

- **Run:** Start the backend and frontend as described above. Vegetation layers use committed outputs and require no API key. Set the server-side `GROQ_API_KEY` to enable chatbot generation.

- **Endpoint:** `GET /api/v1/layers/vegetation` (`as_of=2026`, optional `patch_id` filtering). Chatbot routes are defined in `backend/app/api/chatbot.py`.

- **Frontend:** Four interactive layers — Vegetation, Anomaly Flag, NDVI Change and NDMI Change — with selected-patch details and the integrated Ask Dryad chatbot.

- **Key results:** Threshold calibration uses 1,448 historical records across six vegetation classes. Of 724 evaluated patches in 2026, 93 were flagged (12.8%), 631 were not flagged and 1,337 were not evaluated across the full grid. Documented chatbot evaluation reports 17/17 FAQ retrieval cases, 2/2 patch lookups, 2/2 unsupported or missing cases and 15 passing automated tests.

- **Limits:** Anomaly flags prioritize investigation rather than diagnose disease. Chatbot generation depends on Groq connectivity, and generated-answer accuracy requires further evaluation.

- **Code:** `modules/vegetation/` (`preprocessing.py`, `vegetation.py`, `anomaly.py`, `detection.py`), `modules/chatbot/` (`retrieval.py`, `service.py`), `backend/app/api/vegetation.py`, `backend/app/api/chatbot.py` and `frontend/src/chatbot/`.

- **Details:** `docs/module_readiness/m2.md`, `docs/M2_CHATBOT.md`, `notebooks/m2/vegetation_analysis.ipynb`.

## M3 - Ignition risk and safe routing

Relative next-24-hour ignition-risk score and category (low, moderate, high, extreme) for each of the 2,061 Shaver Lake patches, weather "what-if" scenarios, and A* routing that avoids risky patches and M4 active-fire patches.

- Method: a transparent rule-based risk index (weighted weather, terrain and fuel features), not a trained model. A trained model was tested but is experimental (see key result).
- Inputs: weather (temperature, humidity, wind speed, precipitation, VPD), terrain (elevation, slope, aspect) and fuel (LANDFIRE FBFM40 fuel model and fuel groups), joined to the shared grid `data/grid.geojson` through `patch_static_features.csv`.
- Weather: fixture data by default (no key, works offline). Set `M3_WEATHER_SOURCE=forecast` to use Open-Meteo (no key needed).
- Routing: A* search over the 8-connected patch graph with cost = distance × (1 + 12 × risk²) and a straight-line heuristic; patches with M4 active fires are blocked. Baseline: the shortest path with no risk term.
- Run: start the API as above, then open `/docs` for the M3 risk, scenario and routing endpoints.
- Key result: on a locked 2024–2025 test (749 independent ignition point-days, 2018–2025), the trained model's PR-AUC was 5.5% above the VPD-only baseline, but the interval crosses zero, and a location-only model scored highest. So the app ships the rule-based index.
- Code: `modules/ignition_risk/` (`interface.py` loading, scoring and scenarios; `features.py` rule logic; `weather_provider.py` fixture/live weather) and the route file `ignition_risk.py` in the API.
- Details: `docs/module_readiness/M3_AGENT_BRIEF.md`, `docs/module_readiness/FIRE_SENTINEL_M3_M4_ALIGNMENT.md`.

## M4 - Fire monitoring and spread simulation

Near-real-time satellite heat detections (NASA FIRMS), historical fire perimeters (CAL FIRE) and a what-if fire-spread simulation on the 2,061 Shaver Lake patches. Detections and perimeters are labelled `data_kind: "observed"`; the simulation is labelled `data_kind: "simulated"` and is never shown as a real fire.

- **Live detections:** VIIRS hot spots from NOAA-20/NOAA-21 (`VIIRS_NOAA20_NRT` by default), usually published within about 3 hours of a satellite pass. Low-confidence detections are dropped and each detection is tagged with its `patch_id`. The backend caches answers for 10 minutes (FIRMS limits requests per key); if FIRMS fails, the last good answer up to 6 hours old is served with `data_quality: "stale"`. No detections returns an empty collection (200); FIRMS unavailable returns 502. A detection is a hot pixel, not a confirmed fire.
- **Historical perimeters:** final outlines of past CAL FIRE fires that overlap the study area (about 100). Build the clean file once with `python scripts/build_perimeters.py` (needs the CAL FIRE download in `data/raw/`, which is not committed). Areas are in hectares, dates in UTC, and missing values stay `null` ("Data unavailable"), never 0.
- **Spread simulation:** a stochastic cellular automaton. From an ignition point, burning cells ignite neighbours one at a time, with downwind neighbours more likely, until the chosen area has burned. Inputs: ignition lon/lat (inside the study area), target area (0 to 50 km²), wind direction the wind blows FROM (degrees), wind strength `wind_k` (0 to 6; 0 = no wind effect) and a seed (same inputs give the same fire). Each patch reports the `simulation_step` it was reached (an order, not a time) and its `burned_fraction`.
- Endpoints: `GET /api/v1/fires/active` (`start`, `end`, `source`), `GET /api/v1/fires/perimeters` (`year_from`, `year_to`), `POST /api/v1/simulations/fire-spread`.
- Front end: the "Fire monitoring (M4)" sidebar panel, with independent toggles for live detections, perimeters and the simulation (ignition point picked on the map).
- Key result: tested on 12 past fires against their CAL FIRE final outlines with IoU (overlap divided by union; 1 = perfect). A round fire of the same area scores 0.356; wind-biased spread 0.416 (one average wind) and 0.422 (hourly wind from Open-Meteo). On fires held out from tuning: 0.40 vs 0.37. Adding slope gave no further gain. This is a modest gain and not on every fire.
- Limits: the simulation is given the fire's area, so it predicts shape, not size or timing; it has no fuel map, no spotting, and the 500 m patches are coarse. It is a what-if tool, not a validated forecast.
- Data: NASA FIRMS (VIIRS active fires), CAL FIRE FRAP fire perimeters, Open-Meteo (CC BY 4.0) for historical wind.
- Code: `modules/fire_monitoring/` (`firms_client.py` FIRMS API client; `active_fire.py` detections; `perimeters.py` CAL FIRE polygons; `spread_v0.py` 90 m cellular model with wind and optional slope; `fire_spread.py` aggregation to 500 m patch GeoJSON), `backend/app/api/fires.py` (routes), `backend/app/cache.py` (live cache), `frontend/src/fires/` (map layers and panel).
- Details: `docs/module_readiness/M4_STATUS_FOR_M3.md`, `docs/module_readiness/FIRE_SENTINEL_M3_M4_ALIGNMENT.md`, `docs/API_CONTRACT.md`.

M3 and M4 share the grid conventions, EPSG:4326 GeoJSON output, EPSG:32611 (UTM 11N) for distance and area calculations, UTC timestamps, and one wind-direction rule (degrees the wind blows FROM).

## Team Contributions

| Team member | CMS ID | Primary responsibility | Contribution |
|---|---|---|---|
| Maryam Amir | 550843 | M1 - Forest health | Data preparation, model development, evaluation, and model-card documentation |
| Arham Nabi | 545094 | M2 - Vegetation and chatbot | LANDFIRE vegetation mapping, vegetation-specific threshold calibration, anomaly detection, chatbot integration, and testing |
| Eiman Fatima | 543105 | M3 - Ignition risk and routing | Feature engineering, rule-based risk model, weather integration, A* routing, and evaluation |
| Romaisa Kashif | 552737 | M4 - Fire monitoring and spread | FIRMS integration, historical perimeters, caching, cellular-automaton simulation, and validation |

All members participated in architecture decisions, integration, testing,
documentation, and project demonstrations. Each member is expected to
understand the complete system, including the shared grid, API boundaries,
evaluation methods, limitations, and the work of the other modules.


