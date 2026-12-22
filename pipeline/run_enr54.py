#!/usr/bin/env python3
"""End-to-end pipeline for the SMATSA AIP ENR 5.4 countries (Serbia,
Montenegro), in order. Each step reuses the existing country-agnostic (or
Montenegro-parameterized) module with the country's paths; nothing here
re-implements a step. Run from the repo root:

    python pipeline/run_serbia.py               # all steps
    python pipeline/run_montenegro.py extract   # from a given step onward

Steps: ingest, dem, vrt, extract, geojson, undulation, report, tiles, qgis, figure, word.
The figure step renders the Word report's map from copdem_<country>.qgs and
needs QGIS's Python (default OSGeo4W python-qgis.bat; override with
QGIS_PYTHON). DEM fetch needs CDSE credentials in .env (see README).
See docs/serbia.md and docs/montenegro.md.
"""
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

ROOT = Path(__file__).parent.parent
DATA = ROOT / "data"


class Pipeline:
    def __init__(self, name, slug, code, bbox_attr, ingest_module):
        self.name, self.slug, self.code = name, slug, code
        self.bbox_attr, self.ingest_module = bbox_attr, ingest_module
        obs = DATA / "obstacles" / slug
        self.points_csv = obs / "obstacles_simple_points.csv"
        self.diff_csv = obs / "obstacles_dem_diff.csv"
        self.points_geojson = obs / "obstacles_simple_points.geojson"
        self.diff_geojson = obs / "obstacles_dem_diff.geojson"
        self.dem_dir = DATA / f"dem_tiles_{slug}"
        self.dem_vrt = DATA / f"dem_mosaic_{slug}.vrt"
        self.undulation_tif = DATA / f"egm96_egm2008_undulation_{slug}.tif"
        self.dem_egm96_tif = DATA / f"dem_mosaic_{slug}_egm96.tif"
        self.tiles_csv = DATA / "copdem_tile_metadata" / f"{slug}_tiles.csv"
        self.qgs = ROOT / f"copdem_{slug}.qgs"
        self.map_png = ROOT / "reports" / "word" / "_charts" / f"{code}_qgis_map.png"

    # steps -------------------------------------------------------------------
    def ingest(self):
        import importlib
        mod = importlib.import_module(self.ingest_module)
        mod.write_csv(mod.load_obstacles(), self.points_csv)

    def dem(self):
        import dem_tiles
        dem_tiles.ensure_coverage(getattr(dem_tiles, self.bbox_attr), self.dem_dir)

    def vrt(self):
        import build_dem_vrt
        build_dem_vrt.build_vrt(self.dem_dir, self.dem_vrt)

    def extract(self):
        import extract_dem
        extract_dem.run(self.points_csv, self.dem_dir, self.diff_csv)

    def geojson(self):
        import export_geojson
        export_geojson.csv_to_geojson(self.points_csv, self.points_geojson)
        export_geojson.csv_to_geojson(self.diff_csv, self.diff_geojson)

    def undulation(self):
        import build_egm96_undulation_raster
        build_egm96_undulation_raster.build(self.dem_vrt, self.undulation_tif, self.dem_egm96_tif)

    def report(self):
        if self.slug == "serbia":
            import analyze_obstacles_diff_serbia
            analyze_obstacles_diff_serbia.build_report()
        else:
            import analyze_obstacles_diff_montenegro
            analyze_obstacles_diff_montenegro.build_report()

    def tiles(self):
        import copdem_tile_metadata
        copdem_tile_metadata.build(self.points_csv, self.tiles_csv)

    def qgis(self):
        import build_qgis_project_montenegro as qb
        qb.build_project(country=self.name, code=self.code, dem_vrt=self.dem_vrt,
                         dem_egm96_tif=self.dem_egm96_tif, undulation_tif=self.undulation_tif,
                         obstacles_geojson=self.points_geojson, diff_geojson=self.diff_geojson,
                         output_qgs=self.qgs)

    def figure(self):
        """Render the QGIS map figure for the Word report (needs QGIS's Python)."""
        launcher = os.environ.get("QGIS_PYTHON", r"C:\OSGeo4W\bin\python-qgis.bat")
        self.map_png.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([launcher, str(Path(__file__).parent / "render_qgis_figure.py"),
                        str(self.qgs), str(self.map_png)], check=True)

    def word(self):
        import word_report_enr54 as wr
        wr.build(wr.COUNTRIES[self.slug])

    STEPS = ["ingest", "dem", "vrt", "extract", "geojson", "undulation", "report", "tiles",
             "qgis", "figure", "word"]

    def main(self, argv):
        start = self.STEPS.index(argv[1]) if len(argv) > 1 else 0
        for step in self.STEPS[start:]:
            print(f"\n=== {self.name}: {step} ===")
            getattr(self, step)()


SERBIA = Pipeline("Serbia", "serbia", "srb", "SERBIA_BBOX", "obstacles_serbia")
MONTENEGRO = Pipeline("Montenegro", "montenegro", "mne", "MONTENEGRO_BBOX", "obstacles_montenegro")
