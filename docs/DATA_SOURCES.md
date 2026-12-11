# Data Sources

Raw data is **not stored in the repo** (it is large, and `data/raw/` is in `.gitignore`).
Each team member downloads it once, following the steps below, so everyone works from the same inputs.

Study area and grid rules are in `docs/STUDY_AREA.md`.

---

## 1. NASA FIRMS (satellite fire detections)

Used by: M4 (`active_fire` layer; also useful to M3 as a check on risk predictions).

**Each person needs their own key. Never share it or commit it.**

1. Request a free MAP_KEY: https://firms.modaps.eosdis.nasa.gov/api/map_key/ (an email address is enough).
2. Copy `.env.example` to `.env` in the repo root and set:
   ```
   FIRMS_MAP_KEY=your_key_here
   ```
3. Check that `.env` is listed in `.gitignore` before you save the key.

Test your setup from the repo root:

```
python scripts/fetch_firms_sample.py
```

This prints the data-availability table and saves a small sample to `data/samples/firms_sample.csv`.

### Which satellite source to use

| Need | Source | Covers (checked 2026-11-10) |
|---|---|---|
| Live / recent monitoring | `VIIRS_NOAA20_NRT` or `VIIRS_NOAA21_NRT` | NOAA-20 from 2026-08-01, NOAA-21 from 2024-01-17, up to today |
| History, 2018 to mid-2026 | `VIIRS_NOAA20_SP` / `VIIRS_NOAA21_SP` | NOAA-20 from 2018-04-01, NOAA-21 from 2023-03-01, up to 2026-07-31 |
| History before 2018 (e.g. the 2016 Goose fire) | `VIIRS_SNPP_SP` | 2012-01-20 to 2026-07-31 |

Notes:
- Suomi NPP (SNPP) stopped delivering new observations on 2 November 2026. Do not use SNPP for live data. Its archive (`_SP`) is still the right source for older fires.
- One area request covers 1 to 5 days, so longer periods need several requests.
- Detections are **satellite thermal detections, not confirmed fires**. FIRMS warns of false alarms from hot surfaces such as bright roofs.
- `confidence` for VIIRS is `l`, `n` or `h` (low, nominal, high). It is not the same scale as MODIS confidence.
- Acknowledgement (required by NASA when using the data): "We acknowledge the use of data and/or imagery from NASA's Fire Information for Resource Management System (FIRMS), part of NASA's Land, Atmosphere Near real-time Capability for Earth observations (LANCE)."

Availability can change. Re-run `scripts/fetch_firms_sample.py` to print the current table.

---

## 2. CAL FIRE historical fire perimeters

Used by: M4 (historical layer, time-slider playback, validation of fire spread), and M3 (fire labels).

What it is: polygons outlining the area each fire burned, with fire name, year, alarm date, containment date, cause and acres.

**Download once into `data/raw/`:**

1. Source: California Fire Perimeters (all), https://www.lab.data.ca.gov/dataset/california-fire-perimeters-all
   geojson format file was downloaded
2. File used by the team so far: `California_Historic_Fire_Perimeters_-4891938132824355098` (about 249.5 MB).
3. Save it in `data/raw/` without renaming it, so scripts and notes refer to the same name.

Known properties of this file (from our first run):
- Coordinate system: EPSG:3857 (the scripts convert it to EPSG:4326 / UTM 11N as needed).
- 23,334 features, with fields including `YEAR_`, `FIRE_NAME`, `ALARM_DATE`, `CONT_DATE`, `CAUSE`, `GIS_ACRES`.
- Many older fires have no name or dates, so always check for missing values.
- The polygon is usually the **final** burned area, not the fire's shape hour by hour.

List the fires that touch the study area:

```
python scripts/list_fires_in_box.py "data/raw/California_Historic_Fire_Perimeters_-4891938132824355098"
```

This writes `data/processed/fires_in_box.csv`. Do not commit the raw file.

---

## 3. Shared grid (committed to the repo)

`data/grid.geojson` is built by `scripts/make_grid.py` and **is** in the repo. Everyone loads this file; nobody builds their own grid. See `docs/STUDY_AREA.md`.

---

## Setup checklist for a new team member

1. Clone the repo and create a virtual environment (`.venv/`, not committed).
2. Install the packages the scripts need: `pip install -r requirements.txt`
3. Get a FIRMS key and create `.env` (section 1).
4. Download the perimeter file into `data/raw/` (section 2).
5. Run the two test scripts above and check that they finish without errors.

