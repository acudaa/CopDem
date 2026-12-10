#!/usr/bin/env python3
"""Interpretation of each major discrepancy, for the Word report (Section 5).

The text is a judgement on the evidence in major_discrepancies.csv (other
DEMs, CopDEM quality layers, terrain) and on what the zoomed imagery maps
show - written per case, because no rule can attribute a discrepancy. Every
number in it is taken from the data at build time, never typed in, so a
re-run cannot leave stale values in the prose. Observations from the
imagery are worded as such.

Wording follows the evidence: "consistent with" / "likely" / "cannot be
determined"; each case states its confidence and what would settle it.

CASES[slug] = list of Case. A Case covers one obstacle or a group that
shares one explanation; `context` is a callable(ctx) -> str.
"""
import statistics as st
from dataclasses import dataclass
from typing import Callable, List


@dataclass
class Case:
    ids: List[str]
    title: str
    cause: str          # short label for the summary table
    confidence: str     # High / Moderate / Low, with what it refers to
    text: Callable      # ctx -> paragraph(s)
    kind: str = ""      # surface | fill | aip | unresolved - for the section's overview


def f(r, k):
    return float(r[k])


def rel(r, k):
    """Reading of DEM column k relative to the published base (m)."""
    return float(r[k]) - float(r["elev_base_egm2008_m"])


def s(v, dp=1):
    return f"{v:+.{dp}f}"


def rng(vals, dp=1, signed=True):
    lo, hi = min(vals), max(vals)
    fm = (lambda v: f"{v:+.{dp}f}") if signed else (lambda v: f"{v:.{dp}f}")
    return fm(lo) if abs(hi - lo) < 10 ** -dp else f"{fm(lo)} to {fm(hi)}"


def four(r):
    """'CopDEM +46.2, SRTM +45.8, GEM-15 DSM +52.0 and GEM-15 DTM +44.5 m'"""
    return (f"CopDEM {s(f(r, 'error_single_m'))}, SRTM {s(f(r, 'error_srtm_m'))}, GEM-15 DSM "
            f"{s(f(r, 'error_gem_dsm_m'))} and GEM-15 DTM {s(f(r, 'error_gem_dtm_m'))} m")


def match(r):
    m = r["copdem_match_m"]
    return (f"the nearest CopDEM cell at the published base height (±1 m) is {float(m):.0f} m away" if m
            else "no CopDEM cell within 300 m is at the published base height (±1 m)")


def cell(r):
    """CopDEM quality flags of the cell."""
    if r["edm"] and float(r["edm"]) == 1 and float(r["flm"]) == 2:
        return f"an unedited TanDEM-X height (height error map {float(r['hem_m']):.2f} m)"
    return f"edit code {float(r['edm']):g}, fill code {float(r['flm']):g}"


def ft(m):
    return m / 0.3048


# ---------------------------------------------------------------------------
# Serbia
# ---------------------------------------------------------------------------

def _ovcar(c):
    r = c.row("LY_OBST_0017")
    return (
        "The map shows the point in the antenna compound on the summit of Ovčar. All four surfaces put the "
        "ground well above "
        f"the published base of {f(r, 'elev_base_egm2008_m'):.1f} m: {four(r)}. The CopDEM cell is {cell(r)} on "
        f"gentle ground (slope {f(r, 'slope_deg'):.1f}°); within 30 m CopDEM reads "
        f"{rng([rel(r, 'copdem_r30_min_m'), rel(r, 'copdem_r30_max_m')])} m relative to the base, and {match(r)}, down "
        f"the slope — beyond the ICAO Area 1 horizontal requirement (50 m) and well beyond the rounding of a 1″ "
        f"coordinate (about ±15 m). The obstacle is marked “survey report not available”.",
        f"Likely explanation: the published ELEV and HGT ({f(r, 'elev_top_amsl_ft'):g} ft / "
        f"{f(r, 'height_agl_ft'):g} ft) do not describe the ground at the published position. ELEV would have to be "
        f"about {f(r, 'error_single_m'):.0f} m (≈ {ft(f(r, 'error_single_m')):.0f} ft) higher, or HGT that much lower, "
        "or the coordinate refers to a point down the slope. Elevation data cannot tell which; the obstacle "
        "record would have to be checked against its survey.")


