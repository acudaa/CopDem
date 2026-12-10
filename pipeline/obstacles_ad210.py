#!/usr/bin/env python3
"""Aerodrome obstacles (AIP AD 2.10) for the SMATSA eAIP aerodromes, as a
second obstacle set next to ENR 5.4 in the Serbia and Montenegro reports.

Source: SMATSA eAIP (AIP Serbia / AIP Montenegro), AD 2 aerodrome pages,
section AD 2.10 "Aerodrome obstacles", one HTML page per aerodrome. The
pages are public and fetched once into data/obstacles/<country>/eaip/.

What is kept: every obstacle row that publishes both ELEV and HGT, because
only then can the base be derived (base = ELEV - HGT, the same rule as
ENR 5.4). What is not kept, and counted:
  - rows with HGT "Data not AVBL" (ELEV only), written to ad210_no_hgt.csv;
  - cross-reference rows ("Area 1 Obstacle (See ENR 5.4 ...)", "Area 3
    Obstacle (See ... Area 3)"): the obstacle itself is listed elsewhere
    (ENR 5.4, or the Area 3 table of the same page), so it is not counted
    twice.

Fields per obstacle follow the ENR 5.4 points CSV (so extract_dem.run works
unchanged), plus aerodrome, area (2a/2b/2c from the OB2A/OB2B/OB2C ID, 3 for
the Area 3 table), footnote (the page's own footnote text for the row's
*-marker) and elev_resolution_ft (1 or 0.1, as published).

Vertical reference: EGM96, from the same eAIP's GEN 2.1 §4.2 (as for
ENR 5.4, see docs/montenegro.md), converted to EGM2008 per obstacle.
"""
import csv
import html
import re
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))
from vertical_datum import EGM96, to_egm2008

ROOT = Path(__file__).parent.parent
FT_TO_M = 0.3048

EAIP_BASE = "https://smatsa.rs/upload/aip/published/26-Nov-2026-A/2026-11-26-AIRAC/html/eAIP"
EAIP_EDITION = "AIRAC 26 NOV 2026"

AERODROMES = {
    "serbia": [("LYBE", "Beograd/Nikola Tesla"), ("LYVR", "Vršac")],
    "montenegro": [("LYPG", "Podgorica"), ("LYTV", "Tivat")],
}

COORD_RE = re.compile(r"(\d{6}(?:\.\d+)?)([NS])\s*(\d{7}(?:\.\d+)?)([EW])")
ELEV_HGT_RE = re.compile(r"^\s*([\d.]+)\s*FT\s*/\s*(?:([\d.]+)\s*FT|Data not AVBL)\s*$")
ID_RE = re.compile(r"^(LY[A-Z]{2}_(?:OB2[ABC]|OBST)_\d{4}|LY_OBST_\d{4})(\**)$")


def page_url(icao):
    return f"{EAIP_BASE}/LY-AD-2.{icao}-en-GB.html"


def fetch(icao, cache_dir):
    path = cache_dir / f"LY-AD-2.{icao}-en-GB.html"
    if not path.exists():
        cache_dir.mkdir(parents=True, exist_ok=True)
        r = requests.get(page_url(icao), timeout=60, headers={"User-Agent": "Mozilla/5.0"})
        r.raise_for_status()
        path.write_bytes(r.content)
    return path.read_text(encoding="utf-8")


def _cell_text(cell_html):
    t = re.sub(r"<br[^>]*>", " ", cell_html)
    t = re.sub(r"<[^>]+>", "", t)
    return re.sub(r"\s+", " ", html.unescape(t)).strip()


def _dms(digits, deg_len, hemi):
    d, m, s = int(digits[:deg_len]), int(digits[deg_len:deg_len + 2]), float(digits[deg_len + 2:])
    v = d + m / 60 + s / 3600
    return -v if hemi in "SW" else v


