#!/usr/bin/env python3
"""Per-country statistics of the EGM2008 - EGM96 geoid separation.

Input for the case study "cs-av-dem-egm96-egm2008-geoid-mismatch":
how large the vertical mismatch gets when an EGM96-referenced height
(ICAO/AIXM default for obstacle and aerodrome data) is compared with an
EGM2008-referenced one (Copernicus DEM GLO-30/90 native reference), per
country.

Definitions
-----------
    N96  = EGM96 geoid undulation   (EPSG:5773, PROJ grid us_nga_egm96_15.tif, 15')
    N08  = EGM2008 geoid undulation (EPSG:3855, PROJ grid us_nga_egm08_25.tif, 2.5')
    dN   = N08 - N96                         (geoid-to-geoid separation)
    H08  = H96 - dN                          (height re-referencing at a point)

So a positive dN means the EGM2008 geoid lies ABOVE the EGM96 geoid and the
same physical point gets a LOWER height on EGM2008 (CopDEM) than on EGM96.

Method
------
Each country polygon (Natural Earth 1:10m admin-0, v5) is sampled on a
regular lon/lat lattice (1 arc-minute; 0.1' for countries below ~2 000 km2
so micro-states get enough points). N96 and N08 are evaluated at every
lattice point through pyproj compound-CRS transforms (bilinear interpolation
of the official PROJ grids, the same path pipeline/vertical_datum.py uses).
European countries are clipped to lon -32..45, lat 27..82 so overseas
territories (French Guiana, Reunion, Caribbean NL, ...) are excluded; the
Azores, Madeira, Canaries and Svalbard stay in.

Statistics are lattice-point statistics: on a lon/lat lattice northern
points are slightly over-weighted relative to true area; at 1' this is
irrelevant for min/max and negligible for the percentiles.

Usage:  python pipeline/analyze_egm96_egm2008_by_country.py <ne_10m_admin_0_countries.shp> [out_dir]
"""
import csv
import sys
import time
from pathlib import Path

import numpy as np
import shapefile  # pyshp
from matplotlib.path import Path as MplPath
from pyproj import CRS, Transformer
from pyproj.network import set_network_enabled

set_network_enabled(True)

ROOT = Path(__file__).parent.parent

# (ADM0_A3 code in Natural Earth, display name, group)
EUROPE = [
    "ALB", "AND", "AUT", "BLR", "BEL", "BIH", "BGR", "HRV", "CYP", "CZE", "DNK",
    "EST", "FIN", "FRA", "DEU", "GRC", "HUN", "ISL", "IRL", "ITA", "KOS", "LVA",
    "LIE", "LTU", "LUX", "MLT", "MDA", "MCO", "MNE", "NLD", "MKD", "NOR", "POL",
    "PRT", "ROU", "SMR", "SRB", "SVK", "SVN", "ESP", "SWE", "CHE", "UKR", "GBR",
    "VAT",
]
EXTRA = ["TUR", "COL", "BTN", "KEN"]
EUROPE_BBOX = (-32.0, 27.0, 45.0, 82.0)  # lon_min, lat_min, lon_max, lat_max

STEP_DEFAULT = 1.0 / 60.0   # 1'
SMALL_AREA_KM2 = 2000.0     # below this: adaptive step aiming at >= MIN_POINTS
MIN_POINTS = 2000

# Island groups / outlying territories reported as separate rows so that the
# mainland figures are not driven by them (ring centroid inside the box ->
# goes to the sub-region; the parent row keeps the rest).
SUBREGIONS = {
    "ESP": [("Spain - Canary Islands", (-19.0, 27.0, -13.0, 29.6))],
    "PRT": [("Portugal - Azores", (-32.0, 36.5, -24.5, 40.0)),
            ("Portugal - Madeira", (-17.6, 29.9, -15.8, 33.3))],
    "NOR": [("Norway - Svalbard & Jan Mayen", (-10.0, 70.5, 36.0, 82.0))],
    "TUR": [("Turkey - East Thrace (European part)", (25.5, 40.0, 29.0, 42.2))],
}


def _transformer(vert_epsg):
    return Transformer.from_crs(CRS.from_user_input(f"EPSG:4326+{vert_epsg}"),
                                CRS.from_epsg(4979), always_xy=True)


T96 = _transformer(5773)
T08 = _transformer(3855)


def undulation(t, lon, lat):
    _, _, h = t.transform(lon, lat, np.zeros_like(lon))
    return h


def rings_of(shape):
    pts = np.asarray(shape.points)
    idx = list(shape.parts) + [len(pts)]
    return [pts[idx[i]:idx[i + 1]] for i in range(len(idx) - 1)]


def clip_rings(rings, bbox):
    if bbox is None:
        return rings
    x0, y0, x1, y1 = bbox
    return [r for r in rings
            if r[:, 0].max() >= x0 and r[:, 0].min() <= x1
            and r[:, 1].max() >= y0 and r[:, 1].min() <= y1]


def approx_area_km2(rings):
    """Signed shoelace on an equirectangular projection; good enough to pick a step."""
    total = 0.0
    for r in rings:
        lat0 = np.radians(r[:, 1].mean())
        x = np.radians(r[:, 0]) * np.cos(lat0) * 6371.0
        y = np.radians(r[:, 1]) * 6371.0
        total += 0.5 * (np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))
    return abs(total)


