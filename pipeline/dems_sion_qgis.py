#!/usr/bin/env python3
"""Write copdem_dems_sion.qgs: every elevation model of dems_sion.py stacked
over Sion airport, for flipping between them in QGIS.

    python pipeline/dems_sion.py qgis      (after `fetch`)

Layout (project CRS LV95, EPSG:2056; global DEMs stay in EPSG:4326 and are
reprojected on the fly):

  Areas                     outline of the 0.5 m LiDAR core and the wide area
  Elevation models          mutually exclusive: ticking one unticks the others
    <model>                 hillshade (multiply) over a shared elevation tint
  Background                SWISSIMAGE orthophoto, swisstopo national map
                            (WMTS as XYZ, geo.admin.ch, free, no key)

swissALTI3D is one VRT (swissalti3d.vrt): 0.5 m over the core on top of
the 2 m mosaic resampled to 0.5 m, with the 2 m mosaic as its overview.

The elevation tint uses one range (400-2600 m) for every model so colours
match between them. Hillshade: QGIS hillshade renderer, sun 315/45 deg. For
the EPSG:4326 layers QGIS computes slopes in degrees, so their Z factor is
1/(metres per degree) at Sion's latitude (geometric mean of the east and
north scale, 1.08e-5); the LiDAR layers use 1.
"""
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).parent))
from build_qgis_project import WGS84_SRS_XML, WEBMERCATOR_SRS_XML  # noqa: E402
from dems_sion import CORE, DATA, LV95_TO_WGS, ROOT, WIDE  # noqa: E402

OUTPUT = ROOT / "copdem_dems_sion.qgs"
AREAS = DATA / "areas.geojson"

LV95_SRS_XML = """<spatialrefsys>
  <wkt>PROJCRS["CH1903+ / LV95",BASEGEOGCRS["CH1903+",DATUM["CH1903+",ELLIPSOID["Bessel 1841",6377397.155,299.1528128,LENGTHUNIT["metre",1]]],PRIMEM["Greenwich",0,ANGLEUNIT["degree",0.0174532925199433]],ID["EPSG",4150]],CONVERSION["Swiss Oblique Mercator 1995",METHOD["Hotine Oblique Mercator (variant B)",ID["EPSG",9815]],PARAMETER["Latitude of projection centre",46.9524055555556,ANGLEUNIT["degree",0.0174532925199433],ID["EPSG",8811]],PARAMETER["Longitude of projection centre",7.43958333333333,ANGLEUNIT["degree",0.0174532925199433],ID["EPSG",8812]],PARAMETER["Azimuth at projection centre",90,ANGLEUNIT["degree",0.0174532925199433],ID["EPSG",8813]],PARAMETER["Angle from Rectified to Skew Grid",90,ANGLEUNIT["degree",0.0174532925199433],ID["EPSG",8814]],PARAMETER["Scale factor at projection centre",1,SCALEUNIT["unity",1],ID["EPSG",8815]],PARAMETER["Easting at projection centre",2600000,LENGTHUNIT["metre",1],ID["EPSG",8816]],PARAMETER["Northing at projection centre",1200000,LENGTHUNIT["metre",1],ID["EPSG",8817]]],CS[Cartesian,2],AXIS["easting (E)",east,ORDER[1],LENGTHUNIT["metre",1]],AXIS["northing (N)",north,ORDER[2],LENGTHUNIT["metre",1]],USAGE[SCOPE["Cadastre, engineering survey, topographic mapping (large and medium scale)."],AREA["Liechtenstein; Switzerland."],BBOX[45.82,5.96,47.81,10.49]],ID["EPSG",2056]]</wkt>
  <proj4>+proj=somerc +lat_0=46.9524055555556 +lon_0=7.43958333333333 +k_0=1 +x_0=2600000 +y_0=1200000 +ellps=bessel +towgs84=674.374,15.056,405.346,0,0,0,0 +units=m +no_defs</proj4>
  <srid>2056</srid>
  <authid>EPSG:2056</authid>
  <description>CH1903+ / LV95</description>
  <projectionacronym>somerc</projectionacronym>
  <ellipsoidacronym>EPSG:7004</ellipsoidacronym>
  <geographicflag>false</geographicflag>
</spatialrefsys>"""

