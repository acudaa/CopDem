#!/usr/bin/env python3
"""Vertical reference system conversions for the DEM validation pipeline.

Copernicus DEM GLO-30 heights are referenced to the EGM2008 geoid
(EPSG:3855). Obstacle elevation data's vertical reference is NOT uniform
across states — the generic ICAO/AIXM assumption is EGM96, but individual
states' actual published datasets can differ significantly. Confirmed case:
Austria's obstacle data set states "EVRS" and is realized as EVRF2000
Austria height (EPSG:9274), a national height system whose separation from
EGM96 reaches ~2.5 m in the Alps — but only ~0.1 m from EGM2008. Using the
wrong assumed datum here would inject Alpine-scale spurious error into
exactly the terrain this study most needs to get right.

Conclusion: never assume a source's vertical datum — read it from the
source's own documentation per state, register it below, and use its exact
EPSG code. This module is intentionally generic over the source vertical
CRS rather than hardcoded to EGM96, for exactly that reason.

Conversions use pyproj's compound-CRS mechanism ("EPSG:4326+<vertical>"),
which accounts for the fact that geoid/quasigeoid undulation varies
spatially — height alone is not enough, the horizontal position must be
passed too.

Requires network access the first time each grid is used, so PROJ can fetch
it from the PROJ CDN (https://cdn.proj.org). Grids are cached locally by
PROJ after first use.
"""
from pyproj import CRS, Transformer
from pyproj.network import set_network_enabled

set_network_enabled(True)

WGS84_3D = 4979              # WGS84 ellipsoidal height
EGM96 = 5773                 # EGM96 geoid height (generic ICAO/AIXM default —
                              # verify per state before trusting this)
EGM2008 = 3855                # EGM2008 geoid height (Copernicus DEM's native reference)
GHA = 5778                    # GHA height ("Gebrauchshoehen Adria" / "Adria Triest") —
                              # Austria's legacy practical height system, datum Trieste.
                              # NOT the same as EVRF2000 Austria (EPSG:9274) - see
                              # SOURCE_VERTICAL_CRS["AT_LIDAR_DHM"] below.
TRIESTE_HEIGHT = 5195         # Trieste height (datum EPSG:1050) - normal-orthometric
                              # heights referenced to mean Adriatic Sea level at Trieste's
                              # Molo Sartorio gauge, applicable per EPSG.io to "Montenegro
                              # onshore" and matching the physical datum description in
                              # SMATSA's AIP GEN 2.1 ("mean level of the Adriatic Sea...
                              # epoch 1971.0"). Kept here for documentation/reference only
                              # - DO NOT use this for actual conversions. Verified
                              # empirically (see docs/montenegro.md) that PROJ has no real
                              # transformation grid for EPSG:5195: geoid_to_ellipsoidal()
                              # silently returns the input height UNCHANGED (0.0 undulation
                              # applied) instead of erroring, which is worse than useless -
                              # a wrong-but-plausible-looking number. Caught only because
                              # the resulting EGM2008 value was implausible (~-32m at a
                              # ~7m-elevation valley site, a ~39m "correction" where a few
                              # tenths of a metre was expected).

# Per-source vertical datum registry — the per-state (and per-*source*:
# different products from the same state can use different datums, see
# below) audit called for in the workflow's step 2. Add an entry here only
# after confirming it against the source's own documentation, not by
# assumption.
SOURCE_VERTICAL_CRS = {
    "AT": 9274,   # Austria obstacle data set: "EVRS", realized as EVRF2000 Austria height
    # Austria's national 10m LiDAR-derived DHM (dhm_at_lamb_10m_2018.tif).
    # Corrected from an initial instructed assumption of EVRF2000 Austria
    # (same key as above) after the user questioned it: BEV's own product
    # page for this exact product line ("Digitales Gelaendehoehenmodell -
    # Hoehenraster") states its vertical reference as "Adria Triest"
    # (EPSG:5778, GHA height) - a DIFFERENT, older system from EVRF2000
    # Austria, with an official EPSG grid-based transform between them
    # (EPSG:9275) confirming they're not interchangeable. Verified
    # numerically: GHA->EGM2008 vs EVRF2000-AT->EGM2008 differ by
    # -0.47m/+0.12m/-0.24m at three test points - real, not negligible for
    # this project's error scale. See docs/lidar_comparison.md.
    "AT_LIDAR_DHM": GHA,
    # Montenegro obstacle data set (VFR AIP Srbija/Crna Gora, ENR 5.4).
    # Montenegro's TRUE national datum is Trieste height (EPSG:5195, see
    # above) - but PROJ can't actually transform it (verified: silent
    # no-op, not an error), so it's unusable here even though it's the
    # "correct" answer on paper. Falling back to EGM96 instead - NOT a
    # guess: SMATSA's own AIP GEN 2.1 (Serbia/Montenegro) section 4.2
    # states "Earth Gravitational Model 1996 (EGM 96) is in use. This
    # model is used only for transformation of ellipsoidal heights in
    # orthometric, for points with required accuracy below 1 M" - i.e.
    # EGM96 is what SMATSA itself actually uses in practice for exactly
    # this kind of conversion, not a generic ICAO/AIXM default assumed
    # without checking (contrast with Austria, where EGM96 was explicitly
    # NOT what the source used). See docs/montenegro.md.
    "ME": EGM96,
    # Serbia obstacle data set - the SAME document as Montenegro's (VFR AIP
    # Srbija/Crna Gora, ENR 5.4, section "a) Srbija"), published by the same
    # provider (SMATSA) under the same GEN 2.1 section 4.2 EGM96 statement,
    # which covers both states. Serbia's national height system is also
    # Trieste-referenced (same PROJ dead end as EPSG:5195 above), so the
    # same reasoning and the same answer apply. See docs/serbia.md.
    "RS": EGM96,
}