def ad210_rows(page_html, icao):
    """[(area_table, cells)] for every table row of section AD 2.10."""
    # heading is "<span class="Numbering">LYPG&nbsp;AD 2.10</span>" (no-break space)
    s = re.search(rf'class="Numbering">{icao}\s+AD 2\.10<', page_html)
    e = re.search(rf'class="Numbering">{icao}\s+AD 2\.11<', page_html)
    if not s or not e:
        raise ValueError(f"{icao}: AD 2.10 section not found - page layout changed?")
    out, area = [], None
    for tr in re.findall(r"<tr\b.*?</tr>", page_html[s.end():e.start()], re.S):
        cells = [_cell_text(c) for c in re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", tr, re.S)]
        cells = [c for c in cells if c]
        if len(cells) == 1 and re.fullmatch(r"Area \d\w?", cells[0]):
            area = cells[0].split()[1]
            continue
        out.append((area, cells))
    return out


def parse(page_html, icao, name):
    """Returns (obstacles with HGT, obstacles without HGT, cross-references, errors)."""
    rows = ad210_rows(page_html, icao)
    # footnotes: "* text", "** text" rows, per area table
    notes = {}
    for area, cells in rows:
        m = re.fullmatch(r"(\*+)\s*(.+)", cells[0]) if len(cells) == 1 else None
        if m:
            notes[(area, m.group(1))] = m.group(2).rstrip(". ")
    full, no_hgt, xref, errors = [], [], [], []
    for area, cells in rows:
        m = ID_RE.match(cells[0]) if cells else None
        if not m:
            continue
        oid, star = m.groups()
        if len(cells) < 4 or not COORD_RE.search(cells[2] if len(cells) > 2 else ""):
            xref.append({"id": oid, "aerodrome": icao, "area_table": area, "text": " | ".join(cells[1:])})
            continue
        typ, pos, eh = cells[1], cells[2], cells[3]
        c = COORD_RE.search(pos)
        e = ELEV_HGT_RE.match(eh)
        if not e:
            errors.append(f"{oid}: unreadable ELEV/HGT {eh!r}")
            continue
        lat = _dms(c.group(1), 2, c.group(2))
        lon = _dms(c.group(3), 3, c.group(4))
        elev_ft = float(e.group(1))
        sub = {"OB2A": "2a", "OB2B": "2b", "OB2C": "2c"}.get(oid.split("_")[1], area)
        rec = {
            "id": oid,
            "location": f"{icao} {name}",
            "obstacle_type": typ,
            "lon": lon,
            "lat": lat,
            "elev_top_amsl_ft": elev_ft,
            "aerodrome": icao,
            "area": sub,
            "footnote": notes.get((area, star), "") if star else "",
            "marking_lgt": cells[4] if len(cells) > 4 else "",
            "coord_resolution_arcsec": 0.1 if "." in c.group(1) else 1.0,
            "elev_resolution_ft": 0.1 if "." in e.group(1) else 1.0,
        }
        if e.group(2) is None:
            no_hgt.append(rec)
            continue
        hgt_ft = float(e.group(2))
        top_m, hgt_m = elev_ft * FT_TO_M, hgt_ft * FT_TO_M
        base_m = top_m - hgt_m
        base08 = to_egm2008(lon, lat, base_m, EGM96)
        rec.update({
            "height_agl_ft": hgt_ft,
            "elev_top_amsl_m": top_m,
            "elev_base_amsl_m": base_m,
            "elev_vertical_crs_epsg": EGM96,
            "elev_base_egm2008_m": base08,
            "elev_top_egm2008_m": to_egm2008(lon, lat, top_m, EGM96),
            "geoid_correction_m": base08 - base_m,
            "height_agl_m": hgt_m,
            "survey_report_available": "survey report not avbl" not in rec["footnote"].lower(),
        })
        full.append(rec)
    return full, no_hgt, xref, errors


def paths(slug):
    d = ROOT / "data" / "obstacles" / slug
    return {
        "cache": d / "eaip",
        "points_csv": d / "ad210_points.csv",
        "no_hgt_csv": d / "ad210_no_hgt.csv",
        "xref_csv": d / "ad210_xref.csv",
        "diff_csv": d / "ad210_dem_diff.csv",
        "diff_geojson": d / "ad210_dem_diff.geojson",
        "tiles_csv": ROOT / "data" / "copdem_tile_metadata" / f"{slug}_ad210_tiles.csv",
    }


def _write(rows, path):
    if not rows:
        path.unlink(missing_ok=True)
        return
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def ingest(slug):
    """Fetch, parse and write the AD 2.10 CSVs for one country."""
    p = paths(slug)
    full, no_hgt, xref, errors = [], [], [], []
    for icao, name in AERODROMES[slug]:
        a, b, c, e = parse(fetch(icao, p["cache"]), icao, name)
        print(f"{icao}: {len(a)} with ELEV and HGT, {len(b)} ELEV only, {len(c)} cross-references, "
              f"{len(e)} errors")
        full += a; no_hgt += b; xref += c; errors += e
    for e in errors:
        print("  ERROR", e)
    if errors:
        raise ValueError(f"{len(errors)} AD 2.10 rows could not be parsed")
    dup = {r["id"] for r in full + no_hgt if sum(1 for s in full + no_hgt if s["id"] == r["id"]) > 1}
    if dup:
        print(f"  note: ID published more than once (different obstacles): {sorted(dup)}")
    _write(full, p["points_csv"]); _write(no_hgt, p["no_hgt_csv"]); _write(xref, p["xref_csv"])
    print(f"wrote {p['points_csv']}")
    return full, no_hgt, xref


def load_csv(path):
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


if __name__ == "__main__":
    for s in (sys.argv[1:] or list(AERODROMES)):
        ingest(s)
