#!/usr/bin/env python3
"""All obstacles of one country in one table: AIP ENR 5.4 (Area 1) and the
aerodrome obstacles of AIP AD 2.10 (Areas 2 and 3), so the Word report
analyses them together.

    python pipeline/obstacles_all.py serbia|montenegro

Reads  data/obstacles/<slug>/obstacles_dem_diff.csv   (extract_dem, ENR 5.4)
       data/obstacles/<slug>/ad210_dem_diff.csv       (obstacles_ad210 + extract_dem)
Writes data/obstacles/<slug>/all_obstacles.csv (+ .geojson)

No obstacle is counted twice: AD 2.10 rows that only point to an ENR 5.4
obstacle are cross-references and are not in ad210_dem_diff.csv (see
obstacles_ad210.py); build() also fails if a compared AD 2.10 obstacle lies
within DUP_RADIUS_M of an ENR 5.4 one, so a future edition that publishes the
same obstacle in both lists is caught instead of silently double-counted.
"""
import csv
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import export_geojson

ROOT = Path(__file__).parent.parent
DUP_RADIUS_M = 50.0

SOURCE_ENR, SOURCE_AD = "ENR 5.4", "AD 2.10"


def paths(slug):
    d = ROOT / "data" / "obstacles" / slug
    return {"enr": d / "obstacles_dem_diff.csv", "ad": d / "ad210_dem_diff.csv",
            "csv": d / "all_obstacles.csv", "geojson": d / "all_obstacles.geojson"}


def _read(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _dist_m(a, b):
    lat = math.radians((float(a["lat"]) + float(b["lat"])) / 2)
    return math.hypot((float(a["lon"]) - float(b["lon"])) * 111_320 * math.cos(lat),
                      (float(a["lat"]) - float(b["lat"])) * 110_570)


def build(slug):
    p = paths(slug)
    enr, ad = _read(p["enr"]), _read(p["ad"])
    for a in ad:
        for e in enr:
            if _dist_m(a, e) < DUP_RADIUS_M:
                raise ValueError(f"{a['id']} (AD 2.10) is {_dist_m(a, e):.0f} m from {e['id']} (ENR 5.4): "
                                 "same obstacle in both lists? Decide which to keep before combining.")
    for r in enr:
        r.update(source=SOURCE_ENR, aerodrome="", area="1", elev_resolution_ft="1")
    for r in ad:
        r["source"] = SOURCE_AD
        r.setdefault("location", "")
    rows = enr + ad
    lead = ["id", "source", "aerodrome", "area", "obstacle_type", "location", "lon", "lat"]
    fields = lead + [k for k in dict.fromkeys(k for r in rows for k in r) if k not in lead]
    with open(p["csv"], "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=fields)
        wr.writeheader()
        for r in rows:
            wr.writerow({k: r.get(k, "") for k in fields})
    print(f"wrote {len(rows)} obstacles ({len(enr)} ENR 5.4, {len(ad)} AD 2.10) to {p['csv']}")
    export_geojson.csv_to_geojson(p["csv"], p["geojson"])
    return p["csv"]


def load(slug):
    return _read(paths(slug)["csv"])


if __name__ == "__main__":
    build(sys.argv[1])
