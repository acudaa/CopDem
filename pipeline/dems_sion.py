#!/usr/bin/env python3
"""Global DEMs vs Swiss LiDAR around Sion airport (LSGS) - illustration only.

Stacks four global/national elevation models over one area so the
difference between ~30 m global DEMs and sub-metre LiDAR is visible: the
airport, the town of Sion (buildings, the Valere/Tourbillon castle hills)
and the Rhone valley slopes rising to 2,000+ m. No analysis, no datum
conversion: each dataset is kept as published.

  Copernicus DEM GLO-30  DSM, ~30 m, EGM2008. AWS open data (no login):
                         s3://copernicus-dem-30m, COG per 1x1 degree.
  SRTM GL1 v3            DSM (C-band radar, Feb 2000), 1", EGM96.
                         OpenTopography public bucket.
  ALOS AW3D30            DSM (PRISM optical stereo 2006-2011), 1", EGM96.
                         OpenTopography public bucket (AW3D30_global).
  swissALTI3D            DTM (bare earth) from LiDAR, 0.5 m and 2 m, LV95 /
                         LN02. swisstopo STAC, latest year per 1 km tile.
  swissSURFACE3D Raster  DSM (first return: buildings, trees) from LiDAR,
                         0.5 m, LV95 / LN02. swisstopo STAC. Added next to
                         the DTM so the global DSMs have a like-for-like
                         surface model to compare with.

Areas (LV95, km):
  CORE  E 2589-2597, N 1117-1122  airport + Sion town, 0.5 m LiDAR
  WIDE  E 2583-2601, N 1111-1127  valley + both slopes, 2 m swissALTI3D and
                                  the global DEMs

    python pipeline/dems_sion.py fetch          # download + clip to data/dems_sion/
    python pipeline/dems_sion.py tiles <dir>    # terrarium web tiles -> <dir>
    python pipeline/dems_sion.py qgis           # write copdem_dems_sion.qgs
    python pipeline/dems_sion.py cogs           # COGs -> data/dems_sion/cogs/
    python pipeline/dems_sion.py upload         # COGs -> Cloudflare R2

The web viewer that uses the tiles lives in acudaa/copmobsite, dev/dems/.
"""
import json
import math
import os
import sys
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
os.environ.setdefault("CPL_VSIL_CURL_ALLOWED_EXTENSIONS", ".tif")
os.environ.setdefault("VSI_CACHE", "TRUE")

sys.path.insert(0, str(Path(__file__).parent))
import _rasterio_compat  # noqa: F401
import numpy as np
import rasterio
import requests
from pyproj import Transformer
from rasterio.warp import Resampling, reproject
from rasterio.windows import from_bounds

ROOT = Path(__file__).parent.parent
DATA = ROOT / "data" / "dems_sion"

CORE = (2589000, 1117000, 2597000, 1122000)  # LV95 xmin, ymin, xmax, ymax
WIDE = (2583000, 1111000, 2601000, 1127000)

STAC = "https://data.geo.admin.ch/api/stac/v0.9/collections/{coll}/items"
GLOBAL = {
    "copdem30": "https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_N46_00_E007_00_DEM/"
                "Copernicus_DSM_COG_10_N46_00_E007_00_DEM.tif",
    "srtm_gl1": "https://opentopography.s3.sdsc.edu/raster/SRTM_GL1/SRTM_GL1_srtm/N46E007.tif",
    "aw3d30": "https://opentopography.s3.sdsc.edu/raster/AW3D30/AW3D30_global/ALPSMLC30_N046E007_DSM.tif",
}
# (collection, resolution suffix in the asset name, area, local folder)
SWISS = {
    "swissalti3d_2m": ("ch.swisstopo.swissalti3d", "_2_2056_5728.tif", WIDE),
    "swissalti3d_05m": ("ch.swisstopo.swissalti3d", "_0.5_2056_5728.tif", CORE),
    "swisssurface3d_05m": ("ch.swisstopo.swisssurface3d-raster", "_0.5_2056_5728.tif", CORE),
}

HTTP = requests.Session()
HTTP.mount("https://", requests.adapters.HTTPAdapter(max_retries=requests.adapters.Retry(
    total=6, backoff_factor=1, status_forcelist=(429, 500, 502, 503, 504), allowed_methods=None)))

