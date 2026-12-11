import pandas as pd, geopandas as gpd

t = pd.read_csv("data/training/m3_static_features.csv")
g = gpd.read_file("data/training/sierra_500m_grid.geojson").to_crs(4326)
m = g.merge(t[["patch_id", "outside_raster"]], on="patch_id")
print("outside squares bounds (W,S,E,N):", m[m.outside_raster].total_bounds.round(2))
print("inside squares bounds  (W,S,E,N):", m[~m.outside_raster].total_bounds.round(2))
print("inside squares with missing fuel:", int(t[~t.outside_raster].fuel_model.isna().sum()))
print("inside squares with missing elevation:", int(t[~t.outside_raster].elev_m.isna().sum()))
s = gpd.read_file("data/grid.geojson")[["patch_id"]]
miss = t[(~t.outside_raster) & t.fuel_model.isna()]
print("missing-data squares that are Shaver:", int(miss.patch_id.isin(s.patch_id).sum()), "of", len(miss))