import json
from shapely.geometry import shape, box, mapping
from shapely.ops import unary_union, transform
from pyproj import Transformer

g = json.load(open(r"data\training\m3_pilot\epa_sierra_nevada_l3.geojson"))
geom = unary_union([shape(f["geometry"]) for f in g["features"]])
geom = geom.intersection(box(-121.5, 35.0, -118.0, 40.5))

t = Transformer.from_crs(4326, 3857, always_xy=True).transform
geom = transform(t, geom).simplify(300)      # 300 m tolerance keeps the file small
geom = geom.buffer(0)                        # cleans up any invalid geometry

fc = {
    "type": "FeatureCollection",
    "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::3857"}},
    "features": [{"type": "Feature", "properties": {}, "geometry": mapping(geom)}],
}
text = json.dumps(fc)
open("sierra_3857.geojson", "w").write(text)
print("characters:", len(text))