def pick_step(rings):
    area = approx_area_km2(rings)
    if area >= SMALL_AREA_KM2:
        return STEP_DEFAULT
    lat = np.vstack(rings)[:, 1].mean()
    s = np.sqrt(area / (MIN_POINTS * 111.32 ** 2 * np.cos(np.radians(lat))))
    return float(min(s, 0.1 / 60.0))


def split_rings(rings, box):
    x0, y0, x1, y1 = box
    inn, out = [], []
    for r in rings:
        cx, cy = r.mean(0)
        (inn if (x0 <= cx <= x1 and y0 <= cy <= y1) else out).append(r)
    return inn, out


def lattice_inside(rings, step):
    """Lattice points inside the multipolygon (even-odd over all rings, which is
    how shapefile outer rings + holes combine)."""
    allp = np.vstack(rings)
    lon0, lat0 = np.floor(allp.min(0) / step) * step
    lon1, lat1 = np.ceil(allp.max(0) / step) * step
    lons = np.arange(lon0 + step / 2, lon1, step)
    lats = np.arange(lat0 + step / 2, lat1, step)
    LON, LAT = np.meshgrid(lons, lats)
    LON, LAT = LON.ravel(), LAT.ravel()
    inside = np.zeros(LON.size, dtype=bool)
    for r in rings:
        (rx0, ry0), (rx1, ry1) = r.min(0), r.max(0)
        cand = np.nonzero((LON >= rx0) & (LON <= rx1) & (LAT >= ry0) & (LAT <= ry1))[0]
        if cand.size == 0:
            continue
        hit = MplPath(r).contains_points(np.column_stack([LON[cand], LAT[cand]]))
        inside[cand[hit]] ^= True
    return LON[inside], LAT[inside]


def stats(name, code, group, lon, lat, step):
    n96 = undulation(T96, lon, lat)
    n08 = undulation(T08, lon, lat)
    ok = np.isfinite(n96) & np.isfinite(n08) & (np.abs(n96) < 500) & (np.abs(n08) < 500)
    lon, lat, n96, n08 = lon[ok], lat[ok], n96[ok], n08[ok]
    d = n08 - n96
    i_min, i_max = int(np.argmin(d)), int(np.argmax(d))
    a = np.abs(d)
    return {
        "group": group, "code": code, "country": name, "n_points": d.size,
        "step_arcmin": round(step * 60, 4),
        "dN_min_m": d[i_min], "dN_min_lat": lat[i_min], "dN_min_lon": lon[i_min],
        "dN_max_m": d[i_max], "dN_max_lat": lat[i_max], "dN_max_lon": lon[i_max],
        "dN_range_m": d[i_max] - d[i_min],
        "dN_mean_m": d.mean(), "dN_std_m": d.std(),
        "dN_p01_m": np.percentile(d, 1), "dN_p99_m": np.percentile(d, 99),
        "absdN_max_m": a.max(),
        "pct_abs_gt_0p5m": 100.0 * (a > 0.5).mean(),
        "pct_abs_gt_1m": 100.0 * (a > 1.0).mean(),
        "N96_min_m": n96.min(), "N96_max_m": n96.max(),
        "N08_min_m": n08.min(), "N08_max_m": n08.max(),
    }, None


def main():
    shp = Path(sys.argv[1])
    out_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "reports" / "geoid_egm96_egm2008"
    out_dir.mkdir(parents=True, exist_ok=True)

    # Sanity check against vertical_datum.py's self-test (Vienna: H08-H96 = +0.071 m)
    v = undulation(T08, np.array([16.37]), np.array([48.21])) - undulation(T96, np.array([16.37]), np.array([48.21]))
    print(f"Vienna dN = {v[0]:+.3f} m (expect -0.071)")

    sf = shapefile.Reader(str(shp), encoding="utf-8")
    fields = [f[0] for f in sf.fields[1:]]
    by_code = {}
    for sr in sf.iterShapeRecords():
        rec = dict(zip(fields, sr.record))
        by_code[rec["ADM0_A3"]] = (rec["NAME_EN"] or rec["NAME"], sr.shape)

    rows = []
    for group, codes, bbox in (("Europe", EUROPE, EUROPE_BBOX), ("Other", EXTRA, None)):
        for code in codes:
            if code not in by_code:
                print(f"!! {code} not in shapefile"); continue
            name, shape = by_code[code]
            rings = clip_rings(rings_of(shape), bbox)
            parts = []
            for sub_name, box in SUBREGIONS.get(code, []):
                sub, rings = split_rings(rings, box)
                parts.append((sub_name, sub))
            main_name = name + (" (excl. rows below)" if parts else "")
            for label, rr in [(main_name, rings)] + parts:
                step = pick_step(rr)
                t0 = time.time()
                lon, lat = lattice_inside(rr, step)
                row, smp = stats(label, code, group, lon, lat, step)
                rows.append(row)
                print(f"{code} {label:40s} n={row['n_points']:>9,d} step={row['step_arcmin']}' dN {row['dN_min_m']:+.2f}..{row['dN_max_m']:+.2f} m  ({time.time()-t0:.0f}s)")

    with open(out_dir / "egm2008_minus_egm96_by_country.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        for r in rows:
            w.writerow({k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()})
    print("wrote", out_dir)


if __name__ == "__main__":
    main()
