# EGM2008 − EGM96 geoid separation by country — inputs for the case study

Case study: `cs-av-dem-egm96-egm2008-geoid-mismatch`.
Generated 2026-12-07 by `pipeline/analyze_egm96_egm2008_by_country.py` (table, CSV) and
`pipeline/plot_egm96_egm2008_europe_map.py` (maps). Regional maps and profiles come from
`pipeline/plot_geoid_mismatch_regions.py`.

## Sign convention (state this explicitly in the article)

| Symbol | Meaning |
|---|---|
| N96, N08 | Geoid undulation above the WGS84 ellipsoid, EGM96 (EPSG:5773) / EGM2008 (EPSG:3855) |
| **ΔN = N08 − N96** | What the tables below report |
| H08 = H96 − ΔN | Re-referencing a height at a point |

A **positive ΔN** means the EGM2008 geoid lies above the EGM96 geoid. The same physical point (an obstacle top,
a terrain cell) therefore gets a **lower** height on EGM2008, which is Copernicus DEM's native datum, than on
EGM96, the usual ICAO/AIXM datum for obstacle and aerodrome data. If an EGM96 obstacle height is compared with a
CopDEM terrain height without conversion, the obstacle looks taller above terrain than it is by ΔN.
(The project's earlier rasters, `data/egm96_egm2008_undulation_*.tif`, store the *height correction*
H08 − H96 = −ΔN; this is why their sign is opposite.)

## What "+" and "−" mean when Copernicus DEM is used without geoid conversion

**Scenario.** An aviation user works in an EGM96 system:
- AIP/eTOD obstacle and aerodrome elevations follow the ICAO/AIXM convention.
- Avionics convert GNSS altitude to MSL with EGM96.

The user loads Copernicus DEM heights, which are referenced to EGM2008, **and does not convert them**.

> **True terrain height in your EGM96 system = Copernicus DEM value + ΔN**

| ΔN sign | What raw Copernicus DEM shows you | Terrain clearance you compute (aircraft or obstacle top minus terrain) | Obstacle height above ground (AIP obstacle elevation − CopDEM) | Safety direction |
|---|---|---|---|---|
| **+ (plus)**, red in all figures | Terrain **ΔN metres too LOW** | **Too large** by ΔN | Too large by ΔN (obstacle looks taller than it is) | **Non-conservative** for terrain clearance. You have less margin than you think. |
| **− (minus)**, blue in all figures | Terrain **\|ΔN\| metres too HIGH** | Too small by \|ΔN\| | Too small by \|ΔN\| (obstacle looks shorter) | Conservative for terrain clearance. Non-conservative where obstacles are screened by height above ground: one near a threshold can drop out. |

Worked examples. Heights are Copernicus DEM sampled at the coordinates given. They are not published aerodrome
elevations.

| Location | Copernicus DEM (EGM2008) | ΔN | Same terrain on EGM96 | Meaning for the raw-DEM user |
|---|--:|--:|--:|---|
| Colombia ΔN maximum, Cordillera Central, 3.74°N 75.88°W | 3 661.1 m | **+7.70 m** | 3 668.8 m | Terrain shown 7.7 m too low; clearance overstated by 7.7 m |
| SKBO Bogotá El Dorado (ARP) | 2 546.2 m | +0.84 m | 2 547.1 m | Terrain shown 0.8 m too low |
| Profile A, Eastern Cordillera east of Bogotá | — | up to +2.91 m | — | Terrain shown up to 2.9 m too low |
| Profile A, Cauca and Magdalena valleys | — | down to −2.53 m | — | Terrain shown up to 2.5 m too high (conservative) |
| SKIB Ibagué (ARP) | 915.4 m | −0.44 m | 915.0 m | Terrain shown 0.4 m too high |
| Montenegro ΔN maximum, Orjen, 42.58°N 18.54°E | 1 453.2 m | **+1.75 m** | 1 454.9 m | Terrain shown 1.75 m too low |
| LYTV Tivat (ARP) | 5.0 m | +1.20 m | 6.2 m | Terrain shown 1.2 m too low |
| LYPG Podgorica (ARP) | 30.3 m | −0.03 m | 30.3 m | Negligible |

**Why nobody notices.** On a terrain profile the two curves (CopDEM as published, and CopDEM + ΔN) cannot be told
apart. Up to 7.7 m on a 4 000 m mountain is below line width. The error is also smooth: it changes over tens of
kilometres, so it looks like nothing in a DEM and only shows up as a bias against surveyed points.