def _water_tower(c):
    r = c.row("LYBE_OB2B_0006")
    base = f(r, "elev_base_egm2008_m")
    ground = [f(r, k) for k in ("dem_single_egm2008_m", "srtm_egm2008_m", "gem_dtm_m")]
    top = f(r, "elev_top_egm2008_m")
    p95 = f(r, "gem_dsm_p95_m")
    return (
        "The map shows the point about 10 m from a round water tower in woodland; the coordinate (0.1″, Area 2) "
        f"is not in doubt at the scale of the discrepancy. Relative to the published base of {base:.1f} m: {four(r)}. "
        f"The ground surfaces (CopDEM, SRTM, GEM-15 DTM) agree on {min(ground):.0f}–{max(ground):.0f} m. Even the "
        f"highest CopDEM reading within 30 m is {-rel(r, 'copdem_r30_max_m'):.1f} m below the base, and {match(r)}; "
        "a position error cannot explain it.",
        f"GEM-15 adds one more clue: the 95th percentile of its native heights within the 15 m cell is {p95:.0f} m, "
        f"{p95 - f(r, 'gem_dtm_m'):.0f} m above its ground model — a structure much taller than the published HGT "
        f"of {f(r, 'height_agl_ft'):g} ft ({f(r, 'height_agl_m'):.0f} m). With the published ELEV "
        f"({f(r, 'elev_top_amsl_ft'):g} ft, {top:.0f} m) and the ground from the three surfaces, the tower would be "
        f"about {top - max(ground):.0f}–{top - min(ground):.0f} m tall. Likely explanation: HGT is understated by "
        f"about {top - max(ground) - f(r, 'height_agl_m'):.0f}–{top - min(ground) - f(r, 'height_agl_m'):.0f} m, or "
        "ELEV is overstated by as much. The first fits the GEM-15 evidence better, but only the obstacle survey "
        "can settle it.")


def _ada(c):
    r = c.row("LY_OBST_0002")
    return (
        "The point lies on the deck of the Ada Bridge next to its pylon (map). The published base "
        f"({f(r, 'elev_base_egm2008_m'):.1f} m) is at about river level. Relative to it: {four(r)}. The two surface "
        "models that saw the finished bridge — CopDEM (TanDEM-X, 2011–2014) and GEM-15 DSM — read the deck "
        f"and structure, {s(f(r, 'error_single_m'))} and {s(f(r, 'error_gem_dsm_m'))} m. SRTM, acquired in 2000 "
        f"before the bridge was built, and the GEM-15 bare-earth model agree with the base within "
        f"{max(abs(f(r, 'error_srtm_m')), abs(f(r, 'error_gem_dtm_m'))):.1f} m.",
        "Explanation: CopDEM is a surface model and its cell at this point is the bridge. The discrepancy is the "
        "difference between the surface and the ground at the pylon, not an error in either dataset.")


def _kostolac(c):
    r = c.row("LY_OBST_0012")
    return (
        "The point is inside the Kostolac power-plant building block; on the map the CopDEM contours rise "
        "by up to about 20 m over the boiler house. Relative to the published base: "
        f"{four(r)}. The three surface readings (CopDEM, GEM-15 DSM and SRTM, which also measures the top of the "
        "surface and post-dates the plant) are all high; the GEM-15 bare-earth model agrees with the base within "
        f"{abs(f(r, 'error_gem_dtm_m')):.1f} m. The CopDEM slope of {f(r, 'slope_deg'):.0f}° at the point is the side "
        "of the building in the surface model, not terrain.",
        "Explanation: the surface models include the plant buildings around the chimney. The published base is "
        "consistent with the ground.")


