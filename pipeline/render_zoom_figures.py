#!/usr/bin/env python3
"""Zoomed map of each major discrepancy, for the Word report (headless PyQGIS).

Must run under QGIS's Python, e.g. on Windows:
    C:\\OSGeo4W\\bin\\python-qgis.bat pipeline/render_zoom_figures.py \\
        copdem_montenegro.qgs data/obstacles/montenegro/major_discrepancies.csv \\
        data/obstacles/montenegro/all_obstacles.geojson reports/word/_charts mne

One PNG per obstacle, <out_dir>/<code>_zoom_<id>.png, WIDTH_M across,
north up, drawing bottom to top:
  - ESRI World Imagery (the project's background layer)
  - CopDEM GLO-30 contours, from the official 1x1 deg tile on the native
    1" grid (Copernicus DEM AWS bucket, read remotely), smoothed by
    bilinear resampling to 5 m before contouring; interval chosen per map
    so that 6-15 lines cross it (written to <code>_zoom_contours.json)
  - all other obstacles of the country (small yellow dots)
  - the obstacle itself (large dot, red = CopDEM lower, blue = higher)
plus an ID / discrepancy label and a 100 m scale bar.
"""
import csv
import json
import math
import os
import sys

os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
os.environ.setdefault("CPL_VSIL_CURL_ALLOWED_EXTENSIONS", ".tif")

from osgeo import gdal, ogr, osr
gdal.UseExceptions()
from qgis.core import (QgsApplication, QgsCoordinateReferenceSystem, QgsCoordinateTransform,
                       QgsMapRendererParallelJob, QgsMapSettings, QgsMarkerSymbol, QgsPalLayerSettings,
                       QgsPointXY, QgsProject, QgsRectangle, QgsSingleSymbolRenderer, QgsLineSymbol,
                       QgsTextBufferSettings, QgsTextFormat, QgsVectorLayer, QgsVectorLayerSimpleLabeling)
from qgis.PyQt.QtCore import QPointF, QRectF, QSize, Qt
from qgis.PyQt.QtGui import QColor, QFont, QPainter, QPen

PROJECT, MAJOR_CSV, ALL_GEOJSON, OUT_DIR, CODE = sys.argv[1:6]
WIDTH_M = float(sys.argv[6]) if len(sys.argv) > 6 else 400.0
PX = 900
COP = ("https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_{t}_DEM/"
       "Copernicus_DSM_COG_10_{t}_DEM.tif")
RED, BLUE = "227,73,72", "42,120,214"

app = QgsApplication([], False)
app.initQgis()
proj = QgsProject.instance()
if not proj.read(PROJECT):
    sys.exit(f"could not read {PROJECT}")
crs = proj.crs()
by_name = {l.name(): l for l in proj.mapLayers().values()}
imagery = next(l for n, l in by_name.items() if n.startswith("ESRI Satellite"))
wgs = QgsCoordinateReferenceSystem("EPSG:4326")
to_map = QgsCoordinateTransform(wgs, crs, proj)

others = QgsVectorLayer(ALL_GEOJSON, "all obstacles", "ogr")
others.setRenderer(QgsSingleSymbolRenderer(QgsMarkerSymbol.createSimple(
    {"name": "circle", "color": "255,214,0", "outline_color": "20,20,20", "outline_width": "0.25", "size": "2.2"})))


def contours(lon, lat, half_deg_x, half_deg_y, path):
    t = f"N{math.floor(lat):02d}_00_E{math.floor(lon):03d}_00"
    src = "/vsicurl/" + COP.format(t=t)
    sub = gdal.Warp("/vsimem/sub.tif", src, outputBounds=(lon - half_deg_x, lat - half_deg_y,
                                                          lon + half_deg_x, lat + half_deg_y),
                    xRes=5 / (111320 * math.cos(math.radians(lat))), yRes=5 / 110570,
                    resampleAlg="bilinear", format="GTiff")
    a = sub.GetRasterBand(1).ReadAsArray()
    lo, hi = float(a.min()), float(a.max())
    step = next((s for s in (1, 2, 5, 10, 20, 50) if (hi - lo) / s <= 15), 100)
    drv = ogr.GetDriverByName("GeoJSON")
    if os.path.exists(path):
        drv.DeleteDataSource(path)
    ds = drv.CreateDataSource(path)
    srs = osr.SpatialReference(); srs.ImportFromEPSG(4326)
    lyr = ds.CreateLayer("contours", srs, ogr.wkbLineString)
    lyr.CreateField(ogr.FieldDefn("id", ogr.OFTInteger))
    lyr.CreateField(ogr.FieldDefn("elev", ogr.OFTReal))
    gdal.ContourGenerate(sub.GetRasterBand(1), step, 0, [], 0, 0, lyr, 0, 1)
    ds = None; sub = None
    gdal.Unlink("/vsimem/sub.tif")
    return step


