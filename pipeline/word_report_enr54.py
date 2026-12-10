#!/usr/bin/env python3
"""Word report for the SMATSA AIP ENR 5.4 countries (Serbia, Montenegro):
CopDEM GLO-30 reading vs. AIP obstacle base. One template, one Country
config per country (SERBIA, MONTENEGRO below); build(country).

A dry comparison of two datasets, each with its stated uncertainty - not a
validation of either. Single-cell comparison only (no 5x5-window analysis).
Structure:
  Document history (table without header row, DOC_HISTORY)
  1  Scope: what is compared, stated uncertainties table, interpretation caveats
  2  Method
  3  Results (Figure 1 = QGIS map rendered by render_qgis_figure.py; histogram;
     per-type and per-wind-farm dot plots)
  4  Analysis and summary (factual, no attribution of discrepancies)
  Annex A  Copernicus DEM GLO-30 - main features
  Annex B  Input data and sources, incl. the CopDEM 1x1 deg tiles used and
           their producer-stated accuracy (assessed against ICESat lidar)
  Annex C  Processing steps

Figure numbers are real Word SEQ fields ("Figure {SEQ Figure}"), so Word can
build a list of figures / update numbering.

Inputs per country: data/obstacles/<country>/obstacles_dem_diff.csv,
data/copdem_tile_metadata/<country>_tiles.csv (copdem_tile_metadata.py),
reports/word/_charts/<code>_qgis_map.png (render_qgis_figure.py), all made by
pipeline/run_<country>.py.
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
                xlim=None):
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
    fig, ax = plt.subplots(figsize=(6.6, 0.62 * n + 1.25), dpi=170)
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
              loc="upper center", bbox_to_anchor=(0.5, -0.9 / (0.62 * n + 1.25) - 0.08),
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
                 ("2026-12-10", AUTHOR, "CopDEM reading corrected to bilinear interpolation as stated in Annex C (it was the value of the cell containing the obstacle); all results updated")],
    fig_widths_in={"map": 3.3, "hist": 6.2, "types": 4.25, "farms": 3.55},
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
    coverage_note="The comparison covers mainly flat lowland wind-farm sites and does not describe "
                  "other terrain in Serbia.",
    dem_bbox=(18.80, 41.85, 23.05, 46.20),
    big_threshold_m=5.0, types_xlim=(-6, 25), types_annotate_over_m=10,
)

MONTENEGRO = Country(
    name="Montenegro", code="mne", slug="montenegro",
    doc_history=[("2026-08-11", AUTHOR, "first version"), ("2026-12-02", AUTHOR, "update"),
                 ("2026-12-10", AUTHOR, "aerodrome obstacles (AD 2.10) of LYPG and LYTV added, Section 5"),
                 ("2026-12-10", AUTHOR, "CopDEM reading corrected to bilinear interpolation as stated in Annex C (it was the value of the cell containing the obstacle); all results updated")],
    fig_widths_in={"map": 3.4, "hist": 4.02, "types": 6.2, "farms": 6.2},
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
                  "hill ridge near the coast (Možura) — and does not describe other terrain in Montenegro.",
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


def ad210_section(doc, cap, C, enr_tiles):
    from PIL import Image
    A = ad210_load(C)
    rows, no_hgt, xref = A["rows"], A["no_hgt"], A["xref"]
    icaos = [icao for icao, _ in ad210.AERODROMES[C.slug]]
    allst = stats([r["v"] for r in rows])
    groups = group_stats(rows, lambda r: r["group"])
    groups.sort(key=lambda g: g["name"])
    rows_by_group = {}
    for r in rows:
        rows_by_group.setdefault(r["group"], []).append(r)
    areas = sorted({r["area"][0] for r in rows})            # "2", "3"
    T = C.big_threshold_m
    big = sorted([r for r in rows if abs(r["v"]) > T], key=lambda r: -abs(r["v"]))
    geoid = [float(r["geoid_correction_m"]) for r in rows]
    nosurv = [r for r in rows if r["survey_report_available"] == "False"]
    enr_xref = sorted({x["id"] for x in xref if x["id"].startswith("LY_OBST_")})
    ids_all = [r["id"] for r in rows] + [r["id"] for r in no_hgt]
    dup = sorted({i for i in ids_all if ids_all.count(i) > 1})
    ad_tiles = A["tiles"]
    enr_tile_ids = {t["tile"] for t in enr_tiles}

    doc.add_heading("5. Aerodrome obstacles (AD 2.10)", level=1)
    doc.add_paragraph(
        f"This section applies the comparison of Section 2 to the obstacles published for {ad_names(C)} in "
        f"AD 2.10 “Aerodrome obstacles” of the SMATSA eAIP ({ad210.EAIP_EDITION}). AD 2.10 lists obstacles in "
        "Area 2 (sub-areas 2a, 2b and 2c) and in Area 3 of each aerodrome, each with its elevation (ELEV) and "
        "height above ground (HGT); the obstacle base is derived as ELEV − HGT, as for ENR 5.4. Only rows that "
        f"publish both values are compared (Table {cap.next('Table')}).")
    cnt = []
    for icao in icaos:
        cnt.append([f"{icao} {dict(ad210.AERODROMES[C.slug])[icao]}",
                    str(sum(1 for r in rows if r["aerodrome"] == icao)),
                    str(sum(1 for r in no_hgt if r["aerodrome"] == icao)),
                    str(sum(1 for r in xref if r["aerodrome"] == icao))])
    cnt.append(["Total", str(len(rows)), str(len(no_hgt)), str(len(xref))])
    _table(doc, ["Aerodrome", "ELEV and HGT (compared)", "ELEV only, HGT not available",
                 "Cross-references"], cnt, col_widths_cm=[4.6, 3.6, 3.8, 3.4])
    cap.add(doc, "Table", "AD 2.10 obstacle rows per aerodrome. A cross-reference row points to an obstacle "
                          "listed elsewhere (ENR 5.4, or the other area table of the same aerodrome) and is "
                          "not counted again.")
    notes = []
    if enr_xref:
        notes.append(f"The ENR 5.4 obstacles referenced from AD 2.10 ({', '.join(enr_xref)}) are part of "
                     "Sections 3–4.")
    if dup:
        notes.append(f"{', '.join(dup)} is published twice, for two different obstacles; only the row with "
                     "HGT is compared.")
    by_area = {a: [r for r in rows if r["area"][0] == a] for a in areas}
    notes.append(f"All compared obstacles are in Area {areas[0]}." if len(areas) == 1 else
                 "Compared obstacles by area: " + "; ".join(f"Area {a}: {len(v)}" for a, v in by_area.items())
                 + ".")
    doc.add_paragraph(" ".join(notes))

    # stated uncertainties --------------------------------------------------
    doc.add_heading("Stated uncertainties of the aerodrome obstacle data", level=2)
    def res_txt(rs, key, unit_whole, unit_dec):
        vals = sorted({float(r[key]) for r in rs})
        return " or ".join((unit_whole if v >= 1 else unit_dec) for v in vals)
    unc = [
        ["Vertical"] + [f"ICAO data-quality requirement: {AREA_REQ[a][0]:g} m (90 % confidence). ELEV and "
                        f"HGT published in {res_txt(by_area[a], 'elev_resolution_ft', 'whole feet', '0.1 ft')}."
                        for a in areas],
        ["Horizontal"] + [f"ICAO requirement: {AREA_REQ[a][1]:g} m (90 %). Coordinates published to "
                          f"{res_txt(by_area[a], 'coord_resolution_arcsec', '1″', '0.1″')}." for a in areas],
        ["Height reference"] + ["EGM96 geoid (eAIP GEN 2.1 §4.2); converted to EGM2008 here." for a in areas],
        ["Survey report"] + [
            (f"{sum(1 for r in by_area[a] if r['survey_report_available'] == 'False')} obstacles marked "
             "“survey report not available”." if any(r["survey_report_available"] == "False" for r in by_area[a])
             else "None is marked “survey report not available”.") for a in areas],
    ]
    wcol = 13.2 / len(areas)
    _table(doc, [""] + [f"Area {a}" + (" (2a, 2b, 2c)" if a == "2" else "") for a in areas], unc,
           col_widths_cm=[2.6] + [wcol] * len(areas))
    cap.add(doc, "Table", "Stated uncertainties of the AD 2.10 obstacle data. CopDEM as in Table 1.")
    tl = "; ".join(f"{tile_short(t)} LE90 {float(t['le90_m']):.2f} m" for t in ad_tiles)
    in_b = all(t["tile"] in enr_tile_ids for t in ad_tiles)
    doc.add_paragraph(
        f"The CopDEM readings come from {len(ad_tiles)} tile{'s' if len(ad_tiles) > 1 else ''} ({tl})"
        + (", listed in Annex B." if in_b else ".")
        + f" The EGM96→EGM2008 conversion applied per obstacle is {min(geoid):+.2f} to {max(geoid):+.2f} m. "
        "The caveats in Section 1 apply here too; in addition, many aerodrome obstacles (fences, signs, "
        "poles, small buildings) are much smaller than a CopDEM cell (≈ 30 m).")

    # results ----------------------------------------------------------------
    doc.add_heading("Results", level=2)
    hdr = ["", "n", "mean", "median", "stdev", "LE68", "LE90", "min", "max"]
    srow = lambda label, s: [label, str(s["n"]), f1(s["mean"]), f1(s["median"]), f2(s["stdev"]),
                             f2(s["le68"]), f2(s["le90"]), f1(s["min"]), f1(s["max"])]
    tab_rows = [srow("All aerodrome obstacles", allst)]
    for icao in icaos:
        tab_rows.append(srow(icao, stats([r["v"] for r in rows if r["aerodrome"] == icao])))
    tab_rows += [srow(g["name"], g) for g in groups]
    if nosurv:
        surv = [r["v"] for r in rows if r["survey_report_available"] == "True"]
        tab_rows += [srow("Survey report available", stats(surv)),
                     srow("Survey report not available", stats([r["v"] for r in nosurv]))]
    _table(doc, hdr, tab_rows, col_widths_cm=[4.6, 1.0, 1.4, 1.4, 1.3, 1.3, 1.3, 1.4, 1.4])
    cap.add(doc, "Table", f"Summary statistics of {PARAM} (m), AD 2.10 obstacles, by aerodrome and area.")

    f_map = cap.next("Figure")
    doc.add_paragraph(f"Figure {f_map} shows the compared obstacles at each aerodrome; Figure {f_map + 1} "
                      "every discrepancy by aerodrome and area.")
    jpgs = []
    for icao in icaos:
        png = CHART_DIR / f"{C.code}_ad210_{icao}_map.png"
        if not png.exists():
            raise FileNotFoundError(f"{png} missing - run `python {C.run_script} figure` first")
        jpg = png.with_suffix(".jpg")
        Image.open(png).convert("RGB").save(jpg, quality=85, optimize=True)
        jpgs.append(jpg)
    _two_images(doc, jpgs, 2.9)
    cap.add(doc, "Figure", "AD 2.10 obstacles compared (yellow), " + ", ".join(
        f"{'left' if i == 0 else 'right'}: {icao}" for i, icao in enumerate(icaos))
        + ". ESRI World Imagery with the ESRI World Boundaries and Places overlay; rendered with "
        f"the QGIS project {C.qgs_name}.")
    p_groups = CHART_DIR / f"{C.code}_ad210_groups.png"
    # label only far outliers; clustered labels near the threshold overlap (all are in the table)
    ann = 2 * T if 0 < sum(1 for r in rows if abs(r["v"]) > 2 * T) <= 6 else None
    chart_strip(groups, p_groups, annotate_abs_over=ann, rows_by_group=rows_by_group)
    w.add_image(doc, p_groups)
    cap.add(doc, "Figure", f"{PARAM} per aerodrome and area, AD 2.10 obstacles. Each dot is one obstacle; "
                           "the black tick is the group mean."
            + (f" Discrepancies larger than {ann:g} m are labelled." if ann else ""))

    types = group_stats(rows, lambda r: r["obstacle_type"])
    main_types = [g for g in types if g["n"] >= 3]
    rest = [g for g in types if g["n"] < 3]
    type_rows = [[g["name"], str(g["n"]), f1(g["mean"]), f1(g["median"]), f2(g["stdev"]), f2(g["le90"]),
                  f1(g["min"]), f1(g["max"])] for g in main_types]
    if rest:
        rv = [v for g in rest for v in g["values"]]
        s = stats(rv)
        type_rows.append([f"Other types ({len(rest)})", str(s["n"]), f1(s["mean"]), f1(s["median"]),
                          f2(s["stdev"]), f2(s["le90"]), f1(s["min"]), f1(s["max"])])
    _table(doc, ["Obstacle type", "n", "mean", "median", "stdev", "LE90", "min", "max"], type_rows,
           col_widths_cm=[3.8, 1.1, 1.4, 1.4, 1.3, 1.3, 1.4, 1.4])
    cap.add(doc, "Table", f"{PARAM} (m) by obstacle type, AD 2.10 obstacles, types as published."
            + (f" Other types (n < 3 each): {', '.join(g['name'] for g in rest)}." if rest else ""))

    # analysis ---------------------------------------------------------------
    doc.add_heading("Analysis", level=2)
    paras = [
        ("Overall. ",
         f"Across all {allst['n']} AD 2.10 obstacles the discrepancy has mean {allst['mean']:+.2f} m, median "
         f"{allst['median']:+.2f} m and LE90 {allst['le90']:.2f} m, ranging from {allst['min']:+.2f} to "
         f"{allst['max']:+.2f} m. {sum(1 for r in rows if r['v'] < 0)} discrepancies are negative "
         f"(CopDEM lower) and {sum(1 for r in rows if r['v'] >= 0)} positive."),
        ("By aerodrome and area. ",
         "; ".join(f"{g['name']} (n={g['n']}) mean {g['mean']:+.2f} m, median {g['median']:+.2f} m, "
                   f"stdev {g['stdev']:.2f} m" if g["n"] > 1 else f"{g['name']} (n=1) {g['mean']:+.2f} m"
                   for g in groups) + "."),
        ("By obstacle type. ",
         "; ".join(f"{g['name']} (n={g['n']}) mean {g['mean']:+.2f} m" for g in main_types)
         + (f"; the other {sum(g['n'] for g in rest)} obstacles are of {len(rest)} types with n < 3 each."
            if rest else ".")),
    ]
    if nosurv:
        sv = stats([r["v"] for r in rows if r["survey_report_available"] == "True"])
        ns = stats([r["v"] for r in nosurv])
        paras.append(("By survey-report flag. ",
                      f"With a survey report (n={sv['n']}): mean {sv['mean']:+.2f} m, LE90 {sv['le90']:.2f} m. "
                      f"Marked “survey report not available” (n={ns['n']}, all at "
                      f"{', '.join(sorted({r['aerodrome'] for r in nosurv}))}): mean {ns['mean']:+.2f} m, "
                      f"LE90 {ns['le90']:.2f} m."))
    if big:
        comp = {}
        for r in big:
            by_type = comp.setdefault(r["group"], {})
            by_type[r["obstacle_type"]] = by_type.get(r["obstacle_type"], 0) + 1
        big_txt = (f"{len(big)} obstacle{'s have' if len(big) > 1 else ' has'} |discrepancy| > {T:g} m "
                   f"(Table {cap.next('Table')}) — "
                   + "; ".join(f"{g}: " + ", ".join(f"{t} {n}" for t, n in ts.items())
                               for g, ts in comp.items()) + ".")
    else:
        big_txt = f"No obstacle has |discrepancy| > {T:g} m."
    paras.append(("Largest discrepancies. ", big_txt))
    for lead, text in paras:
        p = doc.add_paragraph()
        p.add_run(lead).bold = True
        p.add_run(text)
    if big:
        _table(doc, ["ID", "Type", "Area", "ELEV (ft)", "HGT (ft)", "Base (m)", "CopDEM (m)", "Discr. (m)"],
               [[r["id"], r["obstacle_type"], r["area"], f"{float(r['elev_top_amsl_ft']):g}",
                 f"{float(r['height_agl_ft']):g}", f"{float(r['elev_base_egm2008_m']):.1f}",
                 f"{float(r['dem_single_egm2008_m']):.1f}", f1(r["v"])] for r in big],
               col_widths_cm=[3.4, 2.2, 1.1, 1.6, 1.6, 1.6, 1.8, 1.7])
        cap.add(doc, "Table", f"AD 2.10 obstacles with |discrepancy| > {T:g} m. ELEV and HGT as published; "
                              "base and CopDEM on EGM2008.")

    doc.add_heading("Summary", level=2)
    summary = [
        f"Discrepancy {PARAM}, all {allst['n']} AD 2.10 obstacles of {', '.join(icaos)}: mean "
        f"{allst['mean']:+.2f} m, median {allst['median']:+.2f} m, LE90 {allst['le90']:.2f} m.",
        "By aerodrome and area, means range from "
        f"{min(g['mean'] for g in groups):+.2f} m ({min(groups, key=lambda g: g['mean'])['name']}) to "
        f"{max(g['mean'] for g in groups):+.2f} m ({max(groups, key=lambda g: g['mean'])['name']})"
        + (f"; {len(big)} obstacles exceed ±{T:g} m." if big else "."),
        "Stated uncertainties: CopDEM tile LE90 "
        + "–".join(dict.fromkeys(f"{v:.2f}" for v in (min(float(t["le90_m"]) for t in ad_tiles),
                                                       max(float(t["le90_m"]) for t in ad_tiles))))
        + " m; ICAO requirement " + ", ".join(f"Area {a} {AREA_REQ[a][0]:g} m vertical, {AREA_REQ[a][1]:g} m "
                                             "horizontal" for a in areas) + ".",
        f"{len(no_hgt)} further AD 2.10 obstacles are published without HGT, so their base cannot be "
        "derived and they are not compared.",
    ]
    for text in summary:
        bullet(doc, text)
    return A


def build(country=SERBIA, output_dir=None):
    C = country
    rows = load(C.diff_csv)
    tiles = tiles_mod.load(C.tiles_csv)
    if not C.qgis_map_png.exists():
        raise FileNotFoundError(f"{C.qgis_map_png} missing - run `python {C.run_script} figure` first")
    allst = stats([r["v"] for r in rows])
    wt = [r for r in rows if r["obstacle_type"] == "Wind turbine"]
    wtst = stats([r["v"] for r in wt])
    other = [r for r in rows if r["obstacle_type"] != "Wind turbine"]
    otherst = stats([r["v"] for r in other]) if other else None
    surv_rows = [r for r in rows if r["survey_report_available"] == "True"]
    nosurv_rows = [r for r in rows if r["survey_report_available"] == "False"]
    surv = stats([r["v"] for r in surv_rows])
    nosurv = stats([r["v"] for r in nosurv_rows]) if nosurv_rows else None
    types = group_stats(rows, lambda r: r["type_disp"])
    farm_key = lambda r: farm_of(r["location"], C.farms)
    farms = group_stats(wt, farm_key)
    for g in farms:
        b = [float(r["elev_base_egm2008_m"]) for r in wt if farm_key(r) == g["name"]]
        g["base_min"], g["base_max"] = min(b), max(b)
    rows_by_type = {}
    for r in rows:
        rows_by_type.setdefault(r["type_disp"], []).append(r)
    tile_le90 = [float(t["le90_m"]) for t in tiles]
    tile_le68 = [float(t["le68_m"]) for t in tiles]
    acq_start = min(t["acq_start"] for t in tiles); acq_stop = max(t["acq_stop"] for t in tiles)
    n_res1 = sum(1 for r in rows if r["coord_resolution_arcsec"] == "1.0")
    geoid = [float(r["geoid_correction_m"]) for r in rows]
    T = C.big_threshold_m
    T_txt = f"{T:g}"
    big = sorted([r for r in rows if abs(r["v"]) > T], key=lambda r: -abs(r["v"]))
    big_wt = [r for r in big if r["obstacle_type"] == "Wind turbine"]
    farm_n5 = [g for g in farms if g["n"] >= 5]
    max_other_type_n = max((g["n"] for g in types if g["name"] != "Wind turbine"), default=0)
    lat_deg = round(st.mean(float(r["lat"]) for r in rows))
    ew_m = 30.87 * math.cos(math.radians(lat_deg))
    n_chunks = len(list(C.dem_dir.glob("*.tif")))
    x0, y0, x1, y1 = C.dem_bbox
    ctx = dict(n=allst["n"], n_wt=len(wt), farms=farms, types=types)

    CHART_DIR.mkdir(parents=True, exist_ok=True)
    p_hist, p_types, p_farms = (CHART_DIR / f"{C.code}_{k}.png" for k in ("hist", "types", "farms"))
    chart_hist(rows, p_hist)
    chart_strip(types, p_types, le90_band_for=("Wind turbine",),
                annotate_abs_over=C.types_annotate_over_m, rows_by_group=rows_by_type, xlim=C.types_xlim)
    chart_strip(farms, p_farms)
    off_scale = [r for r in rows if C.types_xlim and not (C.types_xlim[0] <= r["v"] <= C.types_xlim[1])]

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
        f"AIP ENR 5.4. For each of the {allst['n']} obstacles the discrepancy between the two is "
        f"computed as {PARAM}, and its size and pattern are described. Each dataset is presented "
        "with its own stated uncertainty. Neither dataset is treated as the reference, and the "
        "document does not assess or validate the accuracy of either.")
    doc.add_paragraph(
        f"The obstacle data come from ENR 5.4 “Air Navigation Obstacles”, section {C.aip_section_label} of the "
        "VFR AIP Serbia/Montenegro (SMATSA, AIRAC AMDT 3/26). By its own stated scope it lists only "
        "permanent obstacles in Area 1 that are ≥ 328 ft (100 m) above ground — not a full national "
        f"obstacle inventory. {C.sites(ctx)} CopDEM is described in "
        "Annex A, input data in Annex B and processing steps in Annex C.")
    ad_ctx = ad210_load(C)
    doc.add_paragraph(
        f"Section 5 applies the same comparison to {len(ad_ctx['rows'])} obstacles in the aerodrome "
        f"environment of {ad_names(C)}, published in AD 2.10 “Aerodrome obstacles” of the SMATSA eAIP "
        f"({ad210.EAIP_EDITION}). The rest of Section 1 and Sections 3–4 refer to the ENR 5.4 "
        "obstacles only; the method (Section 2) is the same for both.")

    doc.add_heading("Stated uncertainties of the two datasets", level=2)
    survey_txt = (f"{nosurv['n']} obstacles are marked “survey report not available”." if nosurv
                  else "None is marked “survey report not available”.")
    _table(doc, ["", "Copernicus DEM GLO-30", f"AIP ENR 5.4 obstacles ({C.name})"], [
        ["Vertical",
         f"< 4 m LE90 (global product specification). Producer per-tile LE90 for the {len(tiles)} "
         f"tiles used: {min(tile_le90):.2f}–{max(tile_le90):.2f} m; LE68 {min(tile_le68):.2f}–"
         f"{max(tile_le68):.2f} m (assessed against ICESat lidar; Annex B).",
         "No per-obstacle accuracy is published. ICAO data-quality requirement for Area 1 obstacle "
         "elevation: 30 m (90 % confidence). ELEV and HGT are published in whole feet."],
        ["Horizontal",
         f"< 6 m CE90 (product specification); grid spacing 1″ (≈ 31 m N–S × {ew_m:.0f} m E–W).",
         f"ICAO requirement for Area 1: 50 m (90 %). Coordinates published to 1″ ({n_res1} obstacles) "
         f"or 0.1″ ({allst['n'] - n_res1})."],
        ["Height reference", "EGM2008 geoid.", "EGM96 geoid (SMATSA AIP GEN 2.1); converted to EGM2008 here."],
        ["What is measured",
         f"Top of the surface (DSM) — ground, buildings, structures, vegetation — as it was during "
         f"radar acquisition, {acq_start[:4]}–{acq_stop[:4]}.",
         f"Ground elevation at the obstacle base, derived as ELEV − HGT. {survey_txt}"],
    ], col_widths_cm=[2.6, 6.6, 6.6])
    cap.add(doc, "Table", "Stated uncertainties and characteristics of the two datasets.")

    doc.add_heading("Caveats on interpreting the discrepancies", level=2)
    for lead, text in [
        ("A discrepancy is a difference, not an error. ",
         "It combines the uncertainties of both datasets and cannot by itself be attributed to "
         "either one."),
        ("Different surfaces. ",
         "CopDEM represents the top of whatever covers the ground; the obstacle base is the ground at "
         "the structure. Where a structure or vegetation occupies the DEM cell, the two measure "
         "different things."),
        ("Different dates. ",
         f"CopDEM reflects {acq_start[:4]}–{acq_stop[:4]}. Ground and structures at an obstacle site may "
         "have changed since (e.g. construction and earthworks); obstacles built later are not in "
         "CopDEM."),
        ("Position. ",
         "The CopDEM reading is taken at the published obstacle coordinate. Coordinate rounding (1″) "
         "and DEM cell size (≈ 30 m) are of the same order; on slopes a shift of one cell can change "
         "the reading by several metres, on flat ground very little."),
        ("Rounding and datum conversion. ",
         "Whole-foot ELEV and HGT give the derived base up to ≈ ±0.3 m of rounding. The EGM96→EGM2008 "
         f"conversion applied per obstacle is {min(geoid):+.2f} to {max(geoid):+.2f} m."),
        ("Sample. ",
         f"{100 * wtst['n'] / allst['n']:.0f} % of the obstacles are wind turbines {C.turbine_terrain}. "
         f"Statistics for the other obstacle types rest on n ≤ {max_other_type_n} and the sample says "
         "nothing about other terrain types."),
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
    ]:
        bullet(doc, text, lead)

    # 3 Results ---------------------------------------------------------------
    doc.add_heading("3. Results", level=1)
    hdr = ["", "n", "mean", "median", "stdev", "LE68", "LE90", "min", "max"]

    def srow(label, s):
        return [label, str(s["n"]), f1(s["mean"]), f1(s["median"]), f2(s["stdev"]),
                f2(s["le68"]), f2(s["le90"]), f1(s["min"]), f1(s["max"])]
    summary_rows = [srow("All obstacles", allst), srow("Wind turbines", wtst)]
    if otherst:
        summary_rows.append(srow("Other obstacle types", otherst))
    if nosurv:
        summary_rows += [srow("Survey report available", surv), srow("Survey report not available", nosurv)]
    _table(doc, hdr, summary_rows, col_widths_cm=[4.6, 1.0, 1.4, 1.4, 1.3, 1.3, 1.3, 1.4, 1.4])
    cap.add(doc, "Table", f"Summary statistics of {PARAM} (m).")

    f_map = cap.next("Figure")
    doc.add_paragraph(f"Figure {f_map} shows the obstacle locations; Figure {f_map + 1} the distribution "
                      "of the discrepancy in 1 m bins.")
    # satellite imagery compresses ~10x better as JPEG than PNG
    from PIL import Image
    map_jpg = CHART_DIR / f"{C.code}_qgis_map.jpg"
    Image.open(C.qgis_map_png).convert("RGB").save(map_jpg, quality=85, optimize=True)
    fw = lambda k, default=6.2: C.fig_widths_in.get(k, default)
    w.add_image(doc, map_jpg, width_in=fw("map", 5.6))
    cap.add(doc, "Figure", "Obstacle locations (yellow) from AIP ENR 5.4, on ESRI World Imagery with the "
                           "ESRI World Boundaries and Places overlay. Rendered from the QGIS project "
                           f"{C.qgs_name}.")
    w.add_image(doc, p_hist, width_in=fw("hist"))
    cap.add(doc, "Figure", f"Distribution of {PARAM}, all {allst['n']} obstacles, 1 m bins.")

    f_types = cap.next("Figure")
    doc.add_paragraph(f"By obstacle type (Table {cap.next('Table')}, Figure {f_types}) and, for wind "
                      f"turbines, by wind farm (Figure {f_types + 1}):")
    _table(doc, ["Obstacle type", "n", "mean", "median", "stdev", "LE90", "min", "max"],
                [[g["name"], str(g["n"]), f1(g["mean"]), f1(g["median"]), f2(g["stdev"]),
                  f2(g["le90"]), f1(g["min"]), f1(g["max"])] for g in types],
                col_widths_cm=[3.4, 1.1, 1.4, 1.4, 1.3, 1.3, 1.4, 1.4])
    cap.add(doc, "Table", f"{PARAM} (m) by obstacle type.")
    w.add_image(doc, p_types, width_in=fw("types"))
    types_cap = (f"{PARAM} per obstacle type. Each dot is one obstacle; the black tick is the "
                 "type mean. The grey band is ±LE90 of the wind-turbine discrepancies.")
    if C.types_annotate_over_m:
        types_cap += (f" Discrepancies larger than {C.types_annotate_over_m:g} m are labelled"
                      + (";" if off_scale else "."))
    if off_scale:
        types_cap += (" values beyond the axis (" + "; ".join(f"{r['id']}, {r['v']:+.1f} m" for r in off_scale)
                      + ") are shown as an arrowhead at the edge.")
    cap.add(doc, "Figure", types_cap)
    w.add_image(doc, p_farms, width_in=fw("farms"))
    cap.add(doc, "Figure", f"{PARAM} per wind farm. Each dot is one turbine; the black tick is the farm "
                           "mean. Farm groups as named in the AIP location field.")

    # 4 Analysis --------------------------------------------------------------
    doc.add_heading("4. Analysis", level=1)
    paras = [
        ("Overall. ",
         f"Across all {allst['n']} obstacles the discrepancy has mean {allst['mean']:+.2f} m, median "
         f"{allst['median']:+.2f} m and LE90 {allst['le90']:.2f} m, ranging from {allst['min']:+.2f} to "
         f"{allst['max']:+.2f} m. {sum(1 for r in rows if r['v'] < 0)} discrepancies are negative "
         f"(CopDEM lower) and {sum(1 for r in rows if r['v'] >= 0)} positive."),
        ("By obstacle type. ",
         "; ".join(f"{g['name'] if i == 0 else g['name'].lower()} (n={g['n']}) mean {g['mean']:+.2f} m, "
                   f"median {g['median']:+.2f} m" for i, g in enumerate(types))
         + ". Wind turbines are the only type with a sample large enough for stable statistics."),
        ("By wind farm. ",
         "Mean discrepancies per farm range from "
         f"{min(g['mean'] for g in farms):+.2f} to {max(g['mean'] for g in farms):+.2f} m: "
         + ", ".join(f"{g['name']} {g['mean']:+.2f} m" for g in farm_n5)
         + f". Within farms of n ≥ 5 the standard deviation is {min(g['stdev'] for g in farm_n5):.2f}–"
         f"{max(g['stdev'] for g in farm_n5):.2f} m."),
    ]
    if nosurv:
        n_ns_wt = sum(1 for r in nosurv_rows if r["obstacle_type"] == "Wind turbine")
        paras.append(("By survey-report flag. ",
         f"Obstacles with a survey report (n={surv['n']}): mean {surv['mean']:+.2f} m, LE90 "
         f"{surv['le90']:.2f} m. Obstacles marked “survey report not available” (n={nosurv['n']}, "
         f"{'none of them' if not n_ns_wt else f'{n_ns_wt} of them'} wind turbines): mean "
         f"{nosurv['mean']:+.2f} m, LE90 {nosurv['le90']:.2f} m."))
    if big_wt:
        per_farm = {}
        for r in big_wt:
            per_farm[farm_key(r)] = per_farm.get(farm_key(r), 0) + 1
        if len(per_farm) == 1:
            where = f"in {next(iter(per_farm))}"
        else:
            where = "— " + "; ".join(f"{k}: {v}" for k, v in per_farm.items())
        big_wt_txt = (f"all of them are wind turbines {where}." if len(big_wt) == len(big)
                      else f"{len(big_wt)} of them are wind turbines {where}.")
    else:
        big_wt_txt = "none of them is a wind turbine."
    paras.append(("Largest discrepancies. ",
         f"{len(big)} obstacles have |discrepancy| > {T_txt} m (Table {cap.next('Table')}); " + big_wt_txt))
    for lead, text in paras:
        p = doc.add_paragraph()
        p.add_run(lead).bold = True
        p.add_run(text)

    _table(doc, ["ID", "Type", "Location", "Base (m)", "CopDEM (m)", "Discr. (m)", "Survey rep.",
                      "Coord."],
                [[r["id"].replace("LY_OBST_", ""), r["type_disp"], r["location"].split(" ")[0] + " " +
                  " ".join(r["location"].split(" ")[1:3]), f"{float(r['elev_base_egm2008_m']):.1f}",
                  f"{float(r['dem_single_egm2008_m']):.1f}", f1(r["v"]),
                  "yes" if r["survey_report_available"] == "True" else "no",
                  f"{float(r['coord_resolution_arcsec']):g}″"] for r in big],
                col_widths_cm=[1.2, 2.2, 4.2, 1.7, 1.9, 1.7, 1.6, 1.4])
    cap.add(doc, "Table", f"Obstacles with |discrepancy| > {T_txt} m. Base and CopDEM on EGM2008. "
                          "ID = LY_OBST_ number.")

    doc.add_heading("Summary", level=2)
    wt_bullet = (f"Wind turbines (n={wtst['n']}): mean {wtst['mean']:+.2f} m, LE90 {wtst['le90']:.2f} m; farm "
                 f"means from {min(g['mean'] for g in farms):+.2f} to {max(g['mean'] for g in farms):+.2f} m")
    wt_bullet += f"; {len(big_wt)} exceed ±{T_txt} m." if big_wt else "."
    summary = [
        f"Discrepancy {PARAM}, all {allst['n']} obstacles: mean {allst['mean']:+.2f} m, median "
        f"{allst['median']:+.2f} m, LE90 {allst['le90']:.2f} m.",
        wt_bullet,
    ]
    if otherst:
        big_other = len(big) - len(big_wt)
        summary.append(
            f"Other obstacle types (n={len(other)}): mean {otherst['mean']:+.2f} m, "
            f"median {otherst['median']:+.2f} m" + (f"; {big_other} exceed ±{T_txt} m." if big_other else "."))
    summary += [
        f"Stated uncertainties: CopDEM tile LE90 {min(tile_le90):.2f}–{max(tile_le90):.2f} m; AIP Area 1 "
        "requirement 30 m vertical, 50 m horizontal.",
        C.coverage_note,
    ]
    for text in summary:
        bullet(doc, text)

    # 5 Aerodrome obstacles (AD 2.10) ------------------------------------------
    ad = ad210_section(doc, cap, C, tiles)

    # Annex A CopDEM ------------------------------------------------------------
    doc.add_page_break()
    doc.add_heading("Annex A. Copernicus DEM GLO-30 — main features", level=1)
    for lead, text in [
        ("Type: ", "Digital Surface Model (DSM) — it represents the top of whatever covers the ground "
                   "(buildings, structures, vegetation canopy), not bare earth."),
        ("Source data: ", "TanDEM-X mission (DLR / Airbus), X-band single-pass SAR "
                          f"interferometry. For the tiles used here the radar acquisitions date from "
                          f"{acq_start[:4]} to {acq_stop[:4]}."),
        ("Resolution: ", f"1 arc-second grid spacing (≈ 31 m N–S, ≈ {ew_m:.0f} m E–W at {lat_deg}°N)."),
        ("Reference systems: ", "horizontal WGS 84; vertical EGM2008 geoid."),
        ("Stated accuracy: ", "absolute vertical < 4 m LE90, absolute horizontal < 6 m CE90 (product "
                              "specification); per-tile LE90/LE68 published by the producer, assessed "
                              "against ICESat spaceborne-lidar points (Annex B)."),
        ("Editing: ", "water bodies flattened, spikes and voids filled; buildings and trees are not "
                      "removed."),
        ("Distribution: ", "1° × 1° tiles with auxiliary quality layers (height error, edit, fill, "
                           "water body and accuracy masks); free and open licence via the Copernicus "
                           "Data Space Ecosystem and the Copernicus DEM AWS open-data bucket."),
    ]:
        bullet(doc, text, lead)

    # Annex B inputs ----------------------------------------------------------
    doc.add_heading("Annex B. Input data and sources", level=1)
    _table(doc, ["Dataset", "Provider / version", "Access", "Use"], [
        ["Copernicus DEM GLO-30 (DGED)", "ESA / Copernicus; Airbus DS from TanDEM-X (DLR)",
         "CDSE Sentinel Hub Process API, demInstance COPERNICUS_30, native EGM2008 heights (egm=false), "
         f"{n_chunks} request chunks over {x0:.2f}–{x1:.2f}°E, {y0:.2f}–{y1:.2f}°N",
         "DEM reading at each obstacle"],
        ["CopDEM tile metadata and Accuracy Mask (ACM)", "Same tiles, official delivery package",
         "Copernicus DEM AWS open-data bucket (copernicus-dem-30m): <tile>.xml and AUXFILES/<tile>_ACM.kml",
         "Per-tile accuracy, acquisition period (tiles table below)"],
        ["VFR AIP Serbia/Montenegro ENR 5.4", "SMATSA llc, AIRAC AMDT 3/26 (16 APR 2026)",
         "Eurocontrol EAD Basic (registered access); PDF VFR_LY_ENR_5_4_en_2026-04-16.pdf",
         "Obstacle position, ELEV, HGT, type, survey-report flag"],
        ["VFR AIP Serbia/Montenegro GEN 2.1 §4.2", "SMATSA llc", "EAD Basic",
         "Vertical reference of AIP data (EGM96)"],
        [f"SMATSA eAIP AD 2.10, {', '.join(i for i, _ in ad210.AERODROMES[C.slug])}",
         f"SMATSA llc, {ad210.EAIP_EDITION}",
         "smatsa.rs eAIP, public HTML pages LY-AD-2.<ICAO>-en-GB.html",
         "Aerodrome obstacle position, ELEV, HGT, type, area (Section 5)"],
        ["SMATSA eAIP GEN 2.1 §4.2", f"SMATSA llc, {ad210.EAIP_EDITION}", "smatsa.rs eAIP",
         "Vertical reference of AD 2.10 data (EGM96)"],
        ["EGM96 and EGM2008 geoid grids", "NGA, via PROJ data (pyproj)", "PROJ network grids",
         "EGM96 → EGM2008 conversion of obstacle elevations"],
        ["ESRI World Imagery; ESRI World Boundaries and Places", "Esri (ArcGIS Online)",
         "XYZ tile services, in QGIS", "Background of Figure 1"],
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
        ("Obstacle extraction. ", f"Parse the ENR 5.4 PDF text, section {C.aip_section}; "
         "split rows on the LY_OBST_NNNN designation; read type, coordinates (DMS), ELEV/HGT (ft), "
         f"lighting and the “survey report not available” remark. {allst['n']} of {allst['n']} rows "
         "parsed, 0 errors."),
        ("Base elevation. ", "Convert ft → m (× 0.3048); base = ELEV − HGT."),
        ("Vertical datum. ", "Convert each base elevation from EGM96 to EGM2008 with PROJ "
         "(EGM96 height → WGS 84 ellipsoidal height → EGM2008 height) at the obstacle position."),
        ("DEM retrieval. ", f"Request CopDEM GLO-30 for the {C.name} bounding box from the CDSE Sentinel "
         f"Hub Process API in {n_chunks} chunks (≤ 2490 × 2490 px, ≈ 30 m grid, bilinear resampling, "
         "native EGM2008), cached as GeoTIFFs."),
        ("Sampling. ", "Bilinearly interpolate the DEM at each obstacle coordinate from the native chunk "
         "files (not from the display mosaic)."),
        ("Discrepancy. ", "CopDEM reading − obstacle base (EGM2008), per obstacle."),
        ("Aerodrome obstacles. ", f"Read the AD 2.10 tables of the eAIP AD 2 page of {ad_names(C)} row by "
         "row; keep the rows that publish both ELEV and HGT; count rows with HGT “Data not AVBL” and "
         "cross-reference rows without using them. Then base elevation, vertical datum, sampling and "
         f"discrepancy as in steps 2, 3, 5 and 6. {len(ad['rows'])} obstacles compared, 0 parse errors."),
        ("Tile metadata. ", "For each 1° tile containing an obstacle, read LE90/LE68, ICESat point "
         "count, analysis date, TanDEM-X acquisition count and period from the official tile metadata "
         "and Accuracy Mask; check that XML and KML LE90 agree."),
        ("Statistics. ", "n, mean, median, standard deviation, LE68, LE90 (nearest-rank percentiles of "
         "|discrepancy|), min, max — overall, per obstacle type, per wind farm"
         + (" and by survey-report flag" if nosurv else "")
         + "; for AD 2.10, per aerodrome and area and per obstacle type."),
        ("Map figures. ", f"Render Figure 1 headless from the QGIS project {C.qgs_name} (project CRS "
         "EPSG:3857) with PyQGIS: ESRI World Imagery, ESRI Boundaries and Places, obstacle points. The "
         "aerodrome maps of Section 5 are rendered the same way, with the AD 2.10 points of each "
         "aerodrome."),
        ("Outputs. ", "This report; HTML report; CSV/GeoJSON of all per-obstacle values (ENR 5.4 and "
         f"AD 2.10); QGIS project {C.qgs_name}. Reproducible with python {C.run_script}."),
    ]:
        numbered(doc, text, lead)

    out = (output_dir or w.OUTPUT_DIR) / C.out_name
    doc.save(out)
    print(f"wrote {out}")
    return out


if __name__ == "__main__":
    build(COUNTRIES[sys.argv[1]] if len(sys.argv) > 1 else SERBIA)
