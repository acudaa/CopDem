#!/usr/bin/env python3
"""Word report for the SMATSA AIP ENR 5.4 countries (Serbia, Montenegro):
CopDEM GLO-30 reading vs. AIP obstacle base. One template, one Country
config per country (SERBIA, MONTENEGRO below); build(country).

A dry comparison of two datasets, each with its stated uncertainty - not a
validation of either. Single-cell comparison only (no 5x5-window analysis).
ENR 5.4 (en-route) and AD 2.10 (aerodrome) obstacles are analysed together
(obstacles_all.py). Structure:
  Document history (table without header row, doc_history)
  1  Scope: what is compared, obstacles per source, stated uncertainties,
     interpretation caveats
  2  Method
  3  Results (country map and aerodrome maps rendered by render_qgis_figure.py;
     histogram; by-site and by-type tables and dot plots)
  4  Analysis and summary (factual)
  5  Major discrepancies: evidence tables, one interpretation per case
     (major_discrepancy_notes.py - the only judgement in the report, with its
     confidence) and zoomed maps (render_zoom_figures.py)
  Annex A  Copernicus DEM GLO-30 - main features
  Annex B  Input data and sources, incl. the CopDEM 1x1 deg tiles used and
           their producer-stated accuracy (assessed against ICESat lidar)
  Annex C  Processing steps
  Annex D  Comparison with SRTM GL1 and Google GEM-15 (reference_dems.py)

Figure numbers are real Word SEQ fields ("Figure {SEQ Figure}"), so Word can
build a list of figures / update numbering.

Inputs per country: data/obstacles/<country>/all_obstacles.csv and
major_discrepancies.csv, the AD 2.10 side files (obstacles_ad210.py),
data/copdem_tile_metadata/<country>_tiles.csv (copdem_tile_metadata.py),
the maps in reports/word/_charts/, all made by pipeline/run_<country>.py.
"""
import csv
import math
import statistics as st
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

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
import obstacles_ad210 as ad210

ROOT = Path(__file__).parent.parent
CHART_DIR = w.TMP_CHART_DIR
FIELD = "error_single_m"
PARAM = "CopDEM reading minus obstacle base"

COLOR_NEG, COLOR_POS = w.COLOR_NEG, w.COLOR_POS
INK, MUTED, GRID = "#0b0b0b", "#52514e", "#e1e0d9"

TYPE_DISPLAY = {"Bridge pilon": "Bridge pylon"}  # AIP spelling -> report spelling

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


def farm_of(loc, farms):
    for key, label in farms:
        if key in loc:
            return label
    return loc


