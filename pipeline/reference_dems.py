#!/usr/bin/env python3
"""Sample two further DEMs at every obstacle, for the Word report's annex
comparing CopDEM with them:

  SRTM GL1   NASA Shuttle Radar Topography Mission, 1 arc-second, version 3
             (void-filled). C-band radar, acquired 11-22 Feb 2000. Heights on
             EGM96 -> converted to EGM2008 here (vertical_datum.to_egm2008).
             Read from OpenTopography's public bucket (no login):
             https://opentopography.s3.sdsc.edu/raster/SRTM_GL1/SRTM_GL1_srtm/<N42E019>.tif
  GEM-15     Google GEM-15 v1.1 (experimental), 15 m, from sub-metre optical
             stereo imagery acquired through 2024 (mainly 2022-2024). DSM
             (mean of the native DSM in the 15 m cell, plus its 5th/95th
             percentile and standard deviation) and a bare-earth DTM
             (machine-learning model). Heights on EGM2008. Public COGs:
             gs://climate-and-sustainability/gem-15_v1.1.0 (CC BY 4.0,
             "This dataset is produced by Google").

Both are read remotely as Cloud-Optimised GeoTIFF windows (GDAL /vsicurl),
bilinear at the obstacle coordinate between cell centres, like the CopDEM
reading (extract_dem.frac_index). Datasets are not resampled first.

    python pipeline/reference_dems.py serbia|montenegro

Adds columns to data/obstacles/<slug>/all_obstacles.csv (obstacles_all.py):
  srtm_egm2008_m, error_srtm_m             SRTM reading, SRTM - obstacle base
  gem_dsm_m, error_gem_dsm_m               GEM-15 DSM, DSM - base
  gem_dsm_p5_m, gem_dsm_p95_m, gem_dsm_std_m   within-cell spread of the DSM
  gem_dtm_m, error_gem_dtm_m               GEM-15 DTM, DTM - base
"""
import csv
import math
import os
import sys
from pathlib import Path

os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
os.environ.setdefault("CPL_VSIL_CURL_ALLOWED_EXTENSIONS", ".tif")
os.environ.setdefault("VSI_CACHE", "TRUE")

sys.path.insert(0, str(Path(__file__).parent))
import _rasterio_compat  # noqa: F401
import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.windows import Window

import export_geojson
import obstacles_all
from extract_dem import frac_index
from vertical_datum import EGM96, to_egm2008

SRTM_URL = "https://opentopography.s3.sdsc.edu/raster/SRTM_GL1/SRTM_GL1_srtm/{tile}.tif"
GEM_URL = ("https://storage.googleapis.com/climate-and-sustainability/gem-15_v1.1.0/"
           "p{lat10}_p{lon10}/w{lon}s{lat}/{kind}/zall/mosaic.tif")
GEM_DSM_BANDS = {"gem_dsm_m": 1, "gem_dsm_p5_m": 2, "gem_dsm_p95_m": 4, "gem_dsm_std_m": 5}

ROOT = Path(__file__).parent.parent
_open = {}
_to_crs = {}


def _src(url):
    if url not in _open:
        try:
            _open[url] = rasterio.open("/vsicurl/" + url)
        except rasterio.errors.RasterioIOError:
            _open[url] = None  # no tile (e.g. GEM-15 gap): leave the value empty
    return _open[url]


def sample(src, x, y, band=1):
    """Bilinear between cell centres at (x, y) in src's CRS; None if outside
    the raster or any of the four cells is nodata. Clamped (not
    extrapolated) within half a cell of the edge."""
    frow, fcol = frac_index(src, x, y)
    if not (0 <= frow <= src.height and 0 <= fcol <= src.width):
        return None
    frow, fcol = frow - 0.5, fcol - 0.5
    r0 = min(max(int(math.floor(frow)), 0), src.height - 2)
    c0 = min(max(int(math.floor(fcol)), 0), src.width - 2)
    dr, dc = min(max(frow - r0, 0.0), 1.0), min(max(fcol - c0, 0.0), 1.0)
    b = src.read(band, window=Window(c0, r0, 2, 2), masked=True).astype("float64")
    if np.ma.is_masked(b) and b.mask.any() or np.isnan(b.filled(np.nan)).any():
        return None
    b = b.filled()
    return float((b[0, 0] * (1 - dc) + b[0, 1] * dc) * (1 - dr) + (b[1, 0] * (1 - dc) + b[1, 1] * dc) * dr)