def _tent(c):
    r = c.row("LY_OBST_0006")
    return (
        "The point is inside the Obrenovac (TENT A) power plant, beside the main stacks (map; the stack tops "
        "appear shifted from their bases because of the imagery's viewing angle). The CopDEM cell is not a "
        f"TanDEM-X measurement: its edit mask is {float(r['edm']):g} (infill of external elevation data) and its "
        f"fill mask {float(r['flm']):g} (filled from GMTED2010, a global model with ≈ 230 m spacing), and it has no "
        "height-error value. Such voids occur where the radar could not measure, e.g. in layover or shadow of "
        f"tall structures. Relative to the base: {four(r)}; the GEM-15 bare-earth model agrees with the base "
        f"within {abs(f(r, 'error_gem_dtm_m')):.1f} m.",
        "Explanation: here CopDEM holds a coarse fill value and the comparison says nothing about either dataset. "
        "The published base is consistent with the ground.")


def _vrsac(c):
    rs = [c.row(i) for i in ("LYVR_OB2B_0002", "LYVR_OB2B_0003", "LYVR_OB2B_0001")]
    ar = c.site_rows("LYVR Area 2b")
    return (
        "Two church towers and an antenna in the centre of Vršac. On the maps the CopDEM contours follow the "
        "town blocks, rising a few metres over each roof. All "
        f"{len(ar)} Vršac Area 2b obstacles read high in CopDEM ({rng([float(r['error_single_m']) for r in ar])} m). "
        "The ground models do not: GEM-15 DTM "
        f"{rng([f(r, 'error_gem_dtm_m') for r in rs])} m and SRTM {rng([f(r, 'error_srtm_m') for r in rs])} m "
        f"relative to the base, while GEM-15 DSM reads {rng([f(r, 'error_gem_dsm_m') for r in rs])} m and the "
        f"95th percentile of its native heights in the cell {rng([rel(r, 'gem_dsm_p95_m') for r in rs], 0)} m.",
        "Explanation: the surface models include the churches and the buildings around them. The published bases "
        "are consistent with the ground.")


def _subotica(c):
    r = c.row("LY_OBST_0015")
    return (
        "A lattice mast in a fenced compound planted with trees, among open fields (map). CopDEM rises by "
        "about 3 m over the tree-covered compound; the open fields around it read 2–4 m above the published "
        f"base. Relative to the base: {four(r)}. SRTM reads lower than the other surfaces over the whole of "
        f"northern Serbia (Annex D), so its {s(f(r, 'error_srtm_m'))} m does not contradict them. The obstacle is "
        "marked “survey report not available” and its coordinate is given to 1″.",
        "Likely explanation: about half of the discrepancy is the trees and buildings in the compound (surface "
        "model); the remaining 2–4 m lies within the combined stated uncertainties (Area 1 vertical requirement "
        "30 m; CopDEM tile LE90 ≈ 1.9 m; GEM-15 DTM RMSE ≈ 2 m) and cannot be attributed.")


# ---------------------------------------------------------------------------
# Montenegro
# ---------------------------------------------------------------------------

KRNOVO = ["LY_OBST_0027", "LY_OBST_0025", "LY_OBST_0024", "LY_OBST_0026", "LY_OBST_0028", "LY_OBST_0032",
          "LY_OBST_0039", "LY_OBST_0022"]
POLES = ["LYPG_OB2C_0014", "LYPG_OB2C_0019", "LYPG_OB2C_0021", "LYPG_OB2C_0031", "LYPG_OB2C_0015",
         "LYPG_OB2C_0027", "LYPG_OB2C_0018", "LYPG_OB2C_0010", "LYPG_OB2C_0025"]