**Fix.** Convert before use, H96 = H_CopDEM + ΔN, with the PROJ grids (`EPSG:4326+3855` → `EPSG:4326+5773`;
see `pipeline/vertical_datum.py`). Alternatively, keep the whole system on EGM2008 and convert the EGM96 data
instead. The sign must be applied once and in the right direction. Applying it twice, or the wrong way round,
doubles the error.

Figures (folder `regions/`):

- `bogota_map.png`, `montenegro_map.png` — terrain (hillshade) next to the ΔN map, with profile lines and airports.
- `bogota_profiles.png`, `montenegro_profiles.png`
  - Bogotá: profile A runs through SKBO; profile B runs through Colombia's ΔN maximum.
  - Montenegro: profile A runs through the country's ΔN maximum; profile B follows the Tivat–Podgorica line.
- `*_profiles.csv` — the profile samples (distance, lon, lat, CopDEM height, ΔN, EGM96 height) for re-plotting.

Copernicus DEM was taken from CDSE through `pipeline/dem_tiles.py`: 90 m for Bogotá, 30 m for Montenegro. The
kinks in the ΔN curves come from bilinear interpolation of the 15′ EGM96 grid.

## Key findings

1. **Mainland Europe: −1.3 m … +3.1 m.** The largest positive values are in the Southern Carpathians
   (Romania +3.06 m), the central Balkans (Kosovo +2.84, Serbia +2.75, North Macedonia +2.65, Bulgaria +2.47),
   and the Alps (Italy +2.69, Austria +2.68, Switzerland +2.37, France +2.21). The most negative mainland values
   are around −1.2 m (France/Corsica −1.25, Romania −1.16, Italy −1.02).
2. **Volcanic islands are the European extreme.** The Canary Islands range from −3.52 to +3.92 m (7.4 m spread
   within about 200 km). Madeira and the Azores have systematic offsets of +0.4 to +2.4 m.
3. **In mountain countries the offset is systematic as well as local.** The country-wide mean ΔN is
   +1.54 m in Kosovo, +1.21 m in Switzerland, +1.07 m in Bulgaria, +0.93 m in Serbia and +0.69 m in Austria.
   More than half of the territory of Kosovo, Switzerland, Bulgaria, Serbia, Montenegro and Austria exceeds
   |ΔN| > 0.5 m.
4. **Flat or well-surveyed lowlands are small.** The Benelux countries, Hungary, Belarus, Finland, the Czech
   Republic and Slovakia all stay within ±0.7 m, and none of them exceeds 1 m anywhere.
5. **Outside Europe the effect is several times larger.**
   - Colombia: −3.4 to +7.7 m, peaking in the Cordillera Central and Oriental near 3.7°N 75.9°W.
   - Turkey: Anatolia −3.4 to +5.8 m. East Thrace, the European part, is only ±0.9 m.
   - Bhutan: −4.6 to +1.7 m, with a whole-country mean of −1.68 m, so the bias covers the entire country.
   - Kenya: −1.4 to +2.6 m.
6. **Why the pattern follows relief.** EGM96 is complete to degree and order 360, which resolves features of
   about 55 km half-wavelength. EGM2008 goes to degree 2190, about 9 km, and adds much denser gravity data plus
   topographic information. The difference is therefore mostly the short-wavelength, terrain-correlated geoid
   signal that EGM96 cannot represent. It is concentrated in high, rugged relief and in regions where
   terrestrial gravity coverage in 1996 was poor (Anatolia, Andes, Himalaya, ocean islands).
7. **The difference is large relative to aviation tolerances.** The ICAO PANS-AIM (Doc 10066) terrain and
   obstacle data numerical requirements set vertical accuracy at 30 m for Area 1, 3 m for Area 2, 0.5 m for
   Area 3 and 1 m for Area 4. *Check these against the edition the article cites.*
   - The datum mismatch alone exceeds the Area 3 figure (0.5 m) somewhere in 43 of the 49 European areas
     analysed.
   - It reaches the Area 2 figure (3 m) in Romania and the Canaries, and exceeds it in Colombia, Anatolia and
     Bhutan.
   - It also uses a substantial share of CopDEM's own absolute vertical accuracy target (< 4 m LE90).
8. **EGM2008 is the better reference, but neither model is a national height system.** The project's own
   Austria check (`pipeline/vertical_datum.py`) found that EVRF2000-Austria differs from EGM96 by about 2.5 m in
   the Alps, but from EGM2008 by only about 0.1 m. ΔN should therefore be read as the error of an *unconverted
   EGM96 dataset*, not as uncertainty in CopDEM. Separately, national datums (Trieste, EVRF, …) differ from both
   models, so the actual vertical datum of each source must be confirmed.

