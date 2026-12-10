# Serbia — design decisions

Serbia is the third country in this project (after Austria and Montenegro).
It reuses almost everything from Montenegro, because both countries' obstacle
data come from **the same document** and **the same air navigation services
provider (SMATSA)**. Read [montenegro.md](montenegro.md) first: this file
only records where Serbia differs.

Reproduce everything with one command from the repo root:

```bash
python pipeline/run_serbia.py            # ingest → dem → vrt → extract → geojson → undulation → report → tiles → ad210 → qgis → figure → word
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
| Single-cell | 183 | −0.24 | −0.97 | 4.11 | −1.91 | 3.20 | −4.43 | 46.16 |
| 5×5 median | 183 | −0.52 | −0.90 | 3.10 | −2.32 | 1.68 | −4.13 | 37.44 |
| *Montenegro, single-cell (for reference)* | *51* | *4.99* | *6.99* | *5.53* | | | | |

By type (single-cell): **wind turbines** n=164, mean −0.91, σ 0.71 (158 of
164 within ±2 m); chimneys n=11, mean +3.04; antennas n=5, mean +8.60
(median −1.16, pulled up by one outlier); towers n=2, mean +3.40; bridge
pylon n=1, +21.7.

**Takeaway:** over flat, open terrain (the wind-farm sample), CopDEM matches
the AIP base elevations to within about a metre, with a small consistent
negative bias (~−0.9 m). That is much tighter than Montenegro, where the
wind farms are in rugged karst and coastal terrain (mean +5.0 m). Most of
that gap is likely terrain, not country. See "Scope" above.

**Outliers investigated:**

- **LY_OBST_0017, Čačak – Ovčar vrh antenna: +46.2 m.** The published
  3442 ft top / 377 ft AGL gives a base of 933.6 m. Even the *lowest* CopDEM
  cell in the 5×5 window is 958.5 m, and the summit is ~985 m. CopDEM is
  plausible here. The AIP entry is internally inconsistent (ELEV, HGT, or
  the coordinate). **Treat this as a likely source-data issue, not a CopDEM
  discrepancy.** It is kept in the statistics, like every other point (no
  silent filtering). Without it, the antenna mean is about −0.8 m.
- **LY_OBST_0002, Belgrade Ada Bridge pylon: +21.7 m single-cell, +3.9 m
  5×5 median.** The base is at river level (71 m). CopDEM is a surface model
  and sees the bridge deck and structure: the 5×5 *minimum* (68.0 m) matches
  the base. This is a real DSM-vs-bare-ground effect, not an error.
- The chimneys' positive bias (+3.0 m single-cell, +1.7 m 5×5) fits the same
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
| All obstacles (ENR 5.4 + AD 2.10, with SRTM and GEM-15) | `data/obstacles/serbia/all_obstacles.{csv,geojson}` |
| Major discrepancies, their contours | `data/obstacles/serbia/major_discrepancies.{csv,geojson}`, `major_contours.geojson` |
| Remote SRTM / GEM-15 mosaics | `data/refdem/serbia_{srtm,gem_dsm,gem_dtm}.vrt` |
| QGIS project | `copdem_serbia.qgs` (same layer groups as Montenegro's) |

## Word report (`pipeline/word_report_enr54.py`)

The Serbia and Montenegro Word reports share one template,
`word_report_enr54.py`. Each country is a `Country` config (`SERBIA`,
`MONTENEGRO`) holding its farm names, document history, AIP section, a few
sentences of site description and chart options. Every number in the text
is computed from the data. The pipeline steps are shared the same way, in
`run_enr54.py`; `run_serbia.py` and `run_montenegro.py` are thin wrappers.
The report covers the **single-cell comparison only** (no 5×5 window). It is a **dry comparison of two datasets, each with its own stated
uncertainty**: neither is treated as the truth, and the report does not
validate either one or attribute discrepancies to either one. (The
"Outliers investigated" notes above are working notes and are deliberately
not carried into the report.) Structure:

- a document history table (no header row; `DOC_HISTORY` in the builder);
- 1 Scope: what is compared, a table of each dataset's stated uncertainties
  (CopDEM spec and per-tile LE90; the ICAO Area 1 requirement, AIP rounding
  and coordinate resolution), and caveats on interpreting the discrepancies;
- 2 Method, 3 Results. Figure 1 is the QGIS map, see below. Figures 3 and 4
  are dot plots with one dot per obstacle and the mean as a tick. Figure 3
  has a ±LE90 band for wind turbines only, and its axis is clipped at
  +25 m, with LY_OBST_0017 shown as an off-scale arrowhead. Figure and
  table numbers are Word SEQ fields;
- 4 Analysis (factual numbers only) and Summary. The Analysis does not set
  the discrepancies against either dataset's stated accuracy (a paragraph
  doing that was removed by hand on 2026-12-02 and then from the template);
  the uncertainties are listed side by side in Scope only. Captions sit
  directly under their tables (no spacer paragraph), as in that hand edit;
- Annex A (CopDEM main features), Annex B (input data and the 1° tiles
  used), Annex C (processing steps).

**Figure 1** is rendered headless from `copdem_serbia.qgs` by
`pipeline/render_qgis_figure.py`. The renderer must run under QGIS's
Python: the `figure` step of `run_enr54.py` calls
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

**New per-obstacle fields** (Serbia and Montenegro CSV/GeoJSON, set in the
shared `obstacles_montenegro._parse_chunk`):

- `survey_report_available`: False where the AIP remarks column carries
  "*" ("Tehnički izveštaj o merenju ne postoji / Survey report not AVBL"),
  12 obstacles in Serbia, none in Montenegro.
- `coord_resolution_arcsec`: 0.1 or 1.0, the precision the coordinates
  were published at.

## Aerodrome obstacles, AD 2.10 (since 2026-12-10)

Both reports have a **Section 5** comparing CopDEM with the obstacles in
**AD 2.10 "Aerodrome obstacles"** of the SMATSA eAIP (valid from 26 NOV
2026): LYBE and LYVR for Serbia, LYPG and LYTV for Montenegro. Unlike
ENR 5.4, the eAIP AD 2 pages are **public HTML**, fetched directly by
`pipeline/obstacles_ad210.py` and cached in `data/obstacles/<country>/eaip/`.
(The page titles say "AIP for MONTENEGRO" for every aerodrome, Serbian ones
included; the report calls the source "SMATSA eAIP".) The eAIP's own GEN 2.1
§4.2 states EGM96, as the VFR AIP does, so the same EGM96→EGM2008
conversion is applied.

What is compared: only rows that publish **both ELEV and HGT** (base =
ELEV − HGT). Rows with HGT "Data not AVBL" go to `ad210_no_hgt.csv` and
are counted in the report but not compared. Cross-reference rows
("Area 1 Obstacle (See ENR 5.4 …)", "Area 3 Obstacle (See … Area 3)") are
not counted again; the ENR 5.4 ones are already in Sections 3–4. The `area`
field is 2a/2b/2c from the OB2A/OB2B/OB2C ID, or 3 for the Area 3 table; the
`footnote` field holds the page's own text for the row's `*` marker (at LYBE
it is "Survey report not AVBL", which sets `survey_report_available`).

| | compared | ELEV only | cross-refs |
|---|---|---|---|
| LYBE | 14 (Area 2) | 10 | 8 |
| LYVR | 11 (Area 2) | 0 | 0 |
| LYPG | 104 (42 Area 2, 62 Area 3) | 23 | 17 |
| LYTV | 89 (Area 3; Area 2 has no HGT) | 64 | 5 |

LYPG publishes `LYPG_OB2B_0023` twice, for two different obstacles (an
antenna without HGT, a building with HGT); the parser reports it and the
report says so.

The section has a row-count table, a stated-uncertainties table (ICAO
data-quality requirement Area 2: 3 m vertical / 5 m horizontal; Area 3:
0.5 m / 0.5 m; published resolution), statistics by aerodrome and area and by
obstacle type (types with n < 3 pooled as "Other types"), one QGIS map per
aerodrome (side by side) and a dot plot by aerodrome and area, a
largest-discrepancies table (same threshold as ENR 5.4: 5 m Serbia, 10 m
Montenegro) and its own Summary. Results at a glance (single-cell):

- **Serbia, n=25:** mean −0.52 m, LE90 5.36 m. LYBE_OB2B_0006 (water
  tower) is −33.5 m; LYVR Area 2b (churches, antenna) about +5 m.
- **Montenegro, n=193:** mean −1.03 m, LE90 7.82 m. LYPG Area 2c poles
  (the line north of the aerodrome, by the aluminium plant) average −8.3 m;
  LYTV Area 3 (88 fences and the ATC tower) +0.90 m.

Pipeline: step `ad210` in `run_enr54.py` (after `tiles`) parses, samples
CopDEM (`extract_dem.run`, unchanged), writes GeoJSON and the tile metadata
(`data/copdem_tile_metadata/<country>_ad210_tiles.csv`). The `figure` step
also renders `reports/word/_charts/<code>_ad210_<ICAO>_map.png`:
`render_qgis_figure.py` now takes an optional points GeoJSON, a filter
expression and a minimum extent in metres (1500 m here).

QGIS: both projects have a top layer **"Aerodrome obstacles (AD 2.10),
CopDEM minus base"** (`ad210_dem_diff.geojson`): the ENR 5.4 diff layer's
six classes, as triangles, labelled with ID and discrepancy from 1:10 000
inwards only (limit set to 1:10 001 because QGIS's limit is exclusive). It
was added to the existing `.qgs` files with
`build_qgis_project_montenegro.add_ad210_layer()`, which inserts only that
layer (verified: no existing line changed); `build_project()` adds it too,
so a regeneration keeps it.

Bug found on the way (2026-12-10): the generators wrote the vector style as
`<renderer-v3>`, but QGIS 3 reads `<renderer-v2>` and silently fell back to
a single plain symbol. So the ENR 5.4 "CopDEM minus obstacle base" layer in
`copdem_serbia.qgs` / `copdem_montenegro.qgs` has never shown its ±15 m
classes. Fixed in both generators (`build_qgis_project.py`,
`build_qgis_project_montenegro.py`) and, in both `.qgs` files, by renaming
the element in place for the two existing vector layers (diff layer now in
its six classes, obstacle points in the intended grey #606060).

Text of the Word reports: the hand edit of 2026-12-09 only resized figures
(no text change), so the template keeps its text and carries those widths
in `Country.fig_widths_in`.

## One obstacle set, major discrepancies, other DEMs (since 2026-12-10)

The Serbia and Montenegro reports were reorganised on 2026-12-10. The
"Word report" and "Aerodrome obstacles" sections above describe the earlier
layout; where they differ, this section is current.

**One obstacle set.** ENR 5.4 and AD 2.10 obstacles are analysed together
(`pipeline/obstacles_all.py` → `data/obstacles/<country>/all_obstacles.{csv,geojson}`,
with `source`, `aerodrome` and `area` columns). The merge fails if an AD 2.10
obstacle lies within 50 m of an ENR 5.4 one (no obstacle counted twice; AD
cross-references to ENR 5.4 are already excluded by the AD parser). The
report's structure is now:

- 1 Scope: both sources, a table of obstacles per source, one uncertainty
  table with three columns (CopDEM, ENR 5.4 Area 1, AD 2.10 Areas 2/3);
- 2 Method; 3 Results: summary by source and aerodrome, country map,
  aerodrome maps, histogram, by-site (wind farm, aerodrome area, other
  ENR 5.4) and by-type tables and dot plots. Types with n < 3 share one
  "Other types" row;
- 4 Analysis and Summary;
- **5 Major discrepancies** (|discrepancy| > 5 m in Serbia, 10 m in
  Montenegro: `major_discrepancies.THRESHOLD_M`, above each country's
  overall LE90): two evidence tables, then one subsection per case with the
  interpretation, its confidence, and a zoomed map per obstacle;
- Annexes A–C as before (C now has 14 steps), and **Annex D**, the comparison
  with SRTM GL1 and Google GEM-15.

**Evidence per major discrepancy** (`pipeline/major_discrepancies.py`):
reads the official CopDEM 1° tile at its native 1″ grid and its HEM, EDM and
FLM layers from the AWS bucket (code lists: Copernicus DEM Product Handbook
and the Earth Engine GLO-30 catalogue). It records the value, the quality
codes and slope (Horn) at the obstacle, the CopDEM range within 30 m, and
the distance to the nearest CopDEM and GEM-15 DTM cell within ±1 m of the
published base (300 m search). HEM nodata (−32767, a filled cell) is shown
as "–" in the report.

**Interpretations** are the only judgement in the reports. They are written
per case in `pipeline/major_discrepancy_notes.py`, after looking at the
evidence and the zoomed maps. Every number in that text comes from the data
at build time, and `check()` stops the build if the set of major
discrepancies changes and a case is missing. Each case states its
confidence and, where the elevation data cannot decide, says so.

| Case (Serbia) | Likely cause | Confidence |
|---|---|---|
| LY_OBST_0017 Ovčar vrh antenna, +46.2 m | Published ELEV/HGT don't describe the ground at the coordinate; all four DEMs agree, ground at base height 92 m away | High that CopDEM is not the cause; which published value is wrong: unknown |
| LYBE_OB2B_0006 water tower, −33.5 m | HGT (or ELEV) inconsistent with the ground; GEM-15 p95 shows a structure ≈ 37 m above its DTM | High for the ground; moderate that HGT is at fault |
| LY_OBST_0002 Ada Bridge pylon, +21.7 m | CopDEM/GEM DSM read the bridge deck; SRTM (2000, before the bridge) and GEM DTM agree with the base | High |
| LY_OBST_0012 Kostolac, LY_OBST_0006 TENT A | Plant buildings in the surface models; TENT A cell is a GMTED2010 void fill (EDM 2 / FLM 6) | High |
| LYVR_OB2B_0001–0003 Vršac | Buildings in the surface models; DTM and SRTM agree with the bases | High |
| LY_OBST_0015 Subotica antenna, +5.6 m | Trees in the compound; residual 2–4 m within stated uncertainties | Moderate |

**Zoomed maps** (`pipeline/render_zoom_figures.py`, QGIS's Python): 400 m ×
400 m on ESRI World Imagery, CopDEM contours from the native tile (resampled
bilinearly to 5 m only to smooth the lines; interval 1–20 m, chosen so a map
has at most 15 lines), the obstacle in red/blue, other obstacles yellow.
The `zoom` step also merges the contours into
`data/obstacles/<country>/major_contours.geojson` for the QGIS project.
Qt 6 needs fully qualified enums (`QPainter.RenderHint.Antialiasing`).
The contour layer must stay referenced in Python while rendering:
`QgsMapSettings` does not own layers, and it silently drew none.

**Annex D, other DEMs** (`pipeline/reference_dems.py`, columns in
`all_obstacles.csv`). Both are read remotely as COG windows, bilinear between
cell centres, without resampling:

- **SRTM GL1 v3**, OpenTopography public bucket
  (`opentopography.s3.sdsc.edu/raster/SRTM_GL1/SRTM_GL1_srtm/N44E020.tif`),
  EGM96 heights → EGM2008. Acquired 11–22 Feb 2000. Over the Serbian wind
  farms SRTM reads ≈ 3 m below CopDEM and GEM-15 with a small spread, i.e. a
  regional SRTM offset. The report states this.
- **Google GEM-15 v1.1** (experimental), `gs://climate-and-sustainability/gem-15_v1.1.0/p{lat10}_p{lon10}/w{lon}s{lat}/{dsm|dtm}/zall/mosaic.tif`,
  15 m, UTM 34N for every cell used here, EGM2008. DSM band 1 = mean of the
  native DSM in the cell, 2/3/4 = p5/p50/p95, 5 = std. The DTM is a
  machine-learning model (trained on US 3DEP lidar). Producer accuracy:
  DSM RMSE 4.45 m and DTM ≈ 1.9–2.2 m against aerial lidar. Licence CC BY 4.0, attribution
  "This dataset is produced by Google"; citation Batchu et al. (2026),
  EarthArXiv doi:10.31223/X55N75. Not fully independent of CopDEM: native
  heights more than 50 m from GLO-30 are discarded when the grid is built.
  At 60 of 208 Serbian obstacles DSM = DTM with no spread (no surface detail).

