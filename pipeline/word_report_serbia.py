#!/usr/bin/env python3
"""Serbia Word report: CopDEM GLO-30 reading vs. AIP ENR 5.4 obstacle base.

Single-cell comparison only (no 5x5-window analysis). Structure:
  1  Copernicus DEM GLO-30 - main features
  2  Scope and input data (summary)
  3  Method
  4  Results (numbered figures)
  5  Critical analysis and conclusions
  Annex A  Input data and sources, incl. the CopDEM 1x1 deg tiles used and
           their producer-stated accuracy (assessed against ICESat lidar)
  Annex B  Processing steps

Figure numbers are real Word SEQ fields ("Figure {SEQ Figure}"), so Word can
build a list of figures / update numbering.

Inputs: data/obstacles/serbia/obstacles_dem_diff.csv,
data/copdem_tile_metadata/serbia_tiles.csv (copdem_tile_metadata.py).
"""
import csv
import math
import statistics as st
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

sys.path.insert(0, str(Path(__file__).parent))
import copdem_tile_metadata as tiles_mod
import export_word_reports as w

ROOT = Path(__file__).parent.parent
DIFF_CSV = ROOT / "data" / "obstacles" / "serbia" / "obstacles_dem_diff.csv"
TILES_CSV = ROOT / "data" / "copdem_tile_metadata" / "serbia_tiles.csv"
OUT_NAME = "CopDem_Serbia_Obstacle_Analysis.docx"
CHART_DIR = w.TMP_CHART_DIR
FIELD = "error_single_m"
PARAM = "CopDEM reading minus obstacle base"

COLOR_NEG, COLOR_POS = w.COLOR_NEG, w.COLOR_POS
INK, MUTED, GRID = "#0b0b0b", "#52514e", "#e1e0d9"

TYPE_DISPLAY = {"Bridge pilon": "Bridge pylon"}  # AIP spelling -> report spelling

# AIP location strings -> wind-farm label (AIP lists some turbines only by
# municipality; those are kept as separate groups, not merged by guesswork).
FARMS = [
    ("Čibuk 1", "Čibuk 1 (Mramorak)"),
    ("Košava", "Košava (Izbište)"),
    ("Kovačica – Kovačica", "Kovačica"),
    ("Pupin", "Pupin (Debeljača / Kovačica)"),
    ("Alibunar – vetropark", "Alibunar wind farm"),
    ("Alibunar", "Alibunar (no farm name in AIP)"),
    ("Kula", "Kula"),
    ("Zagajica", "Zagajica"),
]


# ---------------------------------------------------------------------------
# statistics
# ---------------------------------------------------------------------------

def _pct(sorted_vals, p):
    """Same nearest-rank convention as the HTML reports' compute_stats()."""
    n = len(sorted_vals)
    return sorted_vals[min(n - 1, max(0, round(p / 100 * (n - 1))))]


def stats(values):
    s = sorted(values)
    a = sorted(abs(v) for v in values)
    return {
        "n": len(values), "mean": st.mean(values), "median": st.median(values),
        "stdev": st.stdev(values) if len(values) > 1 else 0.0,
        "min": s[0], "max": s[-1],
        "le68": _pct(a, 68), "le90": _pct(a, 90),
    }


def farm_of(loc):
    for key, label in FARMS:
        if key in loc:
            return label
    return loc


def load():
    with open(DIFF_CSV, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["v"] = float(r[FIELD])
        r["type_disp"] = TYPE_DISPLAY.get(r["obstacle_type"], r["obstacle_type"])
    return rows


def group_stats(rows, key):
    groups = {}
    for r in rows:
        groups.setdefault(key(r), []).append(r["v"])
    out = [dict(stats(v), name=k) for k, v in groups.items()]
    out.sort(key=lambda s: -s["n"])
    return out


# ---------------------------------------------------------------------------
# docx helpers
# ---------------------------------------------------------------------------

def _add_seq_field(paragraph, seq_name, number):
    """Insert a Word SEQ field (shows `number` until fields are updated)."""
    run = paragraph.add_run()
    for tag, text in (("begin", None), (None, f" SEQ {seq_name} \\* ARABIC "), ("separate", None)):
        if tag:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), tag)
            run._r.append(el)
        else:
            instr = OxmlElement("w:instrText")
            instr.set(qn("xml:space"), "preserve")
            instr.text = text
            run._r.append(instr)
    num_run = paragraph.add_run(str(number))
    end_run = paragraph.add_run()
    el = OxmlElement("w:fldChar")
    el.set(qn("w:fldCharType"), "end")
    end_run._r.append(el)
    return num_run


