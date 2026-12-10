#!/usr/bin/env python3
"""Generate copdem_montenegro.qgs — Montenegro's counterpart to
copdem_austria.qgs, same generator schema (proven to open cleanly in QGIS —
that's how the Austria project first started, before the user's live edits
layered on top; see build_qgis_project.py's own docstring/caveats, which
apply equally here).

Reuses the low-level, country-agnostic helpers from build_qgis_project.py
(marker symbols, label settings, WGS84 SRS block, DEM color ramp) rather
than duplicating them — only the per-layer path/name glue and the
Montenegro-specific extra layers are new here.

Layers are in groups (build_project's docstring lists them): major
discrepancies, all obstacles with each DEM's discrepancy, obstacles by
source, elevation models (CopDEM, EGM96 version, undulation, SRTM and
GEM-15), basemaps. Used for Serbia too (run_enr54.py).
VHR background — ESRI World Imagery (Esri/ArcGIS Online XYZ tiles).
     NOT basemap.at (Austria-only, national) — used here because it's the
     SAME source the user already migrated Austria's live project to (see
     copdem_austria.qgs's "ESRI Satellite (ArcGIS/World_Imagery)" layer),
     so both country projects now share one VHR background convention
     instead of Austria using a national source and Montenegro needing its
     own separately-researched one. XYZ datasource string copied verbatim
     from that confirmed-working live layer.

No local ground-truth DEM for Montenegro (see docs/montenegro.md) — unlike
Austria's project, there is no LiDAR layer here.
"""
import sys
from pathlib import Path
from uuid import uuid4

import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).parent))
from build_qgis_project import (
    WGS84_SRS_XML, _uuid, _make_marker_symbol, _build_label_settings,
    _dem_range, _elevation_ramp_items,
)

ROOT_DIR = Path(__file__).parent.parent
DEM_VRT = ROOT_DIR / "data" / "dem_mosaic_montenegro.vrt"
DEM_EGM96_TIF = ROOT_DIR / "data" / "dem_mosaic_montenegro_egm96.tif"
UNDULATION_TIF = ROOT_DIR / "data" / "egm96_egm2008_undulation_montenegro.tif"
OBSTACLES_GEOJSON = ROOT_DIR / "data" / "obstacles" / "montenegro" / "obstacles_simple_points.geojson"
DIFF_GEOJSON = ROOT_DIR / "data" / "obstacles" / "montenegro" / "obstacles_dem_diff.geojson"
OUTPUT_QGS = ROOT_DIR / "copdem_montenegro.qgs"

# Verbatim from copdem_austria.qgs's live "ESRI Satellite (ArcGIS/World_Imagery)"
# layer — confirmed working, not re-derived from scratch.
ESRI_XYZ_DATASOURCE = (
    "crs=EPSG:3857&format&type=xyz"
    "&url=https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/%7Bz%7D/%7By%7D/%7Bx%7D"
    "&zmax=19&zmin=0"
)
# ESRI "World Boundaries and Places" reference overlay (transparent PNG
# tiles: country/admin boundaries and place names), drawn above the imagery.
ESRI_PLACES_XYZ_DATASOURCE = (
    "crs=EPSG:3857&format&type=xyz"
    "&url=https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/%7Bz%7D/%7By%7D/%7Bx%7D"
    "&zmax=19&zmin=0"
)
WEBMERCATOR_SRS_XML = """<spatialrefsys>
  <wkt>PROJCRS["WGS 84 / Pseudo-Mercator",BASEGEOGCRS["WGS 84",DATUM["World Geodetic System 1984",ELLIPSOID["WGS 84",6378137,298.257223563,LENGTHUNIT["metre",1]]],PRIMEM["Greenwich",0,ANGLEUNIT["degree",0.0174532925199433]],ID["EPSG",4326]],CONVERSION["Popular Visualisation Pseudo-Mercator",METHOD["Popular Visualisation Pseudo Mercator",ID["EPSG",1024]],PARAMETER["Latitude of natural origin",0,ANGLEUNIT["degree",0.0174532925199433],ID["EPSG",8801]],PARAMETER["Longitude of natural origin",0,ANGLEUNIT["degree",0.0174532925199433],ID["EPSG",8802]],PARAMETER["False easting",0,LENGTHUNIT["metre",1],ID["EPSG",8806]],PARAMETER["False northing",0,LENGTHUNIT["metre",1],ID["EPSG",8807]]],CS[Cartesian,2],AXIS["easting (X)",east,ORDER[1],LENGTHUNIT["metre",1]],AXIS["northing (Y)",north,ORDER[2],LENGTHUNIT["metre",1]],USAGE[SCOPE["unknown"],AREA["World between 85.06 S and 85.06 N"],BBOX[-85.06,-180,85.06,180]],ID["EPSG",3857]]</wkt>
  <proj4>+proj=merc +a=6378137 +b=6378137 +lat_ts=0 +lon_0=0 +x_0=0 +y_0=0 +k=1 +units=m +nadgrids=@null +wktext +no_defs</proj4>
  <srid>3857</srid>
  <authid>EPSG:3857</authid>
  <description>WGS 84 / Pseudo-Mercator</description>
  <projectionacronym>merc</projectionacronym>
  <ellipsoidacronym>EPSG:7030</ellipsoidacronym>
  <geographicflag>false</geographicflag>
</spatialrefsys>"""


