#!/usr/bin/env python3
"""Map of dN = N_EGM2008 - N_EGM96 over Europe (+ insets for TR, CO, BT, KE),
with Natural Earth country borders. Companion figure to
analyze_egm96_egm2008_by_country.py.

Usage: python pipeline/plot_egm96_egm2008_europe_map.py <ne_10m_admin_0_countries.shp> [out_dir]
"""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import shapefile
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm

sys.path.insert(0, str(Path(__file__).parent))
from analyze_egm96_egm2008_by_country import T08, T96, undulation, rings_of  # noqa: E402

ROOT = Path(__file__).parent.parent
CMAP = LinearSegmentedColormap.from_list(
    "bwr_neutral", ["#0b3f86", "#257de0", "#9cc3ee", "#efefef", "#f3a3a3", "#ec4647", "#8e1b1c"])

PANELS = {  # name: (lon0, lon1, lat0, lat1, step_deg)
    "Europe": (-25, 45, 34, 72, 1 / 30),
    "Turkey": (25, 45.5, 35.5, 42.5, 1 / 60),
    "Colombia": (-80, -66, -4.5, 13, 1 / 60),
    "Bhutan": (88.6, 92.3, 26.6, 28.4, 1 / 120),
    "Kenya": (33.5, 42, -5, 5, 1 / 60),
}


def field(lon0, lon1, lat0, lat1, step):
    lons = np.arange(lon0, lon1 + step / 2, step)
    lats = np.arange(lat0, lat1 + step / 2, step)
    LON, LAT = np.meshgrid(lons, lats)
    d = undulation(T08, LON.ravel(), LAT.ravel()) - undulation(T96, LON.ravel(), LAT.ravel())
    return lons, lats, d.reshape(LON.shape)


def draw_borders(ax, shapes, ext):
    lon0, lon1, lat0, lat1 = ext
    for s in shapes:
        b = s.bbox
        if b[2] < lon0 or b[0] > lon1 or b[3] < lat0 or b[1] > lat1:
            continue
        for r in rings_of(s):
            ax.plot(r[:, 0], r[:, 1], color="#333333", lw=0.35)


def main():
    shapes = shapefile.Reader(sys.argv[1]).shapes()
    out_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "reports" / "geoid_egm96_egm2008"
    out_dir.mkdir(parents=True, exist_ok=True)

    for name, (lon0, lon1, lat0, lat1, step) in PANELS.items():
        lons, lats, d = field(lon0, lon1, lat0, lat1, step)
        # Europe: cap at +-3 m so the Alps/Balkans signal is readable (Turkey,
        # which reaches beyond that, has its own panel); others: data-driven.
        lim = 3.0 if name == "Europe" else max(1.0, np.ceil(np.nanmax(np.abs(d)) * 2) / 2)
        w = 11 if name == "Europe" else 7
        h = w * (lat1 - lat0) / ((lon1 - lon0) * np.cos(np.radians((lat0 + lat1) / 2)))
        fig, ax = plt.subplots(figsize=(w, min(max(h, 3.5), 11)), dpi=170)
        im = ax.pcolormesh(lons, lats, d, cmap=CMAP, norm=TwoSlopeNorm(0, -lim, lim),
                           shading="nearest", rasterized=True)
        draw_borders(ax, shapes, (lon0, lon1, lat0, lat1))
        ax.set_xlim(lon0, lon1); ax.set_ylim(lat0, lat1)
        ax.set_aspect(1 / np.cos(np.radians((lat0 + lat1) / 2)))
        ax.tick_params(labelsize=7, colors="#555555")
        for sp in ax.spines.values():
            sp.set_color("#999999")
        ax.set_title(f"{name}: EGM2008 − EGM96 geoid separation ΔN (m)",
                     fontsize=10, loc="left")
        cb = fig.colorbar(im, ax=ax, shrink=0.8, pad=0.02, extend="both")
        cb.set_label("ΔN = N₂₀₀₈ − N₉₆ (m);  H₂₀₀₈ = H₉₆ − ΔN",
                     fontsize=8)
        cb.ax.tick_params(labelsize=7)
        fig.tight_layout()
        out = out_dir / f"dN_map_{name.lower()}.png"
        fig.savefig(out, bbox_inches="tight"); plt.close(fig)
        print(f"{name}: dN {np.nanmin(d):+.2f}..{np.nanmax(d):+.2f} m -> {out}")


if __name__ == "__main__":
    main()
