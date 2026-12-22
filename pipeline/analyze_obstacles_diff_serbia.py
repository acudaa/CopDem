#!/usr/bin/env python3
"""Generate reports/obstacles_dem_diff_analysis_serbia.html — Serbia's
counterpart to the Montenegro report.

Same report shape as Montenegro (single DEM source, no LiDAR; obstacle set
from the same SMATSA ENR 5.4 document, so the same >=100 m AGL scope
caveat), so this reuses analyze_obstacles_diff_montenegro.build_report()
wholesale and supplies only Serbia's scope note and footer. Stats, charts,
and styling are therefore guaranteed identical in method to Montenegro's.

See docs/serbia.md.
"""
from collections import Counter
from pathlib import Path

import analyze_obstacles_diff_montenegro as base

ROOT_DIR = Path(__file__).parent.parent
DIFF_CSV = ROOT_DIR / "data" / "obstacles" / "serbia" / "obstacles_dem_diff.csv"
OUTPUT_HTML = ROOT_DIR / "reports" / "obstacles_dem_diff_analysis_serbia.html"

# Fixed 1 m histogram bins (user requirement), aligned to whole metres.
BIN_WIDTH_M = 1.0
N_BINS = None  # unused when BIN_WIDTH_M is set

# What every discrepancy field measures, stated in each distribution title
# so the chart can't be misread as e.g. obstacle height.
PARAMETER = "CopDEM minus obstacle base"


def dist_heading(meta):
    return f"Distribution of {PARAMETER} ({meta['label'].lower()}, m), whole dataset"


def type_mix_text(rows):
    counts = Counter(r["obstacle_type"] for r in rows)
    return ", ".join(f"{t.lower()} {n}" for t, n in counts.most_common())


def scope_note_html(rows):
    n_total = len(rows)
    n_wt = sum(1 for r in rows if r["obstacle_type"] == "Wind turbine")
    return f"""    <strong>Scope:</strong> Serbia's obstacle list is sourced from AIP ENR 5.4
    ("Air Navigation Obstacles", section "a) Srbija" of the VFR AIP Serbia/Montenegro), which by
    its own stated scope covers only <strong>permanent obstacles &#8805;328 FT (100 M) AGL</strong>
    &#8212; not a full national obstacle inventory. Type mix: {type_mix_text(rows)}. Wind turbines
    ({n_wt} of {n_total}) dominate, and nearly all of them sit in the flat Vojvodina/Banat
    lowlands &#8212; so these figures mostly describe CopDEM over flat, open terrain, not Serbia as
    a whole (no obstacles are listed south of ~43.6&#176;N). The comparison is against Copernicus
    DEM GLO-30 only (no local LiDAR ground truth). Vertical datum of the obstacle data: EGM96, per
    SMATSA's AIP GEN 2.1, converted to EGM2008.
"""


def footer_html():
    return f"""    &#8224; obstacle type with n &lt; {base.MIN_TYPE_N_FOR_NOTE} &#8212; too few points for a stable mean.
    See <a href="../docs/serbia.md">docs/serbia.md</a> for the data source, the EGM96
    vertical-datum decision, and known limitations.
"""


def build_report():
    rows = base.load_rows(DIFF_CSV)
    base.build_report(
        country="Serbia", diff_csv=DIFF_CSV, output_html=OUTPUT_HTML,
        scope_note_html=scope_note_html(rows), footer_html=footer_html(),
        bin_width=BIN_WIDTH_M, dist_heading=dist_heading, generator="pipeline/analyze_obstacles_diff_serbia.py",
        docs_page="serbia.md",
    )


if __name__ == "__main__":
    build_report()