def _build_dem_layer(layer_id, vrt_path, layer_name, vrange=None, srs_xml=None, min_scale=None):
    """Elevation raster with the terrain ramp. vrange: (min, max) to share one
    colour scale between DEMs (and to avoid reading a remote mosaic just for
    its range); srs_xml: the layer CRS if not WGS84; min_scale: draw only at
    1:min_scale and closer (remote mosaics - a country-wide view would pull
    every tile)."""
    vmin, vmax = vrange or _dem_range(vrt_path)
    maplayer = ET.Element("maplayer", type="raster",
                          hasScaleBasedVisibilityFlag="1" if min_scale else "0",
                          minScale=str(min_scale or 1e8), maxScale="0")
    ET.SubElement(maplayer, "id").text = layer_id
    ET.SubElement(maplayer, "datasource").text = f"./{vrt_path.relative_to(ROOT_DIR).as_posix()}"
    ET.SubElement(maplayer, "layername").text = layer_name
    ET.SubElement(maplayer, "provider", encoding="UTF-8").text = "gdal"
    srs = ET.SubElement(maplayer, "srs")
    srs.append(ET.fromstring(srs_xml or WGS84_SRS_XML))

    pipe = ET.SubElement(maplayer, "pipe")
    renderer = ET.SubElement(pipe, "rasterrenderer", type="singlebandpseudocolor",
                              band="1", opacity="1", alphaBand="-1",
                              classificationMin=str(vmin), classificationMax=str(vmax))
    shader = ET.SubElement(renderer, "rastershader")
    ramp_shader = ET.SubElement(shader, "colorrampshader", colorRampType="INTERPOLATED", clip="0")
    for value, color in _elevation_ramp_items(vmin, vmax):
        ET.SubElement(ramp_shader, "item", value=f"{value:.2f}", label=f"{value:.0f} m",
                      color=color, alpha="255")
    ET.SubElement(pipe, "brightnesscontrast", brightness="0", contrast="0")
    ET.SubElement(pipe, "huesaturation", saturation="0", grayscaleMode="0")
    ET.SubElement(pipe, "rasterresampler")
    return maplayer


def _build_diverging_raster_layer(layer_id, tif_path, layer_name, vmin, vmax, unit_label="m"):
    """Diverging pseudocolor raster (blue-white-red), for the undulation
    correction layer (EGM2008 - EGM96, low = blue). Not a CopDEM-vs-reference
    quantity, so it keeps blue-low/red-high; the CopDEM discrepancy layers
    use red = CopDEM lower, blue = CopDEM higher (_build_diff_layer)."""
    maplayer = ET.Element("maplayer", type="raster", hasScaleBasedVisibilityFlag="0")
    ET.SubElement(maplayer, "id").text = layer_id
    ET.SubElement(maplayer, "datasource").text = f"./{tif_path.relative_to(ROOT_DIR).as_posix()}"
    ET.SubElement(maplayer, "layername").text = layer_name
    ET.SubElement(maplayer, "provider", encoding="UTF-8").text = "gdal"
    srs = ET.SubElement(maplayer, "srs")
    srs.append(ET.fromstring(WGS84_SRS_XML))

    pipe = ET.SubElement(maplayer, "pipe")
    renderer = ET.SubElement(pipe, "rasterrenderer", type="singlebandpseudocolor",
                              band="1", opacity="1", alphaBand="-1",
                              classificationMin=str(vmin), classificationMax=str(vmax))
    shader = ET.SubElement(renderer, "rastershader")
    ramp_shader = ET.SubElement(shader, "colorrampshader", colorRampType="INTERPOLATED", clip="0")
    stops = [(0.0, "#2166ac"), (0.5, "#f7f7f7"), (1.0, "#b2182b")]
    for frac, color in stops:
        value = vmin + frac * (vmax - vmin)
        ET.SubElement(ramp_shader, "item", value=f"{value:.4f}", label=f"{value:.2f} {unit_label}",
                      color=color, alpha="255")
    ET.SubElement(pipe, "brightnesscontrast", brightness="0", contrast="0")
    ET.SubElement(pipe, "huesaturation", saturation="0", grayscaleMode="0")
    ET.SubElement(pipe, "rasterresampler")
    return maplayer