LV95_TO_WGS = Transformer.from_crs(2056, 4326, always_xy=True)


def lv95_bbox_wgs84(box, margin=0.0):
    xs, ys = [], []
    for x in (box[0], box[2]):
        for y in (box[1], box[3]):
            lon, lat = LV95_TO_WGS.transform(x, y)
            xs.append(lon); ys.append(lat)
    return min(xs) - margin, min(ys) - margin, max(xs) + margin, max(ys) + margin


# --------------------------------------------------------------------- fetch
def fetch_global(name, url):
    out = DATA / f"{name}.tif"
    if out.exists():
        print(f"  {out.name} cached"); return
    w, s, e, n = lv95_bbox_wgs84(WIDE, margin=0.01)
    with rasterio.open(url) as src:
        win = from_bounds(w, s, e, n, src.transform).round_offsets().round_lengths()
        arr = src.read(1, window=win)
        prof = src.profile.copy()
        prof.update(driver="GTiff", width=arr.shape[1], height=arr.shape[0],
                    transform=src.window_transform(win), compress="deflate",
                    predictor=3 if arr.dtype.kind == "f" else 2, tiled=True,
                    blockxsize=256, blockysize=256)
    with rasterio.open(out, "w", **prof) as dst:
        dst.write(arr, 1)
    print(f"  {out.name} {arr.shape[1]}x{arr.shape[0]} {arr.dtype}")


def swiss_items(coll, box):
    """Latest-year asset href per 1 km tile inside box (LV95)."""
    w, s, e, n = lv95_bbox_wgs84(box)
    url = STAC.format(coll=coll) + f"?bbox={w},{s},{e},{n}&limit=100"
    by_tile = {}
    while url:
        d = HTTP.get(url, timeout=60).json()
        for f in d["features"]:
            _, year, tile = f["id"].rsplit("_", 2)
            ex, ny = (int(v) * 1000 for v in tile.split("-"))
            if not (box[0] <= ex < box[2] and box[1] <= ny < box[3]):
                continue
            if tile not in by_tile or year > by_tile[tile][0]:
                by_tile[tile] = (year, f["assets"])
        url = next((l["href"] for l in d.get("links", []) if l["rel"] == "next"), None)
    return by_tile


def download(href, out):
    """curl with resume: swisstopo's server drops long transfers mid-stream
    often enough that a plain streamed GET keeps failing on 0.5 m tiles."""
    if out.exists() and out.stat().st_size > 0:
        return
    import subprocess
    tmp = out.with_suffix(".part")
    for _ in range(10):
        r = subprocess.run(["curl", "-sSfL", "--retry", "5", "--retry-all-errors", "-C", "-",
                            "-o", str(tmp), href])
        if r.returncode == 0:
            break
    else:
        raise RuntimeError(f"download failed: {href}")
    tmp.replace(out)


def write_vrt(tifs, vrt_path):
    """Mosaic VRT of same-resolution, grid-aligned LV95 tiles (hand-written:
    rasterio has no buildvrt)."""
    metas = []
    for t in tifs:
        with rasterio.open(t) as src:
            metas.append((t, src.transform, src.width, src.height, src.nodata,
                          src.dtypes[0], src.crs.to_wkt()))
    res = metas[0][1].a
    x0 = min(m[1].c for m in metas); y1 = max(m[1].f for m in metas)
    x1 = max(m[1].c + m[2] * res for m in metas); y0 = min(m[1].f - m[3] * res for m in metas)
    W, H = round((x1 - x0) / res), round((y1 - y0) / res)
    dtype = {"float32": "Float32", "int16": "Int16"}[metas[0][5]]
    nodata = metas[0][4] if metas[0][4] is not None else -9999
    root = ET.Element("VRTDataset", rasterXSize=str(W), rasterYSize=str(H))
    ET.SubElement(root, "SRS").text = metas[0][6]
    ET.SubElement(root, "GeoTransform").text = f"{x0}, {res}, 0, {y1}, 0, {-res}"
    band = ET.SubElement(root, "VRTRasterBand", dataType=dtype, band="1")
    ET.SubElement(band, "NoDataValue").text = str(nodata)
    for t, tr, w, h, *_ in metas:
        src = ET.SubElement(band, "ComplexSource")
        ET.SubElement(src, "SourceFilename", relativeToVRT="1").text = \
            Path(os.path.relpath(t, vrt_path.parent)).as_posix()
        ET.SubElement(src, "SourceBand").text = "1"
        ET.SubElement(src, "SrcRect", xOff="0", yOff="0", xSize=str(w), ySize=str(h))
        ET.SubElement(src, "DstRect", xOff=str(round((tr.c - x0) / res)),
                      yOff=str(round((y1 - tr.f) / res)), xSize=str(w), ySize=str(h))
        ET.SubElement(src, "NODATA").text = str(nodata)
    ET.indent(root)
    vrt_path.write_text(ET.tostring(root, encoding="unicode"), encoding="utf-8")