**QGIS projects** are regenerated by the `qgis` step (this overwrites edits
made in QGIS; the previous files are in git history). Layer groups:
Major discrepancies (diamonds, ID and value always labelled; CopDEM contours
from 1:50 000), All obstacles (CopDEM, SRTM, GEM-15 DSM and DTM minus base;
labels from 1:10 000), Obstacles by source (ENR 5.4, AD 2.10, simple points;
off), Elevation models (CopDEM, EGM96 version, undulation, and remote VRT
mosaics of SRTM and GEM-15 in `data/refdem/`, drawn from 1:250 000 inwards;
off), Basemaps. The contour labels are not label obstacles
(`<rendering obstacle="0">`); otherwise QGIS dropped the major-discrepancy
labels between the dense lines.

**Pipeline steps** added to `run_enr54.py`: `combine`, `refdems`, `major`,
`zoom` (between `ad210` and `qgis`). The `figure` step now draws the
country map from `all_obstacles.geojson`. The HTML reports are unchanged
(ENR 5.4 only) until asked otherwise.

## Code reuse (what was parameterized, not copied)

Montenegro's scripts were turned into reusable functions, not copied a third
time. Their defaults still produce Montenegro's outputs:

- `analyze_obstacles_diff_montenegro.build_report(country=…, diff_csv=…, scope_note_html=…, …)`:
  verified to regenerate the Montenegro HTML **byte-identical**.
- `word_report_enr54.build(country)`, the shared Word report (see above).
  It replaced the earlier `export_word_reports.build_enr54_obstacle_report`.
- `build_qgis_project_montenegro.build_project(country=…, code=…, paths…)`.
  Running it with defaults (or `run_montenegro.py qgis`) **overwrites
  `copdem_montenegro.qgs`**. Commit or copy QGIS edits first.
- `build_egm96_undulation_raster.build(vrt, undulation_tif, egm96_tif)`.