def _build_obstacles_labeling():
    expression = (
        "'Type: ' || \"obstacle_type\""
        " || char(10) || "
        "'AGL: ' || round(\"height_agl_m\", 1) || ' m'"
    )
    return _build_label_settings(expression, with_shadow=False, quad_offset="8", offset_mm="4")


def _build_diff_labeling():
    expression = (
        "'CopDEM − base: ' || round(\"error_single_m\", 1) || ' m'"
    )
    return _build_label_settings(expression, with_shadow=True, quad_offset="2", offset_mm="-4")


def _build_points_layer(layer_id, geojson_path, layer_name, color="#606060"):
    maplayer = ET.Element("maplayer", type="vector", hasScaleBasedVisibilityFlag="0",
                           geometry="Point", labelsEnabled="1")
    ET.SubElement(maplayer, "id").text = layer_id
    ET.SubElement(maplayer, "datasource").text = f"./{geojson_path.relative_to(ROOT_DIR).as_posix()}"
    ET.SubElement(maplayer, "layername").text = layer_name
    ET.SubElement(maplayer, "provider", encoding="UTF-8").text = "ogr"
    srs = ET.SubElement(maplayer, "srs")
    srs.append(ET.fromstring(WGS84_SRS_XML))

    renderer = ET.SubElement(maplayer, "renderer-v2", type="singleSymbol",
                              symbollevels="0", enableorderby="0", forceraster="0")
    symbols = ET.SubElement(renderer, "symbols")
    _make_marker_symbol(symbols, "0", color)

    maplayer.append(_build_obstacles_labeling())
    return maplayer


def _build_diff_layer(layer_id, diff_geojson_path, layer_name, shape="circle", labels_on=True,
                      labeling=None, attr="error_single_m", size="2.8", subject="CopDEM"):
    maplayer = ET.Element("maplayer", type="vector", hasScaleBasedVisibilityFlag="0",
                           geometry="Point", labelsEnabled="1" if labels_on else "0")
    ET.SubElement(maplayer, "id").text = layer_id
    ET.SubElement(maplayer, "datasource").text = f"./{diff_geojson_path.relative_to(ROOT_DIR).as_posix()}"
    ET.SubElement(maplayer, "layername").text = layer_name
    ET.SubElement(maplayer, "provider", encoding="UTF-8").text = "ogr"
    srs = ET.SubElement(maplayer, "srs")
    srs.append(ET.fromstring(WGS84_SRS_XML))

    # Same diverging classes/colors as Austria's diff layer (see
    # build_qgis_project.py._build_diff_layer) - kept identical for visual
    # consistency across both country projects.
    ranges = [
        # red = CopDEM lower than the obstacle base (underestimates),
        # blue = CopDEM higher (overestimates); swapped from blue-low on 2026-12-10
        (-1e6, -15, f"< -15 m ({subject} well below obstacle base)", "#b2182b"),
        (-15, -5, "-15 to -5 m", "#ef8a62"),
        (-5, 0, "-5 to 0 m", "#fddbc7"),
        (0, 5, "0 to 5 m", "#d1e5f0"),
        (5, 15, "5 to 15 m", "#67a9cf"),
        (15, 1e6, f"> 15 m ({subject} well above obstacle base)", "#2166ac"),
    ]
    renderer = ET.SubElement(maplayer, "renderer-v2", type="graduatedSymbol", attr=attr,
                              graduatedMethod="GraduatedColor", symbollevels="0",
                              enableorderby="0", forceraster="0")
    ranges_el = ET.SubElement(renderer, "ranges")
    symbols_el = ET.SubElement(renderer, "symbols")
    for i, (lower, upper, label, color) in enumerate(ranges):
        symbol_name = str(i)
        ET.SubElement(ranges_el, "range", lower=str(lower), upper=str(upper),
                      symbol=symbol_name, label=label, render="true", uuid=_uuid())
        _make_marker_symbol(symbols_el, symbol_name, color, size=size, shape=shape)

    maplayer.append(labeling if labeling is not None else _build_diff_labeling())
    return maplayer


