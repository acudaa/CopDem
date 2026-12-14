"""Figures for reports/fpd_software/README.md (flight procedure design software survey).

Produces four PNGs in reports/fpd_software/:
  fig1_fpd_workflow.png        - procedure design tasks and the software features that serve them
  fig2_lowi_terrain_check.png  - illustrative terrain check of a schematic final-approach area
                                 over Copernicus DEM GLO-30 near Innsbruck (LOWI)
  fig3_task_coverage.png       - task coverage per product, from public documentation
  fig4_geodata_matrix.png      - geospatial data offered per product

Fig 2 needs the two CopDEM tiles that pipeline/dem_tiles.py downloads for Austria;
it reads them with tifffile so it runs without rasterio/GDAL.

Usage: python pipeline/plot_fpd_software_figures.py
"""
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import tifffile
from matplotlib.colors import ListedColormap, LightSource
from matplotlib.patches import FancyBboxPatch, Polygon
from scipy.ndimage import map_coordinates

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports" / "fpd_software"
TILES = [
    ROOT / "data/dem_tiles/dem_10.4625_46.8900_11.4250_47.4300.tif",
    ROOT / "data/dem_tiles/dem_11.4250_46.8900_12.3875_47.4300.tif",
]

INK = "#1f2933"
MUTED = "#6b7280"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "text.color": INK,
                     "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK})


# --------------------------------------------------------------------------- fig 1
def fig_workflow():
    stages = [
        ("1  Data collection\n& validation", "AIXM / ARINC import\nobstacle CSV, eTOD\nDEM / DTED import\ngeodesic calculator", "#dbeafe"),
        ("2  Conceptual design\n& nominal track", "2D/3D design view\nfix and leg construction\nPBN path terminators\nturn construction", "#dbeafe"),
        ("3  Protection\nareas", "area builders: VOR, NDB,\nILS, RNAV/RNP, RNP AR\nwind spirals, holding &\nreversal templates", "#e0e7ff"),
        ("4  Obstacle & terrain\nassessment", "dominant obstacle search\nMOC, OAS / VSS / OCS\nILS CRM, OCA/H\nPDG, MSA", "#fde68a"),
        ("5  Validation", "criteria checks\nARINC 424 coding checks\nflyability simulation\nflight validation", "#e0e7ff"),
        ("6  Charting &\npublication", "IAC / SID / STAR charts\nterrain & obstacle profiles\nAIXM 5.1, ARINC 424\nreport forms", "#dbeafe"),
        ("7  Maintenance &\nperiodic review", "obstacle-change\nre-assessment\nAIRAC updates\ndesign records & QA", "#dbeafe"),
    ]
    fig, ax = plt.subplots(figsize=(16, 5.0))
    ax.set_xlim(0, 16)
    ax.set_ylim(0, 5.2)
    ax.axis("off")
    w, gap = 2.05, 0.22
    for i, (title, feats, col) in enumerate(stages):
        x = 0.15 + i * (w + gap)
        ax.add_patch(FancyBboxPatch((x, 3.35), w, 1.15, boxstyle="round,pad=0.02,rounding_size=0.08",
                                    fc=col, ec=INK, lw=1.0))
        ax.text(x + w / 2, 3.92, title, ha="center", va="center", fontsize=9.6, fontweight="bold")
        ax.add_patch(FancyBboxPatch((x, 1.25), w, 1.65, boxstyle="round,pad=0.02,rounding_size=0.08",
                                    fc="white", ec=MUTED, lw=0.8, ls="--"))
        ax.text(x + w / 2, 2.07, feats, ha="center", va="center", fontsize=8.6, color=INK, linespacing=1.35)
        ax.annotate("", xy=(x + w / 2, 2.92), xytext=(x + w / 2, 3.33),
                    arrowprops=dict(arrowstyle="-|>", color=MUTED, lw=1))
        if i < len(stages) - 1:
            ax.annotate("", xy=(x + w + gap - 0.01, 3.92), xytext=(x + w + 0.01, 3.92),
                        arrowprops=dict(arrowstyle="-|>", color=INK, lw=1.3))
    ax.text(0.15, 4.85, "Flight procedure design tasks (top) and the software features that serve them (bottom)",
            fontsize=13, fontweight="bold")
    ax.text(0.15, 0.75, "Highlighted stage (4) is where terrain data (DEM/DTM) is used most heavily; "
            "obstacles come from separate obstacle datasets because a bare-earth DEM omits man-made objects.",
            fontsize=9, color=MUTED)
    ax.text(0.15, 0.4, "Process after ICAO Doc 9906 Vol. I (Flight Procedure Design Process) and Doc 8168 Vol. II (PANS-OPS).",
            fontsize=8.5, color=MUTED)
    fig.savefig(OUT / "fig1_fpd_workflow.png", dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)