# (folder-relative raster, layer name, CRS xml, hillshade z factor)
MODELS = [
    ("Copernicus DEM GLO-30 (DSM, 30 m, 2011-2015)", [("copdem30.tif", "Copernicus DEM GLO-30")], WGS84_SRS_XML, 1.08e-5),
    ("SRTM GL1 v3 (DSM, 30 m, Feb 2000)", [("srtm_gl1.tif", "SRTM GL1")], WGS84_SRS_XML, 1.08e-5),
    ("ALOS AW3D30 (DSM, 30 m, 2006-2011)", [("aw3d30.tif", "ALOS AW3D30")], WGS84_SRS_XML, 1.08e-5),
    ("swissALTI3D (LiDAR DTM, 0.5 m core / 2 m wide)",
     [("swissalti3d.vrt", "swissALTI3D 0.5 m / 2 m")], LV95_SRS_XML, 1.0),
    ("swissSURFACE3D Raster (LiDAR DSM, 0.5 m core)",
     [("swisssurface3d_05m.vrt", "swissSURFACE3D 0.5 m")], LV95_SRS_XML, 1.0),
]
TINT = [(400, "#a4be84"), (700, "#becd96"), (1000, "#d6cea0"), (1500, "#ceb48e"),
        (2000, "#baa088"), (2600, "#ded8d2")]

SWISSIMAGE = ("crs=EPSG:3857&format&type=xyz&url=https://wmts.geo.admin.ch/1.0.0/ch.swisstopo.swissimage/"
              "default/current/3857/%7Bz%7D/%7Bx%7D/%7By%7D.jpeg&zmax=20&zmin=0")
PIXELKARTE = ("crs=EPSG:3857&format&type=xyz&url=https://wmts.geo.admin.ch/1.0.0/ch.swisstopo.pixelkarte-farbe/"
              "default/current/3857/%7Bz%7D/%7Bx%7D/%7By%7D.jpeg&zmax=19&zmin=0")


def _id(prefix):
    return f"{prefix}_{uuid4().hex[:8]}"


def _layer(kind, layer_id, source, name, provider, srs_xml):
    ml = ET.Element("maplayer", type=kind, hasScaleBasedVisibilityFlag="0")
    ET.SubElement(ml, "id").text = layer_id
    ET.SubElement(ml, "datasource").text = source
    ET.SubElement(ml, "layername").text = name
    ET.SubElement(ml, "provider", encoding="UTF-8").text = provider
    ET.SubElement(ml, "srs").append(ET.fromstring(srs_xml))
    return ml


def _early_resampling(pipe):
    """Resample in the provider (QGIS "early resampling"), before the
    renderer: otherwise a hillshade of a zoomed-in 30 m raster is computed on
    nearest-neighbour blocks and comes out cross-hatched."""
    ET.SubElement(ET.SubElement(pipe, "provider"), "resampling", enabled="true",
                  zoomedInResamplingMethod="bilinear", zoomedOutResamplingMethod="bilinear",
                  maxOversampling="2")


def _hillshade(layer_id, path, name, srs_xml, zfactor):
    ml = _layer("raster", layer_id, path, name, "gdal", srs_xml)
    pipe = ET.SubElement(ml, "pipe")
    _early_resampling(pipe)
    ET.SubElement(pipe, "rasterrenderer", type="hillshade", band="1", opacity="0.8", alphaBand="-1",
                  nodataColor="", zfactor=str(zfactor), azimuth="315", angle="45", multidirection="0")
    ET.SubElement(pipe, "brightnesscontrast", brightness="0", contrast="0", gamma="1")
    ET.SubElement(pipe, "huesaturation", saturation="0", grayscaleMode="0")
    ET.SubElement(pipe, "rasterresampler", zoomedInResampler="bilinear", zoomedOutResampler="bilinear")
    ET.SubElement(pipe, "resamplingStage").text = "provider"
    ET.SubElement(ml, "blendMode").text = "6"  # multiply over the tint
    return ml


