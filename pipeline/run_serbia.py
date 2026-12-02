#!/usr/bin/env python3
"""End-to-end Serbia pipeline, in order. Each step reuses the existing
country-agnostic (or Montenegro-parameterized) module with Serbia's paths;
nothing here re-implements a step. Run from the repo root:

    python pipeline/run_serbia.py            # all steps
    python pipeline/run_serbia.py extract    # from a given step onward

Steps: ingest, dem, vrt, extract, geojson, undulation, report, tiles, qgis, figure, word.
The figure step renders the Word report's map from copdem_serbia.qgs and needs
QGIS's Python (default OSGeo4W python-qgis.bat; override with QGIS_PYTHON).
DEM fetch needs CDSE credentials in .env (see README). See docs/serbia.md.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

ROOT = Path(__file__).parent.parent
DATA = ROOT / "data"
OBS_DIR = DATA / "obstacles" / "serbia"
DEM_DIR = DATA / "dem_tiles_serbia"
DEM_VRT = DATA / "dem_mosaic_serbia.vrt"
UNDULATION_TIF = DATA / "egm96_egm2008_undulation_serbia.tif"
DEM_EGM96_TIF = DATA / "dem_mosaic_serbia_egm96.tif"
POINTS_CSV = OBS_DIR / "obstacles_simple_points.csv"
DIFF_CSV = OBS_DIR / "obstacles_dem_diff.csv"
POINTS_GEOJSON = OBS_DIR / "obstacles_simple_points.geojson"
DIFF_GEOJSON = OBS_DIR / "obstacles_dem_diff.geojson"
OUTPUT_QGS = ROOT / "copdem_serbia.qgs"


def ingest():
    import obstacles_serbia
    obstacles_serbia.write_csv(obstacles_serbia.load_obstacles(), POINTS_CSV)


def dem():
    import dem_tiles
    dem_tiles.ensure_coverage(dem_tiles.SERBIA_BBOX, DEM_DIR)


def vrt():
    import build_dem_vrt
    build_dem_vrt.build_vrt(DEM_DIR, DEM_VRT)


def extract():
    import extract_dem
    extract_dem.run(POINTS_CSV, DEM_DIR, DIFF_CSV)


def geojson():
    import export_geojson
    export_geojson.csv_to_geojson(POINTS_CSV, POINTS_GEOJSON)
    export_geojson.csv_to_geojson(DIFF_CSV, DIFF_GEOJSON)


def undulation():
    import build_egm96_undulation_raster
    build_egm96_undulation_raster.build(DEM_VRT, UNDULATION_TIF, DEM_EGM96_TIF)


def report():
    import analyze_obstacles_diff_serbia
    analyze_obstacles_diff_serbia.build_report()


def tiles():
    import copdem_tile_metadata
    copdem_tile_metadata.build(POINTS_CSV, DATA / "copdem_tile_metadata" / "serbia_tiles.csv")


def figure():
    """Render the QGIS map figure for the Word report (needs QGIS's Python)."""
    import os
    import subprocess
    launcher = os.environ.get("QGIS_PYTHON", r"C:\OSGeo4W\bin\python-qgis.bat")
    out = ROOT / "reports" / "word" / "_charts" / "srb_qgis_map.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([launcher, str(Path(__file__).parent / "render_qgis_figure.py"),
                    str(OUTPUT_QGS), str(out)], check=True)


def word():
    import export_word_reports
    export_word_reports.build_serbia_obstacle_report()


def qgis():
    import build_qgis_project_montenegro as qb
    qb.build_project(country="Serbia", code="srb", dem_vrt=DEM_VRT, dem_egm96_tif=DEM_EGM96_TIF,
                     undulation_tif=UNDULATION_TIF, obstacles_geojson=POINTS_GEOJSON,
                     diff_geojson=DIFF_GEOJSON, output_qgs=OUTPUT_QGS)


STEPS = [ingest, dem, vrt, extract, geojson, undulation, report, tiles, qgis, figure, word]

if __name__ == "__main__":
    names = [s.__name__ for s in STEPS]
    start = names.index(sys.argv[1]) if len(sys.argv) > 1 else 0
    for step in STEPS[start:]:
        print(f"\n=== {step.__name__} ===")
        step()
