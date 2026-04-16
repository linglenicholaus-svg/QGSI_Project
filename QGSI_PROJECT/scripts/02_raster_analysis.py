"""
Script 2 — Raster Analysis
Reprojects Landsat B4 (Red), B5 (NIR), B10 (Thermal) TIF files to EPSG:32616,
clips to a shapefile boundary, computes NDVI and LST (°C), saves GeoTIFFs.

Expected input layout
---------------------
  data/raw/landsat/
      *_B4.TIF   – Red band
      *_B5.TIF   – NIR band
      *_B10.TIF  – Thermal band

  data/raw/census/cook_county_tracts_2023.gpkg  (created by script 01)

Outputs
-------
  data/processed/landsat_B4_reproj.tif
  data/processed/landsat_B5_reproj.tif
  data/processed/landsat_B10_reproj.tif
  data/processed/ndvi.tif
  data/processed/lst_celsius.tif
"""

import sys
import numpy as np
from pathlib import Path

import rasterio
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.mask import mask as rio_mask
from rasterio.warp import calculate_default_transform, reproject
import geopandas as gpd
from shapely.ops import unary_union

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
ROOT        = Path(__file__).resolve().parent.parent
LANDSAT_DIR = ROOT / "data" / "raw" / "landsat"
PROCESSED   = ROOT / "data" / "processed"
PROCESSED.mkdir(parents=True, exist_ok=True)

BOUNDARY_FILE = ROOT / "data" / "raw" / "census" / "cook_county_tracts_2023.gpkg"

TARGET_CRS = CRS.from_epsg(32616)   # UTM Zone 16N

# Landsat Collection 2 Level-2 scale factors for LST (Band 10)
LST_SCALE  =  0.00341802
LST_OFFSET = 149.0
KELVIN_TO_C = 273.15

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def find_band(band_suffix: str) -> Path:
    """Locate a Landsat band TIF by its suffix, e.g. '_B4.TIF'."""
    patterns = [f"*{band_suffix}", f"*{band_suffix.upper()}", f"*{band_suffix.lower()}"]
    for pat in patterns:
        matches = list(LANDSAT_DIR.glob(pat))
        if matches:
            return matches[0]
    raise FileNotFoundError(
        f"Cannot find band '{band_suffix}' in {LANDSAT_DIR}.\n"
        f"Place Landsat TIF files in {LANDSAT_DIR} and re-run."
    )


def reproject_raster(src_path: Path, dst_path: Path, target_crs=TARGET_CRS) -> None:
    """Reproject a single-band raster to target_crs and save."""
    with rasterio.open(src_path) as src:
        transform, width, height = calculate_default_transform(
            src.crs, target_crs, src.width, src.height, *src.bounds
        )
        profile = src.profile.copy()
        profile.update(
            crs=target_crs,
            transform=transform,
            width=width,
            height=height,
            nodata=src.nodata if src.nodata is not None else 0,
        )
        with rasterio.open(dst_path, "w", **profile) as dst:
            reproject(
                source=rasterio.band(src, 1),
                destination=rasterio.band(dst, 1),
                src_transform=src.transform,
                src_crs=src.crs,
                dst_transform=transform,
                dst_crs=target_crs,
                resampling=Resampling.bilinear,
            )
    print(f"  Reprojected → {dst_path.name}")


def clip_raster(src_path: Path, shapes, dst_path: Path) -> None:
    """Clip a raster to vector shapes (list of geometries in same CRS)."""
    with rasterio.open(src_path) as src:
        out_image, out_transform = rio_mask(src, shapes, crop=True)
        profile = src.profile.copy()
        profile.update(
            transform=out_transform,
            width=out_image.shape[2],
            height=out_image.shape[1],
        )
        with rasterio.open(dst_path, "w", **profile) as dst:
            dst.write(out_image)
    print(f"  Clipped     → {dst_path.name}")


def load_boundary_shapes(crs=TARGET_CRS):
    """Return dissolved Cook County boundary as list of __geo_interface__ dicts."""
    gdf = gpd.read_file(BOUNDARY_FILE).to_crs(crs)
    dissolved = unary_union(gdf.geometry)
    return [dissolved.__geo_interface__]


