---
description: Architecture, marker contract, ARC LEMS input expectations, and LaTeX/Python invariants for report_template.tex and import_iso_report.py.
---

# ISO 19867-1:2018 LaTeX Report Template & Importer Rules

This directory provides a reusable LaTeX report template and a Python CLI importer that populates the template from Aprovecho Research Center (ARC) LEMS test outputs (`ISOReport.xlsx`, `DataEntrySheetFilePaths.csv`, `*_EnergyInputs.csv`, and `*_subtractbkg1.png` plots).

## Package Contents

Required files to keep together when moving this directory:
- `report_template.tex` — standalone, compilable ISO 19867-1:2018 full template (with Appendix C) and zero stove-specific hardcoded results.
- `report_template_short.tex` — streamlined standalone, compilable template (Methods-first, concise QC summary in Results, no Appendix C, no title-page approval line) with zero stove-specific hardcoded results.
- `report_template_comparison.tex` — standalone, compilable two-stove comparison template (side-by-side cover photos, Executive Summary ISO Combined & Tier comparison table, Methods including `Starting sequence`, `Operating procedures`, `Fuel`, and `The cooking vessel`, Tier Ranges reference table, Section 3 comparison table(s) & 2-up plots, Appendices A–D for both stoves).
- `report_template_comparison_short.tex` — streamlined two-stove comparison template (same restored Methods subsections) omitting Appendix D QC & Carbon Balance tables and title-page approval line.
- `report_template_exec_summary.tex` — standalone L2 single-stove Executive Summary template (title page + Executive Summary prose & table, no Table of Contents, no List of acronyms, stops before Introduction/Methods).
- `report_template_comparison_exec_summary.tex` — standalone L3 two-stove comparison Executive Summary template (two side-by-side cover photos + Executive Summary prose & comparison table, no Table of Contents, no List of acronyms, no full-report cross-reference sentence, stops before Methods).
- `import_iso_report.py` — CLI script that replaces marker blocks in `report_template.tex`, copies required figures, writes `<output_dir>/<output_name>.tex`, and optionally compiles `<output_name>.pdf`.
- `import_comparison_report.py` — CLI script for two-stove comparison reports (`LEMSDataCruncher_L3.py` Step 13), reusing parsers/helpers from `import_iso_report.py`.
- `export_exec_summary.py` — CLI script invoked by `LEMSDataCruncher_L2.py` Step 19 and `LEMSDataCruncher_L3.py` Step 14 that extracts `AUTO: METADATA`, `titlepage`, `AUTO: SUMMARY_TABLE` (L2), and `\section*{Executive Summary}` from a full report `.tex` into `<full_stem>_exec_summary.tex`/`.pdf`. Stores `% === EXEC_SUMMARY_DOCUMENT ===`, `SOURCE_SUMMARY_SHA256`, and `RENDERED_SUMMARY_SHA256` comments so full-report discovery ignores summaries, unchanged re-runs skip redundant rebuilds, L3 full-report cross-references (`Section~\ref{sec:individual-results}` / `Section~\ref{sec:comparison}`) are stripped (warning on any other dangling `\ref`), and `--sync-mode {ask,yes,no}` protects local summary edits from silent overwrites.
- `figures/` — only these **4 static assets** are copied by `STATIC_TEMPLATE_FIGURES`:
  - `logo_aprovecho.jpg`
  - `fig2_iso_phases.png`
  - `table6_iso_criteria.png`
  - `table7_iso_co_co2_criteria.png`
  (Any other images in `figures/` from the original DOCX conversion are unused by the importer and do not need to be copied. If `--stove-image` is omitted, the importer auto-detects `fig1_stove.{jpeg,jpg,png}` first in `<output_dir>/figures/` and second in `figures/` beside `report_template.tex`.)

## Template Marker Contract

`import_iso_report.py` updates `report_template.tex` by matching exact comment delimiters via `replace_marker_block()`. Do not rename or delete these 6 blocks without updating both files together:

1. `% === BEGIN AUTO: METADATA ===` ... `% === END AUTO: METADATA ===`
   Defines title-page and prose macros: `\StoveName`, `\ClientName`, `\ReportTitle`, `\ReportSubtitleOne`, `\ReportSubtitleTwo`, `\ReportAuthor`, `\ReportAuthorRole`, `\ReportDate`, `\ReportApprover`, `\ReportApproverRole`, `\StoveCaption`, `\StoveFigureBlock`, `\TierEffNoChar`, `\TierEffWithChar`, `\TierPM`, `\TierCO`, `\NumReplicates`, `\TestDateRange`, `\LabTempMin`, `\LabTempMax`, `\LabRHMin`, `\LabRHMax`, `\LabPressMin`, `\LabPressMax`, `\FuelSpecies`, `\FuelDimensions`, `\FuelMC`, `\FuelHHV`, `\FuelLHV`, `\CharLHV`, `\FuelEHV`.
2. `% === BEGIN AUTO: SUMMARY_TABLE ===` ... `% === END AUTO: SUMMARY_TABLE ===`
   Tabular rows inside `\SummaryResultsTable` (reused for both Executive Summary Table 1 and Results Table 2).
3. `% === BEGIN AUTO: APPENDIX_A_TABLES ===` ... `% === END AUTO: APPENDIX_A_TABLES ===`
   Landscape replicate result tables (Low Power = Table 3, Medium Power = Table 4, High Power = Table 5).
4. `% === BEGIN AUTO: APPENDIX_B_FIGURES ===` ... `% === END AUTO: APPENDIX_B_FIGURES ===`
   Real-time CO and CO2 dilution-tunnel plots (`*_subtractbkg1.png`), one `figure` environment per replicate.
5. `% === BEGIN AUTO: TABLE_8_BKG_CARBON ===` ... `% === END AUTO: TABLE_8_BKG_CARBON ===`
   Background emissions and carbon balance table (Table 8).
6. `% === BEGIN AUTO: TABLE_9_QC ===` ... `% === END AUTO: TABLE_9_QC ===`
   Quality control metrics landscape `longtable` (Table 9).
7. `% === BEGIN AUTO: TIER_RANGES_TABLE ===` ... `% === END AUTO: TIER_RANGES_TABLE ===`
   ISO/TR 19867-3:2018 Voluntary Tiers of Performance ranges reference table (included in all 4 templates). Populated from the `Tier Ranges` sheet in `ISOReport.xlsx` when present, with a built-in fallback for older workbooks.

### Comparison Template Marker Contract

`import_comparison_report.py` updates `report_template_comparison.tex` / `report_template_comparison_short.tex` using these markers (using ASCII-only `A`/`B` suffixes for TeX macros):
- `METADATA` (`\StoveNameA/B`, `\StoveCaptionA/B`, `\StoveFigureBlockA/B`, and auto-populated `A`/`B` summary, phase-coverage, environmental, and fuel macros; `--sync-l2-images {ask,yes,no}` checks whether an L2 `fig1_stove.*` differs from the existing L3 `fig1_stove_{a,b}.*` copy during reprocessing)
- `EXEC_COMPARISON_TABLE` (Executive Summary ISO Combined & Tier comparison with automatic phase-scope header/caption)
- `TIER_RANGES_TABLE` (ISO/TR 19867-3:2018 reference table)
- `SUMMARY_TABLE_A`, `SUMMARY_TABLE_B` (full phase-by-phase ISO summary tables for each stove)
- `COMPARISON_TABLE` (auto-discovered from `--comparison-table` / `--tables-dir` -> `<l3_dir>/comparison tables/*.{csv,xlsx}` -> `CustomCutTable_L3.{csv,xlsx}` -> `FormattedCustomCutTable_L3.xlsx`; adds per-stove `n` and bolds statistically significant changes where the 90% CI excludes 0%)
- `COMPARISON_FIGURES` (auto-discovered from `--plots-dir` -> `<l3_dir>/comparison plots/` -> `L3*.png` in `<l3_dir>`; defaults to 2-up side-by-side layout via `--plots-per-row 2`)
- `APPENDIX_A_TABLES_A`, `APPENDIX_A_TABLES_B` (replicate tables; skips completely empty power sheets by default unless `--include-empty-phases` is passed)
- `APPENDIX_B_FIGURES_A`, `APPENDIX_B_FIGURES_B` (real-time CO/CO2 plots copied with `a_`/`b_` filename prefixes)
- `TABLE_8_BKG_CARBON_A`, `TABLE_8_BKG_CARBON_B`, `TABLE_9_QC_A`, `TABLE_9_QC_B` (full comparison template only)

Keep manual engineer narrative placeholders wrapped in `\todo{...}` (defined using `\textbf{[TODO:} #1\textbf{]}` so `\texttt{...}` inside `#1` avoids missing bold-tt font warnings). Keep `report_template.tex` compilable standalone with default placeholder values.