AD210_LAYER_NAME = "Aerodrome obstacles (AD 2.10), CopDEM minus base"


def _build_ad210_layer(layer_id, ad210_geojson_path):
    """AD 2.10 aerodrome obstacles (obstacles_ad210.py), same classes and
    colours as the ENR 5.4 diff layer but triangles. Labels (ID and
    discrepancy) show only from 1:10000 inwards: ~200 points around two
    aerodromes would bury each other at smaller scales."""
    labeling = _build_label_settings(
        "\"id\" || char(10) || 'CopDEM − base: ' || round(\"error_single_m\", 1) || ' m'",
        # 10001, not 10000: QGIS's limit is exclusive, so 10000 would hide the
        # labels at exactly 1:10000 (checked headless: 1:9990 shown, 1:10000 not)
        with_shadow=True, quad_offset="2", offset_mm="-4", visible_from_scale=10001)
    return _build_diff_layer(layer_id, ad210_geojson_path, AD210_LAYER_NAME, shape="triangle",
                             labels_on=True, labeling=labeling)


def add_ad210_layer(qgs_path, ad210_geojson, code):
    """Insert (or replace) the AD 2.10 layer in an EXISTING project, on top of
    the layer tree, leaving every other element as it is - unlike
    build_project(), which rewrites the whole file."""
    tree = ET.parse(qgs_path)
    root = tree.getroot()
    group, layers = root.find("layer-tree-group"), root.find("projectlayers")
    for el in list(group):
        if el.get("name") == AD210_LAYER_NAME:
            group.remove(el)
    for el in list(layers):
        if el.findtext("layername") == AD210_LAYER_NAME:
            layers.remove(el)
    layer_id = f"ad210_diff_{code}_" + uuid4().hex[:8]
    node = ET.Element("layer-tree-layer", providerKey="ogr", id=layer_id, name=AD210_LAYER_NAME,
                      checked="Qt::Checked", expanded="1")
    group.insert(0, node)
    layers.insert(0, _build_ad210_layer(layer_id, Path(ad210_geojson)))
    ET.indent(tree, space="  ")
    tree.write(qgs_path, encoding="UTF-8", xml_declaration=True)
    ET.parse(qgs_path)
    print(f"added layer {AD210_LAYER_NAME!r} to {qgs_path}")


def _build_esri_background_layer(layer_id, datasource=ESRI_XYZ_DATASOURCE,
                                 name="ESRI Satellite (ArcGIS/World_Imagery, background)"):
    maplayer = ET.Element("maplayer", type="raster", hasScaleBasedVisibilityFlag="0")
    ET.SubElement(maplayer, "id").text = layer_id
    ET.SubElement(maplayer, "datasource").text = datasource
    ET.SubElement(maplayer, "layername").text = name
    ET.SubElement(maplayer, "provider", encoding="UTF-8").text = "wms"
    srs = ET.SubElement(maplayer, "srs")
    srs.append(ET.fromstring(WEBMERCATOR_SRS_XML))
    pipe = ET.SubElement(maplayer, "pipe")
    ET.SubElement(pipe, "rasterrenderer", type="singlebandcolordata", band="1", opacity="1", alphaBand="-1")
    return maplayer


UTM34N_SRS_XML = """<spatialrefsys>
  <proj4>+proj=utm +zone=34 +datum=WGS84 +units=m +no_defs</proj4>
  <srid>32634</srid>
  <authid>EPSG:32634</authid>
  <description>WGS 84 / UTM zone 34N</description>
  <projectionacronym>utm</projectionacronym>
  <ellipsoidacronym>EPSG:7030</ellipsoidacronym>
  <geographicflag>false</geographicflag>
</spatialrefsys>"""


