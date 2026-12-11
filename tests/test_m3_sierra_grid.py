import geopandas as gpd
from shapely.geometry import box

from scripts import build_m3_sierra_grid


def test_sierra_grid_retains_shaver_cells_outside_mask_and_marks_them(tmp_path, monkeypatch):
    mask_path = tmp_path / "mask.geojson"
    shaver_path = tmp_path / "shaver.geojson"
    mask_path.touch()
    shaver_path.touch()

    mask = gpd.GeoDataFrame(
        geometry=[box(500000, 4100000, 501000, 4100500)],
        crs="EPSG:32611",
    )
    shaver = gpd.GeoDataFrame(
        {
            "patch_id": ["P_r000_c000", "P_r000_c001"],
            "row": [0, 0],
            "col": [0, 1],
        },
        geometry=[
            box(500000, 4100000, 500500, 4100500),
            box(502000, 4100000, 502500, 4100500),
        ],
        crs="EPSG:32611",
    )
    original_geometries = shaver.to_crs("EPSG:4326").set_index("patch_id").geometry

    def fake_read_file(path):
        return mask.copy() if str(path) == str(mask_path) else shaver.copy()

    monkeypatch.setattr(build_m3_sierra_grid.gpd, "read_file", fake_read_file)
    grid = build_m3_sierra_grid.build_sierra_grid(mask_path, shaver_path)
    by_id = grid.set_index("patch_id")

    assert {"P_r000_c000", "P_r000_c001"}.issubset(by_id.index)
    assert by_id.loc["P_r000_c000", "is_shaver"]
    assert by_id.loc["P_r000_c001", "is_shaver"]
    assert by_id.loc["P_r000_c000", "geometry"].equals(original_geometries["P_r000_c000"])
    assert by_id.loc["P_r000_c001", "geometry"].equals(original_geometries["P_r000_c001"])
    assert (~grid["is_shaver"]).sum() == 1