# --------------------------------------------------------------------------- fig 2
def load_mosaic():
    arrs, west = [], None
    for f in TILES:
        t = tifffile.TiffFile(f)
        p = t.pages[0]
        sx, sy = p.tags["ModelPixelScaleTag"].value[:2]
        tie = p.tags["ModelTiepointTag"].value
        if west is None:
            west, north = tie[3], tie[4]
        arrs.append(p.asarray().astype("float32"))
    return np.hstack(arrs), west, north, sx, sy


def fig_lowi():
    dem, west, north, sx, sy = load_mosaic()
    lat0 = 47.26
    mx = 111_320 * np.cos(np.radians(lat0))  # metres per degree lon
    my = 110_950                              # metres per degree lat

    # Schematic: RWY 26 threshold of LOWI (approx.), final area extending outbound on 081 deg true
    thr_lon, thr_lat = 11.357, 47.2616
    brg = np.radians(81.0)
    u = np.array([np.sin(brg), np.cos(brg)])      # along-track (outbound, east-north)
    n = np.array([-u[1], u[0]])                     # across-track
    L, prim, sec = 15_000.0, 900.0, 1_850.0         # metres (illustrative widths)

    def to_lonlat(xy):
        return thr_lon + xy[..., 0] / mx, thr_lat + xy[..., 1] / my

    def sample(lon, lat):
        col = (lon - west) / sx - 0.5
        row = (north - lat) / sy - 0.5
        return map_coordinates(dem, [row, col], order=1, mode="nearest")

    s = np.arange(0, L + 1, 50.0)
    t = np.arange(-sec, sec + 1, 30.0)
    S, T = np.meshgrid(s, t, indexing="ij")
    xy = S[..., None] * u + T[..., None] * n
    lon, lat = to_lonlat(xy)
    z = sample(lon, lat)
    thr_elev = float(sample(np.array([thr_lon]), np.array([thr_lat]))[0])
    z_cl = z[:, np.argmin(np.abs(t))]
    z_prim = np.where(np.abs(T) <= prim, z, -np.inf).max(axis=1)
    # secondary area: obstacle clearance tapers linearly to zero at the outer edge
    taper = np.clip(1 - (np.abs(T) - prim) / (sec - prim), 0, 1)
    gp = thr_elev + 15 + s * np.tan(np.radians(3.0))
    moc = 75.0
    surf = gp - moc  # illustrative assessment surface: 3 deg path less a fixed margin
    in_sec = np.abs(T) > prim
    pen_p = z_prim > surf
    # secondary: the clearance required shrinks towards the outer edge
    pen_s = (in_sec & (z > gp[:, None] - moc * taper)).any(axis=1)

    fig = plt.figure(figsize=(14, 6.3))
    gs = fig.add_gridspec(1, 2, width_ratios=[1.05, 1], wspace=0.18)
    ax = fig.add_subplot(gs[0])
    lon_min, lon_max, lat_min, lat_max = 11.20, 11.70, 47.12, 47.40
    c0, c1 = int((lon_min - west) / sx), int((lon_max - west) / sx)
    r0, r1 = int((north - lat_max) / sy), int((north - lat_min) / sy)
    sub = dem[r0:r1, c0:c1]
    ls = LightSource(azdeg=315, altdeg=40)
    rgb = ls.shade(sub, cmap=plt.get_cmap("gist_earth"), vmin=400, vmax=3000, blend_mode="soft",
                   vert_exag=1.5, dx=sx * mx, dy=sy * my)
    ax.imshow(rgb, extent=[lon_min, lon_max, lat_min, lat_max], aspect=1 / np.cos(np.radians(lat0)))

    def poly(half):
        corners = np.array([0 * u - half * n, 0 * u + half * n, L * u + half * n, L * u - half * n])
        lo, la = to_lonlat(corners)
        return np.c_[lo, la]

    ax.add_patch(Polygon(poly(sec), closed=True, fc=(1, 1, 1, 0.12), ec="white", lw=1.2, ls="--"))
    ax.add_patch(Polygon(poly(prim), closed=True, fc=(1, 1, 1, 0.22), ec="white", lw=1.6))
    pl, pa = to_lonlat(np.array([0 * u, L * u]))
    ax.plot(pl, pa, color="white", lw=1, ls=":")
    pen_pts = np.where((np.abs(T) <= prim) & (z > surf[:, None]))
    plo, pla = lon[pen_pts], lat[pen_pts]
    ax.scatter(plo[::7], pla[::7], s=3, c="#dc2626", lw=0, label="terrain above surface (primary)")
    ax.plot(thr_lon, thr_lat, marker="^", color="#facc15", ms=9, mec=INK, label="LOWI RWY 26 threshold (approx.)")
    ax.set_xlim(lon_min, lon_max)
    ax.set_ylim(lat_min, lat_max)
    ax.set_xlabel("Longitude (°E)")
    ax.set_ylabel("Latitude (°N)")
    ax.legend(loc="lower left", fontsize=8.5, framealpha=0.9)
    ax.set_title("Copernicus DEM GLO-30 hillshade, Inn valley east of Innsbruck\n"
                 "schematic straight-in final area: primary (solid) and secondary (dashed)", fontsize=10.5)

    ax2 = fig.add_subplot(gs[1])
    km = s / 1000
    ax2.fill_between(km, 400, z_cl, color="#a3a3a3", alpha=0.6, label="terrain on centreline")
    ax2.plot(km, z_prim, color="#92400e", lw=1.4, label="highest terrain in primary area")
    ax2.plot(km, gp, color="#2563eb", lw=2, label="nominal 3° descent path")
    ax2.plot(km, surf, color="#2563eb", lw=1.2, ls="--", label=f"illustrative assessment surface (path − {moc:.0f} m)")
    ax2.scatter(km[pen_p], z_prim[pen_p], s=9, color="#dc2626", zorder=5, label="penetration → design must change")
    ax2.set_xlim(0, L / 1000)
    ax2.set_ylim(400, max(2400, float(z_prim.max()) + 100))
    ax2.set_xlabel("Distance from threshold along final (km)")
    ax2.set_ylabel("Elevation (m, EGM2008)")
    ax2.grid(alpha=0.3)
    ax2.legend(loc="upper left", fontsize=8.5, framealpha=0.95)
    ax2.set_title("Along-track profile: what an obstacle/terrain assessment tool computes", fontsize=10.5)
    fig.text(0.01, -0.02,
             "Illustration only: geometry, widths and the surface are simplified and do not represent a real or "
             "PANS-OPS-compliant procedure. In practice LOWI uses offset/RNP approaches precisely because of this terrain.",
             fontsize=8.5, color=MUTED)
    fig.savefig(OUT / "fig2_lowi_terrain_check.png", dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"threshold elev {thr_elev:.0f} m, primary penetrations {pen_p.sum()} of {len(s)} stations, "
          f"secondary {pen_s.sum()}")


