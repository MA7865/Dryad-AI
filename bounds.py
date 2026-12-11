import json
from shapely.geometry import shape, box, mapping
from shapely.ops import unary_union

g = json.load(open(r"data\training\m3_pilot\epa_sierra_nevada_l3.geojson"))
geom = unary_union([shape(f["geometry"]) for f in g["features"]])
geom = geom.intersection(box(-121.5, 35.0, -118.0, 40.5))
print("bounds (W, S, E, N):", [round(v, 3) for v in geom.bounds])
json.dump({"type": "Feature", "properties": {}, "geometry": mapping(geom)},
          open("sierra_clipped.geojson", "w"))