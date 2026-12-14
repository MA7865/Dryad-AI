# M1 - Forest health (Shaver Lake)

M1 turns satellite, terrain and climate data into three things for each of the 2,061 shared 500 m patches around Shaver Lake, California:

1. a **condition index** (0-100): greenness and moisture compared with unburned forest in the area;
2. a **mortality likelihood** from a trained model: how likely US Forest Service aerial surveys are to map dying trees in the patch;
3. a **five-summer trend** of the condition index relative to similar patches.

It also provides past summers and seasons for a time player (19 frames), a live layer refreshed from Google Earth Engine, and a model card. Everything is served by FastAPI and drawn by the map frontend in `frontend/`.

Scores are relative. They are not probabilities and they do not diagnose a cause (see Limits).

## Quick start

```
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt                       # scikit-learn is pinned: the saved model needs that version
python -m modules.forest_health.build_outputs         # builds the summer layer into data/cache/forest_health/
uvicorn backend.app.main:app --reload --reload-dir backend --reload-dir modules
```

Open http://127.0.0.1:8000/docs and try the endpoints.

Live data needs Earth Engine access: run `python -c "import ee; ee.Authenticate()"` once and set `EE_PROJECT` to your project. Without it the API still serves the summer layer, the time series and the model card, and the live layer returns a 503 with an explanation. To warm the live cache before a demo (3 to 6 minutes), run `python -m modules.forest_health.refresh`.

Frontend: `cd frontend`, `npm install`, `npm run dev`, then open http://localhost:5173 (see `frontend/.env.example`).

## What M1 delivers

| Output | Meaning |
|---|---|
| `health_index`, `health_band` | Condition 0-100. Bands: Healthy, Moderate stress, High stress, Post-fire recovery (more than half burned since 2015), Not scored. Relative to unburned forest; not a mortality predictor. |
| `mortality_likelihood`, `mortality_band`, `mortality_percentile` | Model output. Bands Lower, Elevated, High use Sierra-wide cutoffs (see the model card). The percentile ranks the patch among scored Shaver Lake patches. |
| `trend_label`, `trend_slope` | Five-summer trend relative to peers. Context only. |
| `ndvi`, `ndmi`, `burn_status`, `data_quality`, `model_status` | Supporting values and reasons a patch is not scored. |
| Timeline | 19 frames: summers 2022-2026 (one fixed scale) plus experimental autumn, winter and spring frames (each relative to the same season). Mortality exists for summer frames only. |
| Live layer | Condition for the latest 30 days; the mortality score applies to the latest completed summer. |

## API

All routes are under `/api/v1`. Full field lists are in `docs/API_CONTRACT.md` and `docs/DATA_DICTIONARY.md`.

| Route | Returns |
|---|---|
| `GET /layers/forest-health?period=summer\|live` | GeoJSON of all patches. Extra parameters: `frame=2023-summer` or `year=2023` for a past frame; `geometry=false` for properties only (about 5x smaller). |
| `GET /layers/forest-health/timeline` | Frames plus per-patch series for the time player, in one call. |
| `GET /layers/forest-health/status` | Build times, live refresh state, live window. |
| `GET /layers/forest-health/model-card` | Training data, evaluation, bands, calibration, importance, limits. |
| `GET /patches/{patch_id}/forest-health` | Click-panel data: summer values, five-summer history, live block. |
| `GET /patches/{patch_id}/forest-health/timeline` | One patch across all frames. |

Missing values are `null`, never 0. The live layer answers 503 (with `Retry-After`) while it is first computed.

## How it works

```
Earth Engine: Sentinel-2, WorldCover, MODIS burned area, SRTM, TerraClimate
      |
features_gee.py  (one feature recipe, used for training and serving)
      |-- scoring.py ------> condition index, bands, trend      -> summer layer, history, timeline
      '-- model_service.py -> mortality likelihood (trained model) -> live layer
live_service.py: background refresh (default every 6 hours), kept in memory
interface.py -> FastAPI (backend/app/api/forest_health.py) -> frontend
```

- **One recipe.** `features_gee.py` defines every feature once, so the model never sees training and serving features computed differently. `scripts/check_parity.py` confirms that features recomputed through the live path match the training table.
- **Model.** Gradient-boosted decision trees on 16 inputs: terrain, tree cover, climate, Sentinel-2 summer indices, their spread inside the patch, and the change since the previous summer. Trained on 51,641 labelled patch-years from 15,457 USFS mortality polygons across the Sierra Nevada (2021-2024). Shaver Lake was never used in training.
- **Live data.** The newest satellite scene is usually 1 to 5 days old. Climate data (TerraClimate) ends in 2024, so the pipeline uses the latest year available and reports it as `mortality_climate_year`.

## Results

Full tables: `docs/M1_MODEL_CARD.md` (generated from the model card; do not edit by hand).

