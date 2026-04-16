"""
Script 1 — Data Download
Downloads Chicago Cook County census tracts (TIGER 2023), park polygons
(OpenStreetMap via osmnx), and EPA EJScreen 2023 CSV.
Saves to data/raw/ subfolders; filters tracts to FIPS county 031.
"""

import os
import sys
import zipfile
import urllib.request
from pathlib import Path

import geopandas as gpd
import pandas as pd
import requests
import osmnx as ox

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent.parent
RAW_CENSUS  = ROOT / "data" / "raw" / "census"
RAW_PARKS   = ROOT / "data" / "raw" / "parks"
RAW_EJSCREEN = ROOT / "data" / "raw" / "ejscreen"

for d in [RAW_CENSUS, RAW_PARKS, RAW_EJSCREEN]:
    d.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# 1. Census TIGER 2023 — Illinois tracts, then filter to Cook County (031)
# ---------------------------------------------------------------------------
TIGER_URL = (
    "https://www2.census.gov/geo/tiger/TIGER2023/TRACT/"
    "tl_2023_17_tract.zip"          # Illinois (FIPS state 17)
)
TIGER_ZIP  = RAW_CENSUS / "tl_2023_17_tract.zip"
TIGER_DIR  = RAW_CENSUS / "tl_2023_17_tract"
COOK_OUT   = RAW_CENSUS / "cook_county_tracts_2023.gpkg"

def download_tiger():
    if COOK_OUT.exists():
        print(f"[census] Already exists: {COOK_OUT}")
        return

    if not TIGER_ZIP.exists():
        print(f"[census] Downloading TIGER tracts … {TIGER_URL}")
        urllib.request.urlretrieve(TIGER_URL, TIGER_ZIP)
        print(f"[census] Saved {TIGER_ZIP}")

    if not TIGER_DIR.exists():
        print("[census] Extracting …")
        with zipfile.ZipFile(TIGER_ZIP, "r") as z:
            z.extractall(TIGER_DIR)

    shp = next(TIGER_DIR.glob("*.shp"))
    gdf = gpd.read_file(shp)

    # COUNTYFP column contains the 3-digit county FIPS
    cook = gdf[gdf["COUNTYFP"] == "031"].copy()
    cook = cook.to_crs("EPSG:4326")
    cook.to_file(COOK_OUT, driver="GPKG")
    print(f"[census] Cook County tracts saved ({len(cook)} tracts): {COOK_OUT}")

# ---------------------------------------------------------------------------
# 2. OpenStreetMap parks via osmnx
# ---------------------------------------------------------------------------
PARKS_OUT = RAW_PARKS / "cook_county_parks.gpkg"

def download_parks():
    if PARKS_OUT.exists():
        print(f"[parks]  Already exists: {PARKS_OUT}")
        return

    print("[parks]  Querying OSM for parks in Cook County, IL …")
    tags = {"leisure": "park"}
    gdf = ox.features_from_place("Cook County, Illinois, USA", tags=tags)

    # Keep only polygon/multipolygon geometries
    gdf = gdf[gdf.geometry.geom_type.isin(["Polygon", "MultiPolygon"])].copy()
    gdf = gdf.to_crs("EPSG:4326")

    # Flatten multi-index columns returned by osmnx
    gdf.columns = [
        "_".join(str(c) for c in col).strip("_") if isinstance(col, tuple) else col
        for col in gdf.columns
    ]

    # Keep a manageable set of columns
    keep = ["geometry", "name", "leisure", "area"]
    keep = [c for c in keep if c in gdf.columns]
    gdf[keep].to_file(PARKS_OUT, driver="GPKG")
    print(f"[parks]  {len(gdf)} park polygons saved: {PARKS_OUT}")

