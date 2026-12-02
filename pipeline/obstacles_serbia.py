#!/usr/bin/env python3
"""Ingest Serbia's aeronautical obstacle data set from the VFR AIP
Serbia/Montenegro ENR 5.4 "Air Navigation Obstacles" PDF — the SAME
document obstacles_montenegro.py parses, section "a) Srbija" instead of
"b) Crna Gora".

Input: data/obstacles/montenegro/VFR_LY_ENR_5_4_en_*.pdf (the combined
Serbia/Montenegro document lives in the Montenegro folder because it was
downloaded for Montenegro first — see docs/montenegro.md for how it was
obtained via the user's own EAD Basic access).
Output: data/obstacles/serbia/obstacles_simple_points.csv — same column
schema as Austria's / Montenegro's, so extract_dem.py / analysis scripts /
QGIS builder work on it unmodified.

Row parsing is reused from obstacles_montenegro.py (same table layout,
same LY_OBST_NNNN anchoring, same ELEV/HGT-in-feet convention, same
base = top - AGL height rule) — only the section slice and the obstacle-type
table differ. Serbia's section has a broader type mix than Montenegro's
(towers, chimneys, a bridge pylon, antennas, wind turbines) and uses light
types beyond FLG (e.g. LIM).

SCOPE CAVEAT (same as Montenegro): ENR 5.4 covers only permanent obstacles
in Area 1 with height >= 328 FT (100 M) AGL — not a full national obstacle
inventory like Austria's. See docs/serbia.md.
"""
import csv
from pathlib import Path

import obstacles_montenegro as mne
from vertical_datum import SOURCE_VERTICAL_CRS

ROOT_DIR = Path(__file__).parent.parent
SOURCE_DIR = ROOT_DIR / "data" / "obstacles" / "montenegro"  # combined RS/ME document
OUTPUT_PATH = ROOT_DIR / "data" / "obstacles" / "serbia" / "obstacles_simple_points.csv"

SERBIA_MARKER = "a) Srbija"
MONTENEGRO_MARKER = mne.MONTENEGRO_MARKER  # end of Serbia's section

# {English type keyword: Serbian type word}, in match-priority order. Seen in
# the AIRAC AMDT 3/26 edition. Extend (don't silently swallow) if a future
# edition adds a type — unknown types are reported as parse errors.
TYPE_WORDS_SR = {
    "Wind turbine": "Vetrogenerator",
    "Bridge pilon": "Pilon mosta",
    "Chimney": "Dimnjak",
    "Antenna": "Antena",
    "Tower": "Toranj",
}


def load_obstacles(pdf_path=None):
    pdf_path = pdf_path or mne._find_source_pdf()
    import fitz  # pymupdf
    doc = fitz.open(pdf_path)
    full_text = "\n".join(page.get_text() for page in doc)
    doc.close()

    start = full_text.find(SERBIA_MARKER)
    end = full_text.find(MONTENEGRO_MARKER)
    if start == -1 or end == -1 or end <= start:
        raise ValueError(
            f"Could not locate Serbia section ({SERBIA_MARKER!r} .. {MONTENEGRO_MARKER!r}) "
            f"in {pdf_path} — document structure may have changed; re-check before parsing."
        )
    srb_text = full_text[start:end]

    parts = mne.DESIGNATION_RE.split(srb_text)
    obstacles, errors = [], []
    for designation, chunk in zip(parts[1::2], parts[2::2]):
        row, err = mne._parse_chunk(designation, chunk, TYPE_WORDS_SR)
        if err:
            errors.append(err)
        else:
            row["elev_vertical_crs_epsg"] = SOURCE_VERTICAL_CRS["RS"]
            # Remarks column "*" = "Tehnički izveštaj o merenju ne postoji /
            # Survey report not AVBL" (footnote on each page). A bare "*"
            # line is the per-row marker; the footnote itself starts "* T..."
            # and can land inside the last chunk of a page, so it must not
            # count.
            row["survey_report_available"] = not any(
                line.strip() == "*" for line in chunk.splitlines())
            # Published coordinate resolution: "444146.1N" = 0.1 arcsec,
            # "450930N" = 1 arcsec (~31 m N-S, ~22 m E-W here) - about one
            # CopDEM pixel, so relevant to horizontal sampling uncertainty.
            lat_m = mne.LAT_RE.search(chunk)
            row["coord_resolution_arcsec"] = 0.1 if "." in lat_m.group(1) else 1.0
            obstacles.append(row)

    # Sanity: designations should be unique, and every one in the section
    # should have parsed.
    ids = [o["id"] for o in obstacles]
    dupes = {i for i in ids if ids.count(i) > 1}

    print("Serbia obstacle ingestion (ENR 5.4, Area-1 >=100m AGL only):")
    print(f"  designations in section: {len(parts) // 2}")
    print(f"  parsed OK: {len(obstacles)}")
    print(f"  errors: {len(errors)}")
    for e in errors:
        print(f"    - {e}")
    if dupes:
        print(f"  DUPLICATE designations: {sorted(dupes)}")
    by_type = {}
    for o in obstacles:
        by_type[o["obstacle_type"]] = by_type.get(o["obstacle_type"], 0) + 1
    print(f"  by type: {by_type}")
    return obstacles


def write_csv(obstacles, output_path=OUTPUT_PATH):
    mne.write_csv(obstacles, output_path)


if __name__ == "__main__":
    assert SOURCE_VERTICAL_CRS["RS"] == SOURCE_VERTICAL_CRS["ME"], \
        "Serbia and Montenegro share one AIP/GEN 2.1 - datums should match"
    write_csv(load_obstacles())