# --------------------------------------------------------------------------- matrices
CMAP = ListedColormap(["#f3f4f6", "#fcd34d", "#059669"])
LABELS = {0: "–", 1: "◐", 2: "●"}


def matrix_fig(rows, cols, data, title, note, fname, row_groups=None, colw=1.05):
    data = np.array(data)
    fig, ax = plt.subplots(figsize=(1.9 + colw * len(cols), 0.95 + 0.42 * len(rows)))
    ax.imshow(data, cmap=CMAP, vmin=0, vmax=2, aspect="auto")
    for i in range(len(rows)):
        for j in range(len(cols)):
            v = data[i, j]
            ax.text(j, i, LABELS[v], ha="center", va="center", fontsize=12,
                    color="white" if v == 2 else INK)
    ax.set_xticks(range(len(cols)), cols, rotation=35, ha="left", rotation_mode="anchor")
    ax.set_yticks(range(len(rows)), rows)
    ax.tick_params(length=0)
    ax.set_xticks(np.arange(-0.5, len(cols)), minor=True)
    ax.set_yticks(np.arange(-0.5, len(rows)), minor=True)
    ax.grid(which="minor", color="white", lw=2)
    for sp in ax.spines.values():
        sp.set_visible(False)
    if row_groups:
        for r in row_groups:
            ax.axhline(r - 0.5, color=INK, lw=1.2)
    ax.xaxis.tick_top()
    ax.set_title(title, fontsize=12.5, fontweight="bold", loc="left", pad=95)
    fig.text(0.01, 0.0, note, fontsize=8.3, color=MUTED, va="top")
    fig.savefig(OUT / fname, dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def fig_task_coverage():
    rows = ["AIXM / ARINC 424 import", "Terrain (DEM) import", "Obstacle data import",
            "Conventional protection areas", "PBN / RNP AR areas", "Holding, reversal, MSA",
            "OAS / ILS CRM", "Obstacle assessment, OCA/H, PDG",
            "Airspace & separation analysis", "Validation / flyability sim.", "Noise / environmental screening",
            "Charting", "AIXM / ARINC 424 export", "Aerodrome OLS / eTOD surfaces"]
    # one column per product, values in the row order above
    products = {
        "FPDAM\n(IDS AirNav, IT)":            [2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 1, 2, 2, 2],
        "G\u00e9oTITAN\n(CGX AERO, FR)":      [2, 1, 1, 2, 1, 1, 0, 1, 2, 1, 0, 2, 2, 2],
        "PHX\n(ASAP, SK)":                    [0, 0, 0, 2, 2, 0, 0, 0, 2, 0, 0, 0, 0, 0],
        "Global Proc.\nDesigner (49N, CA)":   [0, 1, 1, 2, 1, 0, 0, 1, 0, 1, 0, 1, 2, 0],
        "PANADES\n(NTT Data, JP)":            [2, 1, 2, 2, 2, 0, 0, 2, 2, 1, 0, 1, 2, 0],
        "Final Approach\n(Air Nav. Data, CA)": [0, 2, 2, 2, 2, 0, 0, 1, 0, 0, 0, 0, 0, 0],
        "AirNavCAD\n(online, ES)":            [0, 1, 1, 1, 2, 1, 1, 2, 0, 0, 0, 0, 1, 2],
        "Geo-Design\n(GACS, EG)":             [0, 0, 0, 2, 1, 1, 0, 0, 0, 0, 0, 0, 0, 1],
        "PDToolKit\n(ASD, UK)":               [2, 2, 2, 2, 2, 2, 2, 2, 0, 1, 0, 2, 2, 2],
        "PANDA\n(RISK, AZ)":                  [0, 1, 1, 2, 0, 0, 0, 2, 0, 0, 0, 0, 0, 0],
        "TARGETS\n(FAA/MITRE, US)":           [1, 2, 2, 2, 2, 0, 0, 2, 2, 2, 2, 0, 0, 0],
        "ArcGIS Pro\nAviation":               [2, 2, 2, 0, 0, 0, 0, 0, 0, 0, 1, 2, 1, 2],
        "QGIS +\nFLYGHT7 plugins":            [2, 2, 2, 1, 1, 0, 1, 0, 0, 0, 1, 1, 0, 2],
    }
    cols = list(products)
    data = np.array(list(products.values())).T
    matrix_fig(rows, cols, data, "Task coverage by product (from public vendor documentation, Dec 2026)",
               "\u25cf documented   \u25d0 partial / via host platform / limited   \u2013 not described publicly (not necessarily absent).\n"
               "PHX, Global Procedure Designer, PANDA and Geo-Design publish little detail online, so their empty cells mostly "
               "reflect missing documentation.", "fig3_task_coverage.png", row_groups=[3, 8, 11], colw=0.95)


def fig_geodata():
    cols = ["DEM bundled /\nincluded", "DEM streaming or\none-click download", "DEM file import",
            "Population density\nlayers", "Land cover / land\nuse layers", "Imagery / basemap\nstreaming"]
    products = {
        "FPDAM (IDS AirNav)":                [0, 0, 2, 0, 0, 1],
        "G\u00e9oTITAN (CGX AERO)":           [0, 0, 1, 0, 0, 1],
        "PHX (ASAP)":                        [0, 0, 0, 0, 0, 0],
        "Global Procedure Designer (49North)": [0, 0, 1, 0, 0, 0],
        "PANADES (NTT Data)":                [0, 0, 1, 0, 0, 1],
        "Final Approach (Air Nav. Data)":    [2, 0, 0, 0, 0, 0],
        "AirNavCAD":                         [0, 0, 1, 0, 0, 0],
        "Geo-Design Pans-Ops (GACS)":        [0, 0, 0, 0, 0, 0],
        "PDToolKit (AutoCAD Map 3D)":        [0, 1, 2, 0, 0, 1],
        "PANDA (ArcGIS-based)":              [0, 1, 1, 0, 0, 1],
        "TARGETS (FAA/MITRE)":               [1, 0, 2, 0, 0, 1],
        "ArcGIS Pro + Living Atlas":         [2, 2, 2, 2, 2, 2],
        "QGIS + plugins":                    [0, 2, 2, 1, 1, 2],
        "Global Mapper (companion)":         [0, 2, 2, 0, 1, 2],
        "InfraWorks / Civil 3D (companion)": [0, 2, 2, 0, 0, 2],
    }
    matrix_fig(list(products), cols, list(products.values()), "Geospatial data offered with each product",
               "\u25cf documented   \u25d0 partial (host-platform capability, user-supplied files only, or limited formats)   \u2013 not described publicly.\n"
               "No dedicated procedure-design tool documents built-in access to Copernicus DEM, population or land cover; "
               "those come through GIS hosts (ArcGIS, QGIS) or external portals.", "fig4_geodata_matrix.png",
               row_groups=[11, 13], colw=1.35)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    fig_workflow()
    fig_lowi()
    fig_task_coverage()
    fig_geodata()
    print("figures written to", OUT)
