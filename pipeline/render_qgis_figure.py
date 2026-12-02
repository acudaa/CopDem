#!/usr/bin/env python3
"""Render a report figure from a QGIS project, headless (PyQGIS).

Must run under QGIS's Python, not the project venv, e.g. on Windows:
    C:\\OSGeo4W\\bin\\python-qgis.bat pipeline/render_qgis_figure.py \\
        copdem_serbia.qgs reports/word/_charts/srb_qgis_map.png

The "figure" step of run_enr54.py (run_serbia.py, run_montenegro.py) does this (QGIS_PYTHON env var overrides the
launcher path). Draws, bottom to top: ESRI World Imagery, ESRI Boundaries and
Places overlay, obstacle points (labels off, high-contrast marker). Extent =
all obstacles + margin, in the project CRS (EPSG:3857).
"""
import sys

from qgis.core import (QgsApplication, QgsCoordinateReferenceSystem, QgsCoordinateTransform,
                       QgsMapRendererParallelJob, QgsMapSettings, QgsMarkerSymbol, QgsProject,
                       QgsSingleSymbolRenderer)
from qgis.PyQt.QtCore import QSize
from qgis.PyQt.QtGui import QColor

PROJECT, OUT = sys.argv[1], sys.argv[2]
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