def contour_layer(path):
    lyr = QgsVectorLayer(path, "contours", "ogr")
    lyr.setRenderer(QgsSingleSymbolRenderer(QgsLineSymbol.createSimple(
        {"line_color": "0,229,255,220", "line_width": "0.35"})))
    s = QgsPalLayerSettings()
    s.fieldName = "to_string(round(\"elev\"))"
    s.isExpression = True
    s.placement = QgsPalLayerSettings.Line
    fmt = QgsTextFormat(); fmt.setFont(QFont("Arial")); fmt.setSize(8); fmt.setColor(QColor("white"))
    buf = QgsTextBufferSettings(); buf.setEnabled(True); buf.setSize(0.8); buf.setColor(QColor(0, 60, 80))
    fmt.setBuffer(buf)
    s.setFormat(fmt)
    lyr.setLabeling(QgsVectorLayerSimpleLabeling(s))
    lyr.setLabelsEnabled(True)
    return lyr


steps = {}
with open(MAJOR_CSV, newline="", encoding="utf-8") as f:
    rows = list(csv.DictReader(f))
for r in rows:
    lon, lat, d = float(r["lon"]), float(r["lat"]), float(r["error_single_m"])
    half_x = WIDTH_M / 2 / (111320 * math.cos(math.radians(lat)))
    half_y = WIDTH_M / 2 / 110570
    cpath = os.path.join(OUT_DIR, f"{CODE}_zoom_{r['id']}_contours.geojson")
    steps[r["id"]] = contours(lon, lat, half_x * 1.2, half_y * 1.2, cpath)
    pt = QgsVectorLayer("Point?crs=EPSG:4326", "obstacle", "memory")
    from qgis.core import QgsFeature, QgsGeometry
    feat = QgsFeature(); feat.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(lon, lat)))
    pt.dataProvider().addFeatures([feat])
    pt.setRenderer(QgsSingleSymbolRenderer(QgsMarkerSymbol.createSimple(
        {"name": "circle", "color": RED if d < 0 else BLUE, "outline_color": "255,255,255",
         "outline_width": "0.6", "size": "4.2"})))
    c = to_map.transform(QgsPointXY(lon, lat))
    half = WIDTH_M / 2 / math.cos(math.radians(lat))  # EPSG:3857 metres
    ext = QgsRectangle(c.x() - half, c.y() - half, c.x() + half, c.y() + half)
    ms = QgsMapSettings()
    cl = contour_layer(cpath)  # keep a reference: QgsMapSettings does not own layers
    ms.setLayers([pt, others, cl, imagery])
    ms.setDestinationCrs(crs)
    ms.setTransformContext(proj.transformContext())
    ms.setExtent(ext)
    ms.setOutputSize(QSize(PX, PX))
    ms.setOutputDpi(96)
    ms.setBackgroundColor(QColor("white"))
    job = QgsMapRendererParallelJob(ms)
    job.start(); job.waitForFinished()
    img = job.renderedImage()
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    label = f"{r['id']}   CopDEM − base {d:+.1f} m"
    p.setFont(QFont("Arial", 13, QFont.Weight.Bold))
    box = QRectF(10, 10, p.fontMetrics().horizontalAdvance(label) + 20, 30)
    p.fillRect(box, QColor(255, 255, 255, 225))
    p.setPen(QColor(20, 20, 20)); p.drawText(box, Qt.AlignmentFlag.AlignCenter, label)
    bar = PX * 100 / WIDTH_M
    y = PX - 28
    p.fillRect(QRectF(12, y - 22, bar + 20, 36), QColor(255, 255, 255, 225))
    p.setPen(QPen(QColor(20, 20, 20), 3)); p.drawLine(QPointF(22, y), QPointF(22 + bar, y))
    p.drawLine(QPointF(22, y - 6), QPointF(22, y + 6)); p.drawLine(QPointF(22 + bar, y - 6), QPointF(22 + bar, y + 6))
    p.setFont(QFont("Arial", 10)); p.drawText(QRectF(22, y - 22, bar, 16), Qt.AlignmentFlag.AlignCenter, "100 m")
    p.end()
    out = os.path.join(OUT_DIR, f"{CODE}_zoom_{r['id']}.png")
    img.save(out)
    print(f"wrote {out} (contours every {steps[r['id']]} m)")

with open(os.path.join(OUT_DIR, f"{CODE}_zoom_contours.json"), "w") as f:
    json.dump(steps, f, indent=1)
app.exitQgis()