## ARC LEMS Input Expectations

- **`ISOReport.xlsx`** (loaded with `openpyxl.load_workbook(..., data_only=True)`): expects 6 sheets:
  - `ISO Report Table` (summary table, merged row groups for Mean/SD/90% CI and Tier ratings)
  - `Low Power`, `Medium Power`, `High Power` (dynamic row/column counts; currently 35 rows including BC and fuel heating values; fuel properties are pulled from the `High Power` sheet `Mean` column)
  - `Bkg Em and Carbon Balance` (dynamic columns, merged banners, fills `D3D3D3` / `E6E6FA`)
  - `Quality Control` (dynamic columns — 7 or 8 cols — merged banners, fills `D3D3D3` / `D9D9D9` / `E6E6FA`)
  - Ensure workbooks have cached formula values saved, or `data_only=True` will return `None`.
  - Workbooks generated with `ISOReportOmissions.csv` (`full`, `no_eff_wo_char`, `charcoal`, or `custom`) may omit rows from `ISO Report Table` and `High/Medium/Low Power`; both `import_iso_report.py` and `import_comparison_report.py` iterate dynamically over present rows.
- **`DataEntrySheetFilePaths.csv`**: defines the authoritative `Test 1..Test N` replicate folder order matching `ISOReport.xlsx`. If a recorded absolute path has moved, resolve `<test_dir>/<parent_name>/<filename>`. Fall back to sorted subdirectories containing `*_EnergyInputs.csv` only when the CSV is absent.
- **`*_EnergyInputs.csv`**: key/value rows (`col 0 = variable_name`, `col 2 = value`) supplying `initial_air_temp`/`final_air_temp`, `initial_RH`/`final_RH`, `initial_pressure`/`final_pressure`, `fuel_type_1`, `fuel_dimensions_1`, `fuel_mc_1`, `name_of_tester`, `date`, and `stove_type/model`.
- **Real-time CO/CO2 plots (`*subtractbkg1.png`)**: copy one per replicate in `DataEntrySheetFilePaths.csv` order. If a replicate lacks `*subtractbkg1.png`, print a `[WARNING]` to stderr and emit a framed missing-plot placeholder box inside the `figure` environment. **Never substitute `*_plot_full.png`**, which plots different variables (`H2Otemp`/`firepower_carbon`, not CO/CO2).

## Key LaTeX & Python Invariants

