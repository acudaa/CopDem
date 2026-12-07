#!/usr/bin/env python3
"""Map views and terrain profiles that illustrate the EGM2008 - EGM96 geoid
mismatch in mountainous terrain (Bogota / Colombian Andes, Montenegro).

Scenario illustrated: an aviation user works in an EGM96 system (AIP obstacle
and aerodrome elevations, GNSS-derived MSL altitude in avionics) and uses
Copernicus DEM heights, which are on EGM2008, WITHOUT converting the geoid.

    dN      = N_EGM2008 - N_EGM96                (geoid separation, m)
    H96     = H_CopDEM + dN                      (true terrain height in the EGM96 frame)
    error   = H_CopDEM - H96 = -dN               (what the raw DEM gets wrong)

    dN > 0  -> raw CopDEM shows terrain dN metres TOO LOW
              -> terrain clearance overstated -> NON-CONSERVATIVE
    dN < 0  -> raw CopDEM shows terrain |dN| metres TOO HIGH
              -> clearance understated -> conservative (but wrong obstacle AGL,
                 nuisance alerts)

DEM input: CDSE Process API chunks cached by dem_tiles.py (native EGM2008),
data/dem_tiles_bogota (90 m) and data/dem_tiles_montenegro (30 m).
Reads GeoTIFFs with tifffile (ModelPixelScale/ModelTiepoint tags) so it runs
on the same interpreter as analyze_egm96_egm2008_by_country.py.

Usage: python pipeline/plot_geoid_mismatch_regions.py [ne_10m_admin_0_countries.shp]
"""
import csv
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import tifffile
from matplotlib.colors import LightSource, TwoSlopeNorm

sys.path.insert(0, str(Path(__file__).parent))
from analyze_egm96_egm2008_by_country import T08, T96, undulation, rings_of  # noqa: E402
from plot_egm96_egm2008_europe_map import CMAP  # noqa: E402

ROOT = Path(__file__).parent.parent
OUT = ROOT / "reports" / "geoid_egm96_egm2008" / "regions"

RED, BLUE, INK, MUTED = "#c62f30", "#1d63c4", "#222222", "#666666"

REGIONS = {
    "bogota": dict(
        title="Bogotá / Colombian Andes",
        tiles=ROOT / "data" / "dem_tiles_bogota",
        extent=(-76.6, -73.4, 3.2, 5.6),
        map_step=1 / 300,
        dn_lim=8.0,
        points={"SKBO Bogotá El Dorado": (-74.1469, 4.7016),
                "SKIB Ibagué": (-75.1333, 4.4216),
                "ΔN max Colombia": (-75.88, 3.74)},
        profiles={"A": ("W–E through SKBO (4.70°N)", (-76.5, 4.7016), (-73.5, 4.7016)),
                  "B": ("W–E through Colombia's ΔN maximum (3.74°N)", (-76.5, 3.74), (-73.5, 3.74))},
    ),
    "montenegro": dict(
        title="Montenegro",
        tiles=ROOT / "data" / "dem_tiles_montenegro",
        extent=(18.35, 20.45, 41.75, 43.65),
        map_step=1 / 600,
        dn_lim=3.0,
        points={"LYTV Tivat": (18.7233, 42.4047),
                "LYPG Podgorica": (19.2519, 42.3594),
                "ΔN max Montenegro": (18.54, 42.58)},
        profiles={"A": ("W–E through Montenegro's ΔN maximum (42.58°N)", (18.36, 42.58), (20.40, 42.58)),
                  "B": ("Tivat – Podgorica line", (18.55, 42.42), (19.95, 42.33))},
    ),
}


