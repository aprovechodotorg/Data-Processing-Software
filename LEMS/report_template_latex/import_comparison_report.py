#!/usr/bin/env python3
"""Populate a two-stove ISO 19867-1:2018 LaTeX comparison report from ARC LEMS outputs.

Imports both stoves' ISOReport.xlsx workbooks, replicate EnergyInputs/CO-CO2 plots,
optional cover photos, L3 comparison table(s) (e.g., CustomCutTable_L3.csv), and
L3 comparison plots into report_template_comparison.tex (or short variant).
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import math
import re
import shutil
import sys
from pathlib import Path
from typing import Any

import openpyxl

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from import_iso_report import (  # noqa: E402
    STATIC_TEMPLATE_FIGURES,
    atomic_write_text,
    build_appendix_b_figures,
    build_merge_map,
    compile_tex_isolated,
    copy_image_auto_orient,
    discover_replicates,
    escape_latex,
    extract_macro_values,
    extract_marker_block,
    format_cell_tex,
    format_ci_cell_tex,
    format_fixed_1dp,
    format_number,
    has_marker_block,
    is_power_sheet_empty,
    load_iso_workbook,
    parse_bkg_carbon_table,
    parse_energy_inputs,
    parse_power_sheet,
    parse_qc_longtable,
    parse_summary_table,
    parse_tier_ranges_table,
    replace_marker_block,
    replace_single_line_macro,
)

PHASE_SUFFIXES = {
    "_hp": "High Power",
    "_mp": "Medium Power",
    "_lp": "Low Power",
    "_weighted": "Combined",
}

POWER_SHEET_BY_SUFFIX = {
    "_hp": "High Power",
    "_mp": "Medium Power",
    "_lp": "Low Power",
}

LEMS_METRIC_LABELS = {
    "eff_wo_char": "Thermal Efficiency without Char",
    "eff_w_char": "Thermal Efficiency with Char",
    "char_energy_productivity": "Char Energy Productivity",
    "char_mass_productivity": "Char Mass Productivity",
    "cooking_power": "Cooking Power",
    "firepower_w_char": "Firepower with Char",
    "firepower_wo_char": "Firepower without Char",
    "firepower_carbon": "Firepower (Carbon Balance)",
    "burn_rate_dry": "Fuel Burning Rate (Dry Basis)",
    "burn_rate": "Fuel Burning Rate",
    "time_to_boil": "Time to Boil",
    "boil_time": "Boil Time",
    "phase_time": "Phase Duration",
    "PM_useful_eng_deliver": "PM2.5 per Useful Energy",
    "CO_useful_eng_deliver": "CO per Useful Energy",
    "CO2_useful_eng_deliver": "CO2 per Useful Energy",
    "CO2v_useful_eng_deliver": "CO2 per Useful Energy",
    "BC_useful_eng_deliver": "BC per Useful Energy",
    "PM_fuel_dry_mass": "PM2.5 per Dry Fuel Mass",
    "CO_fuel_dry_mass": "CO per Dry Fuel Mass",
    "CO2_fuel_dry_mass": "CO2 per Dry Fuel Mass",
    "PM_fuel_energy_w_char": "PM2.5 per Fuel Energy",
    "CO_fuel_energy_w_char": "CO per Fuel Energy",
    "PM_mass_time": "PM2.5 Emission Rate",
    "CO_mass_time": "CO Emission Rate",
    "CO2_mass_time": "CO2 Emission Rate",
    "PM_total_mass": "PM2.5 Total Mass",
    "CO_total_mass": "CO Total Mass",
    "CO2_total_mass": "CO2 Total Mass",
    "MCE": "Modified Combustion Efficiency",
}

PLOT_PREFIX_LABELS = (
    ("L3PairsScatterPlot_", "Paired Scatter Plot"),
    ("L3PairsBoxPlot_", "Paired Box Plot"),
    ("L3PairsBarChart_", "Paired Bar Chart"),
    ("L3ScatterPlot_", "Scatter Plot"),
    ("L3BoxPlot_", "Box Plot"),
    ("L3BarChart_", "Bar Chart"),
)

METRICS_SECTION_COMMENT = "% Auto-populated summary & environmental metrics"

AUTO_COMP_METRIC_MACROS = tuple(
    f"{base}{side}"
    for side in ("A", "B")
    for base in (
        "TierEffNoChar",
        "TierEffWithChar",
        "TierPM",
        "TierCO",
        "NumReplicates",
        "PhasesTested",
        "TestDateRange",
        "LabTempMin",
        "LabTempMax",
        "LabRHMin",
        "LabRHMax",
        "LabPressMin",
        "LabPressMax",
        "FuelSpecies",
        "FuelDimensions",
        "FuelMC",
        "FuelHHV",
        "FuelLHV",
        "CharLHV",
        "FuelEHV",
    )
)


def _to_float(val: Any) -> float | None:
    if val is None:
        return None
    s = str(val).strip().replace("%", "")
    if not s or s.lower() in ("nan", "none", "-", "n/a"):
        return None
    try:
        f = float(s)
        return None if math.isnan(f) or math.isinf(f) else f
    except ValueError:
        return None


def smart_round_str(val: Any) -> str:
    """Format numeric comparison values: <10 -> 2 decimals, >=10 -> 1 decimal."""
    f = _to_float(val)
    if f is None:
        s = format_number(val)
        return s if s and s.lower() not in ("nan", "none") else "-"
    if abs(f) < 1e-12:
        return "0.0"
    if abs(f) < 10:
        out = f"{f:.2f}"
        return "0.00" if out == "-0.00" else out
    out = f"{f:.1f}"
    return "0.0" if out == "-0.0" else out


def format_pct_str(val: float | None, signed: bool = True) -> str:
    """Format percentage change cleanly for LaTeX."""
    if val is None:
        return "-"
    if abs(val) < 0.05:
        return r"0.0\%"
    sign = "+" if signed and val > 0 else ""
    return rf"{sign}{val:.1f}\%"


def format_ci_range_str(low: float | None, high: float | None) -> str:
    """Format 90% CI bounds cleanly in ascending order."""
    if low is None or high is None:
        return "-"
    lo, hi = (low, high) if low <= high else (high, low)
    return f"{format_pct_str(lo)} to {format_pct_str(hi)}"


def load_plot_selection_names(plot_selection_path: Path | None) -> dict[str, str]:
    """Load optional human-readable display names from PlotSelection.csv."""
    names: dict[str, str] = {}
    if plot_selection_path is None or not plot_selection_path.is_file():
        return names
    with plot_selection_path.open("r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            var = (row.get("Variable") or "").strip()
            disp = (row.get("Name") or "").strip()
            if var and disp and var.lower() != "all outputs":
                names[var] = disp
    return names


def humanize_metric_name(var_key: str, custom_names: dict[str, str] | None = None) -> str:
    """Convert a LEMS variable key into a clean LaTeX-escaped label."""
    if custom_names and var_key in custom_names:
        return format_cell_tex(custom_names[var_key])

    base = var_key.strip()
    phase_label = ""
    for suffix, label in PHASE_SUFFIXES.items():
        if base.endswith(suffix):
            base = base[: -len(suffix)]
            phase_label = label
            break

    if base in LEMS_METRIC_LABELS:
        pretty = LEMS_METRIC_LABELS[base]
    else:
        pretty = base.replace("_", " ").strip().title()
        pretty = re.sub(r"\bPm\b", "PM2.5", pretty)
        pretty = re.sub(r"\bCo2\b", "CO2", pretty)
        pretty = re.sub(r"\bCo\b", "CO", pretty)
        pretty = re.sub(r"\bBc\b", "BC", pretty)

    full = f"{pretty} ({phase_label})" if phase_label else pretty
    return format_cell_tex(full)


def _has_real_value(val: Any) -> bool:
    s = format_number(val)
    return bool(s) and s not in ("-", "N/A", "n/a", "nan", "NaN")


def detect_tested_phases(wb: openpyxl.Workbook) -> list[str]:
    """Detect which power phases (High, Medium, Low) have real data in ISOReport.xlsx."""
    tested: list[str] = []
    phase_cols = (("High", 3), ("Medium", 4), ("Low", 5))
    if "ISO Report Table" in wb.sheetnames:
        ws = wb["ISO Report Table"]
        for phase_name, col_idx in phase_cols:
            has_data = False
            for r in range(3, ws.max_row + 1):
                label = format_number(ws.cell(r, 1).value).lower()
                if label in ("safety", "durability"):
                    continue
                if _has_real_value(ws.cell(r, col_idx).value):
                    has_data = True
                    break
            if has_data:
                tested.append(phase_name)
    if not tested:
        for phase_name in ("High", "Medium", "Low"):
            sheet_name = f"{phase_name} Power"
            if sheet_name in wb.sheetnames and not is_power_sheet_empty(wb[sheet_name]):
                tested.append(phase_name)
    return tested


def format_phase_labels(phases: list[str]) -> tuple[str, str]:
    """Return (short_header_tag, prose_description) for tested phases."""
    if not phases:
        return "No Phase Data", "no power phases recorded"
    if len(phases) == 3:
        return "All Power Levels", "all power levels: High, Medium, and Low"
    if len(phases) == 1:
        return f"{phases[0]} Power Only", f"{phases[0]} Power only"
    joined = " & ".join(phases)
    return f"{joined} Power", f"{' and '.join(phases)} Power"


def extract_fuel_meta_from_wb(wb: openpyxl.Workbook) -> dict[str, str]:
    """Extract fuel properties from High Power (or first available power sheet)."""
    extracted: dict[str, str] = {}
    for sheet_name in ("High Power", "Medium Power", "Low Power"):
        if sheet_name not in wb.sheetnames:
            continue
        ws = wb[sheet_name]
        for r in range(2, ws.max_row + 1):
            metric_key = format_number(ws.cell(r, 1).value).lower()
            mean_val = format_cell_tex(ws.cell(r, 3).value)
            if not _has_real_value(ws.cell(r, 3).value):
                continue
            if metric_key == "fuel moisture content (wet basis)" and "fuel_mc" not in extracted:
                extracted["fuel_mc"] = mean_val
            elif metric_key == "fuel higher heating value" and "fuel_hhv" not in extracted:
                extracted["fuel_hhv"] = mean_val
            elif metric_key == "fuel lower heating value" and "fuel_lhv" not in extracted:
                extracted["fuel_lhv"] = mean_val
            elif metric_key == "char lower heating value" and "char_lhv" not in extracted:
                extracted["char_lhv"] = mean_val
            elif metric_key == "fuel effective heating value" and "fuel_ehv" not in extracted:
                extracted["fuel_ehv"] = mean_val
        if extracted:
            break
    return extracted


def _infer_rep_count_from_wb(wb: openpyxl.Workbook) -> int:
    for sheet_name in ("High Power", "Medium Power", "Low Power"):
        if sheet_name not in wb.sheetnames:
            continue
        ws = wb[sheet_name]
        if is_power_sheet_empty(ws):
            continue
        test_cols = [
            c for c in range(5, ws.max_column + 1)
            if format_number(ws.cell(1, c).value).lower().startswith("test")
        ]
        if test_cols:
            count = 0
            for c in test_cols:
                col_has = False
                for r in range(2, ws.max_row + 1):
                    lbl = format_number(ws.cell(r, 1).value).lower()
                    if lbl.startswith("fuel ") or lbl.startswith("char higher") or lbl.startswith("char lower"):
                        continue
                    if _has_real_value(ws.cell(r, c).value):
                        col_has = True
                        break
                if col_has:
                    count += 1
            if count > 0:
                return count
    return 0


def find_l3_cover_image(output_dir: Path, slot_suffix: str) -> Path | None:
    """Return existing L3 cover photo (<output_dir>/figures/fig1_stove_{a|b}.*) if present."""
    exts = (".jpeg", ".jpg", ".png")
    out_fig_dir = output_dir / "figures"
    if not out_fig_dir.is_dir():
        return None
    for ext in exts:
        cand = out_fig_dir / f"fig1_stove_{slot_suffix}{ext}"
        if cand.is_file():
            return cand
    return None


def find_l2_cover_image(stove_dir: Path) -> Path | None:
    """Return L2 stove cover photo (<stove_dir>/figures/fig1_stove.* or <stove_dir>/fig1_stove.*)."""
    exts = (".jpeg", ".jpg", ".png")
    for search_dir in (stove_dir / "figures", stove_dir):
        if not search_dir.is_dir():
            continue
        for entry in sorted(search_dir.iterdir()):
            if entry.is_file() and entry.stem.lower() == "fig1_stove" and entry.suffix.lower() in exts:
                return entry
    return None


def _render_oriented_image_bytes(src: Path) -> bytes:
    """Return bytes matching what copy_image_auto_orient writes for src."""
    if src.suffix.lower() in (".jpg", ".jpeg"):
        try:
            from PIL import Image, ImageOps
            with Image.open(src) as im:
                if im.getexif().get(274, 1) != 1:
                    transposed = ImageOps.exif_transpose(im).copy()
                    buf = io.BytesIO()
                    transposed.save(buf, format="JPEG", quality=95)
                    return buf.getvalue()
        except ImportError:
            pass
    return src.read_bytes()


def cover_images_differ(l2_img: Path, l3_img: Path) -> bool:
    """Return True if the L2 cover photo differs from the existing L3 copy."""
    if l2_img.suffix.lower() != l3_img.suffix.lower():
        return True
    return _render_oriented_image_bytes(l2_img) != l3_img.read_bytes()


def find_stove_cover_image(
    explicit_img: Path | None,
    output_dir: Path,
    stove_dir: Path,
    slot_suffix: str,
) -> Path | None:
    """Resolve cover image: explicit > output_dir/figures/fig1_stove_{a|b}.* > stove_dir."""
    if explicit_img is not None:
        return explicit_img.resolve()
    return find_l3_cover_image(output_dir, slot_suffix) or find_l2_cover_image(stove_dir)


def load_stove_bundle(stove_path: Path, explicit_name: str | None = None) -> dict[str, Any]:
    """Load ISOReport.xlsx, replicates, metadata, and phase coverage for one stove."""
    resolved = stove_path.resolve()
    if resolved.is_file():
        excel_path = resolved
        stove_dir = resolved.parent
    else:
        stove_dir = resolved
        excel_path = stove_dir / "ISOReport.xlsx"

    if not excel_path.is_file():
        raise FileNotFoundError(f"ISOReport.xlsx not found: {excel_path}")

    wb = load_iso_workbook(excel_path)
    replicates = discover_replicates(stove_dir)
    energy_meta = parse_energy_inputs(replicates)
    fuel_meta = extract_fuel_meta_from_wb(wb)
    tested_phases = detect_tested_phases(wb)
    phase_short, phase_prose = format_phase_labels(tested_phases)

    qc_stove = format_number(wb["Quality Control"].cell(2, 3).value) if "Quality Control" in wb.sheetnames else ""
    name = explicit_name or (qc_stove.title() if qc_stove else "") or energy_meta["stove"] or stove_dir.name

    num_reps = len(replicates) if replicates else _infer_rep_count_from_wb(wb)
    summary_tex = ""
    tiers = {"eff_no_char": "--", "eff_with_char": "--", "pm": "--", "co": "--"}
    if "ISO Report Table" in wb.sheetnames:
        summary_tex, tiers = parse_summary_table(wb["ISO Report Table"])

    return {
        "dir": stove_dir,
        "excel_path": excel_path,
        "wb": wb,
        "name": name,
        "replicates": replicates,
        "energy_meta": energy_meta,
        "fuel_meta": fuel_meta,
        "tested_phases": tested_phases,
        "phase_short": phase_short,
        "phase_prose": phase_prose,
        "num_reps": str(num_reps) if num_reps > 0 else "N/A",
        "summary_tex": summary_tex,
        "tiers": tiers,
    }


def _compute_combined_from_power_sheets(
    wb: openpyxl.Workbook,
    power_sheet_metric: str,
) -> str | None:
    """Compute combined Mean across power phases from replicate columns."""
    target = power_sheet_metric.strip().lower()
    per_rep: dict[int, list[float]] = {}
    for sheet_name in ("High Power", "Medium Power", "Low Power"):
        if sheet_name not in wb.sheetnames:
            continue
        ws = wb[sheet_name]
        if is_power_sheet_empty(ws):
            continue
        match_row = None
        for r in range(2, ws.max_row + 1):
            if format_number(ws.cell(r, 1).value).strip().lower() == target:
                match_row = r
                break
        if match_row is None:
            continue
        for c in range(5, ws.max_column + 1):
            val = _to_float(ws.cell(match_row, c).value)
            if val is not None:
                per_rep.setdefault(c, []).append(val)

    rep_means = [sum(vals) / len(vals) for _, vals in sorted(per_rep.items()) if vals]
    if not rep_means:
        return None
    return format_fixed_1dp(sum(rep_means) / len(rep_means))


def _fallback_combined_from_summary_row(
    ws: openpyxl.worksheet.worksheet.Worksheet,
    row_idx: int,
) -> str:
    """Fallback combined Mean computed from High/Medium/Low columns of ISO Report Table."""
    vals = [_to_float(ws.cell(row_idx, c).value) for c in (3, 4, 5)]
    nums = [v for v in vals if v is not None]
    if not nums:
        return "-"
    return format_fixed_1dp(sum(nums) / len(nums))


def extract_iso_summary_entries(
    ws: openpyxl.worksheet.worksheet.Worksheet,
    wb: openpyxl.Workbook | None = None,
) -> list[dict[str, Any]]:
    """Extract combined metric rows and tiers from an 'ISO Report Table' sheet."""
    merges = build_merge_map(ws)
    entries: list[dict[str, Any]] = []
    power_metric_map = (
        ("cooking power", "cooking power"),
        ("fuel burning rate", "fuel burning rate (dry basis)"),
    )
    r = 3
    while r <= ws.max_row:
        metric_raw = format_number(ws.cell(r, 1).value)
        if not metric_raw:
            r += 1
            continue

        row_span, _ = merges.get((r, 1), (1, 1))
        if row_span < 1:
            row_span = 1

        is_merged_comb_tier = merges.get((r, 6), (1, 1))[1] == 2
        is_score = row_span == 1 and merges.get((r, 3), (1, 1))[1] == 4
        low_metric = metric_raw.lower()

        if is_merged_comb_tier:
            tier_tex = "N/A"
            mean_val: str | None = None
            if wb is not None:
                for prefix, ps_name in power_metric_map:
                    if low_metric.startswith(prefix):
                        mean_val = _compute_combined_from_power_sheets(wb, ps_name)
                        break
            if mean_val is None:
                mean_val = _fallback_combined_from_summary_row(ws, r)
            stats = [{"stat": "Mean", "comb": mean_val}]
        else:
            tier_tex = format_cell_tex(ws.cell(r, 7).value) or "N/A"
            stats = []
            for k in range(row_span):
                cur_r = r + k
                stat_raw = format_number(ws.cell(cur_r, 2).value)
                stat_label = format_cell_tex(stat_raw)
                stat_low = stat_raw.strip().lower()
                if is_score:
                    comb_val = ""
                elif stat_low == "90% ci":
                    comb_val = format_ci_cell_tex(
                        ws.cell(cur_r, 6).value,
                        metric_raw,
                        highlight_conservative=True,
                    ) or "-"
                elif stat_low in ("mean", "sd"):
                    comb_val = format_fixed_1dp(ws.cell(cur_r, 6).value) or "-"
                else:
                    comb_val = format_cell_tex(ws.cell(cur_r, 6).value) or "-"
                stats.append({"stat": stat_label, "comb": comb_val})

        entries.append({
            "metric_raw": metric_raw,
            "metric_key": re.sub(r"\s+", " ", metric_raw.lower()).strip(),
            "metric_tex": format_cell_tex(metric_raw),
            "stats": stats,
            "tier": tier_tex,
            "is_score": is_score,
        })
        r += row_span
    return entries


def build_exec_comparison_table(
    wb_a: openpyxl.Workbook,
    wb_b: openpyxl.Workbook,
    name_a: str,
    name_b: str,
    phases_a: list[str],
    phases_b: list[str],
) -> str:
    """Build the Executive Summary Combined & Tier comparison table with automatic phase-scope caption."""
    entries_a = extract_iso_summary_entries(wb_a["ISO Report Table"], wb_a) if "ISO Report Table" in wb_a.sheetnames else []
    entries_b = extract_iso_summary_entries(wb_b["ISO Report Table"], wb_b) if "ISO Report Table" in wb_b.sheetnames else []
    map_a = {e["metric_key"]: e for e in entries_a}
    map_b = {e["metric_key"]: e for e in entries_b}

    ordered_keys: list[str] = []
    for e in entries_a + entries_b:
        if e["metric_key"] not in ordered_keys:
            ordered_keys.append(e["metric_key"])

    short_a, prose_a = format_phase_labels(phases_a)
    short_b, prose_b = format_phase_labels(phases_b)

    name_a_tex = escape_latex(name_a)
    name_b_tex = escape_latex(name_b)
    if phases_a == phases_b:
        caption = (
            rf"Executive Summary comparison of ISO 19867-1:2018 combined performance metrics and "
            rf"ISO 19867-3:2018 Voluntary Tier ratings for {name_a_tex} and {name_b_tex} ({prose_a})."
        )
    else:
        caption = (
            rf"Executive Summary comparison of ISO 19867-1:2018 combined performance metrics and "
            rf"ISO 19867-3:2018 Voluntary Tier ratings for {name_a_tex} ({prose_a}) and "
            rf"{name_b_tex} ({prose_b}). Note: Combined values for {name_a_tex} reflect "
            rf"{prose_a}, whereas values for {name_b_tex} reflect {prose_b}."
        )

    lines = [
        r"\begin{table}[H]",
        r"\centering",
        r"\footnotesize",
        rf"\caption{{{caption}}}",
        r"\label{tab:exec-comparison}",
        r"\setlength{\tabcolsep}{4pt}",
        r"\renewcommand{\arraystretch}{1.18}",
        r"\begin{tabular}{|>{\raggedright\arraybackslash}p{1.9in}|l|c|c|c|c|}",
        r"\hline",
        r"\rowcolor{TableHeaderGray}",
        (
            r"\multicolumn{2}{|l|}{} & "
            rf"\multicolumn{{2}}{{c|}}{{\shortstack[c]{{\rule{{0pt}}{{2.4ex}}\textbf{{{name_a_tex}}}\\\scriptsize({short_a})}}}} & "
            rf"\multicolumn{{2}}{{c|}}{{\shortstack[c]{{\rule{{0pt}}{{2.4ex}}\textbf{{{name_b_tex}}}\\\scriptsize({short_b})}}}} \\ \cline{{3-6}}"
        ),
        r"\rowcolor{TableHeaderGray}",
        r"\multicolumn{2}{|l|}{\multirow{-2}{*}{\textbf{Metric}}} & \textbf{Combined} & \textbf{Tier} & \textbf{Combined} & \textbf{Tier} \\ \hline",
    ]

    for key in ordered_keys:
        ea = map_a.get(key)
        eb = map_b.get(key)
        ref = ea or eb
        assert ref is not None

        metric_tex = ref["metric_tex"]
        stat_labels: list[str] = []
        for entry in (ea, eb):
            if entry:
                for st in entry["stats"]:
                    if st["stat"] not in stat_labels:
                        stat_labels.append(st["stat"])

        row_span = len(stat_labels)
        stats_a = {s["stat"]: s["comb"] for s in (ea["stats"] if ea else [])}
        stats_b = {s["stat"]: s["comb"] for s in (eb["stats"] if eb else [])}
        tier_a = ea["tier"] if ea else "N/A"
        tier_b = eb["tier"] if eb else "N/A"

        if ref["is_score"] and row_span == 1:
            lines.append(rf"{metric_tex} & {stat_labels[0]} &  & {tier_a} &  & {tier_b} \\ \hline")
            continue

        if row_span == 1:
            stat = stat_labels[0]
            val_a = stats_a.get(stat, "-")
            val_b = stats_b.get(stat, "-")
            lines.append(rf"{metric_tex} & {stat} & {val_a} & {tier_a} & {val_b} & {tier_b} \\ \hline")
            continue

        for k, stat in enumerate(stat_labels):
            val_a = stats_a.get(stat, "-")
            val_b = stats_b.get(stat, "-")
            m_cell = rf"\multirow{{{row_span}}}{{*}}{{\raggedright\arraybackslash {metric_tex}}}" if k == 0 else ""
            ta_cell = rf"\multirow{{{row_span}}}{{*}}{{{tier_a}}}" if k == 0 else ""
            tb_cell = rf"\multirow{{{row_span}}}{{*}}{{{tier_b}}}" if k == 0 else ""
            lines.append(rf"{m_cell} & {stat} & {val_a} & {ta_cell} & {val_b} & {tb_cell} \\")
            lines.append(r"\cline{2-3}\cline{5-5}" if k < row_span - 1 else r"\hline")

    lines.extend([r"\end{tabular}", r"\end{table}"])
    return "\n".join(lines)


def _match_column_index(headers: list[str], target_name: str, exclude_idx: int | None = None) -> int | None:
    """Best-effort case-insensitive match of a stove display name against CSV header labels."""
    target_norm = re.sub(r"[^a-z0-9]+", "", target_name.lower())
    # Exact match first
    for idx, h in enumerate(headers):
        if idx == exclude_idx:
            continue
        if re.sub(r"[^a-z0-9]+", "", h.lower()) == target_norm:
            return idx
    # Substring match (prefer longer/closer match)
    candidates: list[tuple[int, int]] = []
    for idx, h in enumerate(headers):
        if idx == exclude_idx:
            continue
        hn = re.sub(r"[^a-z0-9]+", "", h.lower())
        if hn and (hn in target_norm or target_norm in hn):
            candidates.append((abs(len(hn) - len(target_norm)), idx))
    if candidates:
        candidates.sort()
        return candidates[0][1]
    return None


def _clean_n_str(val: Any) -> str:
    f = _to_float(val)
    if f is None or f <= 0:
        return "-"
    if abs(f - round(f)) < 1e-6:
        return str(int(round(f)))
    return format_number(f)


def load_per_stove_n(
    formatted_l3_path: Path | None,
    stove_a_dir: Path,
    stove_b_dir: Path,
    name_a: str,
    name_b: str,
    wb_a: openpyxl.Workbook,
    wb_b: openpyxl.Workbook,
) -> dict[str, tuple[str, str]]:
    """Build mapping {variable_key: (n_a, n_b)} using FormattedDataL3.csv N section with fallbacks."""
    n_map: dict[str, list[str]] = {}

    # Priority 1: FormattedDataL3.csv N section
    if formatted_l3_path is not None and formatted_l3_path.is_file():
        with formatted_l3_path.open("r", newline="", encoding="utf-8-sig") as f:
            rows = list(csv.reader(f))
        n_header_idx = None
        for idx, row in enumerate(rows):
            if row and row[0].strip() == "N" and len(row) >= 4 and row[1].strip().lower() == "units":
                n_header_idx = idx
                break
        if n_header_idx is not None:
            header = [h.strip() for h in rows[n_header_idx]]
            col_a = _match_column_index(header, name_a, exclude_idx=None)
            if col_a is None or col_a < 2:
                col_a = 2
            col_b = _match_column_index(header, name_b, exclude_idx=col_a)
            if col_b is None or col_b < 2:
                col_b = 3 if col_a != 3 else 2
            for row in rows[n_header_idx + 1:]:
                if not row or not row[0].strip():
                    continue
                if row[0].strip().lower() in ("stdev", "interval", "high_tier", "low_tier", "cov", "ci"):
                    break
                var = row[0].strip()
                va = _clean_n_str(row[col_a]) if col_a < len(row) else "-"
                vb = _clean_n_str(row[col_b]) if col_b < len(row) else "-"
                n_map[var] = [va, vb]

    # Priority 2: UnFormattedDataL2.csv inside each stove folder
    for side_idx, stove_dir in ((0, stove_a_dir), (1, stove_b_dir)):
        l2_csv = stove_dir / "UnFormattedDataL2.csv"
        if not l2_csv.is_file():
            continue
        with l2_csv.open("r", newline="", encoding="utf-8-sig") as f:
            rows = list(csv.reader(f))
        if not rows:
            continue
        header = [h.strip().lower() for h in rows[0]]
        if "n" not in header:
            continue
        n_col = header.index("n")
        for row in rows[1:]:
            if not row or not row[0].strip() or n_col >= len(row):
                continue
            var = row[0].strip()
            val = _clean_n_str(row[n_col])
            if val == "-":
                continue
            pair = n_map.setdefault(var, ["-", "-"])
            if pair[side_idx] == "-":
                pair[side_idx] = val

    # Priority 3: Fallback inferred replicate count from ISOReport.xlsx power sheets
    fallback_counts = (str(_infer_rep_count_from_wb(wb_a) or "-"), str(_infer_rep_count_from_wb(wb_b) or "-"))
    result: dict[str, tuple[str, str]] = {k: (v[0], v[1]) for k, v in n_map.items()}
    result["__default__"] = fallback_counts
    return result


def load_table_rows(path: Path) -> list[list[str]]:
    """Load tabular rows from a CSV or Excel workbook (first sheet)."""
    if path.suffix.lower() == ".csv":
        with path.open("r", newline="", encoding="utf-8-sig") as f:
            return [[cell.strip() for cell in row] for row in csv.reader(f) if any(c.strip() for c in row)]
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb.active
    rows: list[list[str]] = []
    for r in range(1, ws.max_row + 1):
        row = [format_number(ws.cell(r, c).value) for c in range(1, ws.max_column + 1)]
        if any(row):
            rows.append(row)
    return rows


def discover_comparison_tables(
    l3_dir: Path,
    tables_dir: Path | None,
    explicit_tables: list[Path] | None,
) -> list[Path]:
    """Discover L3 comparison table files in priority order."""
    if explicit_tables:
        found: list[Path] = []
        for p in explicit_tables:
            rp = p.resolve()
            if rp.is_file():
                found.append(rp)
            else:
                print(f"[WARNING] Comparison table not found: {rp}", file=sys.stderr)
        return found

    if tables_dir is not None:
        td = tables_dir.resolve()
        if td.is_dir():
            return sorted(
                p for p in td.iterdir()
                if p.is_file() and not p.name.startswith("~$") and p.suffix.lower() in (".csv", ".xlsx")
            )
        print(f"[WARNING] Tables directory not found: {td}", file=sys.stderr)
        return []

    default_dir = l3_dir / "comparison tables"
    if default_dir.is_dir():
        files = sorted(
            p for p in default_dir.iterdir()
            if p.is_file() and not p.name.startswith("~$") and p.suffix.lower() in (".csv", ".xlsx")
        )
        if files:
            return files

    for candidate_name in (
        "CustomCutTable_L3.csv",
        "CustomCutTable_L3.xlsx",
        "FormattedCustomCutTable_L3.xlsx",
    ):
        cand = l3_dir / candidate_name
        if cand.is_file():
            return [cand]

    return []


def _is_custom_cut_table_schema(header: list[str]) -> bool:
    hl = [h.strip().lower() for h in header]
    return "variable" in hl and "percent change" in hl


def parse_custom_cut_table_l3(
    path: Path,
    name_a: str,
    name_b: str,
    n_lookup: dict[str, tuple[str, str]],
    custom_names: dict[str, str],
    table_index: int = 1,
) -> str:
    """Parse Step 10 CustomCutTable_L3.csv/.xlsx into a clean 2-stove comparison table."""
    rows = load_table_rows(path)
    if len(rows) < 2:
        return ""

    header = rows[0]
    hl = [h.strip().lower() for h in header]
    var_col = hl.index("variable")
    units_col = hl.index("units") if "units" in hl else None
    pct_col = hl.index("percent change")
    hi_col = hl.index("percent change high") if "percent change high" in hl else None
    lo_col = hl.index("percent change low") if "percent change low" in hl else None

    reserved = {
        "variable", "units", "average", "percent change", "percent change high",
        "percent change low", "n", "stdev", "interval", "high_tier", "low_tier", "cov", "ci",
    }
    stove_cols = [idx for idx, h in enumerate(hl) if h not in reserved and header[idx].strip()]
    col_a = _match_column_index(header, name_a)
    if col_a is None or col_a not in stove_cols:
        col_a = stove_cols[0] if stove_cols else 2
    col_b = _match_column_index(header, name_b, exclude_idx=col_a)
    if col_b is None or col_b not in stove_cols:
        others = [i for i in stove_cols if i != col_a]
        col_b = others[0] if others else (3 if col_a != 3 else 2)

    default_na, default_nb = n_lookup.get("__default__", ("-", "-"))
    name_a_tex = escape_latex(name_a)
    name_b_tex = escape_latex(name_b)
    source_label = escape_latex(path.stem.replace("_", " "))
    caption = (
        rf"Performance and emissions comparison of {name_a_tex} and {name_b_tex} "
        rf"(source: {source_label})"
        if table_index > 1
        else rf"Performance and emissions comparison of {name_a_tex} and {name_b_tex}"
    )

    lines = [
        r"\begin{table}[H]",
        r"\centering",
        r"\footnotesize",
        rf"\caption{{{caption}}}",
        rf"\label{{tab:comparison-{table_index}}}",
        r"\setlength{\tabcolsep}{4pt}",
        r"\renewcommand{\arraystretch}{1.18}",
        r"\begin{tabular}{|>{\raggedright\arraybackslash}p{1.9in}|c|c|c|c|c|c|c|}",
        r"\hline",
        r"\rowcolor{TableHeaderGray}",
        (
            rf"\textbf{{Metric}} & \textbf{{Units}} & \textbf{{{name_a_tex}}} & \textbf{{n}} & "
            rf"\textbf{{{name_b_tex}}} & \textbf{{n}} & \textbf{{\% Change}} & \textbf{{90\% CI}} \\ \hline"
        ),
    ]

    for row in rows[1:]:
        if var_col >= len(row) or not row[var_col].strip():
            continue
        var_key = row[var_col].strip()
        metric_tex = humanize_metric_name(var_key, custom_names)
        units_tex = format_cell_tex(row[units_col]) if units_col is not None and units_col < len(row) else ""
        val_a = smart_round_str(row[col_a]) if col_a < len(row) else "-"
        val_b = smart_round_str(row[col_b]) if col_b < len(row) else "-"
        na, nb = n_lookup.get(var_key, (default_na, default_nb))

        pct_val = _to_float(row[pct_col]) if pct_col < len(row) else None
        hi_val = _to_float(row[hi_col]) if hi_col is not None and hi_col < len(row) else None
        lo_val = _to_float(row[lo_col]) if lo_col is not None and lo_col < len(row) else None

        pct_tex = format_pct_str(pct_val, signed=True)
        ci_tex = format_ci_range_str(lo_val, hi_val)

        is_sig = False
        if lo_val is not None and hi_val is not None:
            lo_min, hi_max = (lo_val, hi_val) if lo_val <= hi_val else (hi_val, lo_val)
            is_sig = lo_min > 0 or hi_max < 0

        if is_sig:
            pct_tex = rf"\textbf{{{pct_tex}}}"
            ci_tex = rf"\textbf{{{ci_tex}}}"

        lines.append(
            f"{metric_tex} & {units_tex} & {val_a} & {na} & {val_b} & {nb} & {pct_tex} & {ci_tex} "
            r"\\ \hline"
        )

    lines.extend([
        r"\end{tabular}",
        r"\par\vspace{4pt}",
        r"{\parbox{0.95\textwidth}{\footnotesize\itshape Bold values indicate a statistically significant percent change at the 90\% confidence level (90\% CI does not include 0\%). Percent change is computed relative to " + name_a_tex + r".}}",
        r"\end{table}",
    ])
    return "\n".join(lines)


def parse_generic_comparison_table(path: Path, table_index: int = 1) -> str:
    """Fallback parser for arbitrary CSV/XLSX custom comparison tables (e.g., Step 11)."""
    rows = load_table_rows(path)
    if not rows:
        return ""
    ncols = max(len(r) for r in rows)
    extra = max(0, ncols - 1)
    col_spec = r"|>{\raggedright\arraybackslash}p{1.8in}|" + "|".join(["c"] * extra) + "|"
    title = escape_latex(path.stem.replace("_", " "))
    lines: list[str] = []
    if ncols > 8:
        lines.append(r"\begin{landscape}")
    lines.extend([
        r"\begin{table}[H]",
        r"\centering",
        r"\scriptsize" if ncols > 7 else r"\footnotesize",
        rf"\caption{{Comparison table: {title}}}",
        rf"\label{{tab:comparison-{table_index}}}",
        r"\setlength{\tabcolsep}{4pt}",
        r"\renewcommand{\arraystretch}{1.15}",
        rf"\begin{{tabular}}{{{col_spec}}}",
        r"\hline",
    ])
    for r_idx, row in enumerate(rows):
        padded = row + [""] * (ncols - len(row))
        cells = [format_cell_tex(c) for c in padded]
        if r_idx == 0:
            lines.append(r"\rowcolor{TableHeaderGray}")
            lines.append(" & ".join(rf"\textbf{{{c}}}" for c in cells) + r" \\ \hline")
        else:
            lines.append(" & ".join(cells) + r" \\ \hline")
    lines.extend([r"\end{tabular}", r"\end{table}"])
    if ncols > 8:
        lines.append(r"\end{landscape}")
    return "\n".join(lines)


def discover_comparison_plots(l3_dir: Path, plots_dir: Path | None) -> list[Path]:
    """Discover L3 comparison plot image files."""
    exts = (".png", ".jpg", ".jpeg", ".pdf")
    if plots_dir is not None:
        pd_resolved = plots_dir.resolve()
        if pd_resolved.is_dir():
            return sorted(
                p for p in pd_resolved.iterdir()
                if p.is_file() and p.suffix.lower() in exts and "subtractbkg" not in p.name.lower()
            )
        print(f"[WARNING] Comparison plots directory not found: {pd_resolved}", file=sys.stderr)
        return []

    default_dir = l3_dir / "comparison plots"
    if default_dir.is_dir():
        plots = sorted(
            p for p in default_dir.iterdir()
            if p.is_file() and p.suffix.lower() in exts and "subtractbkg" not in p.name.lower()
        )
        if plots:
            return plots

    return sorted(
        p for p in l3_dir.iterdir()
        if p.is_file() and p.name.startswith("L3") and p.suffix.lower() in exts
    )


def caption_for_plot(plot_path: Path, custom_names: dict[str, str], name_a: str, name_b: str) -> str:
    """Build a clean human-readable figure caption from a comparison plot filename."""
    stem = plot_path.stem
    kind = "Comparison"
    var_part = stem
    for prefix, label in PLOT_PREFIX_LABELS:
        if stem.startswith(prefix):
            kind = label
            var_part = stem[len(prefix):]
            break
    metric_tex = humanize_metric_name(var_part, custom_names)
    return rf"{metric_tex} --- {escape_latex(name_a)} vs. {escape_latex(name_b)} ({kind.lower()})"


def build_comparison_figures_tex(
    plots: list[Path],
    fig_dir: Path,
    custom_names: dict[str, str],
    name_a: str,
    name_b: str,
    plots_per_row: int = 2,
) -> str:
    """Copy comparison plots into figures/comparison/ and emit 2-up or 1-up LaTeX figure blocks."""
    if not plots:
        return (
            r"\begin{figure}[H]" + "\n"
            r"  \centering" + "\n"
            r"  \fbox{\parbox{0.85\textwidth}{\centering\vspace{0.8in}\todo{Add comparison plot images and re-run \texttt{import\_comparison\_report.py}}\vspace{0.8in}}}" + "\n"
            rf"  \caption{{Comparison plots for {escape_latex(name_a)} and {escape_latex(name_b)}}}" + "\n"
            r"  \label{fig:comp-1}" + "\n"
            r"\end{figure}"
        )

    comp_dir = fig_dir / "comparison"
    comp_dir.mkdir(parents=True, exist_ok=True)
    copied: list[tuple[str, str]] = []
    for idx, src in enumerate(plots, 1):
        safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", src.name)
        dst = comp_dir / safe_name
        copy_image_auto_orient(src, dst)
        cap = caption_for_plot(src, custom_names, name_a, name_b)
        copied.append((f"figures/comparison/{safe_name}", cap))

    blocks: list[str] = []
    if plots_per_row == 1:
        for idx, (rel_path, cap) in enumerate(copied, 1):
            blocks.append("\n".join([
                r"\begin{figure}[H]",
                r"  \centering",
                rf"  \includegraphics[width=0.92\textwidth,height=3.8in,keepaspectratio]{{{rel_path}}}",
                rf"  \caption{{{cap}}}",
                rf"  \label{{fig:comp-{idx}}}",
                r"\end{figure}",
            ]))
    else:
        for i in range(0, len(copied), 2):
            pair = copied[i : i + 2]
            if len(pair) == 2:
                (p1, c1), (p2, c2) = pair
                blocks.append("\n".join([
                    r"\begin{figure}[H]",
                    r"  \centering",
                    r"  \begin{minipage}[t]{0.48\textwidth}",
                    r"    \centering",
                    rf"    \includegraphics[width=\linewidth,height=2.8in,keepaspectratio]{{{p1}}}",
                    rf"    \caption{{{c1}}}",
                    rf"    \label{{fig:comp-{i + 1}}}",
                    r"  \end{minipage}\hfill",
                    r"  \begin{minipage}[t]{0.48\textwidth}",
                    r"    \centering",
                    rf"    \includegraphics[width=\linewidth,height=2.8in,keepaspectratio]{{{p2}}}",
                    rf"    \caption{{{c2}}}",
                    rf"    \label{{fig:comp-{i + 2}}}",
                    r"  \end{minipage}",
                    r"\end{figure}",
                ]))
            else:
                p1, c1 = pair[0]
                blocks.append("\n".join([
                    r"\begin{figure}[H]",
                    r"  \centering",
                    r"  \begin{minipage}[t]{0.48\textwidth}",
                    r"    \centering",
                    rf"    \includegraphics[width=\linewidth,height=2.8in,keepaspectratio]{{{p1}}}",
                    rf"    \caption{{{c1}}}",
                    rf"    \label{{fig:comp-{i + 1}}}",
                    r"  \end{minipage}",
                    r"\end{figure}",
                ]))

    return "\n\n".join(blocks)


def build_stove_power_tables(
    wb: openpyxl.Workbook,
    stove_name: str,
    label_prefix: str,
    skip_empty_phases: bool = True,
) -> str:
    """Build Low/Medium/High Power replicate tables, skipping empty sheets when enabled."""
    parts: list[str] = []
    skipped: list[str] = []
    name_tex = escape_latex(stove_name)
    for sheet_name, slug, cap_phase in (
        ("Low Power", "low-power", "low-power"),
        ("Medium Power", "med-power", "medium-power"),
        ("High Power", "high-power", "high-power"),
    ):
        if sheet_name not in wb.sheetnames:
            continue
        ws = wb[sheet_name]
        if skip_empty_phases and is_power_sheet_empty(ws):
            skipped.append(sheet_name)
            continue
        tex, _ = parse_power_sheet(
            ws,
            rf"{name_tex} -- {cap_phase.capitalize()} test replicate results for performance and emissions",
            f"tab:{label_prefix}-{slug}",
        )
        parts.append(tex)

    if not parts:
        return (
            rf"\noindent\textit{{No phase-specific replicate data recorded for {name_tex}.}}"
        )
    prefix_note = ""
    if skipped:
        skipped_str = ", ".join(skipped)
        prefix_note = (
            rf"\noindent\textit{{Note: {escape_latex(skipped_str)} replicate table(s) omitted because "
            rf"those phases were not tested for {name_tex}.}}" + "\n\n"
        )
    return prefix_note + "\n\n\\clearpage\n".join(parts)


def build_comp_metrics_metadata_tex(bundle_a: dict[str, Any], bundle_b: dict[str, Any]) -> str:
    """Build auto-populated Stove A & B summary/environmental macros."""
    lines = [METRICS_SECTION_COMMENT]
    for side, b in (("A", bundle_a), ("B", bundle_b)):
        tiers = b["tiers"]
        em = b["energy_meta"]
        fm = b["fuel_meta"]
        if side == "B":
            lines.append("")
        lines.extend([
            rf"\newcommand{{\TierEffNoChar{side}}}{{{tiers['eff_no_char']}}}",
            rf"\newcommand{{\TierEffWithChar{side}}}{{{tiers['eff_with_char']}}}",
            rf"\newcommand{{\TierPM{side}}}{{{tiers['pm']}}}",
            rf"\newcommand{{\TierCO{side}}}{{{tiers['co']}}}",
            rf"\newcommand{{\NumReplicates{side}}}{{{b['num_reps']}}}",
            rf"\newcommand{{\PhasesTested{side}}}{{{escape_latex(b['phase_prose'])}}}",
            rf"\newcommand{{\TestDateRange{side}}}{{{em['date_range']}}}",
            rf"\newcommand{{\LabTempMin{side}}}{{{em['temp_min']}}}",
            rf"\newcommand{{\LabTempMax{side}}}{{{em['temp_max']}}}",
            rf"\newcommand{{\LabRHMin{side}}}{{{em['rh_min']}}}",
            rf"\newcommand{{\LabRHMax{side}}}{{{em['rh_max']}}}",
            rf"\newcommand{{\LabPressMin{side}}}{{{em['press_min']}}}",
            rf"\newcommand{{\LabPressMax{side}}}{{{em['press_max']}}}",
            rf"\newcommand{{\FuelSpecies{side}}}{{{em['fuel_species']}}}",
            rf"\newcommand{{\FuelDimensions{side}}}{{{em['fuel_dims']}}}",
            rf"\newcommand{{\FuelMC{side}}}{{{fm.get('fuel_mc', em['fuel_mc'])}}}",
            rf"\newcommand{{\FuelHHV{side}}}{{{fm.get('fuel_hhv', '[HHV]')}}}",
            rf"\newcommand{{\FuelLHV{side}}}{{{fm.get('fuel_lhv', '[LHV]')}}}",
            rf"\newcommand{{\CharLHV{side}}}{{{fm.get('char_lhv', '[Char LHV]')}}}",
            rf"\newcommand{{\FuelEHV{side}}}{{{fm.get('fuel_ehv', '[EHV]')}}}",
        ])
    return "\n".join(lines)


def _replace_named_figure_block(header_text: str, macro_name: str, fig_body: str) -> str:
    new_block = "\n".join([
        rf"\newcommand{{\{macro_name}}}{{%",
        rf"  {fig_body}%",
        r"}",
    ])
    pat = re.compile(
        rf"\\newcommand\{{\\{re.escape(macro_name)}\}}\{{%\r?\n.*?\r?\n\}}|\\newcommand\{{\\{re.escape(macro_name)}\}}\{{[^\n]*\}}",
        flags=re.DOTALL,
    )
    if pat.search(header_text):
        return pat.sub(lambda _m: new_block, header_text, count=1)
    return f"{header_text.rstrip()}\n{new_block}"


def find_existing_comparison_tex(output_dir: Path, expected_name: str) -> Path | None:
    """Locate an existing full comparison report .tex file in output_dir."""
    if not output_dir.is_dir():
        return None
    expected = output_dir / f"{expected_name}.tex"
    if expected.is_file() and "exec_summary" not in expected.name.lower():
        txt = expected.read_text(encoding="utf-8", errors="replace")
        if (
            "% === EXEC_SUMMARY_DOCUMENT ===" not in txt
            and ("% === BEGIN AUTO: EXEC_COMPARISON_TABLE ===" in txt or "% === BEGIN AUTO: COMPARISON_TABLE ===" in txt)
        ):
            return expected
    candidates = []
    for p in output_dir.glob("*.tex"):
        if not p.is_file() or "exec_summary" in p.name.lower():
            continue
        txt = p.read_text(encoding="utf-8", errors="replace")
        if (
            "% === EXEC_SUMMARY_DOCUMENT ===" not in txt
            and ("% === BEGIN AUTO: EXEC_COMPARISON_TABLE ===" in txt or "% === BEGIN AUTO: COMPARISON_TABLE ===" in txt)
        ):
            candidates.append(p)
    if candidates:
        return max(candidates, key=lambda p: p.stat().st_mtime)
    return None


def merge_existing_comparison_metadata(
    existing_block: str,
    metrics_tex: str,
    *,
    args: argparse.Namespace,
    fig_block_a: str,
    has_img_a: bool,
    fig_block_b: str,
    has_img_b: bool,
) -> str:
    """Preserve manual edits in AUTO: METADATA while refreshing Stove A/B auto metrics."""
    if METRICS_SECTION_COMMENT in existing_block:
        header_text = existing_block.split(METRICS_SECTION_COMMENT, 1)[0].rstrip()
    else:
        metric_line_re = re.compile(
            r"^\s*%?\s*\\newcommand\{\\(?:" + "|".join(AUTO_COMP_METRIC_MACROS) + r")\}\{"
        )
        header_text = "\n".join(line for line in existing_block.splitlines() if not metric_line_re.match(line)).rstrip()

    for attr, macro in (
        ("name_a", "StoveNameA"),
        ("name_b", "StoveNameB"),
        ("client", "ClientName"),
        ("author", "ReportAuthor"),
        ("author_role", "ReportAuthorRole"),
        ("date", "ReportDate"),
        ("approver", "ReportApprover"),
        ("approver_role", "ReportApproverRole"),
        ("stove_caption_a", "StoveCaptionA"),
        ("stove_caption_b", "StoveCaptionB"),
    ):
        val = getattr(args, attr)
        if val is not None:
            header_text = replace_single_line_macro(header_text, macro, escape_latex(val))

    for explicit_arg, macro_name, block, has_img in (
        (args.stove_image_a, "StoveFigureBlockA", fig_block_a, has_img_a),
        (args.stove_image_b, "StoveFigureBlockB", fig_block_b, has_img_b),
    ):
        if explicit_arg is not None:
            header_text = _replace_named_figure_block(header_text, macro_name, block)
        elif has_img:
            pat = re.compile(
                rf"\\newcommand\{{\\{macro_name}\}}\{{%\r?\n.*?\r?\n\}}|\\newcommand\{{\\{macro_name}\}}\{{[^\n]*\}}",
                flags=re.DOTALL,
            )
            m = pat.search(header_text)
            existing_fig = m.group(0) if m else ""
            if r"\todo{" in existing_fig or block not in existing_fig:
                header_text = _replace_named_figure_block(header_text, macro_name, block)

    return f"{header_text}\n\n{metrics_tex}"


def _auto_discover_two_stoves(l3_dir: Path) -> tuple[Path | None, Path | None]:
    """Read first two L2 folders from UnformattedDataL2FilePaths.csv when CLI args are omitted."""
    csv_path = l3_dir / "UnformattedDataL2FilePaths.csv"
    if not csv_path.is_file():
        return None, None
    dirs: list[Path] = []
    with csv_path.open("r", newline="", encoding="utf-8-sig") as f:
        for row in csv.reader(f):
            if not row or not row[0].strip():
                continue
            p = Path(row[0].strip().strip('"'))
            cand = p.parent if p.suffix.lower() in (".csv", ".xlsx") else p
            if cand not in dirs:
                dirs.append(cand)
    if len(dirs) >= 2:
        return dirs[0], dirs[1]
    return (dirs[0] if dirs else None), None


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Import two ISOReport.xlsx files, cover photos, comparison tables, and plots into the LaTeX comparison template."
    )
    parser.add_argument("l3_dir", type=Path, help="Path to the Level 3 comparison directory")
    parser.add_argument("--stove-a", type=Path, default=None, help="Stove A directory or ISOReport.xlsx path")
    parser.add_argument("--stove-b", type=Path, default=None, help="Stove B directory or ISOReport.xlsx path")
    parser.add_argument("--name-a", default=None, help="Display name for Stove A")
    parser.add_argument("--name-b", default=None, help="Display name for Stove B")
    parser.add_argument("--stove-image-a", type=Path, default=None, help="Cover photo for Stove A")
    parser.add_argument("--stove-image-b", type=Path, default=None, help="Cover photo for Stove B")
    parser.add_argument("--stove-caption-a", default=None, help="Caption for Stove A cover photo")
    parser.add_argument("--stove-caption-b", default=None, help="Caption for Stove B cover photo")
    parser.add_argument("--template", type=Path, default=_SCRIPT_DIR / "report_template_comparison.tex", help="Comparison .tex template")
    parser.add_argument("--output-dir", type=Path, default=None, help="Output directory (default: <l3_dir>)")
    parser.add_argument("--output-name", default=None, help="Output base filename without .tex")
    parser.add_argument("--formatted-l3", type=Path, default=None, help="Path to FormattedDataL3.csv (for per-stove n)")
    parser.add_argument("--tables-dir", type=Path, default=None, help="Directory containing comparison table CSV/XLSX files")
    parser.add_argument("--comparison-table", type=Path, action="append", default=None, help="Explicit comparison table file (repeatable)")
    parser.add_argument("--plots-dir", type=Path, default=None, help="Directory containing comparison plot images")
    parser.add_argument("--plot-selection", type=Path, default=None, help="Path to PlotSelection.csv for human-readable labels")
    parser.add_argument("--plots-per-row", type=int, choices=(1, 2), default=2, help="Comparison plots per row (default: 2)")
    parser.add_argument("--include-empty-phases", action="store_true", help="Include empty power-phase tables in Appendices A & B")
    parser.add_argument("--client", default=None, help="Client organization name")
    parser.add_argument("--author", default=None, help="Report author name")
    parser.add_argument("--author-role", default=None, help="Report author role")
    parser.add_argument("--approver", default=None, help="Approver name")
    parser.add_argument("--approver-role", default=None, help="Approver role")
    parser.add_argument("--date", default=None, help="Report date (MM/DD/YYYY)")
    parser.add_argument("--update-existing", action="store_true", help="Update existing comparison .tex preserving manual edits")
    parser.add_argument(
        "--sync-l2-images",
        choices=("ask", "yes", "no"),
        default="ask",
        help="When an L2 stove cover photo differs from the existing L3 copy during reprocessing, ask interactively (default), overwrite automatically ('yes'), or keep the L3 copy ('no').",
    )
    parser.add_argument("--compile", action="store_true", help="Compile generated .tex with pdflatex (3 passes)")
    args = parser.parse_args()

    l3_dir = args.l3_dir.resolve()
    output_dir = (args.output_dir or l3_dir).resolve()
    template_path = args.template.resolve()

    if not template_path.is_file():
        print(f"Error: Template file not found: {template_path}", file=sys.stderr)
        return 1

    stove_a_arg = args.stove_a
    stove_b_arg = args.stove_b
    if stove_a_arg is None or stove_b_arg is None:
        auto_a, auto_b = _auto_discover_two_stoves(l3_dir)
        stove_a_arg = stove_a_arg or auto_a
        stove_b_arg = stove_b_arg or auto_b

    if stove_a_arg is None or stove_b_arg is None:
        print("Error: Could not resolve both Stove A and Stove B. Pass --stove-a and --stove-b.", file=sys.stderr)
        return 1

    try:
        bundle_a = load_stove_bundle(stove_a_arg, args.name_a)
        bundle_b = load_stove_bundle(stove_b_arg, args.name_b)
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    name_a = bundle_a["name"]
    name_b = bundle_b["name"]
    safe_a = re.sub(r"[^A-Za-z0-9_-]+", "_", name_a).strip("_")
    safe_b = re.sub(r"[^A-Za-z0-9_-]+", "_", name_b).strip("_")
    output_name = args.output_name or f"{safe_a}_vs_{safe_b}_report"

    output_dir.mkdir(parents=True, exist_ok=True)
    existing_tex = find_existing_comparison_tex(output_dir, output_name) if args.update_existing else None
    is_update = existing_tex is not None
    if is_update:
        assert existing_tex is not None
        out_tex = existing_tex
        output_name = existing_tex.stem
        tex_content = existing_tex.read_text(encoding="utf-8")
        print(f"Updating existing comparison LaTeX report: {out_tex}")
    else:
        if args.update_existing:
            print(f"No existing comparison report .tex found in {output_dir}; creating new report from template.")
        out_tex = output_dir / f"{output_name}.tex"
        tex_content = template_path.read_text(encoding="utf-8")

    # Prepare figures directory and copy static assets
    fig_dir = output_dir / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    template_fig_dir = template_path.parent / "figures"
    for static_name in STATIC_TEMPLATE_FIGURES:
        src = template_fig_dir / static_name
        if src.is_file():
            shutil.copy2(src, fig_dir / static_name)

    # Resolve & copy Stove A and Stove B cover photos
    def _remove_stale_slot_images(slot: str, keep_name: str) -> None:
        for ext in (".jpeg", ".jpg", ".png"):
            cand = fig_dir / f"fig1_stove_{slot}{ext}"
            if cand.name != keep_name and cand.is_file():
                cand.unlink(missing_ok=True)

    def _setup_cover_image(explicit: Path | None, bundle: dict[str, Any], slot: str, flag_name: str) -> tuple[str, bool]:
        if explicit is not None:
            resolved = explicit.resolve()
            if not resolved.is_file():
                raise FileNotFoundError(f"Stove {slot.upper()} image not found: {explicit}")
            dst_name = f"fig1_stove_{slot}{resolved.suffix.lower()}"
            _remove_stale_slot_images(slot, dst_name)
            copy_image_auto_orient(resolved, fig_dir / dst_name)
            return rf"\includegraphics[width=\linewidth,height=2.8in,keepaspectratio]{{figures/{dst_name}}}", True

        l3_img = find_l3_cover_image(output_dir, slot)
        l2_img = find_l2_cover_image(bundle["dir"])

        if l3_img is not None and l2_img is not None and cover_images_differ(l2_img, l3_img):
            if args.sync_l2_images == "yes":
                do_update = True
            elif args.sync_l2_images == "no":
                do_update = False
            elif sys.stdin.isatty():
                print(f"Cover photo for Stove {slot.upper()} ({bundle['name']}) differs between L2 and L3:")
                print(f"  L2: {l2_img}")
                print(f"  L3: {l3_img}")
                ans = input("Update L3 cover photo from L2 folder? (y/n) [y]: ").strip().lower()
                do_update = ans in ("", "y", "yes")
            else:
                print(
                    f"[INFO] L2 cover photo for Stove {slot.upper()} ({bundle['name']}) differs from L3 copy "
                    f"({l2_img} vs {l3_img}). Re-run with --sync-l2-images yes to update."
                )
                do_update = False

            if do_update:
                dst_name = f"fig1_stove_{slot}{l2_img.suffix.lower()}"
                _remove_stale_slot_images(slot, dst_name)
                copy_image_auto_orient(l2_img, fig_dir / dst_name)
                print(f"Updated L3 cover photo for Stove {slot.upper()} ({bundle['name']}) from {l2_img}")
                return rf"\includegraphics[width=\linewidth,height=2.8in,keepaspectratio]{{figures/{dst_name}}}", True
            return rf"\includegraphics[width=\linewidth,height=2.8in,keepaspectratio]{{figures/{l3_img.name}}}", True

        if l3_img is not None:
            return rf"\includegraphics[width=\linewidth,height=2.8in,keepaspectratio]{{figures/{l3_img.name}}}", True

        if l2_img is not None:
            dst_name = f"fig1_stove_{slot}{l2_img.suffix.lower()}"
            copy_image_auto_orient(l2_img, fig_dir / dst_name)
            return rf"\includegraphics[width=\linewidth,height=2.8in,keepaspectratio]{{figures/{dst_name}}}", True

        stove_tex = escape_latex(bundle["name"])
        return (
            rf"\fbox{{\parbox{{0.9\linewidth}}{{\centering\vspace{{0.9in}}\todo{{Insert photo of {stove_tex} (\texttt{{{flag_name}}})}}\vspace{{0.9in}}}}}}",
            False,
        )

    try:
        fig_block_a, has_img_a = _setup_cover_image(args.stove_image_a, bundle_a, "a", "--stove-image-a")
        fig_block_b, has_img_b = _setup_cover_image(args.stove_image_b, bundle_b, "b", "--stove-image-b")
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    # Load PlotSelection.csv names & per-stove replicate counts n
    plot_sel_path = args.plot_selection or (l3_dir / "PlotSelection.csv")
    custom_names = load_plot_selection_names(plot_sel_path)
    formatted_l3_path = args.formatted_l3 or (l3_dir / "FormattedDataL3.csv")
    n_lookup = load_per_stove_n(
        formatted_l3_path if formatted_l3_path.is_file() else None,
        bundle_a["dir"],
        bundle_b["dir"],
        name_a,
        name_b,
        bundle_a["wb"],
        bundle_b["wb"],
    )

    # Build marker block payloads
    def should_update(marker: str) -> bool:
        return has_marker_block(tex_content, marker)

    exec_comp_tex = build_exec_comparison_table(
        bundle_a["wb"],
        bundle_b["wb"],
        name_a,
        name_b,
        bundle_a["tested_phases"],
        bundle_b["tested_phases"],
    ) if should_update("EXEC_COMPARISON_TABLE") else None

    tier_ranges_tex = None
    if should_update("TIER_RANGES_TABLE"):
        tier_ws = None
        for b in (bundle_a, bundle_b):
            if "Tier Ranges" in b["wb"].sheetnames:
                tier_ws = b["wb"]["Tier Ranges"]
                break
        tier_ranges_tex = parse_tier_ranges_table(tier_ws)

    comp_tables_tex = None
    if should_update("COMPARISON_TABLE"):
        table_files = discover_comparison_tables(l3_dir, args.tables_dir, args.comparison_table)
        rendered_tables: list[str] = []
        for idx, t_path in enumerate(table_files, 1):
            rows = load_table_rows(t_path)
            if rows and _is_custom_cut_table_schema(rows[0]):
                tbl = parse_custom_cut_table_l3(t_path, name_a, name_b, n_lookup, custom_names, table_index=idx)
            else:
                tbl = parse_generic_comparison_table(t_path, table_index=idx)
            if tbl:
                rendered_tables.append(tbl)
        if rendered_tables:
            comp_tables_tex = "\n\n".join(rendered_tables)
        else:
            comp_tables_tex = (
                r"\noindent\todo{No custom comparison table found (e.g., \texttt{CustomCutTable\_L3.csv}). "
                r"Refer to Table~\ref{tab:exec-comparison} in the Executive Summary for ISO combined comparisons.}"
            )

    comp_plots_tex = None
    if should_update("COMPARISON_FIGURES"):
        plot_files = discover_comparison_plots(l3_dir, args.plots_dir)
        comp_plots_tex = build_comparison_figures_tex(
            plot_files,
            fig_dir,
            custom_names,
            name_a,
            name_b,
            plots_per_row=args.plots_per_row,
        )

    skip_empty = not args.include_empty_phases
    app_a_tex = build_stove_power_tables(bundle_a["wb"], name_a, "a", skip_empty_phases=skip_empty) if should_update("APPENDIX_A_TABLES_A") else None
    app_b_tex = build_stove_power_tables(bundle_b["wb"], name_b, "b", skip_empty_phases=skip_empty) if should_update("APPENDIX_A_TABLES_B") else None

    app_fig_a_tex = build_appendix_b_figures(
        bundle_a["replicates"], fig_dir, file_prefix="a_", label_prefix="fig:co-co2-a", stove_label=name_a
    ) if should_update("APPENDIX_B_FIGURES_A") and bundle_a["replicates"] else None
    app_fig_b_tex = build_appendix_b_figures(
        bundle_b["replicates"], fig_dir, file_prefix="b_", label_prefix="fig:co-co2-b", stove_label=name_b
    ) if should_update("APPENDIX_B_FIGURES_B") and bundle_b["replicates"] else None

    t8_a_tex = parse_bkg_carbon_table(
        bundle_a["wb"]["Bkg Em and Carbon Balance"],
        caption=rf"{escape_latex(name_a)} -- Background emissions and carbon balance results for each test.",
        label="tab:bg-carbon-a",
    ) if should_update("TABLE_8_BKG_CARBON_A") and "Bkg Em and Carbon Balance" in bundle_a["wb"].sheetnames else None

    t8_b_tex = parse_bkg_carbon_table(
        bundle_b["wb"]["Bkg Em and Carbon Balance"],
        caption=rf"{escape_latex(name_b)} -- Background emissions and carbon balance results for each test.",
        label="tab:bg-carbon-b",
    ) if should_update("TABLE_8_BKG_CARBON_B") and "Bkg Em and Carbon Balance" in bundle_b["wb"].sheetnames else None

    t9_a_tex = parse_qc_longtable(
        bundle_a["wb"]["Quality Control"],
        caption=rf"{escape_latex(name_a)} -- Quality control metrics for PM\textsubscript{{2.5}}, dilution tunnel, gas sensors, and environmental conditions",
        label="tab:qc-metrics-a",
    ) if should_update("TABLE_9_QC_A") and "Quality Control" in bundle_a["wb"].sheetnames else None

    t9_b_tex = parse_qc_longtable(
        bundle_b["wb"]["Quality Control"],
        caption=rf"{escape_latex(name_b)} -- Quality control metrics for PM\textsubscript{{2.5}}, dilution tunnel, gas sensors, and environmental conditions",
        label="tab:qc-metrics-b",
    ) if should_update("TABLE_9_QC_B") and "Quality Control" in bundle_b["wb"].sheetnames else None

    # Metadata (preserve manual edits on --update-existing)
    metrics_tex = build_comp_metrics_metadata_tex(bundle_a, bundle_b)
    existing_meta = extract_marker_block(tex_content, "METADATA") if is_update else None
    if is_update and existing_meta is not None:
        metadata_tex: str | None = merge_existing_comparison_metadata(
            existing_meta,
            metrics_tex,
            args=args,
            fig_block_a=fig_block_a,
            has_img_a=has_img_a,
            fig_block_b=fig_block_b,
            has_img_b=has_img_b,
        )
    elif is_update:
        metadata_tex = None
    else:
        client = args.client if args.client is not None else "[Client Name]"
        author = args.author or bundle_a["energy_meta"]["tester"]
        if author == "[Author Name]":
            author = bundle_b["energy_meta"]["tester"]
        author_role = args.author_role if args.author_role is not None else "Research and Design Engineer"
        approver = args.approver if args.approver is not None else "Sam Bentson"
        approver_role = args.approver_role if args.approver_role is not None else "Lab Manager"
        report_date = args.date if args.date is not None else dt.date.today().strftime("%m/%d/%Y")
        cap_a = escape_latex(args.stove_caption_a) if args.stove_caption_a else r"\todo{Describe the \StoveNameA{} cookstove, cooking vessel, and configuration.}"
        cap_b = escape_latex(args.stove_caption_b) if args.stove_caption_b else r"\todo{Describe the \StoveNameB{} cookstove, cooking vessel, and configuration.}"
        metadata_tex = "\n".join([
            rf"\newcommand{{\StoveNameA}}{{{escape_latex(name_a)}}}",
            rf"\newcommand{{\StoveNameB}}{{{escape_latex(name_b)}}}",
            rf"\newcommand{{\ClientName}}{{{escape_latex(client)}}}",
            r"\newcommand{\ReportTitle}{Laboratory Testing and Comparison of \StoveNameA{} and \StoveNameB}",
            r"\newcommand{\ReportSubtitleOne}{In compliance with ISO 19867-1:2018}",
            r"\newcommand{\ReportSubtitleTwo}{Including fuel use, emissions, and comparative performance}",
            rf"\newcommand{{\ReportAuthor}}{{{escape_latex(author)}}}",
            rf"\newcommand{{\ReportAuthorRole}}{{{escape_latex(author_role)}}}",
            rf"\newcommand{{\ReportDate}}{{{escape_latex(report_date)}}}",
            rf"\newcommand{{\ReportApprover}}{{{escape_latex(approver)}}}",
            rf"\newcommand{{\ReportApproverRole}}{{{escape_latex(approver_role)}}}",
            "",
            rf"\newcommand{{\StoveCaptionA}}{{{cap_a}}}",
            r"\newcommand{\StoveFigureBlockA}{%",
            rf"  {fig_block_a}%",
            r"}",
            rf"\newcommand{{\StoveCaptionB}}{{{cap_b}}}",
            r"\newcommand{\StoveFigureBlockB}{%",
            rf"  {fig_block_b}%",
            r"}",
            "",
            metrics_tex,
        ])

    block_replacements: tuple[tuple[str, str | None], ...] = (
        ("METADATA", metadata_tex),
        ("EXEC_COMPARISON_TABLE", exec_comp_tex),
        ("TIER_RANGES_TABLE", tier_ranges_tex),
        ("SUMMARY_TABLE_A", bundle_a["summary_tex"] or None),
        ("SUMMARY_TABLE_B", bundle_b["summary_tex"] or None),
        ("COMPARISON_TABLE", comp_tables_tex),
        ("COMPARISON_FIGURES", comp_plots_tex),
        ("APPENDIX_A_TABLES_A", app_a_tex),
        ("APPENDIX_A_TABLES_B", app_b_tex),
        ("APPENDIX_B_FIGURES_A", app_fig_a_tex),
        ("APPENDIX_B_FIGURES_B", app_fig_b_tex),
        ("TABLE_8_BKG_CARBON_A", t8_a_tex),
        ("TABLE_8_BKG_CARBON_B", t8_b_tex),
        ("TABLE_9_QC_A", t9_a_tex),
        ("TABLE_9_QC_B", t9_b_tex),
    )

    updated_markers: list[str] = []
    for marker, replacement in block_replacements:
        if not has_marker_block(tex_content, marker):
            context = "existing report" if is_update else f"template {template_path.name}"
            print(f"[INFO] Skipping omitted section in {context}: {marker}")
        elif replacement is None:
            if marker in ("APPENDIX_B_FIGURES_A", "APPENDIX_B_FIGURES_B"):
                print(f"[INFO] No replicate folders found; keeping existing {marker} block.")
            else:
                print(f"[INFO] Skipping {marker}: required Excel sheet not found.")
        else:
            tex_content = replace_marker_block(tex_content, marker, replacement)
            updated_markers.append(marker)

    if not updated_markers:
        print(f"Error: No recognizable AUTO marker blocks found in {out_tex if is_update else template_path}", file=sys.stderr)
        return 1

    atomic_write_text(out_tex, tex_content)
    action_label = "Updated" if is_update else "Generated"
    print(f"{action_label} LaTeX comparison report: {out_tex}")

    if args.compile:
        return compile_tex_isolated(out_tex, fig_dir, output_dir)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