def write_combined_vrt(wide_vrt, core_vrt, out_vrt):
    """One swissALTI3D layer for QGIS: the 2 m mosaic over WIDE, resampled
    onto the 0.5 m grid, with the 0.5 m tiles on top over CORE. Its overview
    is the 2 m mosaic itself, so small scales never read the 0.5 m files.
    (Two stacked layers would multiply their hillshades over CORE.)"""
    with rasterio.open(wide_vrt) as w, rasterio.open(core_vrt) as c:
        f = round(w.res[0] / c.res[0])
        W, H = w.width * f, w.height * f
        res = c.res[0]
        x0, y1 = w.transform.c, w.transform.f
        root = ET.Element("VRTDataset", rasterXSize=str(W), rasterYSize=str(H))
        ET.SubElement(root, "SRS").text = w.crs.to_wkt()
        ET.SubElement(root, "GeoTransform").text = f"{x0}, {res}, 0, {y1}, 0, {-res}"
        band = ET.SubElement(root, "VRTRasterBand", dataType="Float32", band="1")
        ET.SubElement(band, "NoDataValue").text = str(c.nodata if c.nodata is not None else -9999)
        for src, rect in ((w, (0, 0, W, H)),
                          (c, (round((c.transform.c - x0) / res), round((y1 - c.transform.f) / res),
                               c.width, c.height))):
            el = ET.SubElement(band, "ComplexSource", resampling="bilinear")
            ET.SubElement(el, "SourceFilename", relativeToVRT="1").text = Path(src.name).name
            ET.SubElement(el, "SourceBand").text = "1"
            ET.SubElement(el, "SrcRect", xOff="0", yOff="0", xSize=str(src.width), ySize=str(src.height))
            ET.SubElement(el, "DstRect", xOff=str(rect[0]), yOff=str(rect[1]),
                          xSize=str(rect[2]), ySize=str(rect[3]))
            ET.SubElement(el, "NODATA").text = str(src.nodata if src.nodata is not None else -9999)
        ov = ET.SubElement(band, "Overview")
        ET.SubElement(ov, "SourceFilename", relativeToVRT="1").text = Path(wide_vrt).name
        ET.SubElement(ov, "SourceBand").text = "1"
    ET.indent(root)
    Path(out_vrt).write_text(ET.tostring(root, encoding="unicode"), encoding="utf-8")