# ---------------------------------------------------------------------------
# 3. EPA EJScreen 2023 — national CSV, filter to IL/Cook
# ---------------------------------------------------------------------------
# EPA reorganised their FTP in 2024/2025; try multiple known mirrors in order.
EJSCREEN_URLS = [
    # Current EPA EDAP portal (2023 block-group file)
    "https://edap.epa.gov/public/extensions/EJScreen_2023_BG_with_AS_CNMI_GU_VI.csv.zip",
    # Older gaftp path (may be restored)
    "https://gaftp.epa.gov/EJSCREEN/2023/EJSCREEN_2023_BG_with_AS_CNMI_GU_VI.csv.zip",
    # data.gov hosted mirror
    "https://data.epa.gov/efservice/downloads/ejscreen/ejscreen_2023_BG_with_AS_CNMI_GU_VI.csv.zip",
]
EJSCREEN_URL = EJSCREEN_URLS[0]   # kept for backwards compat
EJSCREEN_ZIP = RAW_EJSCREEN / "EJSCREEN_2023_BG.csv.zip"
EJSCREEN_CSV = RAW_EJSCREEN / "EJSCREEN_2023_BG.csv"
COOK_EJSCREEN = RAW_EJSCREEN / "cook_county_ejscreen_2023.csv"

# Column name mapping (EJScreen 2023 uses these headers)
EJSCREEN_COLS = {
    "ID": "GEOID",
    "LOWINCPCT": "low_income_pct",
    "MINORPCT":  "minority_pct",
    "ACSTOTPOP": "total_population",
    "STATE_NAME": "state_name",
}

def download_ejscreen():
    if COOK_EJSCREEN.exists():
        print(f"[ejscreen] Already exists: {COOK_EJSCREEN}")
        return

    if not EJSCREEN_ZIP.exists():
        print(f"[ejscreen] Downloading EJScreen CSV … (large file, ~200 MB)")
        resp = None
        for url in EJSCREEN_URLS:
            try:
                r = requests.get(url, stream=True, timeout=120)
                r.raise_for_status()
                resp = r
                print(f"  Using: {url}")
                break
            except Exception as e:
                print(f"  Skipping {url.split('/')[-1]}: {e}")
        if resp is None:
            print(
                "[ejscreen] ERROR: All EJScreen URLs failed.\n"
                "  Download manually from https://www.epa.gov/ejscreen/download-ejscreen-data\n"
                "  and place the CSV in: " + str(RAW_EJSCREEN),
                file=sys.stderr,
            )
            return
        total = int(resp.headers.get("content-length", 0))
        downloaded = 0
        with open(EJSCREEN_ZIP, "wb") as f:
            for chunk in resp.iter_content(chunk_size=1 << 20):
                f.write(chunk)
                downloaded += len(chunk)
                if total:
                    print(f"\r  {downloaded/total*100:.1f}%", end="", flush=True)
        print()
        print(f"[ejscreen] Saved {EJSCREEN_ZIP}")

    if not EJSCREEN_CSV.exists():
        print("[ejscreen] Extracting …")
        with zipfile.ZipFile(EJSCREEN_ZIP, "r") as z:
            z.extractall(RAW_EJSCREEN)

    # The extracted filename may differ; find it
    csv_files = list(RAW_EJSCREEN.glob("*.csv"))
    if not csv_files:
        print("[ejscreen] ERROR: no CSV found after extraction", file=sys.stderr)
        return
    src_csv = csv_files[0]

    print(f"[ejscreen] Reading {src_csv} …")
    df = pd.read_csv(src_csv, dtype={"ID": str}, low_memory=False)

    # Filter to Cook County, IL  (FIPS state 17, county 031)
    # EJScreen block-group IDs are 12-digit FIPS: SSCCCTTTTTTB
    df["state_fips"]  = df["ID"].str[:2]
    df["county_fips"] = df["ID"].str[2:5]
    cook_df = df[(df["state_fips"] == "17") & (df["county_fips"] == "031")].copy()

    # Rename key columns
    rename = {k: v for k, v in EJSCREEN_COLS.items() if k in cook_df.columns}
    cook_df = cook_df.rename(columns=rename)

    cook_df.to_csv(COOK_EJSCREEN, index=False)
    print(f"[ejscreen] {len(cook_df)} block groups saved: {COOK_EJSCREEN}")

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    print("=== Step 1: Download data ===\n")
    download_tiger()
    print()
    download_parks()
    print()
    download_ejscreen()
    print("\n=== Download complete ===")