def _tint(layer_id, path, name, srs_xml):
    ml = _layer("raster", layer_id, path, name, "gdal", srs_xml)
    pipe = ET.SubElement(ml, "pipe")
    r = ET.SubElement(pipe, "rasterrenderer", type="singlebandpseudocolor", band="1", opacity="1",
                      alphaBand="-1", nodataColor="", classificationMin=str(TINT[0][0]),
                      classificationMax=str(TINT[-1][0]))
    shader = ET.SubElement(ET.SubElement(r, "rastershader"), "colorrampshader",
                           colorRampType="INTERPOLATED", clip="0", classificationMode="1",
                           minimumValue=str(TINT[0][0]), maximumValue=str(TINT[-1][0]))
    for v, c in TINT:
        ET.SubElement(shader, "item", value=str(v), label=f"{v} m", color=c, alpha="255")
    ET.SubElement(pipe, "brightnesscontrast", brightness="0", contrast="0", gamma="1")
    ET.SubElement(pipe, "huesaturation", saturation="0", grayscaleMode="0")
    ET.SubElement(pipe, "rasterresampler", zoomedInResampler="bilinear", zoomedOutResampler="bilinear")
    return ml


def _xyz(layer_id, url, name):
    ml = _layer("raster", layer_id, url, name, "wms", WEBMERCATOR_SRS_XML)
    pipe = ET.SubElement(ml, "pipe")
    ET.SubElement(pipe, "rasterrenderer", type="singlebandcolordata", band="1", opacity="1", alphaBand="-1")
    return ml


def _areas_layer(layer_id):
    ml = _layer("vector", layer_id, "./" + AREAS.relative_to(ROOT).as_posix(),
                "Areas: 0.5 m LiDAR core / wide area", "ogr", WGS84_SRS_XML)
    ml.set("geometry", "Polygon")
    ml.set("labelsEnabled", "0")
    rend = ET.SubElement(ml, "renderer-v2", type="singleSymbol", symbollevels="0",
                         enableorderby="0", forceraster="0")
    sym = ET.SubElement(ET.SubElement(rend, "symbols"), "symbol", type="fill", name="0",
                        alpha="1", clip_to_extent="1", force_rhr="0")
    sl = ET.SubElement(sym, "layer", attrib={"class": "SimpleLine", "enabled": "1",
                                             "locked": "0", "pass": "0"})
    opts = ET.SubElement(sl, "Option", type="Map")
    for k, v in {"line_color": "20,20,20,255", "line_style": "dash", "line_width": "0.5",
                 "line_width_unit": "MM", "capstyle": "square", "joinstyle": "bevel"}.items():
        ET.SubElement(opts, "Option", type="QString", name=k, value=v)
    return ml


def write_areas():
    feats = []
    for name, box in (("0.5 m LiDAR core", CORE), ("wide area", WIDE)):
        ring = []
        for x, y in ((box[0], box[1]), (box[2], box[1]), (box[2], box[3]), (box[0], box[3]), (box[0], box[1])):
            lon, lat = LV95_TO_WGS.transform(x, y)
            ring.append([round(lon, 6), round(lat, 6)])
        feats.append({"type": "Feature", "properties": {"name": name},
                      "geometry": {"type": "Polygon", "coordinates": [ring]}})
    fc = {"type": "FeatureCollection", "features": feats}
    AREAS.write_text(json.dumps(fc), encoding="utf-8")
    return fc