| Test | Result |
|---|---|
| Whole 20 km map blocks held out | AUC 0.78 (95% 0.77-0.80). The 10% of patches flagged most strongly were mapped as damaged 69% of the time, against 25% overall. |
| Shaver Lake, never seen (683 patches, 99 damaged) | AUC 0.71. Top 10% flagged: 29% damaged vs 14.5% overall. |
| Terrain and climate alone vs plus satellite features | About +0.01 AUC from satellite data in whole-block testing; no demonstrable gain in the strictest test (new places and a new year). |
| Condition index vs 22 USFS polygons in the Shaver box | AUC 0.18: it tracks greenness and forest type, not damage. |
| Five-summer trend | AUC 0.54 (before the survey year), 0.61 (including it): context only. |

AUC is a ranking score: 0.5 is a coin flip and 1.0 is perfect. It is not the percentage of correct answers.

## Project layout

```
modules/forest_health/
  features_gee.py        single definition of the satellite, terrain and climate features
  scoring.py             condition index, bands, five-summer trend
  build_outputs.py       builds the summer layer, history and sample from the committed table
  build_summers.py       refreshes the summer feature table from Earth Engine (once a year)
  live_gee.py            Earth Engine access for any date window
  live_service.py        background refresh and in-memory cache of the live layer
  refresh.py             builds the live layer (also runnable from the command line)
  model_service.py       applies the trained model to the Shaver Lake patches
  interface.py           the functions the backend calls
  paths.py               every file location in one place
  gee/                   the browser scripts the first summer table was built with
scripts/                 label download, training sample, feature extraction, training, checks
models/m1_mortality_hgb.joblib      the trained model (needs the pinned scikit-learn)
data/processed/          small committed files: m1_features_summers.csv, m1_reference_bounds.json,
                         m1_model_card.json, m1_mortality_history.json, m1_seasonal_history.json
data/cache/forest_health/           generated files (not in Git)
data/training/                      training data (not in Git)
```

## Configuration

| Variable | Purpose |
|---|---|
| `EE_PROJECT` | Earth Engine project to use (default is the author's; set your own) |
| `EE_SERVICE_ACCOUNT`, `EE_KEY_FILE` | Optional service-account login for a server (never commit the key) |
| `M1_LIVE` | `off` disables Earth Engine calls (tests, machines without access) |
| `M1_LIVE_TTL_HOURS` | Live refresh interval (default 6) |
| `M1_LIVE_TEST` | `1` enables the live Earth Engine test |

## Tests

```
python -m pytest -q
$env:M1_LIVE_TEST = "1"; python -m pytest tests/test_m1_live_gee.py; Remove-Item Env:M1_LIVE_TEST
```

M1 tests are in `tests/test_m1_*.py`. They cover scoring rules, the API, the live service (with a fake Earth Engine) and the model service. `conftest.py` turns the live layer off for tests.

## Reproduce the model (about 30 minutes, needs Earth Engine)

```
python -m scripts.count_ids_sierra                 # optional: how many USFS polygons exist
python scripts/fetch_ids_sierra.py                 # USFS polygons -> data/training/
python scripts/make_training_cells.py              # sample of 500 m cells
python -m scripts.extract_training_features --workers 3
python -m scripts.train_baselines                  # environment-only vs plus satellite, three tests
python -m scripts.train_final                      # trains the model, writes models/ and the model card
python -m scripts.make_model_card_md               # docs/M1_MODEL_CARD.md
python -m scripts.build_mortality_history          # mortality for each summer (timeline)
python -m scripts.build_seasonal_history           # optional: autumn, winter, spring frames (30-60 min)
```

Checks: `check_parity`, `check_live_scores`, `check_shaver_calibration`, `check_trajectory`, `check_seasons`.

## Limits

- The model predicts where USFS surveyors map tree mortality (mostly bark beetles). It is not a general forest-health measure and cannot name a cause.
- Terrain, tree cover and climate provide most of the skill; satellite features add a small gain.
- Survey polygons are approximate aerial sketches; the survey service has no flight-coverage layer, so "no polygon" may mean "not surveyed". Negatives are cells within 3 km of a polygon.
- The likelihood is relative to surveyed forest, not a real-world probability. At Shaver Lake it ranks patches sensibly (mean predicted 0.154 vs observed 0.145 on labelled patches) but does not capture year-to-year intensity.
- Burned patches (over 5% burned since 2015) and patches with under 20% tree cover are not scored.
- The mortality model uses summer composites, so it applies to the latest completed summer. Seasonal frames are experimental and only comparable within the same season.
- Climate inputs lag real time by more than a year.
- Shaver Lake results rest on 99 damaged patches and have no confidence interval.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `503 Summer layer not built` | Run `python -m modules.forest_health.build_outputs` |
| `503` on the live layer | It is being computed (3 to 6 minutes after a cold start). Retry, or run `refresh` first |
| Live chip says the data is days old | The saved copy is older than the refresh interval; a background refresh is running |
| `model-card` returns 404 | Run `python -m scripts.train_final` |
| scikit-learn version warning or load error | Install the pinned version from `requirements.txt` |
| `ModuleNotFoundError: modules` | Run from the repo root with `python -m ...` |
| API feels slow | Use `--reload-dir backend --reload-dir modules`, warm the cache with `refresh`, and request `geometry=false` where geometry is not needed |

## Related

M2 (vegetation and the exploratory anomaly flag) serves `GET /api/v1/layers/vegetation`. The other modules are described in the root `README.md`. Handoff notes for teammates: `docs/m1_for_m2.md`.