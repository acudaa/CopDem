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

Layers, foreground to background (same ordering logic as Austria — first
XML child = top of Layers panel = drawn last/foreground):
  1. DEM vs obstacle base - difference (graduated, diverging)
  2. Obstacles (simple points)
  3. EGM96 vs EGM2008 undulation correction (new for Montenegro - see
     build_egm96_undulation_raster.py / docs/montenegro.md)
  4. CopDEM recalculated to EGM96 (new for Montenegro, same source)
  5. Copernicus DEM GLO-30 mosaic (native EGM2008)
  6. VHR background — ESRI World Imagery (Esri/ArcGIS Online XYZ tiles).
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


def _build_dem_layer(layer_id, vrt_path, layer_name):
    vmin, vmax = _dem_range(vrt_path)
    maplayer = ET.Element("maplayer", type="raster", hasScaleBasedVisibilityFlag="0")
    ET.SubElement(maplayer, "id").text = layer_id
    ET.SubElement(maplayer, "datasource").text = f"./{vrt_path.relative_to(ROOT_DIR).as_posix()}"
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
                      labeling=None):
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
        (-1e6, -15, "< -15 m (CopDEM well below obstacle base)", "#b2182b"),
        (-15, -5, "-15 to -5 m", "#ef8a62"),
        (-5, 0, "-5 to 0 m", "#fddbc7"),
        (0, 5, "0 to 5 m", "#d1e5f0"),
        (5, 15, "5 to 15 m", "#67a9cf"),
        (15, 1e6, "> 15 m (CopDEM well above obstacle base)", "#2166ac"),
    ]
    renderer = ET.SubElement(maplayer, "renderer-v2", type="graduatedSymbol", attr="error_single_m",
                              graduatedMethod="GraduatedColor", symbollevels="0",
                              enableorderby="0", forceraster="0")
    ranges_el = ET.SubElement(renderer, "ranges")
    symbols_el = ET.SubElement(renderer, "symbols")
    for i, (lower, upper, label, color) in enumerate(ranges):
        symbol_name = str(i)
        ET.SubElement(ranges_el, "range", lower=str(lower), upper=str(upper),
                      symbol=symbol_name, label=label, render="true", uuid=_uuid())
        _make_marker_symbol(symbols_el, symbol_name, color, size="2.8", shape=shape)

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


