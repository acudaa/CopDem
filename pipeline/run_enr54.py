#!/usr/bin/env python3
"""End-to-end pipeline for the SMATSA AIP ENR 5.4 countries (Serbia,
Montenegro), in order. Each step reuses the existing country-agnostic (or
Montenegro-parameterized) module with the country's paths; nothing here
re-implements a step. Run from the repo root:

    python pipeline/run_serbia.py               # all steps
    python pipeline/run_montenegro.py extract   # from a given step onward

Steps: ingest, dem, vrt, extract, geojson, undulation, report, tiles, ad210, combine,
refdems, major, zoom, qgis, figure, word.
combine merges ENR 5.4 and AD 2.10 into one obstacle set (obstacles_all.py);
refdems samples SRTM and GEM-15 at every obstacle and builds their remote
mosaics (reference_dems.py); major diagnoses the major discrepancies
(major_discrepancies.py); zoom renders one zoomed map per major discrepancy
(render_zoom_figures.py, QGIS's Python) and merges their contours.
ad210 adds the aerodrome obstacles (eAIP AD 2.10, obstacles_ad210.py): parse,
sample CopDEM, GeoJSON, tile metadata. The figure step renders the Word
report's maps (whole country, and one per aerodrome) from copdem_<country>.qgs and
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

    def ad210(self):
        import copdem_tile_metadata
        import export_geojson
        import extract_dem
        import obstacles_ad210
        p = obstacles_ad210.paths(self.slug)
        obstacles_ad210.ingest(self.slug)
        extract_dem.run(p["points_csv"], self.dem_dir, p["diff_csv"])
        export_geojson.csv_to_geojson(p["diff_csv"], p["diff_geojson"])
        copdem_tile_metadata.build(p["points_csv"], p["tiles_csv"])

    def combine(self):
        import obstacles_all
        obstacles_all.build(self.slug)

    def refdems(self):
        import reference_dems
        reference_dems.run(self.slug)
        reference_dems.build_vrts(self.slug)

    def major(self):
        import major_discrepancies
        major_discrepancies.run(self.slug)

    def zoom(self):
        """Zoomed map per major discrepancy (needs QGIS's Python), then one
        GeoJSON of their contours for the QGIS project."""
        import major_discrepancies
        import obstacles_all
        launcher = os.environ.get("QGIS_PYTHON", r"C:\OSGeo4W\bin\python-qgis.bat")
        script = str(Path(__file__).parent / "render_zoom_figures.py")
        obs = DATA / "obstacles" / self.slug
        subprocess.run([launcher, script, str(self.qgs), str(obs / "major_discrepancies.csv"),
                        str(obstacles_all.paths(self.slug)["geojson"]), str(self.map_png.parent),
                        self.code], check=True)
        major_discrepancies.merge_contours(self.slug, self.code, self.map_png.parent)

    def qgis(self):
        import build_qgis_project_montenegro as qb
        import major_discrepancies
        import obstacles_ad210
        import obstacles_all
        import reference_dems
        obs = DATA / "obstacles" / self.slug
        qb.build_project(country=self.name, code=self.code, dem_vrt=self.dem_vrt,
                         dem_egm96_tif=self.dem_egm96_tif, undulation_tif=self.undulation_tif,
                         obstacles_geojson=self.points_geojson, diff_geojson=self.diff_geojson,
                         output_qgs=self.qgs,
                         ad210_geojson=obstacles_ad210.paths(self.slug)["diff_geojson"],
                         all_geojson=obstacles_all.paths(self.slug)["geojson"],
                         major_geojson=obs / "major_discrepancies.geojson",
                         contours_geojson=obs / "major_contours.geojson",
                         ref_vrts=reference_dems.vrt_paths(self.slug),
                         major_threshold_m=major_discrepancies.THRESHOLD_M[self.slug])

    def figure(self):
        """Render the QGIS map figure for the Word report (needs QGIS's Python)."""
        launcher = os.environ.get("QGIS_PYTHON", r"C:\OSGeo4W\bin\python-qgis.bat")
        self.map_png.parent.mkdir(parents=True, exist_ok=True)
        script = str(Path(__file__).parent / "render_qgis_figure.py")
        import obstacles_ad210
        import obstacles_all
        geojson = obstacles_all.paths(self.slug)["geojson"]
        subprocess.run([launcher, script, str(self.qgs), str(self.map_png), str(geojson)], check=True)
        for icao, _ in obstacles_ad210.AERODROMES[self.slug]:
            out = self.map_png.with_name(f"{self.code}_ad210_{icao}_map.png")
            # at least 1.5 km across, so a tight cluster still shows the aerodrome
            subprocess.run([launcher, script, str(self.qgs), str(out), str(geojson),
                            f"\"aerodrome\" = '{icao}'", "1500"], check=True)

    def word(self):
        import word_report_enr54 as wr
        wr.build(wr.COUNTRIES[self.slug])

    STEPS = ["ingest", "dem", "vrt", "extract", "geojson", "undulation", "report", "tiles",
             "ad210", "combine", "refdems", "major", "zoom", "qgis", "figure", "word"]

    def main(self, argv):
        start = self.STEPS.index(argv[1]) if len(argv) > 1 else 0
        for step in self.STEPS[start:]:
            print(f"\n=== {self.name}: {step} ===")
            getattr(self, step)()


SERBIA = Pipeline("Serbia", "serbia", "srb", "SERBIA_BBOX", "obstacles_serbia")
MONTENEGRO = Pipeline("Montenegro", "montenegro", "mne", "MONTENEGRO_BBOX", "obstacles_montenegro")