def _krnovo(c):
    rs = [c.row(i) for i in KRNOVO]
    farm = [r for r in c.rows if "Krnovo" in r["location"]]
    moz = [r for r in c.rows if r["obstacle_type"] == "Wind turbine" and "Krnovo" not in r["location"]]
    fv = [float(r["error_single_m"]) for r in farm]
    mv = [float(r["error_single_m"]) for r in moz]
    hgt = {r["height_agl_ft"] for r in farm}
    hgt_m = float(next(iter(hgt))) * 0.3048
    matches = [float(r["copdem_match_m"]) for r in rs if r["copdem_match_m"]]
    return (
        f"These {len(rs)} turbines are the upper end of a pattern that covers the whole Krnovo wind farm: all "
        f"{len(farm)} turbines read higher in CopDEM than their published base, mean {s(st.mean(fv))} m, standard "
        f"deviation {st.stdev(fv):.1f} m, none below {s(min(fv))} m. Možura, the other wind farm, has mean "
        f"{s(st.mean(mv))} m with a similar spread ({st.stdev(mv):.1f} m). For the {len(rs)} turbines, SRTM (2000) "
        f"reads {rng([f(r, 'error_srtm_m') for r in rs])} m and GEM-15 DTM {rng([f(r, 'error_gem_dtm_m') for r in rs])} m "
        "relative to the base, so three surfaces from 2000 to 2024 agree that the ground is higher. The CopDEM "
        f"cells are unedited TanDEM-X heights (height error map {rng([f(r, 'hem_m') for r in rs], 2, False)} m); "
        f"slopes are {rng([f(r, 'slope_deg') for r in rs], 0, False)}°; the nearest CopDEM cell at the base height is "
        f"{min(matches):.0f}–{max(matches):.0f} m away, so a position error would have to exceed the 50 m Area 1 "
        "requirement for every turbine, always towards lower ground.",
        "The maps show each turbine on a levelled pad cut into the slope, with fresh cut faces. The farm was "
        "built after the CopDEM acquisitions (2011–2014; it entered service in 2017), so CopDEM and SRTM show the "
        "ground before the pads were cut, and the pads lie below it. That is consistent with the sign, but "
        "two observations argue that earthworks are not the main cause: cut depths would vary from pad to pad, "
        "whereas the farm shows a near-uniform offset with the same spread as Možura; and GEM-15, built mainly "
        "from 2022–2024 imagery, reads as high as CopDEM (its acquisition dates per tile are not published, so "
        f"this is not conclusive). The published HGT, {next(iter(hgt))} ft ({hgt_m:.1f} m) for every turbine, fits "
        "the reported turbine size (85 m hub, 103 m rotor: tip ≈ 136.5 m).",
        "Likely explanation: the published ELEV values for this wind farm are systematically about "
        f"{st.mean(fv):.0f} m too low (or were derived from a ground elevation that low); local earthworks may add "
        "to the spread. Elevation data alone cannot separate the two; a survey of the turbine bases would.")


def _poles(c):
    rs = [c.row(i) for i in POLES]
    area = c.site_rows("LYPG Area 2c")
    poles = [r for r in area if r["obstacle_type"] == "Pole"]
    rest = [r for r in area if r["obstacle_type"] != "Pole"]
    implied = [(f(r, "elev_top_egm2008_m") - f(r, "gem_dtm_m")) for r in poles]
    hgt = [f(r, "height_agl_m") for r in poles]
    short = [i - h for i, h in zip(implied, hgt)]
    flat = [f(r, "slope_deg") for r in rs]
    n_flat = sum(1 for v in flat if v < 2)
    nomatch = sum(1 for r in rs if not r["copdem_match_m"])
    return (
        f"These {len(rs)} poles belong to a set of {len(poles)} poles in Podgorica Area 2c, on two lines north "
        f"of the aerodrome. All {len(poles)} read lower in CopDEM than their published base "
        f"({rng([float(r['error_single_m']) for r in poles])} m, mean {s(st.mean(float(r['error_single_m']) for r in poles))} m), "
        f"whereas the other {len(rest)} Area 2c obstacles (light poles, trees, a tower, a chimney, a radar) agree "
        f"with CopDEM within {max(abs(float(r['error_single_m'])) for r in rest):.1f} m. For the {len(rs)} poles, SRTM "
        f"reads {rng([f(r, 'error_srtm_m') for r in rs])} m and GEM-15 DTM {rng([f(r, 'error_gem_dtm_m') for r in rs])} m "
        f"relative to the base, so all surfaces from 2000 to 2024 agree. The ground is nearly flat at {n_flat} "
        f"of the {len(rs)} (CopDEM slope below 2°; {rng(flat, 1, False)}° overall), and for {nomatch} of the "
        f"{len(rs)} no ground at the base height exists within 300 m: position cannot explain it. Vegetation (pine woodland on the maps) would raise a surface model, not lower it.",
        "With the published ELEV and the GEM-15 ground, the poles would be "
        f"{min(implied):.0f}–{max(implied):.0f} m tall ({ft(min(implied)):.0f}–{ft(max(implied)):.0f} ft), against a "
        f"published HGT of {min(hgt):.0f}–{max(hgt):.0f} m ({ft(min(hgt)):.0f}–{ft(max(hgt)):.0f} ft).",
        f"Likely explanation: the published HGT of these poles is understated by about {min(short):.0f}–"
        f"{max(short):.0f} m, or their ELEV overstated by as much. That it affects one set of obstacles and no other "
        "in the same area points to a common origin in how that set was surveyed or compiled. The ground "
        "itself is well established; which published value is wrong cannot be told from elevation data.")