## Method

- **Geoid grids.** The official PROJ grids `us_nga_egm96_15.tif` (15′) and `us_nga_egm08_25.tif` (2.5′),
  evaluated with pyproj compound-CRS transforms (bilinear interpolation). This is the same code path as the
  project's conversion pipeline. Spot check at Vienna: ΔN = −0.071 m, matching the `vertical_datum.py`
  self-test.
- **Boundaries.** Natural Earth 1:10m admin-0 countries (v5).
  - European countries are clipped to 32°W–45°E, 27°N–82°N, which drops overseas territories.
  - Canaries, Azores, Madeira, Svalbard/Jan Mayen and East Thrace are reported as separate rows, so that the
    mainland figures are not driven by them.
- **Sampling.** A regular 1′ lon/lat lattice (about 1.2–1.9 km) inside each polygon. Areas under 2 000 km² use an
  adaptive finer step, with at least about 2 000 points. In total, about 3.8 million points were evaluated.
- **Cross-check.** Serbia's maximum, |ΔN| = 2.75 m at 42.6°N 21.8°E, equals the maximum of the project's
  independently built `egm96_egm2008_undulation_serbia.tif`.
- **Caveats.**
  - Min/max values are lattice-point extremes; the true extreme may be a few centimetres larger.
  - Area percentages are lattice-point shares. On a lon/lat lattice this slightly over-weights northern
    points, which is negligible at country scale.
  - The EGM96 grid at 15′ is itself an interpolated product. Its spherical-harmonic synthesis at a point could
    differ by a few centimetres.

## Files

- `egm2008_minus_egm96_by_country.csv` — all statistics, including the lat/lon of each extreme, mean, std,
  P1/P99 and the N96/N08 ranges.
- `dN_map_europe.png` (colour scale capped at ±3 m), plus `dN_map_turkey.png`, `dN_map_colombia.png`,
  `dN_map_bhutan.png` and `dN_map_kenya.png`. The map panels are rectangular, so they also show values outside
  the country, which is why their extremes exceed the table.

## Tables

Sorted by maximum |ΔN|, descending. "Area |ΔN|>x" is the share of the country's lattice points.

### Europe