def fetch():
    DATA.mkdir(parents=True, exist_ok=True)
    print("global DEMs (clipped to WIDE + 0.01 deg)")
    for name, url in GLOBAL.items():
        fetch_global(name, url)
    for name, (coll, suffix, box) in SWISS.items():
        items = swiss_items(coll, box)
        folder = DATA / name
        folder.mkdir(exist_ok=True)
        jobs = []
        for tile, (year, assets) in sorted(items.items()):
            key = next(k for k in assets if k.endswith(suffix))
            jobs.append((assets[key]["href"], folder / key))
        expected = ((box[2] - box[0]) // 1000) * ((box[3] - box[1]) // 1000)
        print(f"{name}: {len(jobs)} tiles (area has {expected})")
        with ThreadPoolExecutor(4) as ex:
            list(ex.map(lambda j: download(*j), jobs))
        write_vrt(sorted(p for _, p in jobs), DATA / f"{name}.vrt")
        # Overviews so QGIS draws the mosaic quickly at small scales.
        ovr = DATA / f"{name}.vrt.ovr"
        if not ovr.exists():
            with rasterio.Env(COMPRESS_OVERVIEW="DEFLATE", PREDICTOR_OVERVIEW="3"):
                with rasterio.open(DATA / f"{name}.vrt", "r+") as src:
                    src.build_overviews([2, 4, 8, 16, 32], Resampling.average)
        print(f"  -> {name}.vrt")
    write_combined_vrt(DATA / "swissalti3d_2m.vrt", DATA / "swissalti3d_05m.vrt", DATA / "swissalti3d.vrt")
    print("  -> swissalti3d.vrt (2 m wide + 0.5 m core)")
    years = {}
    for name, (coll, suffix, box) in SWISS.items():
        ys = sorted({p.name.split("_")[1] for p in (DATA / name).glob("*.tif")})
        years[name] = ys
    (DATA / "sources.json").write_text(json.dumps({"global": GLOBAL, "swiss_years": years}, indent=1))
    print("acquisition years:", years)


# --------------------------------------------------------------------- tiles
R = 6378137.0
ORIGIN = math.pi * R
TILE = 512
TO_MERC = Transformer.from_crs(4326, 3857, always_xy=True)


def tile_bounds(z, x, y):
    size = 2 * ORIGIN / 2 ** z
    return (-ORIGIN + x * size, ORIGIN - (y + 1) * size, -ORIGIN + (x + 1) * size, ORIGIN - y * size)


def tile_range(z, wgs_box):
    w, s, e, n = wgs_box

    def tx(lon): return int((lon + 180) / 360 * 2 ** z)

    def ty(lat):
        la = math.radians(lat)
        return int((1 - math.log(math.tan(la) + 1 / math.cos(la)) / math.pi) / 2 * 2 ** z)
    return range(tx(w), tx(e) + 1), range(ty(n), ty(s) + 1)


def terrarium(h, step):
    """Height (m) -> Terrarium RGBA; heights quantised to `step` metres so
    the lossless tiles compress (LiDAR noise below a few cm is invisible in a
    hillshade). Nodata -> fully transparent pixel."""
    from PIL import Image
    valid = np.isfinite(h)
    q = np.round(np.where(valid, h, 0) / step) * step
    v = np.round((q + 32768.0) * 256).astype(np.int64)
    rgba = np.zeros(h.shape + (4,), np.uint8)
    rgba[..., 0] = (v >> 16) & 255
    rgba[..., 1] = (v >> 8) & 255
    rgba[..., 2] = v & 255
    rgba[..., 3] = np.where(valid, 255, 0)
    return Image.fromarray(rgba, "RGBA")


def _read_into(src, b, dst):
    size = dst.shape[0]
    """Reproject the part of `src` under 3857 tile bounds `b` into `dst`
    (NaN where src has no data); reads only that window, decimated through
    the overviews at low zooms, instead of warping the whole mosaic."""
    from rasterio.warp import transform_bounds
    from rasterio.windows import Window
    from affine import Affine
    sb = transform_bounds("EPSG:3857", src.crs, *b, densify_pts=21)
    tgt = (sb[2] - sb[0]) / size
    pad = 3 * max(src.res[0], tgt)
    w = from_bounds(sb[0] - pad, sb[1] - pad, sb[2] + pad, sb[3] + pad, src.transform)
    c0, r0 = max(0, math.floor(w.col_off)), max(0, math.floor(w.row_off))
    c1 = min(src.width, math.ceil(w.col_off + w.width))
    r1 = min(src.height, math.ceil(w.row_off + w.height))
    if c1 - c0 < 1 or r1 - r0 < 1:
        return
    win = Window(c0, r0, c1 - c0, r1 - r0)
    f = max(1.0, tgt / src.res[0])
    shape = (max(2, math.ceil(win.height / f)), max(2, math.ceil(win.width / f)))
    arr = src.read(1, window=win, out_shape=shape, resampling=Resampling.average).astype(np.float32)
    if src.nodata is not None:
        arr[arr == src.nodata] = np.nan
    arr[arr < -1000] = np.nan
    tr = src.window_transform(win) * Affine.scale(win.width / shape[1], win.height / shape[0])
    out = np.full((size, size), np.nan, np.float32)
    reproject(arr, out, src_transform=tr, src_crs=src.crs, src_nodata=np.nan,
              dst_transform=rasterio.transform.from_bounds(*b, size, size),
              dst_crs="EPSG:3857", dst_nodata=np.nan, resampling=Resampling.bilinear)
    ok = np.isfinite(out)
    dst[ok] = out[ok]


def _fill_nearest(h):
    """Nodata -> nearest valid height. A Terrarium tile has no nodata: a gap
    would decode as -32768 m and draw a cliff at the area edge. The viewer
    masks everything outside the area anyway."""
    from scipy.ndimage import distance_transform_edt
    bad = ~np.isfinite(h)
    if bad.any():
        idx = distance_transform_edt(bad, return_distances=False, return_indices=True)
        h = h[tuple(idx)]
    return h


# Elevation tint shared by every DEM (m -> RGB), muted so the shading reads.
TINT = [(300, (164, 190, 132)), (600, (190, 205, 150)), (1000, (214, 206, 160)),
        (1500, (206, 180, 142)), (2000, (186, 160, 136)), (2600, (222, 216, 210)),
        (3200, (250, 250, 250))]


def shade_rgb(h, cell):
    """Hillshade (sun 45 deg high; 315 deg weighted 0.6, 270 and 0 deg 0.2
    each) times the elevation tint. `h` has a 1-pixel buffer; `cell` is the
    ground pixel size in metres. Same function for every DEM, so differences
    in the images are differences in the data."""
    dzdx = ((h[:-2, 2:] + 2 * h[1:-1, 2:] + h[2:, 2:]) - (h[:-2, :-2] + 2 * h[1:-1, :-2] + h[2:, :-2])) / (8 * cell)
    dzdn = ((h[:-2, :-2] + 2 * h[:-2, 1:-1] + h[:-2, 2:]) - (h[2:, :-2] + 2 * h[2:, 1:-1] + h[2:, 2:])) / (8 * cell)
    norm = np.sqrt(dzdx ** 2 + dzdn ** 2 + 1)
    alt = math.radians(45)
    shade = 0
    for az, w in ((315, 0.6), (270, 0.2), (0, 0.2)):
        a = math.radians(az)
        lx, ly, lz = math.sin(a) * math.cos(alt), math.cos(a) * math.cos(alt), math.sin(alt)
        shade = shade + w * np.clip((-dzdx * lx - dzdn * ly + lz) / norm, 0, 1)
    e = h[1:-1, 1:-1]
    xs = [t[0] for t in TINT]
    rgb = np.stack([np.interp(e, xs, [t[1][i] for t in TINT]) for i in range(3)], -1)
    out = rgb * (0.18 + 0.95 * shade)[..., None]
    return np.clip(out, 0, 255).astype(np.uint8)


def render_tiles(layers, out_dir, dem_zooms, step, dem_box=None):
    """layers: [(raster path, zooms, wgs84 box)], later entries drawn over
    earlier ones wherever they have data. Writes shade/{z}/{x}/{y}.jpg for
    every zoom of every layer, and dem/{z}/{x}/{y}.webp (Terrarium, for the
    3D terrain) for `dem_zooms` - at the highest of them only over `dem_box`
    (wgs84) if given. Returns {kind: {z: [x0, x1, y0, y1]}}."""
    from PIL import Image
    srcs = [(rasterio.open(p), set(z), box) for p, z, box in layers]
    zooms = sorted(set().union(*(z for _, z, _ in srcs)))
    ranges = {"shade": {}, "dem": {}}
    for z in zooms:
        active = [box for _, zs, box in srcs if z in zs]
        tile_box = (min(b[0] for b in active), min(b[1] for b in active),
                    max(b[2] for b in active), max(b[3] for b in active))
        xs, ys = tile_range(z, tile_box)
        for x in xs:
            for y in ys:
                b = tile_bounds(z, x, y)
                px = (b[2] - b[0]) / TILE
                bb = (b[0] - px, b[1] - px, b[2] + px, b[3] + px)
                h = np.full((TILE + 2, TILE + 2), np.nan, np.float32)
                for s, zs, _ in srcs:  # coarser layers as fill under the top one
                    if z >= min(zs):
                        _read_into(s, bb, h)
                if not np.isfinite(h).any():
                    continue
                h = _fill_nearest(h)
                lat = math.degrees(2 * math.atan(math.exp(((b[1] + b[3]) / 2) / R)) - math.pi / 2)
                cell = px * math.cos(math.radians(lat))
                p = out_dir / "shade" / str(z) / str(x) / f"{y}.jpg"
                p.parent.mkdir(parents=True, exist_ok=True)
                Image.fromarray(shade_rgb(h, cell)).save(p, "JPEG", quality=72, optimize=True)
                written = ["shade"]
                if z in dem_zooms and (dem_box is None or z < max(dem_zooms)
                                       or (x in tile_range(z, dem_box)[0] and y in tile_range(z, dem_box)[1])):
                    p = out_dir / "dem" / str(z) / str(x) / f"{y}.webp"
                    p.parent.mkdir(parents=True, exist_ok=True)
                    terrarium(h[1:-1, 1:-1], step).save(p, "WEBP", lossless=True, quality=100, method=4)
                    written.append("dem")
                for kind in written:  # only the kinds this tile was written for
                    r = ranges[kind].setdefault(z, [x, x, y, y])
                    r[:] = [min(r[0], x), max(r[1], x), min(r[2], y), max(r[3], y)]
    for s, _, _ in srcs:
        s.close()
    return ranges


# Web layers: id -> ([(source raster, zooms, area)], DEM-tile zooms).
# The two LiDAR layers are one pyramid each: swissALTI3D 2 m over WIDE up
# to z14 (3.3 m pixels), the 0.5 m data over CORE at z15-16 (1.7 / 0.8 m
# pixels); outside CORE the viewer shows the z14 tiles enlarged.
# swissSURFACE3D exists here only as 0.5 m over CORE, so outside CORE the DSM
# layer shows the swissALTI3D 2 m DTM (the viewer outlines CORE).
# 3D terrain uses DEM tiles up to z12 (global) / z13, and z14 over CORE
# (LiDAR); the draped shading carries the detail beyond that.
WEB = {
    "copdem30": ([("copdem30.tif", range(8, 13), WIDE)], range(8, 13)),
    "srtm_gl1": ([("srtm_gl1.tif", range(8, 13), WIDE)], range(8, 13)),
    "aw3d30": ([("aw3d30.tif", range(8, 13), WIDE)], range(8, 13)),
    "swissalti3d": ([("swissalti3d_2m.vrt", range(8, 15), WIDE),
                     ("swissalti3d_05m.vrt", range(13, 17), CORE)], range(8, 15)),
    "swisssurface3d": ([("swissalti3d_2m.vrt", range(8, 15), WIDE),
                        ("swisssurface3d_05m.vrt", range(13, 17), CORE)], range(8, 15)),
}
DEM_STEP = 0.5  # Terrarium height quantisation for the 3D terrain tiles, m (shading comes from the JPEGs)


def tiles(out_root, only=None):
    out_root = Path(out_root)
    mpath = out_root / "tiles.json"
    meta = json.loads(mpath.read_text()) if mpath.exists() else {}
    for name, (layers, dem_zooms) in WEB.items():
        if only and name not in only:
            continue
        spec = [(DATA / f, z, lv95_bbox_wgs84(box)) for f, z, box in layers]
        lidar = len(layers) > 1
        ranges = render_tiles(spec, out_root / name, set(dem_zooms), DEM_STEP,
                              dem_box=lv95_bbox_wgs84(CORE) if lidar else None)
        for kind, ext in (("shade", "jpg"), ("dem", "webp")):
            files = list((out_root / name / kind).rglob(f"*.{ext}"))
            print(f"{name} {kind}: {len(files)} tiles, "
                  f"{sum(f.stat().st_size for f in files) / 1e6:.1f} MB", flush=True)
        meta[name] = {"bounds": [round(v, 5) for v in lv95_bbox_wgs84(layers[0][2])],
                      "ranges": ranges}
    mpath.write_text(json.dumps(meta, indent=1))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "fetch":
        fetch()
    elif cmd == "tiles":
        tiles(sys.argv[2], set(sys.argv[3:]) or None)
    elif cmd == "qgis":
        import dems_sion_qgis
        dems_sion_qgis.build()
    elif cmd in ("cogs", "upload"):
        import dems_sion_cogs
        dems_sion_cogs.build() if cmd == "cogs" else dems_sion_cogs.upload()
    else:
        sys.exit(__doc__)