class DemSampler:
    """Nearest-pixel sampler over a set of north-up EPSG:4326 GeoTIFF chunks."""

    def __init__(self, tile_dir):
        self.tiles = []
        for f in sorted(Path(tile_dir).glob("*.tif")):
            with tifffile.TiffFile(f) as t:
                p = t.pages[0]
                sx, sy, _ = p.tags[33550].value
                _, _, _, x0, y0, _ = p.tags[33922].value
                a = t.asarray().astype(np.float32)
            self.tiles.append((x0, y0, sx, sy, a))
        if not self.tiles:
            raise SystemExit(f"no DEM tiles in {tile_dir}")

    def __call__(self, lon, lat):
        lon, lat = np.asarray(lon, float), np.asarray(lat, float)
        out = np.full(lon.shape, np.nan, dtype=np.float32)
        for x0, y0, sx, sy, a in self.tiles:
            col = np.floor((lon - x0) / sx).astype(int)
            row = np.floor((y0 - lat) / sy).astype(int)
            ok = (col >= 0) & (col < a.shape[1]) & (row >= 0) & (row < a.shape[0]) & np.isnan(out)
            out[ok] = a[row[ok], col[ok]]
        return out


def dN(lon, lat):
    lon, lat = np.asarray(lon, float).ravel(), np.asarray(lat, float).ravel()
    return undulation(T08, lon, lat) - undulation(T96, lon, lat)


def km_between(lon0, lat0, lon1, lat1):
    R = 6371.0
    p0, p1 = np.radians(lat0), np.radians(lat1)
    a = np.sin((p1 - p0) / 2) ** 2 + np.cos(p0) * np.cos(p1) * np.sin(np.radians(lon1 - lon0) / 2) ** 2
    return 2 * R * np.arcsin(np.sqrt(a))


def draw_borders(ax, shapes, ext):
    if not shapes:
        return
    x0, x1, y0, y1 = ext
    for s in shapes:
        b = s.bbox
        if b[2] < x0 or b[0] > x1 or b[3] < y0 or b[1] > y1:
            continue
        for r in rings_of(s):
            ax.plot(r[:, 0], r[:, 1], color=INK, lw=0.6, alpha=0.8)


def mark(ax, cfg, profiles=True):
    for name, (lon, lat) in cfg["points"].items():
        star = name.startswith("ΔN")
        ax.plot(lon, lat, marker="*" if star else "^", ms=10 if star else 7,
                mec="white", mew=0.8, color=INK, zorder=5)
        ax.annotate(name, (lon, lat), xytext=(5, 4), textcoords="offset points", fontsize=7.5,
                    color=INK, zorder=6,
                    bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.75))
    if profiles:
        for key, (_, (a0, b0), (a1, b1)) in cfg["profiles"].items():
            ax.plot([a0, a1], [b0, b1], color=INK, lw=1.4, ls="--", zorder=4)
            ax.annotate(key, (a0, b0), xytext=(-12, -3), textcoords="offset points",
                        fontsize=9, weight="bold", color=INK)
            ax.annotate(key + "′", (a1, b1), xytext=(4, -3), textcoords="offset points",
                        fontsize=9, weight="bold", color=INK)