CASES = {
    "serbia": [
        Case(["LY_OBST_0017"], "Čačak – Ovčar vrh, antenna",
             "Published ELEV/HGT do not match the ground at the published position",
             "High that CopDEM is not the cause; the published value at fault cannot be identified", _ovcar,
             kind="aip"),
        Case(["LYBE_OB2B_0006"], "LYBE Area 2b, water tower",
             "Published HGT (or ELEV) inconsistent with the ground; structure taller than published",
             "High for the ground; moderate that HGT is the value at fault", _water_tower, kind="aip"),
        Case(["LY_OBST_0002"], "Belgrade, Ada Bridge pylon",
             "Surface model reads the bridge", "High", _ada, kind="surface"),
        Case(["LY_OBST_0012"], "Kostolac power plant, chimney",
             "Surface model reads the plant buildings", "High", _kostolac, kind="surface"),
        Case(["LY_OBST_0006"], "Obrenovac (TENT A) power plant, chimney",
             "CopDEM cell is a GMTED2010 void fill", "High", _tent, kind="fill"),
        Case(["LYVR_OB2B_0002", "LYVR_OB2B_0003", "LYVR_OB2B_0001"], "Vršac town centre, churches and antenna",
             "Surface model reads buildings", "High", _vrsac, kind="surface"),
        Case(["LY_OBST_0015"], "Subotica – Crveno selo, antenna",
             "Trees in the compound; residual within stated uncertainties", "Moderate", _subotica,
             kind="surface"),
    ],
    "montenegro": [
        Case(KRNOVO, "Krnovo wind farm, turbines",
             "Systematic offset of the published elevations for the farm (likely); earthworks may contribute",
             "Moderate", _krnovo, kind="aip"),
        Case(POLES, "Podgorica Area 2c, poles",
             "Published HGT (or ELEV) of one set of poles inconsistent with the ground",
             "High for the ground; the published value at fault cannot be identified", _poles,
             kind="aip"),
    ],
}


class Ctx:
    """What the case texts read: the major-discrepancy rows by ID and all rows."""
    def __init__(self, major_rows, all_rows, site_of):
        self.major = {r["id"]: r for r in major_rows}
        self.rows = all_rows
        self._site = site_of

    def row(self, i):
        return self.major[i]

    def site_rows(self, name):
        return [r for r in self.rows if self._site(r) == name]


def check(slug, major_rows):
    """Every major discrepancy is covered by exactly one case."""
    ids = [i for c in CASES[slug] for i in c.ids]
    have = {r["id"] for r in major_rows}
    if sorted(ids) != sorted(have):
        raise ValueError(f"{slug}: cases cover {sorted(set(ids) ^ have)} differently from the data - "
                         "update major_discrepancy_notes.CASES after looking at the new evidence")