class Captions:
    def __init__(self):
        self.n = {"Figure": 0, "Table": 0}

    def add(self, doc, kind, text):
        self.n[kind] += 1
        try:
            p = doc.add_paragraph(style="Caption")
        except KeyError:
            p = doc.add_paragraph()
        lead = p.add_run(f"{kind} ")
        lead.bold = True
        num = _add_seq_field(p, kind, self.n[kind])
        num.bold = True
        p.add_run(". ").bold = True
        p.add_run(text)
        for r in p.runs:
            r.font.size = Pt(9)
            r.font.color.rgb = RGBColor(0x40, 0x40, 0x40)
        return self.n[kind]

    def next(self, kind):
        return self.n[kind] + 1


def bullet(doc, text, bold_lead=None):
    p = doc.add_paragraph(style="List Bullet")
    if bold_lead:
        p.add_run(bold_lead).bold = True
    p.add_run(text)
    return p


def numbered(doc, text, bold_lead=None):
    p = doc.add_paragraph(style="List Number")
    if bold_lead:
        p.add_run(bold_lead).bold = True
    p.add_run(text)
    return p


def tile_short(t):
    """'Copernicus_DSM_10_N45_00_E020_00' -> 'N45E020'."""
    n = t["tile"].replace("Copernicus_DSM_10_", "")
    return n[0:3] + n[7:11]


f1 = lambda v: f"{v:+.2f}" if v else "0.00"  # signed, 2 dp
f2 = lambda v: f"{v:.2f}"


# ---------------------------------------------------------------------------
# charts
# ---------------------------------------------------------------------------

def _style(ax):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color("#c3c2b7")
    ax.tick_params(colors=MUTED, labelsize=8.5)
    ax.set_axisbelow(True)


def chart_map(rows, tiles, path):
    fig, ax = plt.subplots(figsize=(6.4, 5.2), dpi=170)
    _style(ax)
    for t in tiles:
        name = t["tile"].replace("Copernicus_DSM_10_", "")
        lat0 = int(name[1:3]); lon0 = int(name[8:11])
        ax.add_patch(plt.Rectangle((lon0, lat0), 1, 1, fill=False, ec="#9a998f", lw=0.8, ls="--", zorder=1))
        ax.text(lon0 + 0.03, lat0 + 0.95, f"N{lat0}E{lon0:03d}\nLE90 {float(t['le90_m']):.2f} m",
                fontsize=6.5, color=MUTED, va="top", zorder=2)
    lim = 3.0
    xs = [float(r["lon"]) for r in rows]; ys = [float(r["lat"]) for r in rows]
    cs = [max(-lim, min(lim, r["v"])) for r in rows]
    sc = ax.scatter(xs, ys, c=cs, cmap="RdBu_r", vmin=-lim, vmax=lim, s=16, ec="#333", lw=0.3, zorder=3)
    for r in rows:
        if abs(r["v"]) > 10:
            ax.annotate(f"{r['id']}: {r['v']:+.1f} m",
                        (float(r["lon"]), float(r["lat"])), xytext=(-16, 12), textcoords="offset points", ha="right",
                        fontsize=7, color=INK, zorder=6,
                        bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="#999", lw=0.5),
                        arrowprops=dict(arrowstyle="-", color="#666", lw=0.6))
    lats = [int(t["tile"][19:21]) for t in tiles]; lons = [int(t["tile"][26:29]) for t in tiles]
    ax.set_xlim(min(lons) - 0.05, max(lons) + 1.05); ax.set_ylim(min(lats) - 0.05, max(lats) + 1.05)
    ax.set_aspect(1 / math.cos(math.radians(44.8)))
    ax.set_xlabel("Longitude (°E)", fontsize=8.5, color=MUTED)
    ax.set_ylabel("Latitude (°N)", fontsize=8.5, color=MUTED)
    cb = fig.colorbar(sc, ax=ax, shrink=0.7, pad=0.02, extend="both")
    cb.set_label(f"{PARAM} (m), colour clipped at ±{lim:.0f} m", fontsize=8, color=MUTED)
    cb.ax.tick_params(labelsize=7.5, colors=MUTED)
    fig.tight_layout(); fig.savefig(path); plt.close(fig)