def region_map(key, cfg, dem, shapes):
    x0, x1, y0, y1 = cfg["extent"]
    s = cfg["map_step"]
    lons = np.arange(x0 + s / 2, x1, s)
    lats = np.arange(y1 - s / 2, y0, -s)
    LON, LAT = np.meshgrid(lons, lats)
    H = dem(LON, LAT)
    D = dN(LON, LAT).reshape(LON.shape)
    Hf = np.where(np.isfinite(H), H, 0.0)
    dx = s * 111320 * np.cos(np.radians((y0 + y1) / 2))
    hs = LightSource(azdeg=315, altdeg=40).hillshade(Hf, vert_exag=2, dx=dx, dy=s * 111320)
    aspect = 1 / np.cos(np.radians((y0 + y1) / 2))

    fig, axes = plt.subplots(1, 2, figsize=(14, 6.6), dpi=160)
    ext = (x0, x1, y0, y1)
    ax = axes[0]
    ax.imshow(hs, extent=ext, cmap="gray", vmin=0, vmax=1)
    im0 = ax.imshow(Hf, extent=ext, cmap="terrain", vmin=0, vmax=np.nanpercentile(H, 99.5), alpha=0.55)
    c = fig.colorbar(im0, ax=ax, shrink=0.8, pad=0.02)
    c.set_label("Copernicus DEM height (m, EGM2008 as published)", fontsize=8)
    ax.set_title(f"{cfg['title']}: terrain (Copernicus DEM)", fontsize=10, loc="left")

    ax = axes[1]
    ax.imshow(hs, extent=ext, cmap="gray", vmin=0, vmax=1)
    im1 = ax.imshow(D, extent=ext, cmap=CMAP, norm=TwoSlopeNorm(0, -cfg["dn_lim"], cfg["dn_lim"]), alpha=0.8)
    c = fig.colorbar(im1, ax=ax, shrink=0.8, pad=0.02, extend="both")
    c.set_label("ΔN = N(EGM2008) − N(EGM96)  (m)", fontsize=8)
    ax.set_title(f"{cfg['title']}: geoid separation ΔN", fontsize=10, loc="left")

    for ax in axes:
        draw_borders(ax, shapes, ext)
        mark(ax, cfg)
        ax.set_xlim(x0, x1); ax.set_ylim(y0, y1); ax.set_aspect(aspect)
        ax.tick_params(labelsize=7, colors=MUTED)
    fig.text(0.01, 0.01,
             f"ΔN range in view: {np.nanmin(D):+.2f} … {np.nanmax(D):+.2f} m.  Using Copernicus DEM (EGM2008) without geoid "
             "conversion in an EGM96 system: true EGM96 terrain = CopDEM + ΔN.\n"
             "Red (+ΔN): raw CopDEM terrain too LOW → clearance overstated (non-conservative).   "
             "Blue (−ΔN): raw CopDEM terrain too HIGH → clearance understated (conservative).",
             fontsize=8, color=MUTED)
    fig.tight_layout(rect=(0, 0.06, 1, 1))
    out = OUT / f"{key}_map.png"
    fig.savefig(out, bbox_inches="tight"); plt.close(fig)
    print("wrote", out, f"dN {np.nanmin(D):+.2f}..{np.nanmax(D):+.2f}")


def profile(cfg, start, end, n=None):
    (a0, b0), (a1, b1) = start, end
    L = km_between(a0, b0, a1, b1)
    n = n or int(L * 1000 / 90) + 1
    t = np.linspace(0, 1, n)
    lon, lat = a0 + t * (a1 - a0), b0 + t * (b1 - b0)
    return t * L, lon, lat


