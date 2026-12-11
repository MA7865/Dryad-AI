
from pathlib import Path
import argparse

import geopandas as gpd
import pygridmet as gridmet
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]

MASK = ROOT / "data/training/m3_pilot/epa_sierra_nevada_l3.geojson"
OUTPUT = ROOT / "data/training/external/gridmet_gridded"

VARIABLES = [
    "erc",
    "bi",
    "fm100",
    "fm1000",
    "vpd",
    "tmmx",
    "rmin",
    "vs",
    "pr",
]


def download_year(year: int, geometry):
    output_file = OUTPUT / f"gridmet_sierra_{year}.nc"

    if output_file.exists():
        print(f"Skipping {year}: already downloaded")
        return

    print(f"Downloading gridMET for {year}...", flush=True)

    dataset = gridmet.get_bygeom(
        geometry,
        (f"{year}-01-01", f"{year}-12-31"),
        crs="EPSG:4326",
        variables=VARIABLES,
        conn_timeout=2000,
        validate_filesize=True,
    )

    dataset.to_netcdf(output_file)

    print(
        f"Saved {year}: {output_file.stat().st_size / 1024**2:.1f} MB",
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--start-year", type=int, default=1992)
    parser.add_argument("--end-year", type=int, default=2024)
    args = parser.parse_args()

    if not MASK.exists():
        raise FileNotFoundError(f"Study area mask missing: {MASK}")

    OUTPUT.mkdir(parents=True, exist_ok=True)

    print("Loading Sierra study-area boundary...")
    mask = gpd.read_file(MASK)

    if mask.crs is None:
        raise ValueError("Study area boundary has no CRS")

    geometry = unary_union(mask.to_crs("EPSG:4326").geometry)

    for year in range(args.start_year, args.end_year + 1):
        download_year(year, geometry)

    print("All requested years downloaded.")


if __name__ == "__main__":
    main()
