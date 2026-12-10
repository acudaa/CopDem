#!/usr/bin/env python3
"""Render a report figure from a QGIS project, headless (PyQGIS).

Must run under QGIS's Python, not the project venv, e.g. on Windows:
    C:\\OSGeo4W\\bin\\python-qgis.bat pipeline/render_qgis_figure.py \\
        copdem_serbia.qgs reports/word/_charts/srb_qgis_map.png

The "figure" step of run_enr54.py (run_serbia.py, run_montenegro.py) does this (QGIS_PYTHON env var overrides the
launcher path). Draws, bottom to top: ESRI World Imagery, ESRI Boundaries and
Places overlay, obstacle points (labels off, high-contrast marker). Extent =
all obstacles + margin, in the project CRS (EPSG:3857).

Optional, for the aerodrome (AD 2.10) maps:
    ... <project> <out.png> <points.geojson> [<filter expression> [<min extent m>]]
draws the points of that GeoJSON instead of the project's obstacle layer,
optionally filtered (e.g. "aerodrome" = 'LYPG'), with the extent widened to
at least <min extent m> so a tight cluster still shows its surroundings.
"""
import sys

from qgis.core import (QgsApplication, QgsCoordinateReferenceSystem, QgsCoordinateTransform,
                       QgsMapRendererParallelJob, QgsMapSettings, QgsMarkerSymbol, QgsProject,
                       QgsSingleSymbolRenderer, QgsVectorLayer)
from qgis.PyQt.QtCore import QSize
from qgis.PyQt.QtGui import QColor

PROJECT, OUT = sys.argv[1], sys.argv[2]
POINTS_GEOJSON = sys.argv[3] if len(sys.argv) > 3 else None
POINTS_FILTER = sys.argv[4] if len(sys.argv) > 4 else ""
MIN_EXTENT_M = float(sys.argv[5]) if len(sys.argv) > 5 else 0.0
# ~1200 px: XYZ tile text (fixed ~11 px) stays legible at page width.
WIDTH_PX = 1200
MARGIN_FRAC = 0.05
MAX_ASPECT = 1.25  # height / width; extent is widened to at most this

app = QgsApplication([], False)
app.initQgis()
proj = QgsProject.instance()
if not proj.read(PROJECT):
    sys.exit(f"could not read {PROJECT}")
crs = proj.crs()
if not crs.isValid():
    sys.exit("project has no valid CRS - layers would be misaligned")

by_name = {l.name(): l for l in proj.mapLayers().values()}
if POINTS_GEOJSON:
    points = QgsVectorLayer(POINTS_GEOJSON, "points", "ogr")
    if not points.isValid():
        sys.exit(f"could not read {POINTS_GEOJSON}")
    if POINTS_FILTER and not points.setSubsetString(POINTS_FILTER):
        sys.exit(f"bad filter {POINTS_FILTER!r}")
    if points.featureCount() == 0:
        sys.exit(f"no points in {POINTS_GEOJSON} for {POINTS_FILTER!r}")
else:
    points = by_name["Obstacles (simple points)"]
places = by_name["ESRI Boundaries and Places (overlay)"]
imagery = by_name["ESRI Satellite (ArcGIS/World_Imagery, background)"]

points.setLabelsEnabled(False)
points.setRenderer(QgsSingleSymbolRenderer(QgsMarkerSymbol.createSimple(
    {"name": "circle", "color": "255,214,0", "outline_color": "20,20,20",
     "outline_width": "0.3", "size": "2.2"})))

xf = QgsCoordinateTransform(points.crs(), crs, proj)
ext = xf.transformBoundingBox(points.extent())
dx, dy = ext.width() * MARGIN_FRAC, ext.height() * MARGIN_FRAC
ext.setXMinimum(ext.xMinimum() - dx); ext.setXMaximum(ext.xMaximum() + dx)
ext.setYMinimum(ext.yMinimum() - dy); ext.setYMaximum(ext.yMaximum() + dy)
if MIN_EXTENT_M:
    # project CRS is EPSG:3857: metres are stretched by 1/cos(lat)
    import math
    lat = QgsCoordinateTransform(crs, QgsCoordinateReferenceSystem("EPSG:4326"), proj) \
        .transform(ext.center()).y()
    need = MIN_EXTENT_M / math.cos(math.radians(lat))
    for lo, hi, size, set_lo, set_hi in (
            (ext.xMinimum(), ext.xMaximum(), ext.width(), ext.setXMinimum, ext.setXMaximum),
            (ext.yMinimum(), ext.yMaximum(), ext.height(), ext.setYMinimum, ext.setYMaximum)):
        if size < need:
            pad = (need - size) / 2
            set_lo(lo - pad); set_hi(hi + pad)
if ext.height() / ext.width() > MAX_ASPECT:
    pad = (ext.height() / MAX_ASPECT - ext.width()) / 2
    ext.setXMinimum(ext.xMinimum() - pad); ext.setXMaximum(ext.xMaximum() + pad)

ms = QgsMapSettings()
ms.setLayers([points, places, imagery])  # first = top
ms.setDestinationCrs(crs)
ms.setTransformContext(proj.transformContext())
ms.setExtent(ext)
ms.setOutputSize(QSize(WIDTH_PX, round(WIDTH_PX * ext.height() / ext.width())))
ms.setOutputDpi(96)
ms.setBackgroundColor(QColor("white"))
job = QgsMapRendererParallelJob(ms)
job.start()
job.waitForFinished()
img = job.renderedImage()
if not img.save(OUT):
    sys.exit(f"could not write {OUT}")
print(f"wrote {OUT} ({img.width()}x{img.height()})")
app.exitQgis()