def chart_hist(rows, path):
    vals = [r["v"] for r in rows]
    lo, hi = math.floor(min(vals)), math.ceil(max(vals))
    edges = list(range(lo, hi + 1))
    fig, ax = plt.subplots(figsize=(6.4, 2.8), dpi=170)
    _style(ax)
    ax.grid(axis="y", color=GRID, lw=0.8)
    counts, _, patches = ax.hist(vals, bins=edges, ec="white", lw=0.6, zorder=3)
    for p, left in zip(patches, edges[:-1]):
        p.set_facecolor(COLOR_NEG if left + 0.5 < 0 else COLOR_POS)
    ax.axvline(0, color="#888", lw=0.9, zorder=4)
    ax.set_xlabel(f"{PARAM} (m), 1 m bins", fontsize=8.5, color=MUTED)
    ax.set_ylabel("obstacles", fontsize=8.5, color=MUTED)
    ax.set_xlim(lo, hi)
    fig.tight_layout(); fig.savefig(path); plt.close(fig)


def chart_ranges(groups, path, title_key="name"):
    """Mean bar + ±LE90 range bar + min/max markers + n per row."""
    n = len(groups)
    fig, ax = plt.subplots(figsize=(6.4, 0.55 * n + 1.1), dpi=170)
    _style(ax)
    ax.grid(axis="x", color=GRID, lw=0.8)
    ys = list(range(n))[::-1]
    for y, g in zip(ys, groups):
        ax.barh(y, g["mean"], height=0.5, color=COLOR_NEG if g["mean"] < 0 else COLOR_POS, zorder=3)
        ax.plot([-g["le90"], g["le90"]], [y + 0.36, y + 0.36], color=INK, lw=1.4, zorder=4,
                solid_capstyle="butt")
        for xe in (-g["le90"], g["le90"]):
            ax.plot([xe, xe], [y + 0.29, y + 0.43], color=INK, lw=1.4, zorder=4)
        ax.scatter([g["min"]], [y], marker="<", s=26, color=INK, zorder=5)
        ax.scatter([g["max"]], [y], marker=">", s=26, color=INK, zorder=5)
    ax.axvline(0, color="#888", lw=0.9, zorder=2)
    ax.set_yticks(ys)
    ax.set_yticklabels([f"{g[title_key]} (n={g['n']})" for g in groups], fontsize=8.5, color=INK)
    ax.set_xlabel(f"{PARAM} (m)", fontsize=8.5, color=MUTED)
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    handles = [Patch(color=COLOR_NEG, label="mean (bar)"),
               Line2D([0], [0], color=INK, lw=1.4, label="±LE90 range"),
               Line2D([0], [0], marker="<", ls="", color=INK, label="min"),
               Line2D([0], [0], marker=">", ls="", color=INK, label="max")]
    ax.legend(handles=handles, fontsize=7.5, ncol=4, frameon=False,
              loc="upper center", bbox_to_anchor=(0.5, -0.18 if n > 4 else -0.3))
    fig.tight_layout(); fig.savefig(path); plt.close(fig)


# ---------------------------------------------------------------------------
# report
# ---------------------------------------------------------------------------

