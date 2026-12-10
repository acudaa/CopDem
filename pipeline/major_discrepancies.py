#!/usr/bin/env python3
"""Diagnostics for the major discrepancies (|CopDEM - base| > the country's
threshold), for the Word report's "Major discrepancies" section.

    python pipeline/major_discrepancies.py serbia|montenegro

Reads data/obstacles/<slug>/all_obstacles.csv (obstacles_all.py +
reference_dems.py); writes data/obstacles/<slug>/major_discrepancies.csv.

Per obstacle, read remotely from the official CopDEM GLO-30 1x1 deg tiles
(Copernicus DEM AWS open-data bucket, native 1 arc-second grid, not the
resampled CDSE chunks used elsewhere):
  native_copdem_m      bilinear CopDEM at the obstacle, native grid
  hem_m                Height Error Mask at the containing cell: the
                       producer's per-cell height error (1 sigma, m)
  edm, flm             Editing / Filling Mask codes of the containing cell
                       (EDM_CODES, FLM_CODES below; EDM 1 / FLM 2 = an
                       unedited TanDEM-X height. A filled cell has no HEM.)
  slope_deg            terrain slope (Horn, 3x3 native cells)
  copdem_r30_min/max   CopDEM range within 30 m (about one cell / the
                       coordinate rounding of 1" positions)
  copdem_match_m       distance to the nearest native CopDEM cell within
                       +-1 m of the published base (empty if none within
                       SEARCH_M)
  dtm_match_m          the same in the GEM-15 bare-earth DTM (15 m)
  site_median_m        median discrepancy of the other obstacles of the
                       same site (wind farm, aerodrome area), for context
"""
import csv
import math
import os
import statistics as st
import sys
from pathlib import Path

os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
os.environ.setdefault("CPL_VSIL_CURL_ALLOWED_EXTENSIONS", ".tif")
os.environ.setdefault("VSI_CACHE", "TRUE")

sys.path.insert(0, str(Path(__file__).parent))
import export_geojson
import _rasterio_compat  # noqa: F401
import numpy as np
import rasterio
from rasterio.windows import Window

import obstacles_all
import reference_dems as rd

ROOT = Path(__file__).parent.parent
THRESHOLD_M = {"serbia": 5.0, "montenegro": 10.0}
SEARCH_M = 300.0
MATCH_TOL_M = 1.0
# Copernicus DEM Product Handbook (GEO.1988-CopernicusDEM-SPE-002), as listed
# in the Earth Engine catalogue entry for COPERNICUS/DEM/GLO30.
EDM_CODES = {0: "void", 1: "not edited", 2: "infill of external elevation data", 3: "interpolated",
             4: "smoothed", 5: "airport edited", 6: "raised negative", 7: "flattened", 8: "ocean",
             9: "lake", 10: "river"}
FLM_CODES = {0: "void", 1: "edited (not filled)", 2: "not edited / not filled", 3: "filled: ASTER",
             4: "filled: SRTM90", 5: "filled: SRTM30", 6: "filled: GMTED2010", 7: "filled: SRTM30plus",
             8: "filled: TerraSAR-X radargrammetric DEM", 9: "filled: AW3D30"}
COP = "https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_{t}_DEM/{sub}Copernicus_DSM_COG_10_{t}_{k}.tif"


def cop_url(lon, lat, kind):
    t = f"N{math.floor(lat):02d}_00_E{math.floor(lon):03d}_00"
    return COP.format(t=t, k=kind, sub="" if kind == "DEM" else "AUXFILES/")


def site(r):
    """Site group of an obstacle: aerodrome area, wind farm (first word of
    the AIP location), or 'other ENR 5.4 obstacles'."""
    if r["source"] == obstacles_all.SOURCE_AD:
        return f"{r['aerodrome']} Area {r['area']}"
    if r["obstacle_type"] == "Wind turbine":
        return "wind turbines " + r["location"].split(" – ")[0].split(" - ")[0]
    return "other ENR 5.4 obstacles"


def _window(src, lon, lat, radius_m, band=1):
    """Values, cell-centre coordinates (metres from the obstacle, E and N) of
    all cells within radius_m. Works for geographic and projected rasters."""
    if src.crs.is_geographic:
        x, y = lon, lat
        mx = 111_320 * math.cos(math.radians(lat)); my = 110_570
    else:
        x, y = rd._xy(src, lon, lat); mx = my = 1.0
    res_x, res_y = abs(src.transform.a) * mx, abs(src.transform.e) * my
    frow, fcol = ~src.transform * (x, y)
    frow, fcol = fcol, frow  # ~transform gives (col, row)
    nr, nc = math.ceil(radius_m / res_y) + 1, math.ceil(radius_m / res_x) + 1
    r0, c0 = max(int(frow) - nr, 0), max(int(fcol) - nc, 0)
    win = Window(c0, r0, min(2 * nc + 1, src.width - c0), min(2 * nr + 1, src.height - r0))
    v = src.read(band, window=win, masked=True).astype("float64").filled(np.nan)
    rows, cols = np.mgrid[r0:r0 + v.shape[0], c0:c0 + v.shape[1]]
    de = (cols + 0.5 - fcol) * res_x
    dn = (frow - (rows + 0.5)) * res_y
    return v, de, dn