## 4. Sentinel-2 surface reflectance (Google Earth Engine)
Used by: M1. Collection `COPERNICUS/S2_SR_HARMONIZED`. Free Earth Engine account; nothing is downloaded.
- June-September median composites (scenes under 60% cloud, cloud/shadow/snow masked with the scene classification band); NDVI (B8,B4), NDMI (B8,B11), NBR (B8,B12) averaged over the tree pixels of each 500 m patch.
- Live window: the newest 30 days. Newest scene is typically 1-5 days old.
- One recipe for training and serving: `modules/forest_health/features_gee.py`. Acknowledgement: "Contains modified Copernicus Sentinel data."

## 5. ESA WorldCover v200 (tree mask)
Used by: M1. Class 10 = tree cover (2021). Patches under 20% tree cover are not scored.

## 6. MODIS burned area (MCD64A1)
Used by: M1. Share of each patch burned since 2015 (500 m, coarse). Burned patches (over 5%) are excluded from the model; mostly burned (over 50%) show "Post-fire recovery".

## 7. SRTM elevation
Used by: M1. Elevation, slope and aspect from `USGS/SRTMGL1_003`.

## 8. TerraClimate (climate)
Used by: M1 (model inputs). Climatic water deficit (water year Oct-Sep) and summer drought index. **The dataset ends in 2024 in Earth Engine, so later summers use the latest year available** (reported as `mortality_climate_year`).

## 9. USFS Insect and Disease Survey (damage areas)
Used by: M1 (labels for training and testing). Layer 1 of `https://apps.fs.usda.gov/arcx/rest/services/EDW/EDW_InsectandDiseaseSurvey_01/MapServer`.
- Sierra Nevada 2021-2024: 15,457 polygons (98% mortality; 68% fir engraver; 53% moderate damage or worse). 2025 is incomplete and not used.
- Caveats: sketch maps drawn from aircraft, partly generalized, no published accuracy assessment, no flight-coverage layer.
- Download once and share: `python -m scripts.count_ids_sierra`, `python scripts/fetch_ids_sierra.py` (saves to `data/training/`, not in Git).

## 10. Training data (not in Git)
`data/training/` holds the sampled cells and features. Regenerate (about 30 minutes): `python scripts/fetch_ids_sierra.py`, `python scripts/make_training_cells.py`, `python -m scripts.extract_training_features --workers 3`, `python -m scripts.train_baselines`, `python -m scripts.train_final`, `python -m scripts.make_model_card_md`.

## 11. M3 terrain and fuel data (manual setup)

M3's static table is `data/processed/patch_static_features.csv`.

### LANDFIRE sources

- Elevation: LF2020 Elevation (`LF2020_Elev_CONUS`) - metres above sea level,
  LANDFIRE/USGS EROS, DOI `10.5066/P1LJEZ3G`.
- Slope: LF2020 Slope Degrees (`LF2020_SlpD_CONUS`) - degrees.
- Aspect: LF2020 Aspect (`LF2020_Asp_CONUS`) - degrees from true north.
- Fuel: LF2024 Scott and Burgan 40 fuel models
  (`LF2024_FBFM40_CONUS`) - numeric FBFM40 codes.

All clipped rasters use native CRS EPSG:5070 (NAD83 / US Albers Conical Equal
Area) with 30 m pixels. The grid is transformed from EPSG:4326 to EPSG:5070
before patch aggregation.

Elevation and slope are mean valid-pixel values. Aspect uses the circular mean
of values from `0` through `359`; `-1` marks flat pixels and is excluded.
Patches with no valid directed aspect are `null`. Fuel is the most common valid
FBFM40 code. Missing values are `null`, not zero.

Rebuild from the downloaded rasters:

```
python scripts/build_patch_static_features.py
```

Optional explicit paths:

```
python scripts/build_patch_static_features.py --dem <elev.tif> --slope <slopedeg.tif> --aspect <aspect.tif> --landfire <fbfm40.tif>
```

### License and provenance

- LF2020 topographic products: USGS/LANDFIRE; metadata states no use constraints.
  Source DOI: `https://doi.org/10.5066/P1LJEZ3G`.
- LF2024 FBFM40: LANDFIRE/USGS; use the license and provenance in the
  metadata bundled with the downloaded LF2024 product.

## 12. M3 weather input

The backend uses the offline fixture by default. To opt in to Open-Meteo
forecasts, set `M3_WEATHER_SOURCE=forecast` before starting the backend. The
provider queries the three Shaver-area reference points in
`data/fixtures/ignition_risk_baseline.json`, caches forecasts for 30 minutes,
and summarizes each requested 24-hour window using maximum temperature,
minimum relative humidity, maximum wind speed, and total precipitation.

Forecast failures return HTTP 503; the backend does not silently fall back to
the fixture. Restart the backend after changing `M3_WEATHER_SOURCE`. The
rule-based score remains uncalibrated and is not a probability or warning.