| # | Country / area | Min ΔN (m) | at | Max ΔN (m) | at | Range (m) | Mean (m) | Max \|ΔN\| (m) | Area \|ΔN\|>0.5 m | Area \|ΔN\|>1 m |
|--:|---|--:|---|--:|---|--:|--:|--:|--:|--:|
| 1 | Spain - Canary Islands | -3.52 | 28.26°N 16.39°W | +3.92 | 28.71°N 17.88°W | 7.44 | +0.97 | 3.92 | 98 % | 95 % |
| 2 | Romania | -1.16 | 44.96°N 23.21°E | +3.06 | 45.54°N 23.74°E | 4.22 | +0.45 | 3.06 | 44 % | 17 % |
| 3 | Kosovo | +0.36 | 43.19°N 20.61°E | +2.84 | 42.54°N 21.38°E | 2.48 | +1.54 | 2.84 | 100 % | 72 % |
| 4 | Serbia | -0.38 | 45.54°N 19.49°E | +2.75 | 42.62°N 21.76°E | 3.13 | +0.93 | 2.75 | 67 % | 46 % |
| 5 | Italy | -1.02 | 39.71°N 16.52°E | +2.69 | 45.88°N 8.21°E | 3.70 | +0.38 | 2.69 | 37 % | 20 % |
| 6 | Austria | -0.46 | 48.61°N 16.93°E | +2.68 | 46.84°N 10.96°E | 3.14 | +0.69 | 2.68 | 53 % | 32 % |
| 7 | North Macedonia | -0.61 | 41.49°N 22.01°E | +2.65 | 42.24°N 21.48°E | 3.26 | +0.41 | 2.65 | 37 % | 16 % |
| 8 | Bulgaria | -0.32 | 41.98°N 28.01°E | +2.47 | 43.41°N 22.68°E | 2.79 | +1.07 | 2.47 | 93 % | 60 % |
| 9 | Portugal - Madeira | +0.60 | 32.56°N 16.52°W | +2.38 | 32.71°N 16.92°W | 1.78 | +1.90 | 2.38 | 100 % | 98 % |
| 10 | Switzerland | +0.24 | 47.49°N 6.99°E | +2.37 | 46.54°N 8.09°E | 2.14 | +1.21 | 2.37 | 87 % | 57 % |
| 11 | France | -1.25 | 42.02°N 9.46°E | +2.21 | 45.33°N 7.09°E | 3.47 | +0.06 | 2.21 | 10 % | 3 % |
| 12 | Iceland | -0.18 | 66.01°N 21.34°W | +2.21 | 64.21°N 16.57°W | 2.39 | +0.41 | 2.21 | 24 % | 9 % |
| 13 | Portugal - Azores | +0.44 | 39.04°N 27.94°W | +2.15 | 36.99°N 25.09°W | 1.70 | +1.23 | 2.15 | 100 % | 80 % |
| 14 | Greece | -0.84 | 40.38°N 22.66°E | +2.11 | 36.17°N 27.91°E | 2.94 | +0.14 | 2.11 | 22 % | 2 % |
| 15 | Norway (excl. rows below) | -0.56 | 69.92°N 23.24°E | +2.03 | 61.54°N 8.34°E | 2.59 | +0.34 | 2.03 | 24 % | 5 % |
| 16 | Spain (excl. rows below) | -0.92 | 39.99°N 5.26°W | +1.80 | 37.04°N 3.33°W | 2.72 | +0.32 | 1.80 | 24 % | 3 % |
| 17 | Montenegro | -0.12 | 42.29°N 19.36°E | +1.75 | 42.58°N 18.54°E | 1.87 | +0.72 | 1.75 | 71 % | 20 % |
| 18 | Germany | -0.55 | 49.99°N 11.49°E | +1.75 | 47.27°N 10.16°E | 2.29 | +0.09 | 1.75 | 4 % | 1 % |
| 19 | Bosnia and Herzegovina | -0.70 | 43.29°N 17.79°E | +1.70 | 42.58°N 18.49°E | 2.41 | +0.02 | 1.70 | 9 % | 1 % |
| 20 | Cyprus | -0.20 | 34.71°N 33.26°E | +1.64 | 35.08°N 32.62°E | 1.84 | +0.74 | 1.64 | 67 % | 31 % |
| 21 | Slovenia | -0.27 | 46.04°N 14.54°E | +1.55 | 46.38°N 13.76°E | 1.82 | +0.23 | 1.55 | 16 % | 5 % |
| 22 | Andorra | +0.92 | 42.43°N 1.46°E | +1.52 | 42.62°N 1.46°E | 0.60 | +1.28 | 1.52 | 100 % | 96 % |
| 23 | Croatia | -0.80 | 45.12°N 14.57°E | +1.49 | 42.54°N 18.44°E | 2.29 | -0.15 | 1.49 | 6 % | 0 % |
| 24 | Albania | -0.65 | 41.04°N 19.99°E | +1.48 | 42.54°N 20.06°E | 2.14 | +0.15 | 1.48 | 19 % | 1 % |
| 25 | Norway - Svalbard & Jan Mayen | -1.26 | 78.96°N 11.36°E | +1.40 | 71.04°N 8.18°W | 2.66 | -0.18 | 1.40 | 28 % | 1 % |
| 26 | Liechtenstein | +0.85 | 47.25°N 9.54°E | +1.35 | 47.08°N 9.61°E | 0.49 | +1.10 | 1.35 | 100 % | 80 % |
| 27 | Lithuania | -0.02 | 56.09°N 21.49°E | +1.03 | 56.29°N 23.12°E | 1.05 | +0.33 | 1.03 | 13 % | 0 % |
| 28 | Latvia | -0.01 | 56.12°N 21.21°E | +1.02 | 56.33°N 23.12°E | 1.03 | +0.51 | 1.02 | 50 % | 0 % |
| 29 | Denmark | -0.35 | 56.54°N 9.01°E | +1.02 | 55.12°N 14.96°E | 1.37 | +0.12 | 1.02 | 2 % | 0 % |
| 30 | Malta | +0.81 | 36.06°N 14.18°E | +1.01 | 35.92°N 14.38°E | 0.20 | +0.94 | 1.01 | 100 % | 2 % |
| 31 | United Kingdom | -0.28 | 57.08°N 2.59°W | +1.00 | 53.12°N 3.96°W | 1.27 | +0.32 | 1.00 | 15 % | 0 % |
| 32 | Portugal (excl. rows below) | -0.34 | 40.46°N 7.96°W | +0.97 | 42.04°N 8.12°W | 1.31 | +0.29 | 0.97 | 15 % | 0 % |
| 33 | Sweden | -0.44 | 66.92°N 17.76°E | +0.91 | 68.08°N 18.12°E | 1.35 | +0.09 | 0.91 | 1 % | 0 % |
| 34 | Ukraine | -0.89 | 45.54°N 28.62°E | +0.71 | 50.54°N 32.96°E | 1.60 | +0.04 | 0.89 | 5 % | 0 % |
| 35 | Moldova | -0.87 | 45.58°N 28.51°E | +0.16 | 46.42°N 29.88°E | 1.03 | -0.19 | 0.87 | 8 % | 0 % |
| 36 | Monaco | +0.70 | 43.72°N 7.41°E | +0.87 | 43.76°N 7.41°E | 0.17 | +0.78 | 0.87 | 100 % | 0 % |
| 37 | Poland | -0.81 | 49.58°N 22.24°E | +0.69 | 54.56°N 16.66°E | 1.50 | -0.05 | 0.81 | 3 % | 0 % |
| 38 | Estonia | -0.14 | 59.46°N 24.46°E | +0.80 | 57.91°N 24.44°E | 0.94 | +0.27 | 0.80 | 12 % | 0 % |
| 39 | Ireland | -0.11 | 55.01°N 8.44°W | +0.72 | 53.01°N 6.34°W | 0.82 | +0.29 | 0.72 | 6 % | 0 % |
| 40 | Czech Republic | -0.57 | 50.24°N 12.79°E | +0.68 | 50.09°N 17.26°E | 1.25 | -0.03 | 0.68 | 1 % | 0 % |
| 41 | Slovakia | -0.54 | 48.74°N 22.12°E | +0.64 | 49.21°N 20.09°E | 1.18 | -0.10 | 0.64 | 1 % | 0 % |
| 42 | Hungary | -0.52 | 48.51°N 21.21°E | +0.32 | 47.38°N 16.44°E | 0.84 | -0.24 | 0.52 | 0 % | 0 % |
| 43 | Belarus | -0.48 | 52.08°N 27.74°E | +0.51 | 54.96°N 28.68°E | 1.00 | +0.07 | 0.51 | 0 % | 0 % |
| 44 | Finland | -0.41 | 68.51°N 22.18°E | +0.50 | 68.33°N 28.57°E | 0.91 | +0.10 | 0.50 | 0 % | 0 % |
| 45 | Netherlands | -0.25 | 51.08°N 5.96°E | +0.40 | 53.23°N 4.92°E | 0.65 | +0.15 | 0.40 | 0 % | 0 % |
| 46 | Belgium | -0.18 | 51.11°N 5.83°E | +0.38 | 50.46°N 6.33°E | 0.56 | +0.04 | 0.38 | 0 % | 0 % |
| 47 | San Marino | -0.34 | 43.98°N 12.46°E | -0.24 | 43.89°N 12.43°E | 0.10 | -0.30 | 0.34 | 0 % | 0 % |
| 48 | Luxembourg | -0.11 | 49.79°N 6.46°E | +0.24 | 49.89°N 5.72°E | 0.34 | +0.07 | 0.24 | 0 % | 0 % |
| 49 | Vatican City | -0.07 | 41.90°N 12.45°E | -0.07 | 41.90°N 12.45°E | 0.00 | -0.07 | 0.07 | 0 % | 0 % |

