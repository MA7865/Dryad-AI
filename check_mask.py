import geopandas as gpd
from shapely.ops import unary_union

m = gpd.read_file("data/training/m3_pilot/epa_sierra_nevada_l3.geojson")
s = gpd.read_file("data/grid.geojson")
print("mask crs:", m.crs)
print("grid crs:", s.crs)
m = m.to_crs(4326)
s = s.to_crs(4326)
print("mask bounds:", m.total_bounds.round(2))
print("grid bounds:", s.total_bounds.round(2))
inside = s.geometry.representative_point().within(unary_union(m.geometry))
print("Shaver squares inside mask:", int(inside.sum()), "of", len(s))