def _build_contour_layer(layer_id, geojson_path, layer_name):
    """CopDEM contours around the major discrepancies (the lines drawn on the
    report's zoomed maps), cyan, labelled with the height along the line."""
    maplayer = ET.Element("maplayer", type="vector", hasScaleBasedVisibilityFlag="1",
                          minScale="50000", maxScale="0", geometry="Line", labelsEnabled="1")
    ET.SubElement(maplayer, "id").text = layer_id
    ET.SubElement(maplayer, "datasource").text = f"./{geojson_path.relative_to(ROOT_DIR).as_posix()}"
    ET.SubElement(maplayer, "layername").text = layer_name
    ET.SubElement(maplayer, "provider", encoding="UTF-8").text = "ogr"
    ET.SubElement(maplayer, "srs").append(ET.fromstring(WGS84_SRS_XML))
    renderer = ET.SubElement(maplayer, "renderer-v2", type="singleSymbol", symbollevels="0",
                             enableorderby="0", forceraster="0")
    sym = ET.SubElement(ET.SubElement(renderer, "symbols"), "symbol", type="line", name="0",
                        alpha="1", clip_to_extent="1", force_rhr="0")
    lyr = ET.SubElement(sym, "layer", attrib={"class": "SimpleLine", "enabled": "1",
                                              "locked": "0", "pass": "0"})
    opts = ET.SubElement(lyr, "Option", type="Map")
    for k, v in {"line_color": "0,229,238,255", "line_width": "0.3", "line_width_unit": "MM",
                 "line_style": "solid", "capstyle": "round", "joinstyle": "round"}.items():
        ET.SubElement(opts, "Option", type="QString", name=k, value=v)
    labeling = ET.SubElement(maplayer, "labeling", type="simple")
    st = ET.SubElement(labeling, "settings")
    ts = ET.SubElement(st, "text-style", fieldName='to_string(round("elev"))', isExpression="1",
                       fontFamily="MS Shell Dlg 2", fontSize="7", fontSizeUnit="Point",
                       textColor="0,90,110,255", textOpacity="1", multilineHeight="1")
    ET.SubElement(ts, "text-buffer", bufferDraw="1", bufferSize="0.7", bufferSizeUnit="MM",
                  bufferColor="255,255,255,255", bufferOpacity="1", bufferNoFill="0")
    # placement 3 = curved along the line
    ET.SubElement(st, "placement", placement="3", placementFlags="10", repeatDistance="60",
                  repeatDistanceUnits="MM", overlapHandling="PreventOverlap", priority="2")
    # obstacle="0": the dense lines must not block the point labels (with the
    # default, the major-discrepancy labels were dropped - checked headless)
    ET.SubElement(st, "rendering", obstacle="0", drawLabels="1")
    return maplayer


def _major_labeling():
    """Major discrepancies: ID and value at every scale (few points), placed
    first and allowed to overlap other labels if they must."""
    lab = _build_label_settings(
        "\"id\" || char(10) || 'CopDEM − base: ' || round(\"error_single_m\", 1) || ' m'",
        font_size="9", with_shadow=True, quad_offset="2", offset_mm="-5")
    pl = lab.find("settings/placement")
    pl.set("priority", "10"); pl.set("overlapHandling", "AllowOverlapIfRequired")
    return lab