def region_profiles(key, cfg, dem):
    fig, axes = plt.subplots(4, 1, figsize=(12, 10.5), dpi=160,
                             gridspec_kw=dict(height_ratios=[1.4, 1, 1.4, 1]))
    rows = []
    for i, (pk, (label, start, end)) in enumerate(cfg["profiles"].items()):
        dist, lon, lat = profile(cfg, start, end)
        H = dem(lon, lat)
        D = dN(lon, lat)
        H96 = H + D
        for r in zip([pk] * len(dist), dist, lon, lat, H, D, H96):
            rows.append(r)

        ax = axes[2 * i]
        ax.fill_between(dist, 0, H, color="#d9d4c7", lw=0)
        ax.plot(dist, H, color="#6b5d3f", lw=1.0, label="Copernicus DEM as published (EGM2008)")
        ax.set_ylabel("Height (m)", fontsize=8)
        ax.set_ylim(min(0, np.nanmin(H)), np.nanmax(H) * 1.45)  # headroom for the legend
        ax.set_title(f"Profile {pk}–{pk}′: {label}", fontsize=10, loc="left")
        ax.legend(fontsize=7, loc="upper right", frameon=False, title=(
            f"EGM96 terrain = CopDEM + ΔN differs by up to {np.nanmax(np.abs(D)):.1f} m:\n"
            "invisible at this scale, which is why the error goes unnoticed"), title_fontsize=7)
        for name, (plon, plat) in cfg["points"].items():
            d_km = km_between(plon, plat, lon, lat)
            j = int(np.argmin(d_km))
            if d_km[j] < 3:
                ax.annotate(name, (dist[j], H[j]), xytext=(0, 14), textcoords="offset points",
                            ha="center", fontsize=7.5, arrowprops=dict(arrowstyle="-", color=MUTED, lw=0.6))
                axes[2 * i + 1].annotate(f"{D[j]:+.2f} m", (dist[j], D[j]), xytext=(0, 10 if D[j] >= 0 else -14),
                                         textcoords="offset points", ha="center", fontsize=7.5, weight="bold")
                axes[2 * i + 1].plot(dist[j], D[j], "o", color=INK, ms=4)

        ax = axes[2 * i + 1]
        ax.axhline(0, color=MUTED, lw=0.8)
        ax.fill_between(dist, 0, D, where=D >= 0, color=RED, alpha=0.35, lw=0, interpolate=True)
        ax.fill_between(dist, 0, D, where=D < 0, color=BLUE, alpha=0.35, lw=0, interpolate=True)
        ax.plot(dist, D, color=INK, lw=1.0)
        lim = max(1.0, np.ceil(np.nanmax(np.abs(D)) * 1.3))
        ax.set_ylim(-lim, lim)
        ax.set_ylabel("ΔN (m)", fontsize=8)
        ax.text(0.995, 0.95, f"min {np.nanmin(D):+.2f} m   max {np.nanmax(D):+.2f} m",
                transform=ax.transAxes, va="top", ha="right", fontsize=7.5, color=INK)
        for a in axes[2 * i:2 * i + 2]:
            a.set_xlim(dist[0], dist[-1])
            a.tick_params(labelsize=7, colors=MUTED)
            for sp in ("top", "right"):
                a.spines[sp].set_visible(False)
        ax.set_xlabel("Distance along profile (km)", fontsize=8)
        print(f"{key} {pk}: dN {np.nanmin(D):+.2f}..{np.nanmax(D):+.2f}  H {np.nanmin(H):.0f}..{np.nanmax(H):.0f}")

    fig.suptitle(f"{cfg['title']}: terrain profiles and EGM2008 − EGM96 geoid separation ΔN",
                 x=0.01, ha="left", fontsize=11)
    from matplotlib.patches import Patch
    fig.legend(handles=[
        Patch(color=RED, alpha=0.35, label="+ΔN: raw CopDEM terrain is ΔN m TOO LOW → terrain clearance overstated (NON-CONSERVATIVE)"),
        Patch(color=BLUE, alpha=0.35, label="−ΔN: raw CopDEM terrain is |ΔN| m TOO HIGH → terrain clearance understated (conservative)")],
        loc="upper left", bbox_to_anchor=(0.01, 0.975), fontsize=8, frameon=False, ncol=1)
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    out = OUT / f"{key}_profiles.png"
    fig.savefig(out, bbox_inches="tight"); plt.close(fig)
    with open(OUT / f"{key}_profiles.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["profile", "dist_km", "lon", "lat", "H_copdem_egm2008_m", "dN_m", "H_egm96_m"])
        for r in rows:
            w.writerow([r[0]] + [f"{v:.5f}" if k in (2, 3) else f"{v:.3f}" for k, v in enumerate(r[1:], 1)])
    print("wrote", out)


def point_table(cfg, dem):
    for name, (lon, lat) in cfg["points"].items():
        h = float(dem(np.array([lon]), np.array([lat]))[0])
        d = float(dN([lon], [lat])[0])
        print(f"  {name:28s} CopDEM {h:7.1f} m  dN {d:+.2f} m  EGM96 terrain {h + d:7.1f} m")


def main():
    shapes = None
    if len(sys.argv) > 1:
        import shapefile
        shapes = shapefile.Reader(sys.argv[1]).shapes()
    OUT.mkdir(parents=True, exist_ok=True)
    for key, cfg in REGIONS.items():
        dem = DemSampler(cfg["tiles"])
        point_table(cfg, dem)
        region_map(key, cfg, dem, shapes)
        region_profiles(key, cfg, dem)


if __name__ == "__main__":
    main()