### Turkey, Colombia, Bhutan, Kenya

| # | Country / area | Min ΔN (m) | at | Max ΔN (m) | at | Range (m) | Mean (m) | Max \|ΔN\| (m) | Area \|ΔN\|>0.5 m | Area \|ΔN\|>1 m |
|--:|---|--:|---|--:|---|--:|--:|--:|--:|--:|
| 1 | Colombia | -3.36 | 1.71°N 73.09°W | +7.72 | 3.74°N 75.88°W | 11.08 | +0.17 | 7.72 | 70 % | 41 % |
| 2 | Turkey – Anatolia (Asian part) | -3.40 | 37.62°N 36.74°E | +5.77 | 40.54°N 38.17°E | 9.17 | +0.57 | 5.77 | 63 % | 39 % |
| 3 | Bhutan | -4.56 | 27.24°N 89.12°E | +1.74 | 28.16°N 90.42°E | 6.29 | -1.68 | 4.56 | 90 % | 77 % |
| 4 | Kenya | -1.43 | 4.24°N 34.09°E | +2.60 | 1.07°N 34.54°E | 4.02 | -0.13 | 2.60 | 25 % | 3 % |
| 5 | Turkey - East Thrace (European part) | -0.88 | 41.34°N 27.49°E | +0.75 | 42.08°N 27.04°E | 1.63 | -0.03 | 0.88 | 28 % | 0 % |