def load(diff_csv):
    with open(diff_csv, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["v"] = float(r[FIELD])
        r["type_disp"] = TYPE_DISPLAY.get(r["obstacle_type"], r["obstacle_type"])
    return rows


def group_stats(rows, key):
    groups = {}
    for r in rows:
        groups.setdefault(key(r), []).append(r["v"])
    out = [dict(stats(v), name=k, values=v) for k, v in groups.items()]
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
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color("#c3c2b7")
    ax.tick_params(colors=MUTED, labelsize=8.5)
    ax.tick_params(axis="y", length=0)
    ax.set_axisbelow(True)


def chart_hist(rows, path):
    vals = [r["v"] for r in rows]
    lo, hi = math.floor(min(vals)), math.ceil(max(vals))
    edges = list(range(lo, hi + 1))
    fig, ax = plt.subplots(figsize=(6.4, 2.8), dpi=170)
    _style(ax)
    ax.spines["left"].set_visible(True); ax.spines["left"].set_color("#c3c2b7")
    ax.tick_params(axis="y", length=3)
    ax.grid(axis="y", color=GRID, lw=0.8)
    counts, _, patches = ax.hist(vals, bins=edges, ec="white", lw=0.6, zorder=3)
    for p, left in zip(patches, edges[:-1]):
        p.set_facecolor(COLOR_NEG if left + 0.5 < 0 else COLOR_POS)
    ax.axvline(0, color="#888", lw=0.9, zorder=4)
    ax.set_xlabel(f"{PARAM} (m), 1 m bins", fontsize=8.5, color=MUTED)
    ax.set_ylabel("obstacles", fontsize=8.5, color=MUTED)
    ax.set_xlim(lo, hi)
    fig.tight_layout(); fig.savefig(path); plt.close(fig)


def chart_strip(groups, path, le90_band_for=(), annotate_abs_over=None, rows_by_group=None,
                xlim=None, row_h=0.62):
    """One row per group: every individual discrepancy as a dot (jittered
    vertically so overlapping values stay visible), the group mean as a black
    tick with its value printed at the right, n under the group name. A grey
    ±LE90 band is drawn only for the groups named in le90_band_for. With xlim,
    values beyond the axis are drawn as an arrowhead at the edge and labelled
    with their value, so one far outlier does not squash the other rows."""
    import random
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    n = len(groups)
    fig, ax = plt.subplots(figsize=(6.6, row_h * n + 1.25), dpi=170)
    _style(ax)
    ax.grid(axis="x", color=GRID, lw=0.8)
    ys = list(range(n))[::-1]
    rnd = random.Random(42)  # deterministic jitter
    allv = [v for g in groups for v in g["values"]]
    if xlim:
        xmin, xmax = xlim
        pad = 0.0
    else:
        xmin, xmax = min(allv + [0]), max(allv + [0])
        pad = (xmax - xmin) * 0.04 + 0.2
    for y, g in zip(ys, groups):
        if g["name"] in le90_band_for:
            ax.add_patch(plt.Rectangle((-g["le90"], y - 0.36), 2 * g["le90"], 0.72,
                                       color="#d9d8d2", zorder=1, lw=0))
            ax.text(g["le90"], y + 0.40, f" ±LE90 = {g['le90']:.2f} m", fontsize=7, color=MUTED,
                    va="bottom", ha="left")
        xs = g["values"]
        jit = [y + rnd.uniform(-0.25, 0.25) for _ in xs] if len(xs) > 1 else [y]
        cols = [COLOR_NEG if v < 0 else COLOR_POS for v in xs]
        inside = [i for i, v in enumerate(xs) if not xlim or xmin <= v <= xmax]
        ax.scatter([xs[i] for i in inside], [jit[i] for i in inside], s=16,
                   c=[cols[i] for i in inside], alpha=0.7, ec="white", lw=0.4, zorder=3)
        ids = [r["id"] for r in rows_by_group[g["name"]]] if rows_by_group else [""] * len(xs)
        for i, v in enumerate(xs):
            if i in inside:
                continue
            edge = xmax if v > xmax else xmin
            ax.scatter([edge], [y], marker=">" if v > xmax else "<", s=40, c=cols[i], zorder=5,
                       clip_on=False)
            ax.annotate(f"{ids[i]}  {v:+.1f} m (off scale)", (edge, y), xytext=(-6 if v > xmax else 6, -11),
                        textcoords="offset points", ha="right" if v > xmax else "left",
                        fontsize=7, color=MUTED)
        ax.plot([g["mean"], g["mean"]], [y - 0.34, y + 0.34], color=INK, lw=2.2, zorder=4,
                solid_capstyle="butt")
        ax.text(1.045, y, f"mean {g['mean']:+.2f} m", transform=ax.get_yaxis_transform(),
                fontsize=8, color=INK, va="center", ha="left")
        if annotate_abs_over is not None and rows_by_group:
            for r in rows_by_group[g["name"]]:
                if abs(r["v"]) > annotate_abs_over and (not xlim or xmin <= r["v"] <= xmax):
                    ax.annotate(f"{r['id']}  {r['v']:+.1f} m", (r["v"], y), xytext=(0, 9),
                                textcoords="offset points", ha="right" if r["v"] > 0 else "left",
                                fontsize=7, color=MUTED)
    ax.axvline(0, color="#888", lw=0.9, zorder=2)
    ax.set_xlim(xmin - pad, xmax + pad)
    ax.set_ylim(-0.7, n - 0.3)
    ax.set_yticks(ys)
    ax.set_yticklabels([f"{g['name']}\nn = {g['n']}" for g in groups], fontsize=8.5, color=INK)
    ax.set_xlabel(f"{PARAM} (m)", fontsize=8.5, color=MUTED)
    handles = [Line2D([0], [0], marker="o", ls="", color=COLOR_NEG, alpha=0.7, label="one obstacle (CopDEM lower)"),
               Line2D([0], [0], marker="o", ls="", color=COLOR_POS, alpha=0.7, label="one obstacle (CopDEM higher)"),
               Line2D([0], [0], color=INK, lw=2.2, label="group mean")]
    if le90_band_for:
        handles.append(Patch(color="#d9d8d2", label="±LE90 of discrepancy"))
    ax.legend(handles=handles, fontsize=7.5, ncol=len(handles), frameon=False,
              loc="upper center", bbox_to_anchor=(0.5, -0.9 / (row_h * n + 1.25) - 0.08),
              handletextpad=0.3, columnspacing=1.2)
    fig.tight_layout(); fig.savefig(path, bbox_inches="tight"); plt.close(fig)


# ---------------------------------------------------------------------------
# report
# ---------------------------------------------------------------------------


@dataclass
class Country:
    """Everything country-specific in the report. Text callables get the
    report context (dict of computed values) so numbers are never typed in."""
    name: str
    code: str                      # chart/figure file prefix
    slug: str                      # data/obstacles/<slug>, run_<slug>.py, copdem_<slug>.qgs
    doc_history: list
    farms: list                    # [(substring of AIP location, farm label)], match order
    aip_section_label: str         # the country's section heading in ENR 5.4
    aip_section: str               # how that section is delimited (Annex C)
    sites: Callable                # ctx -> sentence on where the obstacles are
    turbine_terrain: str           # e.g. "in flat lowland", for the sample caveat
    coverage_note: str             # last Summary bullet
    dem_bbox: tuple                # (lon0, lat0, lon1, lat1) of the CDSE DEM request
    big_threshold_m: float = 5.0   # |discrepancy| listed in the largest-discrepancies table
    types_xlim: Optional[tuple] = None   # clip Figure 3 x-axis (far outliers drawn off-scale)
    types_annotate_over_m: Optional[float] = None
    # figure widths (inches) as set by hand in Word on 2026-12-09
    fig_widths_in: dict = field(default_factory=dict)

    @property
    def diff_csv(self):
        return ROOT / "data" / "obstacles" / self.slug / "obstacles_dem_diff.csv"

    @property
    def tiles_csv(self):
        return ROOT / "data" / "copdem_tile_metadata" / f"{self.slug}_tiles.csv"

    @property
    def dem_dir(self):
        return ROOT / "data" / f"dem_tiles_{self.slug}"

    @property
    def out_name(self):
        return f"CopDem_{self.name}_Obstacle_Analysis.docx"

    @property
    def qgs_name(self):
        return f"copdem_{self.slug}.qgs"

    @property
    def run_script(self):
        return f"pipeline/run_{self.slug}.py"

    @property
    def qgis_map_png(self):
        return CHART_DIR / f"{self.code}_qgis_map.png"


AUTHOR = "Arnis Kadakovskis"

SERBIA = Country(
    name="Serbia", code="srb", slug="serbia",
    doc_history=[("2026-11-03", AUTHOR, "first version"), ("2026-12-02", AUTHOR, "update"),
                 ("2026-12-10", AUTHOR, "aerodrome obstacles (AD 2.10) of LYBE and LYVR added, Section 5"),
                 ("2026-12-10", AUTHOR, "CopDEM reading corrected to bilinear interpolation as stated in Annex C (it was the value of the cell containing the obstacle); all results updated"),
                 ("2026-12-10", AUTHOR, "ENR 5.4 and AD 2.10 obstacles analysed together; Section 5 major discrepancies with likely causes and zoomed maps; Annex D comparison with SRTM and GEM-15")],
    fig_widths_in={"map": 3.3, "hist": 6.2, "types": 4.25, "sites": 5.6},
    # AIP lists some turbines only by municipality; those are kept as separate
    # groups, not merged by guesswork.
    farms=[
        ("Čibuk 1", "Čibuk 1 (Mramorak)"),
        ("Košava", "Košava (Izbište)"),
        ("Kovačica – Kovačica", "Kovačica"),
        ("Pupin", "Pupin (Debeljača / Kovačica)"),
        ("Alibunar – vetropark", "Alibunar wind farm"),
        ("Alibunar", "Alibunar (no farm name in AIP)"),
        ("Kula", "Kula"),
        ("Zagajica", "Zagajica"),
    ],
    aip_section_label="“a) Srbija”",
    aip_section="“a) Srbija” up to “b) Crna Gora”",
    sites=lambda c: (f"{c['n_wt']} of the {c['n']} obstacles are wind turbines in the flat "
                     "Vojvodina/Banat lowlands; no obstacles are listed south of ≈ 43.6°N."),
    turbine_terrain="in flat lowland",
    coverage_note="The comparison covers mainly flat lowland wind-farm sites and two aerodromes and does "
                  "not describe other terrain in Serbia.",
    dem_bbox=(18.80, 41.85, 23.05, 46.20),
    big_threshold_m=5.0, types_xlim=(-12, 25), types_annotate_over_m=10,
)

MONTENEGRO = Country(
    name="Montenegro", code="mne", slug="montenegro",
    doc_history=[("2026-08-11", AUTHOR, "first version"), ("2026-12-02", AUTHOR, "update"),
                 ("2026-12-10", AUTHOR, "aerodrome obstacles (AD 2.10) of LYPG and LYTV added, Section 5"),
                 ("2026-12-10", AUTHOR, "CopDEM reading corrected to bilinear interpolation as stated in Annex C (it was the value of the cell containing the obstacle); all results updated"),
                 ("2026-12-10", AUTHOR, "ENR 5.4 and AD 2.10 obstacles analysed together; Section 5 major discrepancies with likely causes and zoomed maps; Annex D comparison with SRTM and GEM-15")],
    fig_widths_in={"map": 3.4, "hist": 4.02, "types": 6.2, "sites": 6.2},
    farms=[("Krnovo", "Krnovo (Nikšić)"), ("Možura", "Možura (Ulcinj)")],
    aip_section_label="“b) Crna Gora”",
    aip_section="“b) Crna Gora” to the end of the table",
    # farm labels end in ")" - the turbine count and base elevations go inside
    sites=lambda c: (f"{c['n_wt']} of the {c['n']} obstacles are wind turbines in two wind farms, "
                     + " and ".join(f"{g['name'][:-1]}; {g['n']} turbines, base elevations "
                                    f"{g['base_min']:,.0f}–{g['base_max']:,.0f} m)" for g in c["farms"])
                     + f". The other {c['n'] - c['n_wt']} are antennas."),
    turbine_terrain="at two sites, a mountain plateau (Krnovo) and a hill ridge near the coast (Možura)",
    coverage_note="The comparison covers mainly two wind-farm sites — a mountain plateau (Krnovo) and a "
                  "hill ridge near the coast (Možura) — and two aerodromes, and does not describe other "
                  "terrain in Montenegro.",
    dem_bbox=(18.35, 41.75, 20.45, 43.65),
    big_threshold_m=10.0,
)

COUNTRIES = {c.slug: c for c in (SERBIA, MONTENEGRO)}


def _plain_table(doc, rows, widths_cm):
    """Table without a header row (Table Grid style)."""
    from docx.shared import Cm
    t = doc.add_table(rows=0, cols=len(rows[0]))
    t.style = "Table Grid"
    for r in rows:
        cells = t.add_row().cells
        for c, v, wcm in zip(cells, r, widths_cm):
            c.text = v
            c.width = Cm(wcm)
            for p in c.paragraphs:
                for run in p.runs:
                    run.font.size = Pt(9.5)
    return t


def _table(doc, headers, rows, col_widths_cm=None):
    """w.add_table without its trailing spacer paragraph: every table here is
    followed directly by its caption."""
    t = w.add_table(doc, headers, rows, col_widths_cm)
    spacer = doc.paragraphs[-1]._p
    spacer.getparent().remove(spacer)
    return t


# ---------------------------------------------------------------------------
# Section 5: aerodrome obstacles (AIP AD 2.10), see obstacles_ad210.py
# ---------------------------------------------------------------------------

# ICAO data-quality requirement for obstacle data, 90 % confidence:
# (vertical m, horizontal m) per obstacle area. Area 1 is in Table 1.
AREA_REQ = {"2": (3.0, 5.0), "3": (0.5, 0.5)}


def ad_names(C, codes=False):
    return " and ".join(f"{name} ({icao})" for icao, name in ad210.AERODROMES[C.slug])


def ad210_load(C):
    p = ad210.paths(C.slug)
    rows = ad210.load_csv(p["diff_csv"])
    if not rows:
        raise FileNotFoundError(f"{p['diff_csv']} missing - run `python {C.run_script} ad210` first")
    for r in rows:
        r["v"] = float(r[FIELD])
        r["group"] = f"{r['aerodrome']} Area {r['area']}"
    return {"rows": rows, "no_hgt": ad210.load_csv(p["no_hgt_csv"]), "xref": ad210.load_csv(p["xref_csv"]),
            "tiles": tiles_mod.load(p["tiles_csv"])}


def _two_images(doc, paths, width_in):
    from docx.shared import Inches
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next = True  # caption stays on the same page
    for i, path in enumerate(paths):
        if i:
            p.add_run("  ")
        p.add_run().add_picture(str(path), width=Inches(width_in))


def _image_grid(doc, paths, per_row, width_in):
    """Images in rows of per_row; every row is kept with the next paragraph,
    so the caption that follows stays on the page of the last row."""
    from docx.shared import Inches
    for i in range(0, len(paths), per_row):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.keep_with_next = True
        p.paragraph_format.space_after = Pt(2)
        for j, path in enumerate(paths[i:i + per_row]):
            if j:
                p.add_run(" ")
            p.add_run().add_picture(str(path), width=Inches(width_in))


def _image(doc, path, width_in=6.2):
    """Centred picture kept on the page of the caption that follows it."""
    w.add_image(doc, path, width_in=width_in)
    doc.paragraphs[-1].paragraph_format.keep_with_next = True


def _jpg(png):
    """Satellite imagery compresses ~10x better as JPEG than PNG."""
    from PIL import Image
    if not Path(png).exists():
        raise FileNotFoundError(f"{png} missing - run the figure / zoom steps of run_enr54.py first")
    jpg = Path(png).with_suffix(".jpg")
    Image.open(png).convert("RGB").save(jpg, quality=85, optimize=True)
    return jpg


def _paras(doc, items):
    for lead, text in items:
        p = doc.add_paragraph()
        p.add_run(lead).bold = True
        p.add_run(text)


# Reference DEMs of Annex D, in the fixed categorical order of every chart
# (colours validated for CVD separation with the dataviz palette checker;
# marker shapes are the secondary encoding).
REF = [("error_single_m", "CopDEM GLO-30", "#257de0", "o"),
       ("error_srtm_m", "SRTM GL1", "#f47230", "s"),
       ("error_gem_dsm_m", "GEM-15 DSM", "#00b894", "^"),
       ("error_gem_dtm_m", "GEM-15 DTM", "#f2a600", "D")]


def chart_ref_means(groups, path):
    """Mean discrepancy per group for each DEM (one marker per DEM)."""
    from matplotlib.lines import Line2D
    n = len(groups)
    fig, ax = plt.subplots(figsize=(6.6, 0.42 * n + 1.1), dpi=170)
    _style(ax)
    ax.grid(axis="x", color=GRID, lw=0.8)
    ys = list(range(n))[::-1]
    for y, g in zip(ys, groups):
        vals = [g["means"][k] for k, *_ in REF]
        ax.plot([min(vals), max(vals)], [y, y], color="#c3c2b7", lw=1.2, zorder=2)
        for (k, label, col, mk), off in zip(REF, (0.12, 0.04, -0.04, -0.12)):
            ax.scatter([g["means"][k]], [y + off], s=30, c=col, marker=mk, ec="white", lw=0.5, zorder=3)
    ax.axvline(0, color="#888", lw=0.9, zorder=1)
    ax.set_yticks(ys)
    ax.set_yticklabels([f"{g['name']}  (n = {g['n']})" for g in groups], fontsize=8, color=INK)
    ax.set_ylim(-0.6, n - 0.4)
    ax.set_xlabel("mean of DEM reading minus obstacle base (m)", fontsize=8.5, color=MUTED)
    ax.legend(handles=[Line2D([0], [0], marker=mk, ls="", color=col, label=label, markersize=6)
                       for _, label, col, mk in REF],
              fontsize=7.5, ncol=4, frameon=False, loc="upper center",
              bbox_to_anchor=(0.5, -0.9 / (0.42 * n + 1.1) - 0.1), handletextpad=0.3, columnspacing=1.4)
    fig.tight_layout(); fig.savefig(path, bbox_inches="tight"); plt.close(fig)


def site_of(r, C):
    """Group for the by-site statistics: aerodrome area, wind farm, or other."""
    if r["source"] == ad210_source():
        return f"{r['aerodrome']} Area {r['area']}"
    if r["obstacle_type"] == "Wind turbine":
        return farm_of(r["location"], C.farms)
    return "Other ENR 5.4 obstacles"


def ad210_source():
    import obstacles_all
    return obstacles_all.SOURCE_AD


def load_all(C):
    import obstacles_all
    path = obstacles_all.paths(C.slug)["csv"]
    if not path.exists():
        raise FileNotFoundError(f"{path} missing - run `python {C.run_script} combine` first")
    rows = load(path)
    if "error_srtm_m" not in rows[0]:
        raise ValueError(f"{path} has no reference-DEM columns - run `python {C.run_script} refdems`")
    for r in rows:
        r["site"] = site_of(r, C)
    return rows


def build(country=SERBIA, output_dir=None):
    import major_discrepancies as mdm
    import major_discrepancy_notes as notes
    import obstacles_all
    C = country
    rows = load_all(C)
    enr = [r for r in rows if r["source"] == obstacles_all.SOURCE_ENR]
    ad = [r for r in rows if r["source"] == obstacles_all.SOURCE_AD]
    A = ad210_load(C)
    no_hgt, xref = A["no_hgt"], A["xref"]
    icaos = [icao for icao, _ in ad210.AERODROMES[C.slug]]
    # tiles: ENR and AD lists merged (obstacle counts added)
    tiles = {}
    for t in tiles_mod.load(C.tiles_csv) + A["tiles"]:
        if t["tile"] in tiles:
            tiles[t["tile"]]["n_obstacles"] = str(int(tiles[t["tile"]]["n_obstacles"]) + int(t["n_obstacles"]))
        else:
            tiles[t["tile"]] = dict(t)
    tiles = [tiles[k] for k in sorted(tiles)]
    allst = stats([r["v"] for r in rows])
    enrst, adst = stats([r["v"] for r in enr]), stats([r["v"] for r in ad])
    wt = [r for r in rows if r["obstacle_type"] == "Wind turbine"]
    wtst = stats([r["v"] for r in wt])
    surv_rows = [r for r in rows if r["survey_report_available"] == "True"]
    nosurv_rows = [r for r in rows if r["survey_report_available"] == "False"]
    nosurv = stats([r["v"] for r in nosurv_rows]) if nosurv_rows else None
    surv = stats([r["v"] for r in surv_rows])
    types = group_stats(rows, lambda r: r["type_disp"])
    main_types = [g for g in types if g["n"] >= 3]
    rest_types = [g for g in types if g["n"] < 3]
    farm_key = lambda r: farm_of(r["location"], C.farms)
    farms = group_stats(wt, farm_key)
    for g in farms:
        b = [float(r["elev_base_egm2008_m"]) for r in wt if farm_key(r) == g["name"]]
        g["base_min"], g["base_max"] = min(b), max(b)
    site_order = [g["name"] for g in farms] + ["Other ENR 5.4 obstacles"] + sorted({r["site"] for r in ad})
    sites = {g["name"]: g for g in group_stats(rows, lambda r: r["site"])}
    sites = [sites[k] for k in site_order if k in sites]
    rows_by = lambda key: {k: [r for r in rows if key(r) == k] for k in {key(r) for r in rows}}
    tile_le90 = [float(t["le90_m"]) for t in tiles]
    tile_le68 = [float(t["le68_m"]) for t in tiles]
    acq_start = min(t["acq_start"] for t in tiles); acq_stop = max(t["acq_stop"] for t in tiles)
    geoid = [float(r["geoid_correction_m"]) for r in rows]
    T = mdm.THRESHOLD_M[C.slug]
    major = mdm.load(C.slug)
    if sorted(r["id"] for r in major) != sorted(r["id"] for r in rows if abs(r["v"]) > T):
        raise ValueError(f"major_discrepancies.csv is out of date - run `python {C.run_script} major`")
    notes.check(C.slug, major)
    cases = notes.CASES[C.slug]
    case_of = {i: c for c in cases for i in c.ids}
    major.sort(key=lambda r: (cases.index(case_of[r["id"]]), -abs(float(r["error_single_m"]))))
    nctx = notes.Ctx(major, rows, mdm.site)
    lat_deg = round(st.mean(float(r["lat"]) for r in rows))
    ew_m = 30.87 * math.cos(math.radians(lat_deg))
    n_chunks = len(list(C.dem_dir.glob("*.tif")))
    x0, y0, x1, y1 = C.dem_bbox
    ctx = dict(n=len(enr), n_wt=len(wt), farms=farms, types=types)
    ad_areas = sorted({r["area"][0] for r in ad})
    by_area = {a: [r for r in ad if r["area"][0] == a] for a in ad_areas}

    CHART_DIR.mkdir(parents=True, exist_ok=True)
    p_hist, p_types, p_sites, p_ref = (CHART_DIR / f"{C.code}_{k}.png" for k in ("hist", "types", "sites", "refdem"))
    chart_hist(rows, p_hist)
    # chart rows as in the type table: types with n >= 3, the rest in one row
    other_name = f"Other types ({len(rest_types)})"
    type_key = lambda r: (r["type_disp"] if any(g["name"] == r["type_disp"] for g in main_types)
                          else other_name)
    # values in row order, so they line up with rows_by_group (the off-scale labels use their IDs)
    ov = [r["v"] for r in rows if type_key(r) == other_name]
    chart_types = main_types + ([dict(stats(ov), name=other_name, values=ov)] if rest_types else [])
    chart_strip(chart_types, p_types, le90_band_for=("Wind turbine",),
                annotate_abs_over=C.types_annotate_over_m, rows_by_group=rows_by(type_key),
                xlim=C.types_xlim)
    chart_strip(sites, p_sites, rows_by_group=rows_by(lambda r: r["site"]), row_h=0.42)
    off_scale = [r for r in rows if C.types_xlim and not (C.types_xlim[0] <= r["v"] <= C.types_xlim[1])]
    fw = lambda k, default=6.2: C.fig_widths_in.get(k, default)

    doc = Document()
    cap = Captions()
    w.add_title(doc, f"Copernicus DEM GLO-30 vs. AIP Obstacle Base Elevations — {C.name}")

    doc.add_heading("Document history", level=1)
    _plain_table(doc, [list(r) for r in C.doc_history], [3.0, 5.0, 8.0])

    # 1 Scope -----------------------------------------------------------------
    doc.add_heading("1. Scope", level=1)
    doc.add_paragraph(
        "This document compares two independent elevation datasets at the same locations: the "
        f"Copernicus DEM GLO-30 (CopDEM) and the base elevation of obstacles published in {C.name}'s "
        f"AIP — the en-route obstacles of ENR 5.4 and the aerodrome obstacles of AD 2.10. For each of the "
        f"{allst['n']} obstacles the discrepancy between the two is computed as {PARAM}, and its size and "
        "pattern are described. Each dataset is presented with its own stated uncertainty. Neither dataset "
        "is treated as the reference, and the document does not assess or validate the accuracy of either.")
    doc.add_paragraph(
        f"The en-route obstacles come from ENR 5.4 “Air Navigation Obstacles”, section {C.aip_section_label} "
        "of the VFR AIP Serbia/Montenegro (SMATSA, AIRAC AMDT 3/26). By its own stated scope it lists only "
        "permanent obstacles in Area 1 that are ≥ 328 ft (100 m) above ground — not a full national "
        f"obstacle inventory. {C.sites(ctx)} The aerodrome obstacles come from AD 2.10 “Aerodrome "
        f"obstacles” of {ad_names(C)} in the SMATSA eAIP ({ad210.EAIP_EDITION}), which lists obstacles in "
        "Area 2 (sub-areas 2a, 2b, 2c) and Area 3 of each aerodrome. For both, the obstacle base is derived "
        "as published elevation (ELEV) minus height above ground (HGT); only obstacles that publish both "
        f"are compared (Table {cap.next('Table')}). Both sets are analysed together; results are broken "
        "down by source, site and obstacle type.")
    cnt = [[f"ENR 5.4, section {C.aip_section_label}", str(len(enr)), "–", "–"]]
    for icao in icaos:
        cnt.append([f"AD 2.10 {icao} {dict(ad210.AERODROMES[C.slug])[icao]}",
                    str(sum(1 for r in ad if r["aerodrome"] == icao)),
                    str(sum(1 for r in no_hgt if r["aerodrome"] == icao)),
                    str(sum(1 for r in xref if r["aerodrome"] == icao))])
    cnt.append(["Total", str(len(rows)), str(len(no_hgt)), str(len(xref))])
    _table(doc, ["Source", "ELEV and HGT (compared)", "ELEV only, HGT not available", "Cross-references"],
           cnt, col_widths_cm=[5.4, 3.4, 3.8, 3.2])
    enr_xref = sorted({x["id"] for x in xref if x["id"].startswith("LY_OBST_")})
    ids_all = [r["id"] for r in ad] + [r["id"] for r in no_hgt]
    dup = sorted({i for i in ids_all if ids_all.count(i) > 1})
    cap.add(doc, "Table", "Obstacles per source. A cross-reference row in AD 2.10 points to an obstacle listed "
                          "elsewhere (ENR 5.4, or the other area table of the same aerodrome) and is not "
                          "counted again"
            + (f" ({', '.join(enr_xref)} are in ENR 5.4)" if enr_xref else "") + "."
            + (f" {', '.join(dup)} is published twice in AD 2.10, for two different obstacles; only the "
               "row with HGT is compared." if dup else ""))
    doc.add_paragraph(
        f"Section 5 examines the {len(major)} major discrepancies (|discrepancy| > {T:g} m) one by one, with "
        "further evidence and zoomed maps. CopDEM is described in Annex A, input data in Annex B, processing "
        "steps in Annex C; Annex D repeats the comparison with two other elevation models, SRTM and "
        "Google GEM-15.")

    doc.add_heading("Stated uncertainties of the datasets", level=2)

    def res_txt(rs, key, whole, dec):
        vals = sorted({float(r[key]) for r in rs})
        return " or ".join((whole if v >= 1 else dec) for v in vals)
    n_res1 = sum(1 for r in enr if r["coord_resolution_arcsec"] == "1.0")
    ad_vert = "; ".join(f"Area {a}: {AREA_REQ[a][0]:g} m" for a in ad_areas)
    ad_hor = "; ".join(f"Area {a}: {AREA_REQ[a][1]:g} m" for a in ad_areas)
    ad_elev_res = "; ".join(f"Area {a}: {res_txt(by_area[a], 'elev_resolution_ft', 'whole feet', '0.1 ft')}"
                            for a in ad_areas)
    ad_coord_res = "; ".join(f"Area {a}: {res_txt(by_area[a], 'coord_resolution_arcsec', '1″', '0.1″')}"
                             for a in ad_areas)
    survey = lambda rs: (f"{sum(1 for r in rs if r['survey_report_available'] == 'False')} obstacles are marked "
                         "“survey report not available”."
                         if any(r["survey_report_available"] == "False" for r in rs)
                         else "None is marked “survey report not available”.")
    _table(doc, ["", "Copernicus DEM GLO-30", "AIP ENR 5.4 (Area 1)", "AIP AD 2.10 (aerodromes)"], [
        ["Vertical",
         f"< 4 m LE90 (global product specification). Producer per-tile LE90 for the {len(tiles)} tiles "
         f"used: {min(tile_le90):.2f}–{max(tile_le90):.2f} m; LE68 {min(tile_le68):.2f}–{max(tile_le68):.2f} m "
         "(assessed against ICESat lidar; Annex B).",
         "No per-obstacle accuracy is published. ICAO data-quality requirement for obstacle elevation: "
         "30 m (90 % confidence). ELEV and HGT in whole feet.",
         f"No per-obstacle accuracy is published. ICAO requirement (90 %): {ad_vert}. ELEV and HGT in "
         f"{ad_elev_res}."],
        ["Horizontal",
         f"< 6 m CE90 (product specification); grid spacing 1″ (≈ 31 m N–S × {ew_m:.0f} m E–W).",
         f"ICAO requirement: 50 m (90 %). Coordinates to 1″ ({n_res1} obstacles) or 0.1″ ({len(enr) - n_res1}).",
         f"ICAO requirement (90 %): {ad_hor}. Coordinates to {ad_coord_res}."],
        ["Height reference", "EGM2008 geoid.",
         "EGM96 geoid (AIP GEN 2.1); converted to EGM2008 here.",
         "EGM96 geoid (eAIP GEN 2.1 §4.2); converted to EGM2008 here."],
        ["What is measured",
         f"Top of the surface (DSM) — ground, buildings, structures, vegetation — as it was during radar "
         f"acquisition, {acq_start[:4]}–{acq_stop[:4]}.",
         f"Ground at the obstacle base, derived as ELEV − HGT. {survey(enr)}",
         f"Ground at the obstacle base, derived as ELEV − HGT. {survey(ad)}"],
    ], col_widths_cm=[2.3, 5.0, 4.3, 4.6])
    cap.add(doc, "Table", "Stated uncertainties and characteristics of the datasets. The ICAO values are the "
                          "data-quality requirements for obstacle data, not statements of the published data's "
                          "accuracy.")

    doc.add_heading("Caveats on interpreting the discrepancies", level=2)
    for lead, text in [
        ("A discrepancy is a difference, not an error. ",
         "It combines the uncertainties of both datasets and cannot by itself be attributed to either one."),
        ("Different surfaces. ",
         "CopDEM represents the top of whatever covers the ground; the obstacle base is the ground at the "
         "structure. Where a structure or vegetation occupies the DEM cell, the two measure different "
         "things. Many aerodrome obstacles (fences, signs, poles, small buildings) are much smaller than a "
         "CopDEM cell (≈ 30 m)."),
        ("Different dates. ",
         f"CopDEM reflects {acq_start[:4]}–{acq_stop[:4]}. Ground and structures at an obstacle site may have "
         "changed since (e.g. construction and earthworks); obstacles built later are not in CopDEM."),
        ("Position. ",
         "The CopDEM reading is taken at the published obstacle coordinate. Coordinate rounding (1″) and DEM "
         "cell size (≈ 30 m) are of the same order; on slopes a shift of one cell can change the reading by "
         "several metres, on flat ground very little."),
        ("Rounding and datum conversion. ",
         "Whole-foot ELEV and HGT give the derived base up to ≈ ±0.3 m of rounding. The EGM96→EGM2008 "
         f"conversion applied per obstacle is {min(geoid):+.2f} to {max(geoid):+.2f} m."),
        ("Sample. ",
         f"{100 * len(wt) / allst['n']:.0f} % of the obstacles are wind turbines {C.turbine_terrain}, and "
         f"{100 * len(ad) / allst['n']:.0f} % are at {len(icaos)} aerodromes. Groups with few obstacles give "
         "unstable statistics, and the sample says nothing about other terrain types."),
    ]:
        bullet(doc, text, lead)

    # 2 Method ----------------------------------------------------------------
    doc.add_heading("2. Method", level=1)
    doc.add_paragraph("discrepancy = CopDEM reading − obstacle base elevation (metres, EGM2008).")
    p = doc.add_paragraph(); p.add_run("Positive").bold = True
    p.add_run(" → CopDEM reads higher than the obstacle base; ")
    p.add_run("negative").bold = True
    p.add_run(" → CopDEM reads lower than the obstacle base.")
    for lead, text in [
        ("Obstacle base: ", "published top elevation (ELEV) minus height above ground (HGT), "
                            "both converted from feet to metres."),
        ("CopDEM reading: ", "DEM value at the published obstacle coordinate, bilinearly interpolated "
                             "from the four surrounding cells."),
        ("LE68 / LE90: ", "68th / 90th percentile of |discrepancy|. Here these are statistics of the "
                          "discrepancy between the datasets, not accuracies of either dataset."),
        ("Major discrepancies: ", f"|discrepancy| > {T:g} m. Each is examined with the other elevation "
                                  "models of Annex D, the CopDEM quality layers, the terrain around the "
                                  "obstacle and imagery (Section 5)."),
    ]:
        bullet(doc, text, lead)

    # 3 Results ---------------------------------------------------------------
    doc.add_heading("3. Results", level=1)
    hdr = ["", "n", "mean", "median", "stdev", "LE68", "LE90", "min", "max"]

    def srow(label, s):
        return [label, str(s["n"]), f1(s["mean"]), f1(s["median"]), f2(s["stdev"]),
                f2(s["le68"]), f2(s["le90"]), f1(s["min"]), f1(s["max"])]
    summary_rows = [srow("All obstacles", allst), srow("ENR 5.4 (Area 1)", enrst),
                    srow("AD 2.10 (aerodromes)", adst)]
    for icao in icaos:
        summary_rows.append(srow(f"   {icao}", stats([r["v"] for r in ad if r["aerodrome"] == icao])))
    summary_rows.append(srow("Wind turbines", wtst))
    if nosurv:
        summary_rows += [srow("Survey report available", surv), srow("Survey report not available", nosurv)]
    _table(doc, hdr, summary_rows, col_widths_cm=[4.6, 1.0, 1.4, 1.4, 1.3, 1.3, 1.3, 1.4, 1.4])
    cap.add(doc, "Table", f"Summary statistics of {PARAM} (m).")

    f_map = cap.next("Figure")
    doc.add_paragraph(f"Figure {f_map} shows where the obstacles are, Figure {f_map + 1} the aerodrome "
                      f"obstacles, and Figure {f_map + 2} the distribution of the discrepancy in 1 m bins.")
    _image(doc, _jpg(C.qgis_map_png), width_in=fw("map", 5.6))
    cap.add(doc, "Figure", "All compared obstacles (yellow), ENR 5.4 and AD 2.10, on ESRI World Imagery with "
                           "the ESRI World Boundaries and Places overlay. Rendered from the QGIS project "
                           f"{C.qgs_name}.")
    _two_images(doc, [_jpg(CHART_DIR / f"{C.code}_ad210_{icao}_map.png") for icao in icaos], 2.9)
    cap.add(doc, "Figure", "AD 2.10 obstacles compared (yellow), " + ", ".join(
        f"{'left' if i == 0 else 'right'}: {icao}" for i, icao in enumerate(icaos))
        + ". Same background and project as Figure " + f"{f_map}.")
    _image(doc, p_hist, width_in=fw("hist"))
    cap.add(doc, "Figure", f"Distribution of {PARAM}, all {allst['n']} obstacles, 1 m bins.")

    f_sites = cap.next("Figure")
    doc.add_paragraph(f"By site — wind farm, aerodrome area, other en-route obstacles (Table "
                      f"{cap.next('Table')}, Figure {f_sites}) — and by obstacle type (Table "
                      f"{cap.next('Table') + 1}, Figure {f_sites + 1}):")
    _table(doc, ["Site", "n", "mean", "median", "stdev", "LE90", "min", "max"],
           [[g["name"], str(g["n"]), f1(g["mean"]), f1(g["median"]),
             f2(g["stdev"]) if g["n"] > 1 else "–", f2(g["le90"]), f1(g["min"]), f1(g["max"])] for g in sites],
           col_widths_cm=[4.6, 1.0, 1.4, 1.4, 1.3, 1.3, 1.4, 1.4])
    cap.add(doc, "Table", f"{PARAM} (m) by site. Wind farms as named in the ENR 5.4 location field; "
                          "aerodrome areas as in AD 2.10.")
    _image(doc, p_sites, width_in=fw("sites"))
    cap.add(doc, "Figure", f"{PARAM} per site. Each dot is one obstacle; the black tick is the site mean.")
    type_rows = [[g["name"], str(g["n"]), f1(g["mean"]), f1(g["median"]), f2(g["stdev"]), f2(g["le90"]),
                  f1(g["min"]), f1(g["max"])] for g in main_types]
    if rest_types:
        s = stats([v for g in rest_types for v in g["values"]])
        type_rows.append([f"Other types ({len(rest_types)})", str(s["n"]), f1(s["mean"]), f1(s["median"]),
                          f2(s["stdev"]), f2(s["le90"]), f1(s["min"]), f1(s["max"])])
    _table(doc, ["Obstacle type", "n", "mean", "median", "stdev", "LE90", "min", "max"], type_rows,
           col_widths_cm=[3.8, 1.1, 1.4, 1.4, 1.3, 1.3, 1.4, 1.4])
    cap.add(doc, "Table", f"{PARAM} (m) by obstacle type, types as published."
            + (f" Other types (n < 3 each): {', '.join(g['name'] for g in rest_types)}." if rest_types else ""))
    _image(doc, p_types, width_in=fw("types"))
    types_cap = (f"{PARAM} per obstacle type. Each dot is one obstacle; the black tick is the type mean. "
                 "The grey band is ±LE90 of the wind-turbine discrepancies.")
    if C.types_annotate_over_m:
        types_cap += (f" Discrepancies larger than {C.types_annotate_over_m:g} m are labelled"
                      + (";" if off_scale else "."))
    if off_scale:
        types_cap += (" values beyond the axis (" + "; ".join(f"{r['id']}, {r['v']:+.1f} m" for r in off_scale)
                      + ") are shown as an arrowhead at the edge.")
    cap.add(doc, "Figure", types_cap)

    # 4 Analysis --------------------------------------------------------------
    doc.add_heading("4. Analysis", level=1)
    sites_n3 = [g for g in sites if g["n"] >= 3]
    paras = [
        ("Overall. ",
         f"Across all {allst['n']} obstacles the discrepancy has mean {allst['mean']:+.2f} m, median "
         f"{allst['median']:+.2f} m and LE90 {allst['le90']:.2f} m, ranging from {allst['min']:+.2f} to "
         f"{allst['max']:+.2f} m. {sum(1 for r in rows if r['v'] < 0)} discrepancies are negative "
         f"(CopDEM lower) and {sum(1 for r in rows if r['v'] >= 0)} positive."),
        ("By source. ",
         f"ENR 5.4 (n={enrst['n']}): mean {enrst['mean']:+.2f} m, LE90 {enrst['le90']:.2f} m. AD 2.10 "
         f"(n={adst['n']}): mean {adst['mean']:+.2f} m, LE90 {adst['le90']:.2f} m. The two sets differ in "
         "obstacle type and terrain, so the difference between them says little about either source."),
        ("By site. ",
         f"For the {len(sites_n3)} sites with at least 3 obstacles the mean ranges from "
         f"{min(g['mean'] for g in sites_n3):+.2f} m ({min(sites_n3, key=lambda g: g['mean'])['name']}) to "
         f"{max(g['mean'] for g in sites_n3):+.2f} m ({max(sites_n3, key=lambda g: g['mean'])['name']}). "
         "Within a site the standard deviation is "
         f"{min(g['stdev'] for g in sites_n3):.2f}–{max(g['stdev'] for g in sites_n3):.2f} m, so most of the "
         "variation is between sites rather than within them."),
        ("By obstacle type. ",
         "; ".join(f"{g['name']} (n={g['n']}) mean {g['mean']:+.2f} m" for g in main_types)
         + (f"; {sum(g['n'] for g in rest_types)} further obstacles are of {len(rest_types)} types with n < 3 "
            "each." if rest_types else ".")),
    ]
    if nosurv:
        paras.append(("By survey-report flag. ",
                      f"With a survey report (n={surv['n']}): mean {surv['mean']:+.2f} m, LE90 "
                      f"{surv['le90']:.2f} m. Marked “survey report not available” (n={nosurv['n']}): mean "
                      f"{nosurv['mean']:+.2f} m, LE90 {nosurv['le90']:.2f} m."))
    kinds = {}
    for c in cases:
        kinds.setdefault(c.kind, []).extend(c.ids)
    paras.append(("Major discrepancies. ",
                  f"{len(major)} obstacles have |discrepancy| > {T:g} m; Section 5 examines each."))
    _paras(doc, paras)

    doc.add_heading("Summary", level=2)
    summary = [
        f"Discrepancy {PARAM}, all {allst['n']} obstacles: mean {allst['mean']:+.2f} m, median "
        f"{allst['median']:+.2f} m, LE90 {allst['le90']:.2f} m (ENR 5.4: {enrst['mean']:+.2f} / "
        f"{enrst['le90']:.2f} m; AD 2.10: {adst['mean']:+.2f} / {adst['le90']:.2f} m).",
        f"Site means range from {min(g['mean'] for g in sites_n3):+.2f} to "
        f"{max(g['mean'] for g in sites_n3):+.2f} m (sites with n ≥ 3).",
        f"{len(major)} major discrepancies (> {T:g} m): "
        + "; ".join(f"{len(set(ids))} {KIND_TEXT[k]}" for k, ids in kinds.items()) + " (Section 5).",
        f"Stated uncertainties: CopDEM tile LE90 {min(tile_le90):.2f}–{max(tile_le90):.2f} m; ICAO "
        "requirement Area 1 30 m vertical, 50 m horizontal; "
        + ", ".join(f"Area {a} {AREA_REQ[a][0]:g} m / {AREA_REQ[a][1]:g} m" for a in ad_areas) + ".",
        f"{len(no_hgt)} further AD 2.10 obstacles are published without HGT and are not compared.",
        C.coverage_note,
    ]
    for text in summary:
        bullet(doc, text)

    # 5 Major discrepancies -----------------------------------------------------
    major_section(doc, cap, C, major, cases, case_of, nctx, T, allst["le90"])

    # Annex A CopDEM ------------------------------------------------------------
    doc.add_page_break()
    doc.add_heading("Annex A. Copernicus DEM GLO-30 — main features", level=1)
    for lead, text in [
        ("Type: ", "Digital Surface Model (DSM) — it represents the top of whatever covers the ground "
                   "(buildings, structures, vegetation canopy), not bare earth."),
        ("Source data: ", "TanDEM-X mission (DLR / Airbus), X-band single-pass SAR interferometry. For the "
                          f"tiles used here the radar acquisitions date from {acq_start[:4]} to {acq_stop[:4]}."),
        ("Resolution: ", f"1 arc-second grid spacing (≈ 31 m N–S, ≈ {ew_m:.0f} m E–W at {lat_deg}°N)."),
        ("Reference systems: ", "horizontal WGS 84; vertical EGM2008 geoid."),
        ("Stated accuracy: ", "absolute vertical < 4 m LE90, absolute horizontal < 6 m CE90 (product "
                              "specification); per-tile LE90/LE68 published by the producer, assessed "
                              "against ICESat spaceborne-lidar points (Annex B)."),
        ("Editing: ", "water bodies flattened, spikes and voids filled; buildings and trees are not removed."),
        ("Quality layers: ", "each tile comes with a Height Error Mask (HEM: the interferometric height "
                             "error of each cell, 1 σ), an Editing Mask (EDM: which cells were edited, e.g. "
                             "void infill, smoothing, water flattening) and a Filling Mask (FLM: which external "
                             "DEM filled a void, e.g. SRTM, ASTER, GMTED2010). Section 5 uses all three."),
        ("Distribution: ", "1° × 1° tiles with these auxiliary layers and water body and accuracy masks; "
                           "free and open licence via the Copernicus Data Space Ecosystem and the Copernicus "
                           "DEM AWS open-data bucket."),
    ]:
        bullet(doc, text, lead)

    # Annex B inputs ----------------------------------------------------------
    doc.add_heading("Annex B. Input data and sources", level=1)
    _table(doc, ["Dataset", "Provider / version", "Access", "Use"], [
        ["Copernicus DEM GLO-30 (DGED)", "ESA / Copernicus; Airbus DS from TanDEM-X (DLR)",
         "CDSE Sentinel Hub Process API, demInstance COPERNICUS_30, native EGM2008 heights (egm=false), "
         f"{n_chunks} request chunks over {x0:.2f}–{x1:.2f}°E, {y0:.2f}–{y1:.2f}°N",
         "DEM reading at each obstacle"],
        ["Copernicus DEM GLO-30, official 1° tiles with HEM, EDM, FLM",
         "Same product, official delivery package",
         "Copernicus DEM AWS open-data bucket (copernicus-dem-30m), read remotely",
         "Native 1″ grid, quality layers and slope at the major discrepancies; zoomed-map contours (Section 5)"],
        ["CopDEM tile metadata and Accuracy Mask (ACM)", "Same tiles, official delivery package",
         "Same bucket: <tile>.xml and AUXFILES/<tile>_ACM.kml",
         "Per-tile accuracy, acquisition period (tiles table below)"],
        ["VFR AIP Serbia/Montenegro ENR 5.4", "SMATSA llc, AIRAC AMDT 3/26 (16 APR 2026)",
         "Eurocontrol EAD Basic (registered access); PDF VFR_LY_ENR_5_4_en_2026-04-16.pdf",
         "En-route obstacle position, ELEV, HGT, type, survey-report flag"],
        ["VFR AIP Serbia/Montenegro GEN 2.1 §4.2", "SMATSA llc", "EAD Basic",
         "Vertical reference of ENR 5.4 data (EGM96)"],
        [f"SMATSA eAIP AD 2.10, {', '.join(icaos)}", f"SMATSA llc, {ad210.EAIP_EDITION}",
         "smatsa.rs eAIP, public HTML pages LY-AD-2.<ICAO>-en-GB.html",
         "Aerodrome obstacle position, ELEV, HGT, type, area"],
        ["SMATSA eAIP GEN 2.1 §4.2", f"SMATSA llc, {ad210.EAIP_EDITION}", "smatsa.rs eAIP",
         "Vertical reference of AD 2.10 data (EGM96)"],
        ["SRTM GL1 v3 (1″, void-filled)", "NASA / NGA; acquired 11–22 Feb 2000",
         "OpenTopography public bucket (SRTM_GL1), read remotely", "Annex D; Section 5 evidence"],
        ["GEM-15 v1.1 (experimental) DSM and DTM, 15 m", "Google (CC BY 4.0: “This dataset is produced by "
         "Google”)", "Public bucket climate-and-sustainability/gem-15_v1.1.0, read remotely",
         "Annex D; Section 5 evidence"],
        ["EGM96 and EGM2008 geoid grids", "NGA, via PROJ data (pyproj)", "PROJ network grids",
         "EGM96 → EGM2008 conversion of obstacle and SRTM heights"],
        ["ESRI World Imagery; ESRI World Boundaries and Places", "Esri (ArcGIS Online)",
         "XYZ tile services, in QGIS", "Background of the maps"],
    ], col_widths_cm=[3.6, 3.6, 5.6, 3.6])
    cap.add(doc, "Table", "Input datasets.")
    doc.add_paragraph(
        f"CopDEM tiles used. The DEM was retrieved as a seamless mosaic; the table lists the {len(tiles)} "
        "official 1° × 1° tiles that contain at least one obstacle, i.e. the tiles from which every DEM "
        "reading in this report originates. Accuracy figures are the producer's own per-tile values from "
        "the tile metadata (productQuality) and Accuracy Mask; their reference is ICESat — NASA's Ice, "
        "Cloud and land Elevation Satellite (GLAS spaceborne lidar) — with the number of valid ICESat "
        "points in the tile given in the table.")
    _table(doc,
           ["Tile", "n", "LE90 (m)", "LE68 (m)", "Ref.", "ICESat points", "Assessed",
            "TDX acq.", "TanDEM-X acquisition period", "Quality"],
           [[tile_short(t), t["n_obstacles"], f"{float(t['le90_m']):.2f}", f"{float(t['le68_m']):.2f}",
             "ICESat lidar", f"{int(t['icesat_points']):,}", t["date_of_analysis"], t["n_tdx_acquisitions"],
             f"{t['acq_start'][:7]}–{t['acq_stop'][:7]}", t["quality_remark"]] for t in tiles],
           col_widths_cm=[1.7, 0.9, 1.2, 1.2, 1.6, 1.4, 2.0, 1.1, 3.3, 1.8])
    eg = max(tiles, key=lambda t: int(t["n_obstacles"]))
    cap.add(doc, "Table", f"Copernicus DEM GLO-30 tiles used (e.g. {tile_short(eg)} = {eg['tile']}). "
                          "LE90/LE68: absolute vertical accuracy at 90 % / 68 %, assessed by the producer "
                          "against ICESat lidar points (Ref.: accuracy reference dataset). n: obstacles in "
                          "the tile. TDX acq.: number of TanDEM-X acquisitions used.")

    # Annex C processing ------------------------------------------------------
    doc.add_heading("Annex C. Processing steps", level=1)
    for lead, text in [
        ("En-route obstacles. ", f"Parse the ENR 5.4 PDF text, section {C.aip_section}; split rows on the "
         "LY_OBST_NNNN designation; read type, coordinates (DMS), ELEV/HGT (ft), lighting and the “survey "
         f"report not available” remark. {len(enr)} of {len(enr)} rows parsed, 0 errors."),
        ("Aerodrome obstacles. ", f"Read the AD 2.10 tables of the eAIP AD 2 page of {ad_names(C)} row by row; "
         "keep the rows that publish both ELEV and HGT; count rows with HGT “Data not AVBL” and "
         f"cross-reference rows without using them. {len(ad)} obstacles compared, 0 parse errors."),
        ("Base elevation. ", "Convert ft → m (× 0.3048); base = ELEV − HGT."),
        ("Vertical datum. ", "Convert each base elevation from EGM96 to EGM2008 with PROJ (EGM96 height → "
         "WGS 84 ellipsoidal height → EGM2008 height) at the obstacle position."),
        ("DEM retrieval. ", f"Request CopDEM GLO-30 for the {C.name} bounding box from the CDSE Sentinel Hub "
         f"Process API in {n_chunks} chunks (≤ 2490 × 2490 px, ≈ 30 m grid, bilinear resampling, native "
         "EGM2008), cached as GeoTIFFs."),
        ("Sampling. ", "Bilinearly interpolate the DEM at each obstacle coordinate from the native chunk "
         "files (not from the display mosaic)."),
        ("Discrepancy. ", "CopDEM reading − obstacle base (EGM2008), per obstacle."),
        ("One obstacle set. ", "Merge the ENR 5.4 and AD 2.10 results; check that no AD 2.10 obstacle lies "
         "within 50 m of an ENR 5.4 obstacle, so none is counted twice."),
        ("Tile metadata. ", "For each 1° tile containing an obstacle, read LE90/LE68, ICESat point count, "
         "analysis date, TanDEM-X acquisition count and period from the official tile metadata and Accuracy "
         "Mask; check that XML and KML LE90 agree."),
        ("Statistics. ", "n, mean, median, standard deviation, LE68, LE90 (nearest-rank percentiles of "
         "|discrepancy|), min, max — overall, by source, aerodrome, site, obstacle type"
         + (" and survey-report flag" if nosurv else "") + "."),
        ("Other elevation models. ", "Sample SRTM GL1 (converted EGM96 → EGM2008) and GEM-15 DSM and DTM "
         "bilinearly at every obstacle, from the producers' cloud-optimised GeoTIFFs, without resampling; "
         "difference to the obstacle base as for CopDEM (Annex D)."),
        ("Major discrepancies. ", f"For |discrepancy| > {T:g} m, read the official CopDEM tile at its native "
         "1″ grid with its HEM, EDM and FLM layers: value, quality codes and slope (Horn, 3 × 3 cells) at the "
         "obstacle, CopDEM range within 30 m, and the distance to the nearest CopDEM cell and GEM-15 DTM "
         "cell within ±1 m of the published base (search radius 300 m)."),
        ("Map figures. ", f"Render the maps headless from the QGIS project {C.qgs_name} (project CRS "
         "EPSG:3857) with PyQGIS: ESRI World Imagery, ESRI Boundaries and Places, obstacle points. Zoomed "
         "maps: 400 m × 400 m around each major discrepancy, with CopDEM contours derived from the native "
         "tile (resampled bilinearly to 5 m for smooth lines only)."),
        ("Outputs. ", "This report; CSV/GeoJSON of all per-obstacle values and of the major-discrepancy "
         f"diagnostics; QGIS project {C.qgs_name} with all these layers. Reproducible with python "
         f"{C.run_script}."),
    ]:
        numbered(doc, text, lead)

    # Annex D other DEMs -----------------------------------------------------------
    ref_annex(doc, cap, C, rows, enr, ad, sites, p_ref)

    out = (output_dir or w.OUTPUT_DIR) / C.out_name
    doc.save(out)
    print(f"wrote {out}")
    return out


KIND_TEXT = {"surface": "where the surface model reads structures, buildings or trees",
             "fill": "where the CopDEM cell is a void fill from another DEM",
             "aip": "where the published values are inconsistent with the ground in every elevation model",
             "unresolved": "unresolved"}


def major_section(doc, cap, C, major, cases, case_of, nctx, T, le90):
    import json
    doc.add_heading(f"5. Major discrepancies (more than {T:g} m)", level=1)
    doc.add_paragraph(
        f"{len(major)} obstacles have |discrepancy| > {T:g} m. The threshold is set per country above the "
        f"overall LE90 ({le90:.2f} m), so that it picks out the tail of the distribution rather than the "
        "bulk. For each, the following evidence was collected (Annex C, step 12):")
    for lead, text in [
        ("Other elevation models. ", "SRTM GL1 (radar, February 2000) and Google GEM-15 (optical stereo, "
         "mainly 2022–2024; a surface model DSM and a bare-earth model DTM), read at the same coordinate "
         "(Annex D). Agreement of models from different sensors and dates makes a CopDEM artefact unlikely; "
         "a bare-earth model separates ground from structures."),
        ("CopDEM quality layers. ", "Height error (HEM) and editing/filling codes (EDM, FLM) of the CopDEM "
         "cell: whether the value is a TanDEM-X measurement or filled from another source."),
        ("Terrain and position. ", "slope, the CopDEM range within 30 m (the rounding of a 1″ coordinate) "
         "and the distance to the nearest ground at the published base height — if no such ground is near, "
         "a coordinate error cannot explain the discrepancy."),
        ("Imagery. ", "zoomed maps on ESRI World Imagery with CopDEM contours. The imagery date is not "
         "stated by the provider and may differ from all elevation models."),
    ]:
        bullet(doc, text, lead)
    doc.add_paragraph(
        "None of this evidence is a survey. Where the elevation models agree with each other and not with "
        "the published base, the data cannot tell which published value — ELEV, HGT or the coordinate — is "
        "at fault; the text says so. Confidence is stated per case.")

    rel = lambda r, k: float(r[k])
    _table(doc, ["ID", "Type", "Base (m)", "CopDEM", "SRTM", "GEM DSM", "GEM DTM", "Likely cause"],
           [[r["id"], TYPE_DISPLAY.get(r["obstacle_type"], r["obstacle_type"]),
             f"{rel(r, 'elev_base_egm2008_m'):.1f}", f1(rel(r, "error_single_m")), f1(rel(r, "error_srtm_m")),
             f1(rel(r, "error_gem_dsm_m")), f1(rel(r, "error_gem_dtm_m")), case_of[r["id"]].cause]
            for r in major],
           col_widths_cm=[2.9, 1.8, 1.4, 1.3, 1.2, 1.3, 1.3, 5.2])
    cap.add(doc, "Table", "Major discrepancies: each elevation model's reading minus the published obstacle "
                          "base (m, EGM2008), and the likely cause (see the case texts below).")
    # HEM has no value (nodata -32767) where the cell is filled from another DEM
    hem = lambda r: f"{float(r['hem_m']):.2f}" if r["hem_m"] and float(r["hem_m"]) > -1000 else "–"
    _table(doc, ["ID", "HEM (m)", "EDM / FLM", "Slope (°)", "CopDEM within 30 m", "Ground at base height"],
           [[r["id"], hem(r), f"{float(r['edm']):g} / {float(r['flm']):g}", f"{float(r['slope_deg']):.1f}",
             f"{float(r['copdem_r30_min_m']) - rel(r, 'elev_base_egm2008_m'):+.1f} to "
             f"{float(r['copdem_r30_max_m']) - rel(r, 'elev_base_egm2008_m'):+.1f}",
             (f"{float(r['copdem_match_m']):.0f} m" if r["copdem_match_m"] else "none within 300 m")]
            for r in major],
           col_widths_cm=[3.0, 1.7, 2.0, 1.7, 3.6, 4.4])
    cap.add(doc, "Table", "CopDEM evidence at the major discrepancies, from the official tile at its native 1″ "
                          "grid. HEM: height error of the cell (1 σ). EDM / FLM: editing / filling code "
                          "(1 / 2 = an unedited TanDEM-X measurement; 2 / 6 = void filled from GMTED2010). "
                          "CopDEM within 30 m: range relative to the base. Ground at base height: distance "
                          "to the nearest CopDEM cell within ±1 m of the published base.")

    steps = json.loads((CHART_DIR / f"{C.code}_zoom_contours.json").read_text(encoding="utf-8"))
    for c in cases:
        doc.add_heading(c.title, level=2)
        for text in c.text(nctx):
            doc.add_paragraph(text)
        p = doc.add_paragraph()
        p.add_run("Confidence: ").bold = True
        p.add_run(c.confidence + ".")
        ids = [r["id"] for r in major if r["id"] in c.ids]
        per_row = 2 if len(ids) <= 2 else 3
        # text block is 6.0 in wide: 3 x 1.9 in (+ spaces) per row, or 2 x 2.9 in
        _image_grid(doc, [_jpg(CHART_DIR / f"{C.code}_zoom_{i}.png") for i in ids], per_row,
                    2.9 if per_row == 2 else 1.9)
        ints = sorted({steps[i] for i in ids})
        cap.add(doc, "Figure",
                ("Zoomed map" if len(ids) == 1 else f"Zoomed maps ({', '.join(ids)})") + ", 400 m × 400 m. "
                "The compared obstacle is the large dot (red: CopDEM lower than its base, blue: higher), other "
                "obstacles are yellow; cyan lines are CopDEM contours every "
                + " or ".join(f"{v:g}" for v in ints) + " m. ESRI World Imagery.")

    doc.add_heading("Overview", level=2)
    kinds = {}
    for c in cases:
        kinds.setdefault(c.kind, []).extend(c.ids)
    for k, ids in kinds.items():
        bullet(doc, f"{', '.join(ids)}.", f"{len(ids)} {KIND_TEXT[k]}: ")
    doc.add_paragraph(
        "With the evidence available, no case points to an error in a TanDEM-X measurement. The "
        "discrepancies come from what a surface model measures (structures, buildings, trees), from one "
        "void-filled cell, or from published obstacle values that disagree with the ground as every "
        "elevation model sees it; for the last group the published ELEV and HGT, and the coordinates, "
        "would need to be checked against the obstacle surveys.")


def ref_annex(doc, cap, C, rows, enr, ad, sites, p_ref):
    doc.add_heading("Annex D. Comparison with SRTM and Google GEM-15", level=1)
    doc.add_paragraph(
        "The comparison of Sections 3–4 is repeated with two other elevation models, read at the same "
        "obstacle coordinates in the same way (bilinear between cell centres, on EGM2008). Each "
        "difference is again between a model and the published obstacle base, not an accuracy of either.")
    _table(doc, ["", "CopDEM GLO-30", "SRTM GL1 v3", "GEM-15 v1.1 DSM", "GEM-15 v1.1 DTM"], [
        ["Measures", "Surface (DSM)", "Surface (DSM)", "Surface (DSM): mean of the native heights in the 15 m "
         "cell", "Bare earth (DTM)"],
        ["Source", "TanDEM-X X-band radar interferometry", "C-band radar interferometry (Space Shuttle)",
         "Sub-metre optical stereo imagery (mainly Pléiades Neo)",
         "Machine-learning model from SAR, GEDI lidar, imagery and GEM-15 heights"],
        ["Acquired", "2011–2014", "11–22 Feb 2000", "Up to 2024, mainly 2022–2024; no per-cell date",
         "As DSM; inputs up to 2026"],
        ["Grid", "1″ (≈ 30 m)", "1″ (≈ 30 m)", "15 m (UTM)", "15 m (UTM)"],
        ["Vertical datum", "EGM2008", "EGM96, converted to EGM2008", "EGM2008", "EGM2008"],
        ["Stated accuracy", "< 4 m LE90 (spec.); tile LE90 in Annex B",
         "16 m LE90 (mission spec.); ≈ 6 m LE90 measured over Eurasia (Rodríguez et al., 2006)",
         "RMSE 4.45 m vs aerial lidar (producer)", "RMSE ≈ 1.9–2.2 m vs aerial lidar (producer; model "
         "trained on US lidar)"],
    ], col_widths_cm=[2.4, 3.2, 3.4, 3.7, 3.7])
    cap.add(doc, "Table", "The elevation models compared. GEM-15: Batchu et al. (2026), EarthArXiv, "
                          "doi:10.31223/X55N75; experimental dataset.")

    hdr = ["", "n", "mean", "median", "stdev", "LE68", "LE90", "min", "max"]

    def srow(label, s):
        return [label, str(s["n"]), f1(s["mean"]), f1(s["median"]), f2(s["stdev"]),
                f2(s["le68"]), f2(s["le90"]), f1(s["min"]), f1(s["max"])]
    tab = []
    for subset, sname in ((rows, "all"), (enr, "ENR 5.4"), (ad, "AD 2.10")):
        for k, label, *_ in REF:
            tab.append(srow(f"{label}, {sname}", stats([float(r[k]) for r in subset if r[k] != ""])))
    _table(doc, hdr, tab, col_widths_cm=[4.6, 1.0, 1.4, 1.4, 1.3, 1.3, 1.3, 1.4, 1.4])
    cap.add(doc, "Table", "Each model's reading minus the published obstacle base (m), all obstacles and by "
                          "source.")

    groups = []
    for g in [{"name": "All obstacles", "n": len(rows)}] + [{"name": s["name"], "n": s["n"]} for s in sites
                                                              if s["n"] >= 3]:
        sub = rows if g["name"] == "All obstacles" else [r for r in rows if r["site"] == g["name"]]
        g["means"] = {k: st.mean(float(r[k]) for r in sub) for k, *_ in REF}
        groups.append(g)
    chart_ref_means(groups, p_ref)
    f_ref = cap.next("Figure")
    t_ref = cap.next("Table")
    doc.add_paragraph(f"Mean per site (Table {t_ref}, Figure {f_ref}):")
    _table(doc, ["Site", "n"] + [label for _, label, *_ in REF],
           [[g["name"], str(g["n"])] + [f1(g["means"][k]) for k, *_ in REF] for g in groups],
           col_widths_cm=[4.6, 1.0, 2.6, 2.6, 2.6, 2.6])
    cap.add(doc, "Table", "Mean of each model's reading minus the published obstacle base (m), per site with at "
                          "least 3 obstacles.")
    _image(doc, p_ref, width_in=6.2)
    cap.add(doc, "Figure", "Mean of each model's reading minus the published obstacle base, per site "
                           f"(values in Table {t_ref}).")

    # observations, all numbers from the data
    d = lambda r, a, b: float(r[a]) - float(r[b])
    open_g = [r for r in rows if r["obstacle_type"] == "Wind turbine"]
    s_c = stats([d(r, "srtm_egm2008_m", "dem_single_egm2008_m") for r in open_g])
    s_t = stats([d(r, "srtm_egm2008_m", "gem_dtm_m") for r in open_g])
    s_ct = stats([d(r, "dem_single_egm2008_m", "gem_dtm_m") for r in open_g])
    same = [r for r in rows if abs(float(r["gem_dsm_m"]) - float(r["gem_dtm_m"])) < 0.01
            and abs(float(r["gem_dsm_p95_m"]) - float(r["gem_dsm_p5_m"])) < 0.01]
    ad_dsm_dtm = stats([d(r, "gem_dsm_m", "gem_dtm_m") for r in ad])
    items = [
        ("Open ground. ",
         f"At the {len(open_g)} wind turbines (open ground, little vegetation or building around the base) "
         f"CopDEM and GEM-15 DTM agree to {s_ct['mean']:+.2f} m on average (stdev {s_ct['stdev']:.2f} m). SRTM "
         f"reads {s_c['mean']:+.2f} m relative to CopDEM (stdev {s_c['stdev']:.2f} m) and {s_t['mean']:+.2f} m "
         "relative to GEM-15 DTM."
         + (" An offset this consistent over open ground is within SRTM's stated absolute accuracy and most "
            "likely a regional offset of SRTM; its statistics against the obstacle base are shifted by it."
            if abs(s_c["mean"]) > 1.5 and s_c["stdev"] < abs(s_c["mean"]) / 2 else
            " The spread is wide for a uniform offset; part of the difference may be a regional offset of "
            "SRTM, part local (terrain, construction since 2000)." if abs(s_c["mean"]) > 1.5 else "")),
        ("Built-up sites. ",
         f"At the aerodrome obstacles GEM-15 DSM reads on average {ad_dsm_dtm['mean']:+.2f} m above GEM-15 DTM: "
         "its 15 m cells contain buildings, fences and trees, which the bare-earth model removes. Of the four "
         "models only the DTM aims at the ground that the obstacle base refers to; it is a model output, "
         "trained on US lidar, with a stated RMSE of about 2 m, so it is supporting evidence, not a reference."),
        ("Cells without surface detail. ",
         f"At {len(same)} of the {len(rows)} obstacles GEM-15 DSM equals its DTM and has no spread within the "
         "cell; there GEM-15 carries no independent surface information, and its DSM and DTM count as one "
         "reading."),
        ("Independence. ",
         "GEM-15 discards native heights that differ by more than 50 m from CopDEM GLO-30 when it builds the "
         "15 m grid, and its DTM model uses GEM-15 heights as input. Agreement between GEM-15 and CopDEM is "
         "therefore not fully independent evidence; differences of up to 50 m, which covers every discrepancy "
         "in this report, are not affected by that filter."),
        ("Dates. ",
         "SRTM predates CopDEM by more than a decade and GEM-15 follows it by about a decade; a structure or "
         "earthwork that appears in only some of the models can be dated that way"
         + (" (the Ada Bridge, absent from SRTM, Section 5)." if C.slug == "serbia" else ".")),
    ]
    _paras(doc, items)


if __name__ == "__main__":
    build(COUNTRIES[sys.argv[1]] if len(sys.argv) > 1 else SERBIA)
