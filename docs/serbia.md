# Serbia — design decisions

Serbia is the third country in this project (after Austria and Montenegro).
It reuses almost everything from Montenegro, because both countries' obstacle
data come from **the same document** and **the same air navigation services
provider (SMATSA)**. Read [montenegro.md](montenegro.md) first: this file
only records where Serbia differs.

Reproduce everything with one command from the repo root:

```bash
python pipeline/run_serbia.py            # ingest → dem → vrt → extract → geojson → undulation → report → word → qgis
python pipeline/run_serbia.py extract    # resume from a given step
```

## Data source: already in hand

The VFR AIP Serbia/Montenegro **ENR 5.4 "Air Navigation Obstacles"** PDF
that was downloaded for Montenegro (via the user's EAD Basic access, see
montenegro.md) covers both states in one table: **"a) Srbija"** first, then
"b) Crna Gora". No new download was needed. The file stays where it was,
`data/obstacles/montenegro/VFR_LY_ENR_5_4_en_2026-04-16.pdf` (AIRAC AMDT
3/26). Serbia's outputs go to `data/obstacles/serbia/`.

`pipeline/obstacles_serbia.py` slices the text between the two section
markers and reuses `obstacles_montenegro._parse_chunk` row by row (same
`LY_OBST_NNNN` anchoring, ELEV/HGT in feet, and **base = top − AGL height**
rule). What changed in the shared parser:

- `_parse_chunk` takes an optional obstacle-type table, since Serbia has a
  wider type mix: **Wind turbine (Vetrogenerator), Chimney (Dimnjak),
  Antenna (Antena), Tower (Toranj), Bridge pilon (Pilon mosta)**. An unknown
  type is reported as a parse error, not dropped silently.
- The light-type regex now also accepts `LIM` (and a few other standard
  codes), not just `FLG`. Serbia uses `LIM / R` and `LIM / W`. Re-parsing
  Montenegro after both changes gives the same 51 rows, field for field.

**Result: 183 of 183 designations parsed, 0 errors.** Types: wind turbine
164, chimney 11, antenna 5, tower 2, bridge pylon 1.

71 obstacles have `lit` and `obst_lgt_type_colour` blank because the AIP
publishes them as `NIL` (no lighting information). That reflects the
source; it is not a parsing gap.

## Scope: same ≥100 m AGL caveat, plus a terrain skew

The ENR 5.4 scope is the same as Montenegro's: only **permanent obstacles
≥328 FT (100 M) AGL**, not a full national inventory. On top of that,
Serbia's sample has a **strong geographic and terrain skew**:

- 164 of 183 points are wind turbines, almost all in the **flat
  Vojvodina/Banat lowlands** (Alibunar, Kovačica, Čibuk, Košava, Kula, etc.).
- All obstacles lie between ~43.6°N and ~46.1°N and between ~19.6°E and
  ~21.2°E. **Nothing is listed for southern Serbia or Kosovo.**

So Serbia's numbers mostly describe CopDEM over **flat, open, often
agricultural terrain**. Montenegro's wind farms sit on karst plateaus and
coastal hills. A difference between the two countries' statistics should be
read as a terrain/sample difference first, before treating it as a
country-level CopDEM accuracy difference.

## Vertical datum: EGM96, for the same reason as Montenegro

`SOURCE_VERTICAL_CRS["RS"] = EGM96` in `vertical_datum.py`. SMATSA's AIP
GEN 2.1 §4.2 ("EGM 96 is in use…") is one statement covering both states.
Serbia's national height system is also referenced to the Trieste tide
gauge, so it hits the same dead end as Montenegro's EPSG:5195: PROJ has no
transformation grid for it. Per-obstacle EGM96→EGM2008 corrections fall in
**−1.13 to +0.27 m**, in line with Montenegro's range.

## DEM

