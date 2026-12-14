# DRYAD AI

DRYAD AI is a research and demonstration application for exploring forest
health, vegetation, ignition risk, weather scenarios, and fire activity around
Shaver Lake, California. It is not an operational emergency-alert system.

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

  Never commit the local `.env` file.
- **M1 live Earth Engine data:** this uses Earth Engine authentication and an
  `EE_PROJECT`, not a CARTO or FIRMS key. Without Earth Engine authorization,
  live M1 data can report unavailable; the rest of the app can still run.
- **M3 weather:** fixture data is the default and needs no key. To opt in to
  Open-Meteo, set `$env:M3_WEATHER_SOURCE = "forecast"` in the backend
  terminal before starting the API. Open-Meteo does not require an API key.

Restart the relevant dev server after changing environment variables.

## Checks

```powershell
# Frontend type check
Set-Location frontend
npm.cmd run typecheck

# Focused offline M3 tests (from the repository root)
Set-Location ..
python -m pytest tests/test_m3_contracts.py -m "not live" -k "weather_provider or weather_forecast_endpoint" -q
```
## M1 - Forest health

Condition index, mortality likelihood (trained model) and five-summer trend for the 2,061 Shaver Lake patches, with a 19-frame time series and a live layer from Google Earth Engine.

- Run: `python -m modules.forest_health.build_outputs`, then `uvicorn backend.app.main:app --reload --reload-dir backend --reload-dir modules`, then open `/docs`.
- Live data needs Earth Engine access (see the module README). Without it the API still works, minus the live layer.
- Endpoints: `/api/v1/layers/forest-health` (summer, live, `frame` or `year`), `/timeline`, `/status`, `/model-card`, `/api/v1/patches/{patch_id}/forest-health`.
- Key result: AUC 0.78 on map blocks the model had not seen, 0.71 at Shaver Lake (never used in training). Scores are relative, not probabilities.
- Details: `modules/forest_health/README.md`, `docs/M1_MODEL_CARD.md`, `docs/module_readiness/m1.md`, `docs/API_CONTRACT.md`.