def save_array_as_tif(
    array: np.ndarray,
    reference_path: Path,
    dst_path: Path,
    nodata: float = np.nan,
    dtype: str = "float32",
) -> None:
    """Save a numpy array as a single-band GeoTIFF using an existing raster as template."""
    with rasterio.open(reference_path) as ref:
        profile = ref.profile.copy()
    profile.update(count=1, dtype=dtype, nodata=nodata)
    with rasterio.open(dst_path, "w", **profile) as dst:
        dst.write(array.astype(dtype), 1)
    print(f"  Saved       → {dst_path.name}")

# ---------------------------------------------------------------------------
# Main processing steps
# ---------------------------------------------------------------------------

def main():
    print("=== Step 2: Raster Analysis ===\n")

    # ------------------------------------------------------------------
    # Locate raw bands
    # ------------------------------------------------------------------
    print("[1/5] Locating Landsat bands …")
    try:
        b4_raw  = find_band("_B4.TIF")
        b5_raw  = find_band("_B5.TIF")
        b10_raw = find_band("_B10.TIF")
    except FileNotFoundError as e:
        print(f"\nERROR: {e}", file=sys.stderr)
        sys.exit(1)

    print(f"  B4  = {b4_raw.name}")
    print(f"  B5  = {b5_raw.name}")
    print(f"  B10 = {b10_raw.name}")

    # ------------------------------------------------------------------
    # Reproject to EPSG:32616
    # ------------------------------------------------------------------
    print("\n[2/5] Reprojecting to EPSG:32616 …")
    b4_reproj  = PROCESSED / "landsat_B4_reproj.tif"
    b5_reproj  = PROCESSED / "landsat_B5_reproj.tif"
    b10_reproj = PROCESSED / "landsat_B10_reproj.tif"

    reproject_raster(b4_raw,  b4_reproj)
    reproject_raster(b5_raw,  b5_reproj)
    reproject_raster(b10_raw, b10_reproj)

    # ------------------------------------------------------------------
    # Load boundary and clip
    # ------------------------------------------------------------------
    print("\n[3/5] Clipping to Cook County boundary …")
    shapes = load_boundary_shapes()

    b4_clip  = PROCESSED / "landsat_B4_clip.tif"
    b5_clip  = PROCESSED / "landsat_B5_clip.tif"
    b10_clip = PROCESSED / "landsat_B10_clip.tif"

    clip_raster(b4_reproj,  shapes, b4_clip)
    clip_raster(b5_reproj,  shapes, b5_clip)
    clip_raster(b10_reproj, shapes, b10_clip)

    # ------------------------------------------------------------------
    # Read clipped arrays
    # ------------------------------------------------------------------
    def read_band(path: Path) -> np.ndarray:
        with rasterio.open(path) as src:
            arr = src.read(1).astype("float32")
            nd  = src.nodata
        if nd is not None:
            arr[arr == nd] = np.nan
        return arr

    red = read_band(b4_clip)
    nir = read_band(b5_clip)
    tir = read_band(b10_clip)   # raw DN for thermal

    # ------------------------------------------------------------------
    # NDVI
    # ------------------------------------------------------------------
    print("\n[4/5] Computing NDVI …")
    with np.errstate(divide="ignore", invalid="ignore"):
        ndvi = np.where(
            (nir + red) == 0,
            np.nan,
            (nir - red) / (nir + red),
        ).astype("float32")

    ndvi_out = PROCESSED / "ndvi.tif"
    save_array_as_tif(ndvi, b4_clip, ndvi_out)
    print(f"  NDVI range: [{np.nanmin(ndvi):.3f}, {np.nanmax(ndvi):.3f}]")

    # ------------------------------------------------------------------
    # LST (°C)  — Landsat Collection 2 L2 formula:
    #   LST_K = DN * 0.00341802 + 149.0
    #   LST_C = LST_K − 273.15
    # ------------------------------------------------------------------
    print("\n[5/5] Computing LST (°C) …")
    lst_kelvin  = tir * LST_SCALE + LST_OFFSET
    lst_celsius = lst_kelvin - KELVIN_TO_C

    # Mask pixels that were nodata in the thermal band
    lst_celsius[np.isnan(tir)] = np.nan

    lst_out = PROCESSED / "lst_celsius.tif"
    save_array_as_tif(lst_celsius, b10_clip, lst_out)
    print(f"  LST range:  [{np.nanmin(lst_celsius):.1f}, {np.nanmax(lst_celsius):.1f}] °C")

    print("\n=== Raster analysis complete ===")
    print(f"Outputs in: {PROCESSED}")


if __name__ == "__main__":
    main()