def build(output_dir=None):
    rows = load()
    tiles = tiles_mod.load(TILES_CSV)
    allst = stats([r["v"] for r in rows])
    wt = [r for r in rows if r["obstacle_type"] == "Wind turbine"]
    wtst = stats([r["v"] for r in wt])
    other = [r for r in rows if r["obstacle_type"] != "Wind turbine"]
    surv = stats([r["v"] for r in rows if r["survey_report_available"] == "True"])
    nosurv_rows = [r for r in rows if r["survey_report_available"] == "False"]
    nosurv = stats([r["v"] for r in nosurv_rows])
    types = group_stats(rows, lambda r: r["type_disp"])
    farms = group_stats(wt, lambda r: farm_of(r["location"]))
    ovcar = next(r for r in rows if r["id"] == "LY_OBST_0017")
    bridge = next(r for r in rows if r["id"] == "LY_OBST_0002")
    no_ovcar = stats([r["v"] for r in rows if r["id"] != "LY_OBST_0017"])
    t_main = [t for t in tiles if int(t["n_obstacles"]) >= 50]
    tile_le90 = [float(t["le90_m"]) for t in tiles]
    acq_start = min(t["acq_start"] for t in tiles); acq_stop = max(t["acq_stop"] for t in tiles)
    n_res1 = sum(1 for r in rows if r["coord_resolution_arcsec"] == "1.0")
    chimney = next(g for g in types if g["name"] == "Chimney")

    CHART_DIR.mkdir(parents=True, exist_ok=True)
    p_map, p_hist = CHART_DIR / "srb_map.png", CHART_DIR / "srb_hist.png"
    p_types, p_farms = CHART_DIR / "srb_types.png", CHART_DIR / "srb_farms.png"
    chart_map(rows, tiles, p_map)
    chart_hist(rows, p_hist)
    chart_ranges(types, p_types)
    chart_ranges(farms, p_farms)

    doc = Document()
    cap = Captions()
    w.add_title(doc, "Copernicus DEM GLO-30 vs. AIP Obstacle Base Elevations — Serbia")
    w.add_intro(doc,
        f"Comparison of the Copernicus DEM GLO-30 elevation reading with the published base "
        f"elevation of {allst['n']} obstacles from Serbia's AIP ENR 5.4. Discrepancy = "
        f"{PARAM}, in metres, on EGM2008.")

    # 1 ---------------------------------------------------------------------
    doc.add_heading("1. Copernicus DEM GLO-30 — main features", level=1)
    for lead, text in [
        ("Type: ", "Digital Surface Model (DSM) — it represents the top of whatever covers the ground "
                   "(buildings, structures, vegetation canopy), not bare earth."),
        ("Source data: ", "TanDEM-X mission (DLR / Airbus), X-band single-pass SAR interferometry. "
                          f"For the tiles used here the radar acquisitions date from {acq_start[:4]} to "
                          f"{acq_stop[:4]}; anything built later is not in the DEM."),
        ("Resolution: ", "1 arc-second grid spacing (≈ 31 m N–S, ≈ 22 m E–W at 45°N)."),
        ("Reference systems: ", "horizontal WGS 84; vertical EGM2008 geoid (orthometric heights)."),
        ("Accuracy specification: ", "absolute vertical accuracy < 4 m (LE90) globally; the producer "
                                     "additionally publishes a per-tile LE90/LE68 assessed against ICESat "
                                     "spaceborne-lidar points (see Annex A)."),
        ("Editing: ", "water bodies flattened, spikes/voids filled; no removal of buildings or trees."),
        ("Distribution: ", "1° × 1° tiles with auxiliary quality layers (height error, edit, fill, water "
                           "body and accuracy masks); free and open licence via the Copernicus Data Space "
                           "Ecosystem and the Copernicus DEM AWS open-data bucket."),
    ]:
        bullet(doc, text, lead)

    # 2 ---------------------------------------------------------------------
    doc.add_heading("2. Scope", level=1)
    doc.add_paragraph(
        "Obstacles come from AIP ENR 5.4 “Air Navigation Obstacles”, section “a) Srbija” of the VFR "
        "AIP Serbia/Montenegro (SMATSA, AIRAC AMDT 3/26). By its own stated scope it lists only "
        "permanent obstacles in Area 1 that are ≥ 328 ft (100 m) above ground — not a full national "
        f"obstacle inventory. {len(wt)} of the {allst['n']} obstacles are wind turbines in the flat "
        "Vojvodina/Banat lowlands; no obstacles are listed south of ≈ 43.6°N. Input datasets are "
        "listed in Annex A.")

    # 3 ---------------------------------------------------------------------
    doc.add_heading("3. Method", level=1)
    doc.add_paragraph(
        f"discrepancy = CopDEM reading − obstacle base elevation (both in metres on EGM2008).")
    p = doc.add_paragraph(); p.add_run("Positive").bold = True
    p.add_run(" → CopDEM reads higher than the obstacle base; ")
    p.add_run("negative").bold = True
    p.add_run(" → CopDEM reads lower than the obstacle base.")
    for lead, text in [
        ("Obstacle base: ", "the AIP publishes the obstacle top elevation (ELEV) and its height above "
                            "ground (HGT), both in whole feet; base = ELEV − HGT."),
        ("Vertical datum: ", "the AIP values are referenced to EGM96 (SMATSA AIP GEN 2.1) and are "
                             "converted to EGM2008, CopDEM's native datum, per obstacle (correction "
                             "−1.13 to +0.27 m)."),
        ("CopDEM reading: ", "the DEM value at the obstacle's published coordinates, bilinearly "
                             "interpolated from the four surrounding DEM cells."),
        ("LE90 / LE68: ", "90th / 68th percentile of the absolute discrepancy |CopDEM − base| — the "
                          "same metric the producer uses for the CopDEM accuracy specification."),
    ]:
        bullet(doc, text, lead)
    doc.add_paragraph("All processing steps are listed in Annex B.")

    # 4 ---------------------------------------------------------------------
    doc.add_heading("4. Results", level=1)
    hdr = ["", "n", "mean", "median", "stdev", "LE68", "LE90", "min", "max"]
    def row(label, s):
        return [label, str(s["n"]), f1(s["mean"]), f1(s["median"]), f2(s["stdev"]),
                f2(s["le68"]), f2(s["le90"]), f1(s["min"]), f1(s["max"])]
    w.add_table(doc, hdr, [
        row("All obstacles", allst),
        row("Wind turbines", wtst),
        row("Other obstacle types", stats([r["v"] for r in other])),
        row("All, excl. LY_OBST_0017", no_ovcar),
    ], col_widths_cm=[4.2, 1.1, 1.4, 1.4, 1.3, 1.3, 1.3, 1.4, 1.4])
    cap.add(doc, "Table", f"Summary statistics of {PARAM} (m).")

    fig_map = cap.next("Figure")
    doc.add_paragraph(
        f"Figure {fig_map} shows where the obstacles are, the CopDEM 1° tiles they fall in and each "
        f"tile's producer-stated LE90. Figure {fig_map + 1} is the distribution of the discrepancy in "
        f"1 m bins.")
    w.add_image(doc, p_map)
    cap.add(doc, "Figure", f"Obstacle locations coloured by {PARAM} (colour clipped at ±3 m; "
                           "|discrepancy| > 10 m labelled), with CopDEM 1° tiles and their LE90.")
    w.add_image(doc, p_hist)
    cap.add(doc, "Figure", f"Distribution of {PARAM} (single-cell), all {allst['n']} obstacles, "
                           "1 m bins.")

    fig_types = cap.next("Figure")
    doc.add_paragraph(f"By obstacle type (Table {cap.next('Table')}, Figure {fig_types}):")
    w.add_table(doc, ["Obstacle type", "n", "mean", "median", "stdev", "LE90", "min", "max"],
                [[g["name"], str(g["n"]), f1(g["mean"]), f1(g["median"]), f2(g["stdev"]),
                  f2(g["le90"]), f1(g["min"]), f1(g["max"])] for g in types],
                col_widths_cm=[3.4, 1.1, 1.4, 1.4, 1.3, 1.3, 1.4, 1.4])
    cap.add(doc, "Table", f"{PARAM} (m) by obstacle type.")
    w.add_image(doc, p_types)
    cap.add(doc, "Figure", f"Mean {PARAM} per obstacle type (bar), ±LE90 range (black bar), and "
                           "minimum / maximum (left / right triangle markers). n per type in the label. LE90 is a percentile of "
                           "absolute values, so the range bar is symmetric about zero; for types with "
                           "n ≤ 2 it equals the largest |discrepancy|.")

    fig_farms = cap.next("Figure")
    doc.add_paragraph(f"Wind turbines by wind farm (Figure {fig_farms}):")
    w.add_image(doc, p_farms)
    cap.add(doc, "Figure", f"Mean {PARAM} per wind farm (bar), ±LE90 range, min / max. Farm groups "
                           "as named in the AIP location field.")

    # 5 ---------------------------------------------------------------------
    doc.add_heading("5. Critical analysis", level=1)
    farm_lo = [g for g in farms if g["mean"] < -1.0]
    farm_hi = [g for g in farms if abs(g["mean"]) < 0.3 and g["n"] >= 5]
    paras = [
        ("The reference is nominally less accurate than the DEM. ",
         "ENR 5.4 lists Area 1 obstacles. The ICAO numerical requirement for Area 1 obstacle data is "
         "30 m vertical and 50 m horizontal accuracy (90 % confidence) — roughly an order of magnitude "
         "looser than CopDEM's own < 4 m LE90 specification. Formally, this comparison therefore tests "
         "the consistency of the two datasets; it cannot validate CopDEM to its specification. In "
         "practice the surveyed obstacles agree far better than the Area 1 requirement (LE90 "
         f"{surv['le90']:.2f} m), which shows the published wind-turbine data are much better than the "
         "minimum the AIP has to meet."),
        ("Over flat terrain CopDEM performs at its producer-stated accuracy. ",
         f"For the {wtst['n']} wind turbines LE90 is {wtst['le90']:.2f} m and LE68 {wtst['le68']:.2f} m. "
         "The producer's ICESat-based LE90 for the two tiles holding most of them is "
         + ", ".join(f"{float(t['le90_m']):.2f} m ({tile_short(t)})" for t in t_main)
         + f" (range over all {len(tiles)} tiles {min(tile_le90):.2f}–{max(tile_le90):.2f} m). The two "
         "independent references give the same picture: CopDEM is accurate to ≈ 2 m (LE90) over open, "
         "flat land."),
        ("The −0.9 m wind-turbine bias is mostly farm-specific, not a DEM property. ",
         "Mean discrepancies cluster by wind farm: "
         + ", ".join(f"{g['name']} {g['mean']:+.2f} m" for g in farm_lo)
         + " versus "
         + ", ".join(f"{g['name']} {g['mean']:+.2f} m" for g in farm_hi)
         + f", while the spread within a farm is small (stdev {min(g['stdev'] for g in farms if g['n'] >= 5):.2f}–"
         f"{max(g['stdev'] for g in farms if g['n'] >= 5):.2f} m). A DEM error would not switch on and "
         "off at farm boundaries in uniform terrain; farm-level offsets in the reference data (different "
         "surveys, a base defined at foundation or platform level, design rather than as-built heights — "
         "turbines within a farm share one published HGT) are the more likely explanation."),
        ("Time gap between DEM and obstacles. ",
         f"The TanDEM-X acquisitions behind these tiles date from {acq_start[:4]}–{acq_stop[:4]}. The "
         "Vojvodina wind farms in this sample were, to our knowledge, built from the mid-2010s onwards "
         "(not verified against construction records in this study), so CopDEM shows the sites before "
         "construction. Foundations, crane pads and access-road earthworks change the local ground "
         "level by decimetres to about a metre, of the same order as the farm-level offsets above. "
         "The turbines themselves are not in the DEM, which is also why single-cell readings at turbine "
         "sites do not show a structure signal."),
        ("CopDEM is a surface model: structures that existed at acquisition time push readings up. ",
         f"Chimneys (n={chimney['n']}) read {chimney['mean']:+.2f} m on average. The Ada Bridge pylon "
         f"in Belgrade (LY_OBST_0002) reads {bridge['v']:+.1f} m: its base is at river level "
         f"({float(bridge['elev_base_egm2008_m']):.0f} m) and the 30 m cell is dominated by the "
         "bridge deck. These are correct DSM readings, not DEM errors — CopDEM should not be "
         "used as a bare-ground base elevation at built-up or industrial sites without care."),
        ("Reference data quality varies, and the AIP flags it. ",
         f"{nosurv['n']} obstacles are marked “survey report not available”. Their discrepancies are much "
         f"larger (mean {nosurv['mean']:+.2f} m, LE90 {nosurv['le90']:.2f} m) than for surveyed "
         f"obstacles (mean {surv['mean']:+.2f} m, LE90 {surv['le90']:.2f} m). The largest outlier, the "
         f"Ovčar vrh antenna (LY_OBST_0017, {ovcar['v']:+.1f} m), is one of them: the published "
         f"ELEV/HGT put its base at {float(ovcar['elev_base_egm2008_m']):.0f} m, while CopDEM reads "
         f"{float(ovcar['dem_single_egm2008_m']):.0f} m at a hill-top site; its coordinates are given only "
         "to whole arc-seconds. The AIP entry is the more likely source of the discrepancy. Without it, "
         f"the all-obstacle mean is {no_ovcar['mean']:+.2f} m and LE90 {no_ovcar['le90']:.2f} m."),
        ("Precision limits of the reference. ",
         f"{n_res1} of {allst['n']} obstacles have coordinates published to 1 arc-second (≈ 31 × 22 m, "
         "about one DEM cell), and ELEV and HGT are rounded to whole feet, so the derived base carries up "
         "to ≈ ±0.3 m of rounding alone. Both are negligible on flat land but significant on slopes, "
         "where a one-cell shift can change the CopDEM reading by metres."),
        ("Representativeness. ",
         f"The sample is {100 * wtst['n'] / allst['n']:.0f} % wind turbines in flat agricultural "
         "lowland. It says little about CopDEM in Serbia's hills, mountains, forests or towns, and "
         "every non-turbine type has n ≤ 11, too few for stable statistics. A country-wide assessment "
         "would need an independent reference with broad terrain coverage (e.g. national LiDAR, GNSS "
         "control points or ICESat-2 ground tracks)."),
    ]
    for lead, text in paras:
        p = doc.add_paragraph()
        p.add_run(lead).bold = True
        p.add_run(text)

    doc.add_heading("Conclusions", level=2)
    for text in [
        f"Over flat, open terrain, CopDEM GLO-30 agrees with surveyed AIP obstacle base elevations to "
        f"LE90 ≈ {wtst['le90']:.1f} m, matching the producer's ICESat-based tile accuracy "
        f"({min(tile_le90):.1f}–{max(tile_le90):.1f} m LE90) and well inside the 4 m specification.",
        "The residual wind-turbine bias (≈ −0.9 m) is dominated by farm-level offsets in the reference "
        "data and by post-acquisition construction, not by a systematic CopDEM error.",
        "At structures that existed during the TanDEM-X acquisitions (chimneys, bridges), CopDEM reads the "
        "structure, as a DSM should; it is not a substitute for a surveyed base elevation there.",
        "AIP obstacles without a survey report should be treated as low-confidence references; the one "
        "large outlier is most likely an error in the AIP entry.",
        "The result cannot be extrapolated to Serbia as a whole: the reference covers almost only "
        "lowland wind farms.",
    ]:
        bullet(doc, text)

    # Annex A ---------------------------------------------------------------
    doc.add_page_break()
    doc.add_heading("Annex A. Input data and sources", level=1)
    w.add_table(doc, ["Dataset", "Provider / version", "Access", "Use"], [
        ["Copernicus DEM GLO-30 (DGED)", "ESA / Copernicus; Airbus DS from TanDEM-X (DLR)",
         "CDSE Sentinel Hub Process API, demInstance COPERNICUS_30, native EGM2008 heights (egm=false), "
         "35 request chunks over 18.80–23.05°E, 41.85–46.20°N", "DEM reading at each obstacle"],
        ["CopDEM tile metadata and Accuracy Mask (ACM)", "Same tiles, official delivery package",
         "Copernicus DEM AWS open-data bucket (copernicus-dem-30m): <tile>.xml and AUXFILES/<tile>_ACM.kml",
         "Per-tile accuracy, acquisition period (tiles table below)"],
        ["VFR AIP Serbia/Montenegro ENR 5.4", "SMATSA llc, AIRAC AMDT 3/26 (16 APR 2026)",
         "Eurocontrol EAD Basic (registered access); PDF VFR_LY_ENR_5_4_en_2026-04-16.pdf",
         "Obstacle position, ELEV, HGT, type, survey-report flag"],
        ["VFR AIP Serbia/Montenegro GEN 2.1 §4.2", "SMATSA llc",
         "EAD Basic", "Vertical reference of AIP data (EGM96)"],
        ["EGM96 and EGM2008 geoid grids", "NGA, via PROJ data (pyproj)", "PROJ network grids",
         "EGM96 → EGM2008 conversion of obstacle elevations"],
    ], col_widths_cm=[3.6, 3.6, 5.6, 3.6])
    cap.add(doc, "Table", "Input datasets.")

    doc.add_paragraph(
        f"CopDEM tiles used. The DEM was retrieved as a seamless mosaic; the table lists the {len(tiles)} "
        "official 1° × 1° tiles that contain at least one obstacle, i.e. the tiles from which every DEM "
        "reading in this report originates. Accuracy figures are the producer's own per-tile values from "
        "the tile metadata (productQuality) and Accuracy Mask; their reference is ICESat — NASA's Ice, "
        "Cloud and land Elevation Satellite (GLAS spaceborne lidar) — with the number of valid ICESat "
        "points in the tile given in the table.")
    w.add_table(doc,
        ["Tile", "n", "LE90 (m)", "LE68 (m)", "Ref.", "ICESat points", "Assessed",
         "TDX acq.", "TanDEM-X acquisition period", "Quality"],
        [[tile_short(t), t["n_obstacles"],
          f"{float(t['le90_m']):.2f}", f"{float(t['le68_m']):.2f}", "ICESat lidar",
          f"{int(t['icesat_points']):,}", t["date_of_analysis"], t["n_tdx_acquisitions"],
          f"{t['acq_start'][:7]}–{t['acq_stop'][:7]}", t["quality_remark"]] for t in tiles],
        col_widths_cm=[1.7, 0.9, 1.2, 1.2, 1.6, 1.4, 2.0, 1.1, 3.3, 1.8])
    cap.add(doc, "Table", "Copernicus DEM GLO-30 tiles used (e.g. N45E020 = Copernicus_DSM_10_N45_00_E020_00). "
                          "LE90/LE68: absolute vertical accuracy at 90 % / 68 %, assessed by the producer "
                          "against ICESat lidar points (Ref.: accuracy reference dataset). n: obstacles in the tile. TDX acq.: number of TanDEM-X acquisitions used.")

    # Annex B ---------------------------------------------------------------
    doc.add_heading("Annex B. Processing steps", level=1)
    for lead, text in [
        ("Obstacle extraction. ", "Parse the ENR 5.4 PDF text, section “a) Srbija” up to “b) Crna Gora”; "
         "split rows on the LY_OBST_NNNN designation; read type, coordinates (DMS), ELEV/HGT (ft), "
         "lighting and the “survey report not available” remark. 183 of 183 rows parsed, 0 errors."),
        ("Base elevation. ", "Convert ft → m (× 0.3048); base = ELEV − HGT."),
        ("Vertical datum. ", "Convert each base elevation from EGM96 to EGM2008 with PROJ "
         "(EGM96 height → WGS 84 ellipsoidal height → EGM2008 height) at the obstacle position."),
        ("DEM retrieval. ", "Request CopDEM GLO-30 for the Serbia bounding box from the CDSE Sentinel "
         "Hub Process API in 35 chunks (≤ 2490 × 2490 px, ≈ 30 m grid, bilinear resampling, "
         "native EGM2008), cached as GeoTIFFs."),
        ("Sampling. ", "Bilinearly interpolate the DEM at each obstacle coordinate from the native chunk "
         "files (not from the display mosaic)."),
        ("Discrepancy. ", "CopDEM reading − obstacle base (EGM2008), per obstacle."),
        ("Tile metadata. ", "For each 1° tile containing an obstacle, read LE90/LE68, ICESat point "
         "count, analysis date, TanDEM-X acquisition count and period from the official tile metadata "
         "and Accuracy Mask; check that XML and KML LE90 agree."),
        ("Statistics. ", "n, mean, median, standard deviation, LE68, LE90 (nearest-rank percentiles of "
         "|discrepancy|), min, max — overall, per obstacle type, per wind farm and by survey-report flag."),
        ("Outputs. ", "This report; HTML report; CSV/GeoJSON of all per-obstacle values; QGIS project "
         "copdem_serbia.qgs. Reproducible with python pipeline/run_serbia.py."),
    ]:
        numbered(doc, text, lead)

    out = (output_dir or w.OUTPUT_DIR) / OUT_NAME
    doc.save(out)
    print(f"wrote {out}")
    return out


if __name__ == "__main__":
    build()