def build_project(country="Montenegro", code="mne", dem_vrt=DEM_VRT, dem_egm96_tif=DEM_EGM96_TIF,
                  undulation_tif=UNDULATION_TIF, obstacles_geojson=OBSTACLES_GEOJSON,
                  diff_geojson=DIFF_GEOJSON, output_qgs=OUTPUT_QGS, ad210_geojson=None,
                  all_geojson=None, major_geojson=None, contours_geojson=None, ref_vrts=None,
                  major_threshold_m=None):
    """Write the country's QGIS project (overwrites any edits made in QGIS).

    Layer tree, top to bottom (first = drawn last, on top):

      Major discrepancies (|CopDEM - base| > threshold)     [on]
        major discrepancies (large markers, ID + value always labelled)
        CopDEM contours at the major discrepancies (1:50 000 and closer)
      All obstacles (ENR 5.4 + AD 2.10)                       [on]
        CopDEM minus obstacle base                            [on]
        SRTM / GEM-15 DSM / GEM-15 DTM minus obstacle base    [off]
      Obstacles by source                                     [off]
        AD 2.10 aerodrome obstacles, ENR 5.4 obstacles, simple points
      Elevation models                                        [off]
        CopDEM (EGM2008), CopDEM to EGM96, EGM96/EGM2008 undulation,
        SRTM GL1, GEM-15 DSM, GEM-15 DTM (remote, 1:250 000 and closer)
      Basemaps                                                [on]
        ESRI Boundaries and Places, ESRI World Imagery

    Point labels of the obstacle layers show from 1:10 000 inwards. Same red
    (CopDEM lower) / blue (CopDEM higher) classes on every discrepancy layer.
    The optional inputs (all_geojson ... ref_vrts) are each left out if None."""
    import json
    import math

    uid = lambda k: f"{k}_{code}_" + uuid4().hex[:8]
    title = f"CopDem - {country} DEM Validation"
    qgis_root = ET.Element("qgis", projectname=title, version="3.34.0")
    ET.SubElement(qgis_root, "title").text = title
    ET.SubElement(qgis_root, "homePath", path="")

    # Project CRS = EPSG:3857, the ESRI basemap's native CRS. QGIS only
    # honours <projectCrs> with SpatialRefSys/ProjectionsEnabled = 1; without
    # it the project opens with no CRS and the layers are misaligned.
    ET.SubElement(qgis_root, "projectCrs").append(ET.fromstring(WEBMERCATOR_SRS_XML))
    props = ET.SubElement(qgis_root, "properties")
    ET.SubElement(ET.SubElement(props, "SpatialRefSys"), "ProjectionsEnabled", type="int").text = "1"

    # Open zoomed to all obstacles (+ margin), in EPSG:3857 metres.
    with open(all_geojson or obstacles_geojson, encoding="utf-8") as f:
        coords = [ft["geometry"]["coordinates"] for ft in json.load(f)["features"]]
    lons = [c[0] for c in coords]; lats = [c[1] for c in coords]
    margin = 0.15

    def _merc(lon, lat):
        r = 6378137.0
        return r * math.radians(lon), r * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))

    x0, y0 = _merc(min(lons) - margin, min(lats) - margin)
    x1, y1 = _merc(max(lons) + margin, max(lats) + margin)
    canvas = ET.SubElement(qgis_root, "mapcanvas", name="theMapCanvas", annotationsVisible="1")
    ET.SubElement(canvas, "units").text = "meters"
    ext = ET.SubElement(canvas, "extent")
    for tag, val in (("xmin", x0), ("ymin", y0), ("xmax", x1), ("ymax", y1)):
        ET.SubElement(ext, tag).text = f"{val:.3f}"
    ET.SubElement(canvas, "rotation").text = "0"
    ET.SubElement(canvas, "destinationsrs").append(ET.fromstring(WEBMERCATOR_SRS_XML))

    with __import__("rasterio").open(undulation_tif) as src:
        import numpy as np
        data = src.read(1, out_shape=(1, max(1, src.height // 10), max(1, src.width // 10)))
        u_vmin, u_vmax = float(np.nanmin(data)), float(np.nanmax(data))
    dem_range = _dem_range(dem_vrt)
    labels_10k = lambda attr, who: _build_label_settings(
        f"\"id\" || char(10) || '{who} − base: ' || round(\"{attr}\", 1) || ' m'",
        with_shadow=True, quad_offset="2", offset_mm="-4", visible_from_scale=10001)

    # (group name, checked, expanded, [(id, provider, checked, maplayer element)])
    groups = []
    if major_geojson is not None and Path(major_geojson).exists():
        name = "Major discrepancies" + (f" (|CopDEM − base| > {major_threshold_m:g} m)"
                                        if major_threshold_m else "")
        members = []
        i = uid("major")
        members.append((i, "ogr", True, _build_diff_layer(
            i, Path(major_geojson), name, shape="diamond", size="4.6",
            labeling=_major_labeling())))
        if contours_geojson is not None and Path(contours_geojson).exists():
            i = uid("major_contours")
            members.append((i, "ogr", True, _build_contour_layer(
                i, Path(contours_geojson), "CopDEM contours at the major discrepancies")))
        groups.append(("Major discrepancies", True, True, members))
    if all_geojson is not None and Path(all_geojson).exists():
        members = []
        for attr, who, layer_name, on in (
                ("error_single_m", "CopDEM", "CopDEM minus obstacle base", True),
                ("error_srtm_m", "SRTM", "SRTM GL1 minus obstacle base", False),
                ("error_gem_dsm_m", "GEM-15 DSM", "GEM-15 DSM minus obstacle base", False),
                ("error_gem_dtm_m", "GEM-15 DTM", "GEM-15 DTM minus obstacle base", False)):
            i = uid(attr)
            members.append((i, "ogr", on, _build_diff_layer(
                i, Path(all_geojson), layer_name, attr=attr, subject=who,
                labeling=labels_10k(attr, who))))
        groups.append(("All obstacles (ENR 5.4 + AD 2.10)", True, True, members))
    members = []
    if ad210_geojson is not None and Path(ad210_geojson).exists():
        i = uid("ad210_diff")
        members.append((i, "ogr", True, _build_ad210_layer(i, Path(ad210_geojson))))
    i = uid("obstacles_diff")
    members.append((i, "ogr", True, _build_diff_layer(
        i, Path(diff_geojson), "En-route obstacles (ENR 5.4), CopDEM minus base",
        labeling=labels_10k("error_single_m", "CopDEM"))))
    i = uid("obstacles_points")
    members.append((i, "ogr", False, _build_points_layer(i, Path(obstacles_geojson),
                                                         "Obstacles (simple points)")))
    groups.append(("Obstacles by source", False, False, members))
    members = []
    i = uid("dem_mosaic")
    members.append((i, "gdal", True, _build_dem_layer(i, Path(dem_vrt), "CopDEM, EGM2008",
                                                      vrange=dem_range)))
    i = uid("dem_egm96")
    members.append((i, "gdal", False, _build_dem_layer(i, Path(dem_egm96_tif),
                                                       "CopDEM, recalculated to EGM96",
                                                       vrange=dem_range)))
    i = uid("egm96_undulation")
    members.append((i, "gdal", False, _build_diverging_raster_layer(
        i, Path(undulation_tif), "EGM96 vs EGM2008 undulation correction (m)", u_vmin, u_vmax)))
    for key, layer_name, srs in (
            ("srtm", "SRTM GL1 v3 (heights on EGM96; remote, 1:250 000 and closer)", None),
            ("gem_dsm", "GEM-15 DSM (EGM2008; remote, 1:250 000 and closer)", UTM34N_SRS_XML),
            ("gem_dtm", "GEM-15 DTM (EGM2008; remote, 1:250 000 and closer)", UTM34N_SRS_XML)):
        if ref_vrts and Path(ref_vrts[key]).exists():
            i = uid(key)
            members.append((i, "gdal", False, _build_dem_layer(
                i, Path(ref_vrts[key]), layer_name, vrange=dem_range, srs_xml=srs,
                min_scale=250000)))
    groups.append(("Elevation models", False, False, members))
    members = []
    i = uid("esri_places")
    members.append((i, "wms", True, _build_esri_background_layer(
        i, ESRI_PLACES_XYZ_DATASOURCE, "ESRI Boundaries and Places (overlay)")))
    i = uid("esri_ortho")
    members.append((i, "wms", True, _build_esri_background_layer(i)))
    groups.append(("Basemaps", True, False, members))

    layer_tree = ET.SubElement(qgis_root, "layer-tree-group")
    ET.SubElement(layer_tree, "customproperties")
    project_layers = ET.SubElement(qgis_root, "projectlayers")
    q = lambda b: "Qt::Checked" if b else "Qt::Unchecked"
    for gname, gon, gexp, members in groups:
        g = ET.SubElement(layer_tree, "layer-tree-group", name=gname, checked=q(gon),
                          expanded="1" if gexp else "0")
        ET.SubElement(g, "customproperties")
        for layer_id, provider, on, el in members:
            ET.SubElement(g, "layer-tree-layer", providerKey=provider, id=layer_id,
                          name=el.findtext("layername"), checked=q(on), expanded="0")
            project_layers.append(el)

    tree = ET.ElementTree(qgis_root)
    ET.indent(tree, space="  ")
    tree.write(output_qgs, encoding="UTF-8", xml_declaration=True)
    print(f"wrote {output_qgs}")
    ET.parse(output_qgs)
    print("re-parsed OK (well-formed XML)")


if __name__ == "__main__":
    build_project()