_transformer_cache = {}


def _compound_crs(vertical_epsg: int) -> CRS:
    return CRS.from_user_input(f"EPSG:4326+{vertical_epsg}")


def _get_transformer(src_epsg, dst_epsg) -> Transformer:
    key = (src_epsg, dst_epsg)
    if key not in _transformer_cache:
        src = CRS.from_epsg(src_epsg) if src_epsg == WGS84_3D else _compound_crs(src_epsg)
        dst = CRS.from_epsg(dst_epsg) if dst_epsg == WGS84_3D else _compound_crs(dst_epsg)
        _transformer_cache[key] = Transformer.from_crs(src, dst, always_xy=True)
    return _transformer_cache[key]


def geoid_to_ellipsoidal(lon: float, lat: float, height: float, vertical_epsg: int) -> float:
    """Convert a geoid-referenced height (e.g. EGM96 or EGM2008) to WGS84
    ellipsoidal height at the given position."""
    transformer = _get_transformer(vertical_epsg, WGS84_3D)
    _, _, h = transformer.transform(lon, lat, height)
    return h


def ellipsoidal_to_geoid(lon: float, lat: float, height: float, vertical_epsg: int) -> float:
    """Convert a WGS84 ellipsoidal height to a geoid-referenced height
    (e.g. EGM96 or EGM2008) at the given position."""
    transformer = _get_transformer(WGS84_3D, vertical_epsg)
    _, _, h = transformer.transform(lon, lat, height)
    return h


def to_egm2008(lon: float, lat: float, height: float, source_vertical_epsg: int) -> float:
    """Convert a height in any registered source vertical CRS to EGM2008
    (Copernicus DEM's native reference) — the general-purpose entry point
    the obstacle-ingestion pipeline should use, instead of assuming EGM96."""
    if source_vertical_epsg == EGM2008:
        return height
    h_ellipsoidal = geoid_to_ellipsoidal(lon, lat, height, source_vertical_epsg)
    return ellipsoidal_to_geoid(lon, lat, h_ellipsoidal, EGM2008)


def egm96_to_egm2008(lon: float, lat: float, height_egm96: float) -> float:
    """Convert an EGM96-referenced height to EGM2008. Only valid where EGM96
    has actually been confirmed as the source's real vertical datum —
    see SOURCE_VERTICAL_CRS."""
    return to_egm2008(lon, lat, height_egm96, EGM96)


if __name__ == "__main__":
    # Self-test: round-trip a sample point (Vienna area) and check we get
    # back (close to) the original value, plus report the actual
    # EGM96 <-> EGM2008 separation at that point.
    lon, lat = 16.37, 48.21  # Vienna
    h_egm96 = 200.0

    h_ellip = geoid_to_ellipsoidal(lon, lat, h_egm96, EGM96)
    h_back = ellipsoidal_to_geoid(lon, lat, h_ellip, EGM96)
    print(f"EGM96 {h_egm96:.3f} m -> ellipsoidal {h_ellip:.3f} m -> back {h_back:.3f} m "
          f"(round-trip error: {abs(h_back - h_egm96):.6f} m)")

    h_egm2008 = egm96_to_egm2008(lon, lat, h_egm96)
    print(f"EGM96 {h_egm96:.3f} m -> EGM2008 {h_egm2008:.3f} m "
          f"(geoid separation at Vienna: {h_egm2008 - h_egm96:+.3f} m)")

    # Austria's actual obstacle-data datum: EVRF2000 Austria height (EPSG:9274)
    lon_at, lat_at = 10.9, 46.9  # Oetztal Alps, Tyrol — largest known EGM96 divergence
    h_evrf_at = 500.0
    h_egm2008_at = to_egm2008(lon_at, lat_at, h_evrf_at, SOURCE_VERTICAL_CRS["AT"])
    h_egm96_at = to_egm2008(lon_at, lat_at, h_evrf_at, SOURCE_VERTICAL_CRS["AT"])
    print(f"\nEVRF2000 Austria {h_evrf_at:.3f} m -> EGM2008 {h_egm2008_at:.3f} m "
          f"(separation: {h_egm2008_at - h_evrf_at:+.3f} m)")
    h_egm96_equiv = ellipsoidal_to_geoid(
        lon_at, lat_at, geoid_to_ellipsoidal(lon_at, lat_at, h_evrf_at, SOURCE_VERTICAL_CRS["AT"]), EGM96
    )
    print(f"For comparison, EVRF2000 Austria vs EGM96 separation: "
          f"{h_egm96_equiv - h_evrf_at:+.3f} m (this is the error avoided by NOT "
          f"assuming the generic ICAO/AIXM EGM96 default)")

    # Austria's LiDAR DHM datum: GHA height (EPSG:5778) - corrected from an
    # earlier instructed assumption of EVRF2000 Austria after the user
    # questioned it. Confirm the two really do differ, at several points.
    print("\nGHA (Austria LiDAR DHM) vs EVRF2000 Austria (obstacle data), both -> EGM2008:")
    for name, lon_t, lat_t in [("Vienna", 16.37, 48.21), ("Tyrol", 10.9, 46.9), ("near Graz", 15.4, 47.1)]:
        h = 500.0
        h_via_gha = to_egm2008(lon_t, lat_t, h, GHA)
        h_via_evrf = to_egm2008(lon_t, lat_t, h, SOURCE_VERTICAL_CRS["AT"])
        print(f"  {name}: GHA->EGM2008={h_via_gha:.3f}  EVRF2000-AT->EGM2008={h_via_evrf:.3f}  "
              f"diff={h_via_gha - h_via_evrf:+.3f} m")