def build_project(country="Montenegro", code="mne", dem_vrt=DEM_VRT, dem_egm96_tif=DEM_EGM96_TIF,
                  undulation_tif=UNDULATION_TIF, obstacles_geojson=OBSTACLES_GEOJSON,
                  diff_geojson=DIFF_GEOJSON, output_qgs=OUTPUT_QGS, ad210_geojson=None):
    """Defaults are Montenegro's. NOTE: copdem_montenegro.qgs is edited live
    in QGIS - running with defaults overwrites those edits. Serbia
    (run_serbia.py) passes its own paths/output. With ad210_geojson (and the
    file present) the AD 2.10 aerodrome-obstacle layer goes on top; to add it
    to an existing project without rewriting it, use add_ad210_layer()."""
    diff_id = f"obstacles_diff_{code}_" + uuid4().hex[:8]
    obstacles_id = f"obstacles_points_{code}_" + uuid4().hex[:8]
    undulation_id = f"egm96_undulation_{code}_" + uuid4().hex[:8]
    dem_egm96_id = f"dem_egm96_{code}_" + uuid4().hex[:8]
    dem_id = f"dem_mosaic_{code}_" + uuid4().hex[:8]
    ortho_id = f"esri_ortho_{code}_" + uuid4().hex[:8]
    places_id = f"esri_places_{code}_" + uuid4().hex[:8]

    title = f"CopDem - {country} DEM Validation"
    qgis_root = ET.Element("qgis", projectname=title, version="3.34.0")
    ET.SubElement(qgis_root, "title").text = title
    ET.SubElement(qgis_root, "homePath", path="")

    # Project CRS = EPSG:3857, the ESRI basemap's native CRS (as the user set
    # it in the live Austria/Montenegro projects). Vector/raster data stay in
    # EPSG:4326 and are reprojected on the fly.
    #
    # BUG FIXED HERE: QGIS only honours <projectCrs> when the project property
    # SpatialRefSys/ProjectionsEnabled = 1. Without it the project opens with
    # NO CRS, on-the-fly reprojection is off, and degree-based data and the
    # metre-based basemap are drawn in raw coordinates - i.e. "misaligned"
    # (verified by headless render with PyQGIS: project CRS came back empty).
    project_crs = ET.SubElement(qgis_root, "projectCrs")
    project_crs.append(ET.fromstring(WEBMERCATOR_SRS_XML))
    props = ET.SubElement(qgis_root, "properties")
    srs_props = ET.SubElement(props, "SpatialRefSys")
    ET.SubElement(srs_props, "ProjectionsEnabled", type="int").text = "1"

    # Open zoomed to the obstacles (+ margin), in EPSG:3857 metres.
    import json
    with open(obstacles_geojson, encoding="utf-8") as f:
        coords = [ft["geometry"]["coordinates"] for ft in json.load(f)["features"]]
    lons = [c[0] for c in coords]; lats = [c[1] for c in coords]
    margin = 0.15

    def _merc(lon, lat):
        import math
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
    dest = ET.SubElement(canvas, "destinationsrs")
    dest.append(ET.fromstring(WEBMERCATOR_SRS_XML))

    # Layer names follow the user's live renames in copdem_austria.qgs /
    # copdem_montenegro.qgs. The three full-country rasters are OPAQUE and
    # sit above the ESRI background, so they start unchecked (as the user
    # set them in both live projects) - otherwise the background orthophoto
    # is completely hidden on open.
    names = {
        diff_id: "CopDEM minus obstacle base",
        obstacles_id: "Obstacles (simple points)",
        undulation_id: "EGM96 vs EGM2008 undulation correction (m)",
        dem_egm96_id: "CopDEM, recalculated to EGM96",
        dem_id: "CopDEM, EGM2008",
        places_id: "ESRI Boundaries and Places (overlay)",
        ortho_id: "ESRI Satellite (ArcGIS/World_Imagery, background)",
    }
    layer_tree = ET.SubElement(qgis_root, "layer-tree-group")
    ad210_id = None
    if ad210_geojson is not None and Path(ad210_geojson).exists():
        ad210_id = f"ad210_diff_{code}_" + uuid4().hex[:8]
        ET.SubElement(layer_tree, "layer-tree-layer", providerKey="ogr", id=ad210_id,
                      name=AD210_LAYER_NAME, checked="Qt::Checked", expanded="1")
    for layer_id, provider, checked in [
        (diff_id, "ogr", True), (obstacles_id, "ogr", True),
        (undulation_id, "gdal", False), (dem_egm96_id, "gdal", False),
        (dem_id, "gdal", False), (places_id, "wms", True), (ortho_id, "wms", True),
    ]:
        ET.SubElement(layer_tree, "layer-tree-layer", providerKey=provider, id=layer_id,
                      name=names[layer_id],
                      checked="Qt::Checked" if checked else "Qt::Unchecked", expanded="1")

    with __import__("rasterio").open(undulation_tif) as src:
        import numpy as np
        data = src.read(1, out_shape=(1, max(1, src.height // 10), max(1, src.width // 10)))
        u_vmin, u_vmax = float(np.nanmin(data)), float(np.nanmax(data))

    project_layers = ET.SubElement(qgis_root, "projectlayers")
    if ad210_id:
        project_layers.append(_build_ad210_layer(ad210_id, Path(ad210_geojson)))
    project_layers.append(_build_diff_layer(diff_id, diff_geojson, names[diff_id]))
    project_layers.append(_build_points_layer(obstacles_id, obstacles_geojson, names[obstacles_id]))
    project_layers.append(_build_diverging_raster_layer(
        undulation_id, undulation_tif, names[undulation_id], u_vmin, u_vmax))
    project_layers.append(_build_dem_layer(dem_egm96_id, dem_egm96_tif, names[dem_egm96_id]))
    project_layers.append(_build_dem_layer(dem_id, dem_vrt, names[dem_id]))
    project_layers.append(_build_esri_background_layer(places_id, ESRI_PLACES_XYZ_DATASOURCE, names[places_id]))
    project_layers.append(_build_esri_background_layer(ortho_id))

    tree = ET.ElementTree(qgis_root)
    ET.indent(tree, space="  ")
    tree.write(output_qgs, encoding="UTF-8", xml_declaration=True)
    print(f"wrote {output_qgs}")

    ET.parse(output_qgs)
    print("re-parsed OK (well-formed XML)")


if __name__ == "__main__":
    build_project()
