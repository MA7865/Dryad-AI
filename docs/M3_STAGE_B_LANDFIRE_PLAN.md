# M3 Stage B LANDFIRE Plan

Training bounding box: compute the bounding box of the cached EPA “Sierra Nevada”
Level III geometry intersected with the approved original FIRMS box
`(-121.5, 35.0, -118.0, 40.5)`. Download it once via the viewer for a 500 m-grid
area, not a hand-drawn rectangle, and preserve the exact clipped geometry.

LANDFIRE downloads in Colab or WSL:

- LF 2020 Elevation CONUS (topographic).
- LF 2020 Slope Degree CONUS (topographic).
- LF 2020 Aspect CONUS (topographic).
- LF 2024 FBFM40 CONUS (fuel).
- EPA Sierra Nevada Level III boundary or use the cached local GeoJSON.

Put full-extent LANDFIRE TIFFs under `data/raw/landfire/`; do not commit rasters.
Colab/WSL must export a plain CSV. It may use rasterio, Pillow/numpy, or GDAL,
but Windows local scripts must not require rasterio.

Static CSV definitions:

- 500 m grid aligned to EPSG:32611, matching `patch_static_features.csv`.
- `elev_m`, `slope_deg`, `aspect_deg`: means/circular mean over valid pixels.
- `fuel_model`: modal valid FBFM40 code.
- `fuel_group`: project mapping of FBFM40 groups.
- `burnable_frac`: fraction of patch area whose fuel pixels are burnable.
- LF2020 elevation/slope/aspect and LF2024 FBFM40 exactly preserve versions.

Colab/WSL export:

1. Upload `scripts/build_m3_sierra_grid.py`, `scripts/export_m3_static_features_colab.py`,
   `data/grid.geojson`, the Sierra mask GeoJSON, and the four full-extent TIFFs.
2. Run the grid builder first; it writes `data/training/sierra_500m_grid.geojson`
   and preserves all existing Shaver `patch_id` values.
3. Run `python export_m3_static_features_colab.py --grid data/training/sierra_500m_grid.geojson ...`.
4. Download `m3_patch_static_features.csv`; it is plain CSV and has no rasterio dependency.
5. The Windows-local path only consumes the exported CSV and the label builder applies
   `burnable_mask` separately from fuel/static missing values.