def build():
    write_areas()
    title = "CopDem - global DEMs vs Swiss LiDAR, Sion airport (LSGS)"
    root = ET.Element("qgis", projectname=title, version="3.34.0")
    ET.SubElement(root, "title").text = title
    ET.SubElement(root, "homePath", path="")
    ET.SubElement(root, "projectCrs").append(ET.fromstring(LV95_SRS_XML))
    props = ET.SubElement(root, "properties")
    ET.SubElement(ET.SubElement(props, "SpatialRefSys"), "ProjectionsEnabled", type="int").text = "1"

    canvas = ET.SubElement(root, "mapcanvas", name="theMapCanvas", annotationsVisible="1")
    ET.SubElement(canvas, "units").text = "meters"
    ext = ET.SubElement(canvas, "extent")
    for tag, val in zip(("xmin", "ymin", "xmax", "ymax"), (CORE[0] - 1500, CORE[1] - 1500, CORE[2] + 1500, CORE[3] + 1500)):
        ET.SubElement(ext, tag).text = str(val)
    ET.SubElement(canvas, "rotation").text = "0"
    ET.SubElement(canvas, "destinationsrs").append(ET.fromstring(LV95_SRS_XML))

    tree = ET.SubElement(root, "layer-tree-group")
    layers = ET.SubElement(root, "projectlayers")
    order = []

    areas_id = _id("areas")
    ET.SubElement(tree, "layer-tree-layer", providerKey="ogr", id=areas_id,
                  name="Areas: 0.5 m LiDAR core / wide area", checked="Qt::Checked", expanded="0")
    layers.append(_areas_layer(areas_id))
    order.append(areas_id)

    # Mutually exclusive: one model at a time (the last one, swissALTI3D,
    # starts ticked; tick another to switch).
    models = ET.SubElement(tree, "layer-tree-group", name="Elevation models (one at a time)",
                           checked="Qt::Checked", expanded="1", **{"mutually-exclusive": "1",
                                                                   "mutually-exclusive-child": "3"})
    for i, (group_name, files, srs_xml, zf) in enumerate(MODELS):
        g = ET.SubElement(models, "layer-tree-group", name=group_name, expanded="0",
                          checked="Qt::Checked" if i == 3 else "Qt::Unchecked")
        shades, tints = [], []
        for fname, lname in files:
            src = "./" + (DATA / fname).relative_to(ROOT).as_posix()
            hid, tid = _id("hillshade"), _id("tint")
            layers.append(_hillshade(hid, src, f"{lname} - hillshade", srs_xml, zf))
            layers.append(_tint(tid, src, f"{lname} - elevation", srs_xml))
            shades.append((hid, f"{lname} - hillshade"))
            tints.append((tid, f"{lname} - elevation"))
        for lid, name in shades + tints:
            ET.SubElement(g, "layer-tree-layer", providerKey="gdal", id=lid, name=name,
                          checked="Qt::Checked", expanded="0")
            order.append(lid)

    bg = ET.SubElement(tree, "layer-tree-group", name="Background (swisstopo)", checked="Qt::Checked",
                       expanded="1")
    for url, name, checked in ((PIXELKARTE, "swisstopo national map (colour)", False),
                               (SWISSIMAGE, "SWISSIMAGE orthophoto", True)):
        lid = _id("xyz")
        layers.append(_xyz(lid, url, name))
        ET.SubElement(bg, "layer-tree-layer", providerKey="wms", id=lid, name=name,
                      checked="Qt::Checked" if checked else "Qt::Unchecked", expanded="0")
        order.append(lid)

    lo = ET.SubElement(root, "layerorder")
    for lid in order:
        ET.SubElement(lo, "layer", id=lid)

    et = ET.ElementTree(root)
    ET.indent(et, space="  ")
    et.write(OUTPUT, encoding="UTF-8", xml_declaration=True)
    ET.parse(OUTPUT)
    print(f"wrote {OUTPUT.name}")


if __name__ == "__main__":
    build()