- Copernicus DEM GLO-30, fetched from CDSE for the **whole country**
  (`dem_tiles.SERBIA_BBOX = (18.80, 41.85, 23.05, 46.20)`, including
  Kosovo's extent), 35 chunks in `data/dem_tiles_serbia/`. This matches the
  whole-country mosaics for Austria and Montenegro, even though the
  obstacles only cover the northern half.
- Sampling: `extract_dem.run()` unchanged (single-cell bilinear + 5×5 window,
  read from the native chunk files, never from the VRT).
- No LiDAR / national ground-truth DEM for Serbia. Comparison is CopDEM only.

## EGM96 vs. EGM2008 undulation rasters

`build_egm96_undulation_raster.build()` now takes paths as parameters
(Montenegro's are the defaults). For Serbia it writes
`data/egm96_egm2008_undulation_serbia.tif` and
`data/dem_mosaic_serbia_egm96.tif`, using the same coarse-grid + bilinear
upsampling method. There is no separate HTML note for Serbia's undulation
(Montenegro has `egm96_egm2008_undulation_montenegro.html`). The layer is in
the QGIS project, and the range is summarized below.

## Results

All 183 obstacles were sampled with a full 5×5 window (none at a chunk
edge). Discrepancy = CopDEM − obstacle base, on EGM2008, in metres.

| | n | mean | median | stdev | p5 | p95 | min | max |
|---|---|---|---|---|---|---|---|---|
| Single-cell | 183 | −0.24 | −0.90 | 4.21 | −2.06 | 3.09 | −5.04 | 47.11 |
| 5×5 median | 183 | −0.52 | −0.90 | 3.10 | −2.32 | 1.68 | −4.13 | 37.44 |
| *Montenegro, single-cell (for reference)* | *51* | *5.28* | *7.21* | *5.43* | | | | |

By type (single-cell): **wind turbines** n=164, mean −0.89, σ 0.72 (156 of
164 within ±2 m); chimneys n=11, mean +2.89; antennas n=5, mean +8.30
(median −1.21, pulled up by one outlier); towers n=2, mean +3.33; bridge
pylon n=1, +22.2.

**Takeaway:** over flat, open terrain (the wind-farm sample), CopDEM matches
the AIP base elevations to within about a metre, with a small consistent
negative bias (~−0.9 m). That is much tighter than Montenegro, where the
wind farms are in rugged karst and coastal terrain (mean +5.3 m). Most of
that gap is likely terrain, not country. See "Scope" above.

**Outliers investigated:**

- **LY_OBST_0017, Čačak – Ovčar vrh antenna: +47.1 m.** The published
  3442 ft top / 377 ft AGL gives a base of 933.6 m. Even the *lowest* CopDEM
  cell in the 5×5 window is 958.5 m, and the summit is ~985 m. CopDEM is
  plausible here. The AIP entry is internally inconsistent (ELEV, HGT, or
  the coordinate). **Treat this as a likely source-data issue, not a CopDEM
  discrepancy.** It is kept in the statistics, like every other point (no
  silent filtering). Without it, the antenna mean is about −1.4 m.
- **LY_OBST_0002, Belgrade Ada Bridge pylon: +22.2 m single-cell, +3.9 m
  5×5 median.** The base is at river level (71 m). CopDEM is a surface model
  and sees the bridge deck and structure: the 5×5 *minimum* (68.0 m) matches
  the base. This is a real DSM-vs-bare-ground effect, not an error.
- The chimneys' positive bias (+2.9 m single-cell, +1.7 m 5×5) fits the same
  structure-capture effect at industrial sites (power plants, heating
  plants).

**EGM96 → EGM2008 undulation over Serbia's whole bbox:** min −2.84 m,
max +0.99 m, mean −0.91 m, median −0.88 m (estimated from a 1/20-resolution
read of the raster). The extremes are in the southern mountains and
Kosovo, outside the obstacle area. At the obstacle points it is −1.13 to
+0.27 m.

## Outputs

| Output | Path |
|---|---|
| Parsed obstacles | `data/obstacles/serbia/obstacles_simple_points.{csv,geojson}` |
| DEM comparison | `data/obstacles/serbia/obstacles_dem_diff.{csv,geojson}` |
| HTML report | `reports/obstacles_dem_diff_analysis_serbia.html` |
| Word report | `reports/word/CopDem_Serbia_Obstacle_Analysis.docx` |
| QGIS project | `copdem_serbia.qgs` (same layer stack as Montenegro's) |

## Word report (`pipeline/word_report_serbia.py`)

The Serbia Word report has its own structure, separate from Montenegro's
shared builder. It covers the **single-cell comparison only** (no 5×5
window). It is a **dry comparison of two datasets, each with its own stated
uncertainty**: neither is treated as the truth, and the report does not
validate either one or attribute discrepancies to either one. (The
"Outliers investigated" notes above are working notes and are deliberately
not carried into the report.) Structure:

- a document history table (no header row; `DOC_HISTORY` in the builder);
- 1 Scope: what is compared, a stated-uncertainties table (CopDEM spec and
  per-tile LE90 vs. the ICAO Area 1 requirement, plus AIP rounding and
  coordinate resolution), and caveats on interpreting the discrepancies;
- 2 Method, 3 Results. Figure 1 is the QGIS map, see below. Figures 3 and 4
  are dot plots with one dot per obstacle and the mean as a tick. Figure 3
  has a ±LE90 band for wind turbines only, and its axis is clipped at
  +25 m, with LY_OBST_0017 shown as an off-scale arrowhead. Figure and
  table numbers are Word SEQ fields;
- 4 Analysis (factual numbers only) and Summary;
- Annex A (CopDEM main features), Annex B (input data and the 1° tiles
  used), Annex C (processing steps).

**Figure 1** is rendered headless from `copdem_serbia.qgs` by
`pipeline/render_qgis_figure.py`. The renderer must run under QGIS's
Python: the `figure` step of `run_serbia.py` calls
`C:\OSGeo4W\bin\python-qgis.bat`, and the `QGIS_PYTHON` environment
variable overrides that path. The figure shows ESRI World Imagery, the
ESRI World Boundaries and Places overlay, and the obstacle points. The
same overlay layer is in the QGIS project. The project's map labels show
only "CopDEM − base" (no 5×5 values).

**Per-tile CopDEM accuracy** (`pipeline/copdem_tile_metadata.py`): for
each 1° tile containing an obstacle, the official tile metadata XML and
Accuracy Mask KML are read from the public Copernicus DEM AWS bucket
(`copernicus-dem-30m`) and cached in `data/copdem_tile_metadata/`. The
script records:

- LE90/LE68 absolute vertical accuracy;
- the number of valid **ICESat** points. The KML itself names ICESat as
  the reference, so it isn't assumed;
- the analysis date, quality remark, and the TanDEM-X acquisition count
  and period.

The XML and KML LE90 values are checked against each other. Serbia's 8
tiles have LE90 1.69–1.93 m, and acquisitions run 2011–2014.

**New per-obstacle fields** (Serbia CSV/GeoJSON):

- `survey_report_available`: False where the AIP remarks column carries
  "*" ("Tehnički izveštaj o merenju ne postoji / Survey report not AVBL"),
  12 obstacles.
- `coord_resolution_arcsec`: 0.1 or 1.0, the precision the coordinates
  were published at.

## Code reuse (what was parameterized, not copied)

Montenegro's scripts were turned into reusable functions, not copied a third
time. Their defaults still produce Montenegro's outputs:

- `analyze_obstacles_diff_montenegro.build_report(country=…, diff_csv=…, scope_note_html=…, …)`:
  verified to regenerate the Montenegro HTML **byte-identical**.
- `export_word_reports.build_enr54_obstacle_report(...)`, the shared body of
  the Montenegro and Serbia Word reports. Verified: the Montenegro .docx text
  is identical to the committed version.
- `build_qgis_project_montenegro.build_project(country=…, code=…, paths…)`.
  Running it **with defaults still overwrites the live-edited
  `copdem_montenegro.qgs`**, the same caveat as before.
- `build_egm96_undulation_raster.build(vrt, undulation_tif, egm96_tif)`.