def _nearest_match(v, de, dn, base):
    d = np.hypot(de, dn)
    ok = np.isfinite(v) & (np.abs(v - base) <= MATCH_TOL_M) & (d <= SEARCH_M)
    return float(d[ok].min()) if ok.any() else None


def diagnose(r):
    lon, lat, base = float(r["lon"]), float(r["lat"]), float(r["elev_base_egm2008_m"])
    dem = rd._src(cop_url(lon, lat, "DEM"))
    out = {"native_copdem_m": rd.sample(dem, lon, lat)}
    row, col = dem.index(lon, lat)
    for k, kind in (("hem_m", "HEM"), ("edm", "EDM"), ("flm", "FLM")):
        s = rd._src(cop_url(lon, lat, kind))
        out[k] = float(s.read(1, window=Window(col, row, 1, 1))[0, 0])
    v, de, dn = _window(dem, lon, lat, SEARCH_M)
    i, j = np.unravel_index(np.argmin(np.hypot(de, dn)), v.shape)
    z = v[i - 1:i + 2, j - 1:j + 2]
    cx, cy = abs(de[0, 1] - de[0, 0]), abs(dn[1, 0] - dn[0, 0])
    gx = ((z[0, 2] + 2 * z[1, 2] + z[2, 2]) - (z[0, 0] + 2 * z[1, 0] + z[2, 0])) / (8 * cx)
    gy = ((z[2, 0] + 2 * z[2, 1] + z[2, 2]) - (z[0, 0] + 2 * z[0, 1] + z[0, 2])) / (8 * cy)
    out["slope_deg"] = math.degrees(math.atan(math.hypot(gx, gy)))
    near = np.hypot(de, dn) <= 30
    out["copdem_r30_min_m"], out["copdem_r30_max_m"] = float(np.nanmin(v[near])), float(np.nanmax(v[near]))
    out["copdem_match_m"] = _nearest_match(v, de, dn, base)
    dtm = rd._src(rd.gem_url(lon, lat, "dtm"))
    out["dtm_match_m"] = _nearest_match(*_window(dtm, lon, lat, SEARCH_M), base) if dtm else None
    return out


def run(slug):
    rows = obstacles_all.load(slug)
    T = THRESHOLD_M[slug]
    big = sorted([r for r in rows if abs(float(r["error_single_m"])) > T],
                 key=lambda r: -abs(float(r["error_single_m"])))
    by_site = {}
    for r in rows:
        by_site.setdefault(site(r), []).append(r)
    out = []
    for r in big:
        others = [float(o["error_single_m"]) for o in by_site[site(r)] if o["id"] != r["id"]]
        d = diagnose(r)
        d.update(site=site(r), site_n=len(others) + 1,
                 site_median_m=st.median(others) if others else None)
        out.append({**{k: r[k] for k in r}, **{k: ("" if v is None else (f"{v:.3f}" if isinstance(v, float) else v))
                                               for k, v in d.items()}})
        print(f"  {r['id']:16s} d {float(r['error_single_m']):+7.2f}  native {d['native_copdem_m'] - float(r['elev_base_egm2008_m']):+7.2f}"
              f"  HEM {d['hem_m'] if d['hem_m'] is None else round(d['hem_m'], 2)}  EDM {d['edm']:g} FLM {d['flm']:g}  slope {d['slope_deg']:4.1f}"
              f"  match CopDEM {d['copdem_match_m'] or '-'}  DTM {d['dtm_match_m'] or '-'}")
    path = ROOT / "data" / "obstacles" / slug / "major_discrepancies.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=list(out[0].keys()))
        wr.writeheader()
        wr.writerows(out)
    print(f"{len(out)} obstacles with |discrepancy| > {T:g} m -> {path}")
    export_geojson.csv_to_geojson(path, path.with_suffix(".geojson"))
    return path


def merge_contours(slug, code, charts_dir):
    """One GeoJSON of the CopDEM contours drawn on every zoomed map
    (render_zoom_figures.py writes one file per obstacle), with the obstacle
    id and contour interval on each line, for the QGIS project."""
    import json
    charts_dir = Path(charts_dir)
    steps = json.loads((charts_dir / f"{code}_zoom_contours.json").read_text(encoding="utf-8"))
    feats = []
    for r in load(slug):
        fc = json.loads((charts_dir / f"{code}_zoom_{r['id']}_contours.geojson").read_text(encoding="utf-8"))
        for ft in fc["features"]:
            ft["properties"] = {"elev": ft["properties"]["elev"], "obstacle_id": r["id"],
                                "interval_m": steps[r["id"]]}
            feats.append(ft)
    out = ROOT / "data" / "obstacles" / slug / "major_contours.geojson"
    out.write_text(json.dumps({"type": "FeatureCollection", "name": out.stem, "crs": fc.get("crs"),
                               "features": feats}), encoding="utf-8")
    print(f"wrote {len(feats)} contour lines to {out}")
    return out


def load(slug):
    with open(ROOT / "data" / "obstacles" / slug / "major_discrepancies.csv", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


if __name__ == "__main__":
    run(sys.argv[1])