- **Number formatting**: format floats with fixed-decimal precision and strip trailing zeros (`f"{val:.6f}".rstrip("0").rstrip(".")`, normalizing `-0` to `0`). Do **not** use `{val:.6g}`, which emits scientific notation for values like `16594.4`.
- **Conservative 90% CI bound bolding**: `LEMS_ISOReport.py` bolds the conservative bound in the `Combined` column of `ISO Report Table` using `openpyxl` `CellRichText` (lower bound for Thermal Efficiency; upper bound for PM2.5 and CO). `import_iso_report.py` and `import_comparison_report.py` load workbooks with `rich_text=True` via `load_iso_workbook()` and emit `\textbf{...}` via `format_ci_cell_tex()`, falling back to metric-based conservative-bound detection for older plain-text workbooks.
- **Escaping & scientific units**: escape LaTeX specials (`\`, `{`, `}`, `$`, `&`, `#`, `%`, `_`, `~`, `^`), smart quotes, dashes, `µ`, `≤`, `≥`, and convert `PM2.5` -> `PM\textsubscript{2.5}`, `CO2` -> `CO\textsubscript{2}`, `H2O` -> `H\textsubscript{2}O`, `m^2/g` -> `m\textsuperscript{2}/g`, `m^3/sec` -> `m\textsuperscript{3}/sec`, `ug/m3` -> `ug/m\textsuperscript{3}`.
- **Table numbering (1–10)**: keep the Acronyms list as an uncaptioned `tabular` (not `table` or `longtable`), Tables 6–7 as `table` floats wrapping PNGs, and only Table 9 as a `longtable` with a `\caption`, so auto-numbering stays Table 1–10 and prose `\ref{...}` labels remain aligned.
- **`colortbl` + `\multirow` overlap**: in shaded multi-row headers (`ISO Report Table`), place `\multirow{-2}{*}{...}` on the **second** header row so `\rowcolor{TableHeaderGray}` does not paint over text from the first row.
- **Appendix A landscape fit**: use `\scriptsize`, `\setlength{\tabcolsep}{4pt}`, and `\renewcommand{\arraystretch}{1.06}` so 35-row replicate tables fit cleanly on a single landscape page each.
- **PDF compatibility (`pdflatex`)**:
  - Transpose JPEG EXIF orientation into pixels (`PIL.ImageOps.exif_transpose`) when copying `--stove-image` or auto-detected `fig1_stove.*` images (handling in-place saves safely), because `pdflatex` ignores EXIF orientation tags.
  - Use `\texorpdfstring{CO\textsubscript{2}}{CO2}` in section headings to prevent `hyperref` bookmark warnings.
  - Keep `\RequirePackage{fix-cm}` before `\documentclass` and `\hypersetup{pageanchor=false}` around `titlepage`.
- **Safe cleanup & isolated build**: `--compile` runs all 3 `pdflatex` passes inside an isolated `tempfile.TemporaryDirectory` and atomically replaces `<output_name>.tex` and `<output_name>.pdf` in `<output_dir>`, preventing collisions with external LaTeX editors/auto-compilers and leaving zero `.aux/.log/.toc/.out` artifacts in `<output_dir>`. Never delete or glob `log.txt` (ARC LEMS writes its own `log.txt` in test folders).
- **Default output location**: `--output-dir` defaults to `<test_dir>` so generated `<output_name>.tex`, `<output_name>.pdf`, and `figures/` sit directly inside the stove test folder.

## Dependencies & Verification

- **Python**: 3.10+, `openpyxl`, optional `Pillow` (for JPEG EXIF orientation).
- **TeX**: `pdflatex` (TeX Live packages: `fix-cm`, `tgtermes`, `tgheros`, `microtype`, `geometry`, `xcolor`, `colortbl`, `graphicx`, `booktabs`, `array`, `tabularx`, `longtable`, `multirow`, `pdflscape`, `titlesec`, `fancyhdr`, `caption`, `float`, `hyperref`).
- **Executive Summary export**:
  ```bash
  python3 export_exec_summary.py /path/to/Stove_report.tex --compile --sync-mode ask
  ```
- **Typical CLI run**:
  ```bash
  python3 import_iso_report.py /path/to/StoveFolder --client EGA --stove-image stove.jpeg --stove-caption "Description." --compile
  ```
- **Updating an existing edited report (`--update-existing`)**:
  - Looks for `<output_dir>/<output_name>.tex` (or the most recently modified `*.tex` in `<output_dir>` containing `% === BEGIN AUTO:`).
  - Preserves all manual edits outside marker blocks and manual header lines inside `AUTO: METADATA` (including commented-out macros) unless overridden by explicit CLI flags (or when `\StoveFigureBlock` still holds a `\todo{...}` placeholder or stale filename while a `fig1_stove.*` image is resolved).
  - Always refreshes the 19 auto-populated summary/environmental macros and all present data blocks (`SUMMARY_TABLE`, `APPENDIX_A_TABLES`, `APPENDIX_B_FIGURES`, `TABLE_8_BKG_CARBON`, `TABLE_9_QC`). Omitted `AUTO` marker blocks in either a custom/short `--template` or an edited `.tex` (e.g., if Appendix C `TABLE_8_BKG_CARBON` / `TABLE_9_QC` was removed) are skipped cleanly with an `[INFO]` notice (failing only if zero `AUTO` blocks are found), and existing `APPENDIX_B_FIGURES` / environmental metrics are preserved when no replicate folders are present during `--update-existing`.
  - Falls back to creating a new report from `--template` when no existing marker-bearing `.tex` is present in `<output_dir>`.
- **After editing `import_iso_report.py` or `report_template.tex`**, verify:
  1. Standalone `report_template.tex` compiles cleanly across 3 `pdflatex` passes (clean its `.aux/.log/.toc/.out` afterward).
  2. Running `import_iso_report.py --compile` against a real test folder exits 0 with zero `!` errors, zero undefined `\ref`s, and no large `Overfull \hbox` warnings.
  3. Every non-empty cell across all 6 sheets of `ISOReport.xlsx` appears in the generated `.tex` (formatted via `format_cell_tex`).
  4. Visually inspect rendered pages (Title, Summary Table 1, Methods, Appendix A 35-row landscape tables, Appendix B plots/placeholders, and Appendix C Tables 8–9).
