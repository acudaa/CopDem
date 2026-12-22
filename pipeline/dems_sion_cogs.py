"""Cloud-optimised GeoTIFFs of the Sion DEMs, for reading heights in a browser.

One COG per dataset, on its native grid and CRS (nothing is resampled), so a
profile or histogram reads the published cells. Global DEMs are lossless; the
LiDAR models use LERC with a 1 cm height tolerance, about half the lossless
size. Overviews are block averages.

    python pipeline/dems_sion.py cogs      # build + check -> data/dems_sion/cogs/
    python pipeline/dems_sion.py upload    # push them to R2 (see r2.py)

Objects are cached for a year, so never replace one in place: a browser could
then mix byte ranges of two versions. Raise VERSION instead.
"""
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor

import _rasterio_compat  # noqa: F401
import numpy as np
import rasterio
from rasterio.shutil import copy as rio_copy
from rasterio.windows import Window

from dems_sion import DATA

VERSION = "v1"
PREFIX = f"dems/sion/{VERSION}"
OUT = DATA / "cogs"
Z_TOL = 0.01  # m

LERC = {"compress": "LERC_DEFLATE", "max_z_error": Z_TOL}
LOSSLESS = {"compress": "DEFLATE", "predictor": "YES", "level": 9}
SWISSTOPO = "© swisstopo, open government data"

COGS = {
    "copdem30": dict(src="copdem30.tif", opts=LOSSLESS, name="Copernicus DEM GLO-30", surface="DSM",
                     vertical="EGM2008",
                     credit="Produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence "
                            "and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; "
                            "all rights reserved"),
    "srtm_gl1": dict(src="srtm_gl1.tif", opts=LOSSLESS, name="SRTM GL1 v3", surface="DSM",
                     vertical="EGM96", credit="NASA / USGS, distributed by OpenTopography"),
    "aw3d30": dict(src="aw3d30.tif", opts=LOSSLESS, name="ALOS World 3D 30 m (AW3D30)", surface="DSM",
                   vertical="EGM96", credit="© JAXA, distributed by OpenTopography"),
    "swissalti3d_2m": dict(src="swissalti3d_2m.vrt", opts=LERC, name="swissALTI3D 2 m", surface="DTM",
                           vertical="LN02", credit=SWISSTOPO),
    "swissalti3d_05m": dict(src="swissalti3d_05m.vrt", opts=LERC, name="swissALTI3D 0.5 m", surface="DTM",
                            vertical="LN02", credit=SWISSTOPO),
    "swisssurface3d_05m": dict(src="swisssurface3d_05m.vrt", opts=LERC, name="swissSURFACE3D Raster 0.5 m",
                               surface="DSM", vertical="LN02", credit=SWISSTOPO),
}


def verify(src_path, cog_path, tol):
    """Compare every cell with the source. Returns the largest difference (m)."""
    worst = 0.0
    with rasterio.open(src_path) as a, rasterio.open(cog_path) as b:
        assert b.tags(ns="IMAGE_STRUCTURE").get("LAYOUT") == "COG", "not a COG"
        assert (a.width, a.height, a.transform, a.crs, a.dtypes, a.nodata) == \
               (b.width, b.height, b.transform, b.crs, b.dtypes, b.nodata), "grid differs from source"
        for r in range(0, a.height, 1024):
            win = Window(0, r, a.width, min(1024, a.height - r))
            x, y = a.read(1, window=win).astype("f8"), b.read(1, window=win).astype("f8")
            if a.nodata is not None:
                assert ((x == a.nodata) == (y == a.nodata)).all(), "nodata cells differ"
            worst = max(worst, float(np.abs(x - y).max()))
    # float32 spacing at 3,000 m is 0.0002 m
    assert worst <= tol + 0.0005, f"max difference {worst} m"
    return worst


def build():
    OUT.mkdir(parents=True, exist_ok=True)
    index = {"site": "Sion airport (LSGS)", "version": VERSION, "datasets": {}}
    for key, c in COGS.items():
        out, tmp = OUT / f"{key}.tif", OUT / f"{key}.part.tif"
        rio_copy(DATA / c["src"], tmp, driver="COG", blocksize=512, overviews="IGNORE_EXISTING",
                 overview_resampling="AVERAGE", bigtiff="IF_SAFER", num_threads="ALL_CPUS", **c["opts"])
        tol = Z_TOL if c["opts"] is LERC else 0.0
        worst = verify(DATA / c["src"], tmp, tol)
        tmp.replace(out)
        with rasterio.open(out) as s:
            index["datasets"][key] = {
                "file": out.name, "bytes": out.stat().st_size, "name": c["name"], "surface": c["surface"],
                "crs": f"EPSG:{s.crs.to_epsg()}", "vertical": c["vertical"], "res": list(s.res),
                "size": [s.width, s.height], "bounds": list(s.bounds), "nodata": s.nodata,
                "overviews": s.overviews(1), "z_tolerance_m": tol, "credit": c["credit"]}
            print(f"{out.name}: {out.stat().st_size / 1e6:.1f} MB, {s.width}x{s.height}, "
                  f"overviews {s.overviews(1)}, max difference {worst:.4f} m", flush=True)
    (OUT / "index.json").write_text(json.dumps(index, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"total {sum(d['bytes'] for d in index['datasets'].values()) / 1e6:.1f} MB")


def upload():
    import r2
    index = json.loads((OUT / "index.json").read_text(encoding="utf-8"))
    tifs = [OUT / d["file"] for d in index["datasets"].values()]
    client, bucket = r2.client()
    have = {o["Key"]: o["Size"] for o in r2.ls(PREFIX + "/")}

    def send(f):
        key = f"{PREFIX}/{f.name}"
        if key in have and f.suffix == ".tif":
            same = client.head_object(Bucket=bucket, Key=key)["Metadata"].get("sha256") == sha256(f)
            if not same:
                raise SystemExit(f"{key} exists with other content: raise VERSION instead of replacing it")
            print(f"{key}: already uploaded", flush=True)
            return
        cache = "public, max-age=31536000, immutable" if f.suffix == ".tif" else "public, max-age=300"
        r2.put(f, key, cache=cache, metadata={"sha256": sha256(f)})
        size = client.head_object(Bucket=bucket, Key=key)["ContentLength"]
        assert size == f.stat().st_size, f"{key}: size differs after upload"
        print(f"{key}: {size / 1e6:.1f} MB uploaded", flush=True)

    with ThreadPoolExecutor(3) as ex:
        list(ex.map(send, tifs))
    send(OUT / "index.json")  # last, so it never lists a file that is not there yet


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()
