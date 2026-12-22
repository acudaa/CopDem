#!/usr/bin/env python3
"""Per-tile Copernicus DEM GLO-30 provenance and accuracy figures, for the
1x1 degree tiles that contain obstacle points.

The DEM values themselves come from CDSE's Sentinel Hub Process API
(dem_tiles.py), which mosaics the official 1x1 degree tiles on the fly.
Process API exposes no per-tile metadata, so the metadata is read from the
SAME tiles' official delivery package as published on the Copernicus DEM
AWS Open Data bucket (copernicus-dem-30m, public, no account needed):

  <tile>/Copernicus_DSM_10_<tile>.xml            ISO 19115 metadata:
      productQuality/absolutePositionalAccuracyLE90 / LE68 (m),
      DateofAnalysis, qualityRemark, source TanDEM-X tile id, number of
      TanDEM-X acquisitions used, acquisition start/stop time.
  <tile>/AUXFILES/Copernicus_DSM_10_<tile>_ACM.kml   Accuracy Mask:
      the same LE90/LE68 plus "No. of valid IceSat Points" - i.e. the
      per-tile absolute vertical accuracy was assessed against ICESat
      (NASA's Ice, Cloud and land Elevation Satellite, GLAS spaceborne
      lidar) reference points. The reference is named in the KML itself,
      not assumed.

Files are cached in data/copdem_tile_metadata/ and parsed as data only.
Output: data/copdem_tile_metadata/<country>_tiles.csv
"""
import csv
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

ROOT = Path(__file__).parent.parent
CACHE = ROOT / "data" / "copdem_tile_metadata"
BUCKET = "https://copernicus-dem-30m.s3.amazonaws.com"


def tile_id(lat, lon):
    """1x1 degree tile containing (lat, lon), e.g. 'N45_00_E020_00'."""
    la, lo = math.floor(lat), math.floor(lon)
    return f"{'N' if la >= 0 else 'S'}{abs(la):02d}_00_{'E' if lo >= 0 else 'W'}{abs(lo):03d}_00"


def _fetch(url, path):
    if not path.exists():
        r = requests.get(url, timeout=60)
        r.raise_for_status()
        path.write_bytes(r.content)
    return path


def _find(root, local_name):
    for el in root.iter():
        if el.tag.rsplit("}", 1)[-1] == local_name:
            return el.text.strip() if el.text else None
    return None


def tile_record(tid):
    CACHE.mkdir(parents=True, exist_ok=True)
    base = f"{BUCKET}/Copernicus_DSM_COG_10_{tid}_DEM"
    xml_path = _fetch(f"{base}/Copernicus_DSM_10_{tid}.xml", CACHE / f"Copernicus_DSM_10_{tid}.xml")
    kml_path = _fetch(f"{base}/AUXFILES/Copernicus_DSM_10_{tid}_ACM.kml",
                      CACHE / f"Copernicus_DSM_10_{tid}_ACM.kml")

    root = ET.parse(xml_path).getroot()
    kml = kml_path.read_text(encoding="utf-8")
    icesat = re.search(r'IceSat Points\s*"\s*>\s*<value>(\d+)</value>', kml)
    le90_kml = re.search(r'LE_90 \[m\]\s*"\s*>\s*<value>([\d.]+)</value>', kml)
    return {
        "tile": f"Copernicus_DSM_10_{tid}",
        "le90_m": float(_find(root, "absolutePositionalAccuracyLE90")),
        "le68_m": float(_find(root, "absolutePositionalAccuracyLE68")),
        "le90_m_kml": float(le90_kml.group(1)) if le90_kml else None,
        "icesat_points": int(icesat.group(1)) if icesat else None,
        "reference": "ICESat (GLAS spaceborne lidar) points",
        "date_of_analysis": _find(root, "DateofAnalysis"),
        "quality_remark": _find(root, "qualityRemark"),
        "source_tdx_tile": _find(root, "demTileIdentifier"),
        "n_tdx_acquisitions": int(_find(root, "numberOfUsedAcquisitions")),
        "acq_start": (_find(root, "tsxx_startTime") or "")[:10],
        "acq_stop": (_find(root, "tsxx_stopTime") or "")[:10],
        "dem_min_m": float(_find(root, "minValue")),
        "dem_max_m": float(_find(root, "maxValue")),
    }


def build(points_csv, out_csv):
    with open(points_csv, newline="", encoding="utf-8") as f:
        pts = list(csv.DictReader(f))
    counts = {}
    for p in pts:
        tid = tile_id(float(p["lat"]), float(p["lon"]))
        counts[tid] = counts.get(tid, 0) + 1
    rows = []
    for tid in sorted(counts):
        rec = tile_record(tid)
        rec["n_obstacles"] = counts[tid]
        if rec["le90_m_kml"] is not None:
            assert abs(rec["le90_m_kml"] - rec["le90_m"]) < 1e-6, f"{tid}: XML/KML LE90 disagree"
        rows.append(rec)
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} tiles to {out_csv}")
    return rows


def load(csv_path):
    with open(csv_path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))