def _xy(src, lon, lat):
    key = src.crs.to_string()
    if key not in _to_crs:
        _to_crs[key] = Transformer.from_crs("EPSG:4326", src.crs, always_xy=True)
    return _to_crs[key].transform(lon, lat)


def srtm_tile(lon, lat):
    return f"N{math.floor(lat):02d}E{math.floor(lon):03d}"


def srtm_egm2008(lon, lat):
    src = _src(SRTM_URL.format(tile=srtm_tile(lon, lat)))
    v = sample(src, lon, lat) if src else None
    return None if v is None else to_egm2008(lon, lat, v, EGM96)


def gem_url(lon, lat, kind):
    lo, la = math.floor(lon), math.floor(lat)
    return GEM_URL.format(lat10=la // 10 * 10, lon10=lo // 10 * 10, lon=lo, lat=la, kind=kind)


def gem(lon, lat):
    out = {}
    dsm, dtm = _src(gem_url(lon, lat, "dsm")), _src(gem_url(lon, lat, "dtm"))
    for key, band in GEM_DSM_BANDS.items():
        out[key] = sample(dsm, *_xy(dsm, lon, lat), band=band) if dsm else None
    out["gem_dtm_m"] = sample(dtm, *_xy(dtm, lon, lat)) if dtm else None
    return out


def run(slug):
    path = obstacles_all.paths(slug)["csv"]
    rows = obstacles_all.load(slug)
    missing = {"srtm": 0, "gem_dsm": 0, "gem_dtm": 0}
    for i, r in enumerate(rows):
        lon, lat, base = float(r["lon"]), float(r["lat"]), float(r["elev_base_egm2008_m"])
        vals = {"srtm_egm2008_m": srtm_egm2008(lon, lat), **gem(lon, lat)}
        for k, v in vals.items():
            r[k] = "" if v is None else f"{v:.3f}"
        for k, err in (("srtm_egm2008_m", "error_srtm_m"), ("gem_dsm_m", "error_gem_dsm_m"),
                       ("gem_dtm_m", "error_gem_dtm_m")):
            r[err] = "" if vals[k] is None else f"{vals[k] - base:.3f}"
        missing["srtm"] += vals["srtm_egm2008_m"] is None
        missing["gem_dsm"] += vals["gem_dsm_m"] is None
        missing["gem_dtm"] += vals["gem_dtm_m"] is None
        if (i + 1) % 50 == 0:
            print(f"  {i + 1}/{len(rows)}", flush=True)
    fields = list(rows[0].keys())
    with open(path, "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=fields)
        wr.writeheader()
        wr.writerows(rows)
    print(f"{len(rows)} obstacles sampled; no value: {missing}; updated {path}")
    export_geojson.csv_to_geojson(path, obstacles_all.paths(slug)["geojson"])


def vrt_paths(slug):
    d = ROOT / "data" / "refdem"
    return {k: d / f"{slug}_{k}.vrt" for k in ("srtm", "gem_dsm", "gem_dtm")}


def build_vrts(slug):
    """Mosaics (GDAL VRT) of the SRTM and GEM-15 tiles under the obstacles,
    reading the remote COGs through /vsicurl/, for the QGIS project. Nothing
    is downloaded; QGIS reads the needed windows (the COGs have overviews).
    GEM-15 DSM: band 1 (mean height) only. All GEM-15 cells used here are in
    UTM 34N (EPSG:32634), so one VRT can hold them."""
    import subprocess
    exe = os.environ.get("GDALBUILDVRT", r"C:\OSGeo4W\bin\gdalbuildvrt.exe")
    with open(obstacles_all.paths(slug)["csv"], newline="", encoding="utf-8") as f:
        cells = sorted({(math.floor(float(r["lon"])), math.floor(float(r["lat"]))) for r in csv.DictReader(f)})
    urls = {"srtm": [SRTM_URL.format(tile=srtm_tile(lo + .5, la + .5)) for lo, la in cells],
            "gem_dsm": [gem_url(lo + .5, la + .5, "dsm") for lo, la in cells],
            "gem_dtm": [gem_url(lo + .5, la + .5, "dtm") for lo, la in cells]}
    for k, out in vrt_paths(slug).items():
        out.parent.mkdir(parents=True, exist_ok=True)
        args = [exe, "-q", "-overwrite"] + (["-b", "1"] if k == "gem_dsm" else []) + [str(out)]
        subprocess.run(args + ["/vsicurl/" + u for u in urls[k]], check=True,
                       env={**os.environ, "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR"})
        print(f"wrote {out} ({len(cells)} tiles)")


if __name__ == "__main__":
    run(sys.argv[1])
