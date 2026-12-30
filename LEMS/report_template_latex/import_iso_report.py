#!/usr/bin/env python3
"""Populate the ISO 19867-1:2018 LaTeX report template from ARC LEMS test outputs.

Reads ISOReport.xlsx, DataEntrySheetFilePaths.csv, *_EnergyInputs.csv, and
*_subtractbkg1.png plots from a stove test folder (e.g., Kudya/) and writes a
populated .tex file (and optionally compiles a PDF) directly into the target
output directory (defaulting to the stove test folder itself).
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import openpyxl
try:
    from openpyxl.cell.rich_text import CellRichText
except ImportError:
    CellRichText = None

STATIC_TEMPLATE_FIGURES = (
    "logo_aprovecho.jpg",
    "fig2_iso_phases.png",
    "table6_iso_criteria.png",
    "table7_iso_co_co2_criteria.png",
)

FILL_TO_COLOR = {
    "D3D3D3": "TableHeaderGray",
    "D9D9D9": "TableSubheaderGray",
    "E6E6FA": "TableGroupLavender",
}

DEFAULT_TIER_RANGES = (
    ("Tier 0", "< 10", "> 1030", "> 18.3"),
    ("Tier 1", "≥ 10 and < 20", "> 481 and ≤ 1030", "> 11.5 and ≤ 18.3"),
    ("Tier 2", "≥ 20 and < 30", "> 218 and ≤ 481", "> 7.2 and ≤ 11.5"),
    ("Tier 3", "≥ 30 and < 40", "> 62 and ≤ 218", "> 4.4 and ≤ 7.2"),
    ("Tier 4", "≥ 40 and < 50", "> 5 and ≤ 62", "> 3.0 and ≤ 4.4"),
    ("Tier 5", "≥ 50", "≤ 5", "≤ 3.0"),
)

DEFAULT_TIER_RANGES_HEADERS = (
    "Tier",
    "Thermal Efficiency (%)",
    "PM2.5 per useful energy (mg/MJ)",
    "CO per useful energy (g/MJ)",
)

DEFAULT_TIER_RANGES_NOTE = (
    "Note: Thermal Efficiency tier ranges apply to both with-char and without-char thermal efficiency. "
    "Combined tier ratings use the conservative 90% CI bound (lower bound for Thermal Efficiency; "
    "upper bound for PM2.5 and CO), or the combined mean when the 90% CI is unavailable."
)

NON_PHASE_FUEL_METRICS = frozenset({
    "fuel moisture content (wet basis)",
    "fuel higher heating value",
    "char higher heating value",
    "fuel lower heating value",
    "char lower heating value",
    "fuel effective heating value",
})


def is_power_sheet_empty(ws: openpyxl.worksheet.worksheet.Worksheet) -> bool:
    """Return True if a Low/Medium/High Power sheet has no phase-specific data (ignoring fuel properties)."""
    for r in range(2, ws.max_row + 1):
        metric_name = format_number(ws.cell(r, 1).value).lower()
        if not metric_name or metric_name in NON_PHASE_FUEL_METRICS:
            continue
        for c in range(3, ws.max_column + 1):
            val = format_number(ws.cell(r, c).value)
            if val and val not in ("-", "N/A", "n/a", "nan", "NaN"):
                return False
    return True


def parse_tier_ranges_table(
    ws: openpyxl.worksheet.worksheet.Worksheet | None = None,
    label: str = "tab:tier-ranges",
) -> str:
    """Build the ISO/TR 19867-3:2018 Voluntary Tiers of Performance reference table."""
    if ws is not None:
        headers = [
            format_cell_tex(ws.cell(2, c).value) or format_cell_tex(DEFAULT_TIER_RANGES_HEADERS[c - 1])
            for c in range(1, 5)
        ]
        rows: list[tuple[str, ...]] = []
        for r in range(3, 9):
            vals = tuple(format_cell_tex(ws.cell(r, c).value) for c in range(1, 5))
            if any(vals):
                rows.append(vals)
        if not rows:
            rows = [tuple(format_cell_tex(v) for v in row) for row in DEFAULT_TIER_RANGES]
        note_raw = format_number(ws.cell(10, 1).value) if ws.max_row >= 10 else ""
        note_tex = format_cell_tex(note_raw) if note_raw else format_cell_tex(DEFAULT_TIER_RANGES_NOTE)
    else:
        headers = [format_cell_tex(h) for h in DEFAULT_TIER_RANGES_HEADERS]
        rows = [tuple(format_cell_tex(v) for v in row) for row in DEFAULT_TIER_RANGES]
        note_tex = format_cell_tex(DEFAULT_TIER_RANGES_NOTE)

    lines = [
        r"\begin{table}[H]",
        r"\centering",
        r"\footnotesize",
        r"\caption{ISO/TR 19867-3:2018 Voluntary Tiers of Performance ranges}",
        rf"\label{{{label}}}",
        r"\setlength{\tabcolsep}{6pt}",
        r"\renewcommand{\arraystretch}{1.18}",
        r"\begin{tabular}{|l|c|c|c|}",
        r"\hline",
        r"\rowcolor{TableHeaderGray}",
        " & ".join(rf"\textbf{{{h}}}" for h in headers) + r" \\ \hline",
    ]
    for row in rows:
        cells = [rf"\textbf{{{row[0]}}}"] + list(row[1:])
        lines.append(" & ".join(cells) + r" \\ \hline")
    lines.extend([
        r"\end{tabular}",
        r"\par\vspace{4pt}",
        rf"{{\parbox{{0.95\textwidth}}{{\footnotesize\itshape {note_tex}}}}}",
        r"\end{table}",
    ])
    return "\n".join(lines)


def load_iso_workbook(excel_path: Path) -> openpyxl.Workbook:
    """Load ISOReport.xlsx preserving inline rich-text bolding when supported."""
    try:
        return openpyxl.load_workbook(excel_path, data_only=True, rich_text=True)
    except TypeError:
        return openpyxl.load_workbook(excel_path, data_only=True)


def _conservative_ci_side(metric_name: str) -> str | None:
    """Return 'lower' for Thermal Efficiency, 'upper' for PM2.5/CO, else None."""
    low = metric_name.strip().lower()
    if "thermal efficiency" in low:
        return "lower"
    if "pm2.5" in low or low.startswith("co ") or "co per" in low:
        return "upper"
    return None


def format_ci_cell_tex(
    val: Any,
    metric_name: str,
    *,
    highlight_conservative: bool = False,
) -> str:
    """Format a 90% CI cell, preserving Excel bold runs or falling back to conservative bound."""
    if CellRichText is not None and isinstance(val, CellRichText):
        has_bold = any(bool(getattr(block, "font", None) and block.font.b) for block in val)
        if has_bold:
            parts: list[str] = []
            for block in val:
                text = block.text if hasattr(block, "text") else str(block)
                is_bold = bool(getattr(block, "font", None) and block.font.b)
                if is_bold and text.strip():
                    m = re.match(r"^(\s*)(.*?)(\s*)$", text, re.DOTALL)
                    assert m is not None
                    lead, core, trail = m.groups()
                    if re.fullmatch(r"-?\d+(?:\.\d+)?", core):
                        core_tex = format_fixed_1dp(core)
                    else:
                        core_tex = escape_latex(core)
                    parts.append(f"{lead}\\textbf{{{core_tex}}}{trail}")
                else:
                    parts.append(escape_latex(text))
            return "".join(parts).strip()
        val = str(val)

    s = format_number(val)
    m_ci = re.match(r"^\s*(-?\d+(?:\.\d+)?)\s*[-–—]\s*(-?\d+(?:\.\d+)?)\s*$", s)
    if m_ci:
        low_s = format_fixed_1dp(m_ci.group(1))
        high_s = format_fixed_1dp(m_ci.group(2))
        if highlight_conservative:
            side = _conservative_ci_side(metric_name)
            if side == "lower":
                return rf"\textbf{{{low_s}}} - {high_s}"
            if side == "upper":
                return rf"{low_s} - \textbf{{{high_s}}}"
        return rf"{low_s} - {high_s}"

    return format_cell_tex(val)


def format_number(val: Any) -> str:
    """Format Excel values cleanly without scientific notation or float noise."""
    if val is None:
        return ""
    if isinstance(val, bool):
        return str(val)
    if isinstance(val, int):
        return str(val)
    if isinstance(val, float):
        if abs(val) < 1e-12:
            return "0"
        s = f"{val:.6f}".rstrip("0").rstrip(".")
        return "0" if s == "-0" else s
    return str(val).strip()


def escape_latex(text: str) -> str:
    """Escape LaTeX special characters in plain text."""
    text = text.replace("\xa0", " ")
    out: list[str] = []
    for ch in text:
        if ch == "\\":
            out.append(r"\textbackslash{}")
        elif ch == "{":
            out.append(r"\{")
        elif ch == "}":
            out.append(r"\}")
        elif ch == "$":
            out.append(r"\$")
        elif ch == "&":
            out.append(r"\&")
        elif ch == "#":
            out.append(r"\#")
        elif ch == "%":
            out.append(r"\%")
        elif ch == "_":
            out.append(r"\_")
        elif ch == "~":
            out.append(r"\textasciitilde{}")
        elif ch == "^":
            out.append(r"\textasciicircum{}")
        elif ch == "“":
            out.append("``")
        elif ch == "”":
            out.append("''")
        elif ch == "‘":
            out.append("`")
        elif ch == "’":
            out.append("'")
        elif ch == "–":
            out.append("--")
        elif ch == "—":
            out.append("---")
        elif ch == "µ":
            out.append(r"\textmu{}")
        elif ch == "≤":
            out.append(r"$\le$")
        elif ch == "≥":
            out.append(r"$\ge$")
        else:
            out.append(ch)
    return "".join(out)


def format_cell_tex(val: Any) -> str:
    """Convert an Excel or CSV value into clean LaTeX with scientific subscripts/units."""
    raw = format_number(val)
    if not raw:
        return ""
    tex = escape_latex(raw)
    tex = tex.replace(r"m\textasciicircum{}2/g", r"m\textsuperscript{2}/g")
    tex = tex.replace(r"m\textasciicircum{}3/sec", r"m\textsuperscript{3}/sec")
    tex = tex.replace(r"ug/m3", r"ug/m\textsuperscript{3}")
    tex = tex.replace(r"mg/m3", r"mg/m\textsuperscript{3}")
    tex = re.sub(r"\bPM2\.5\b", r"PM\\textsubscript{2.5}", tex)
    tex = re.sub(r"\bCO2\b", r"CO\\textsubscript{2}", tex)
    tex = re.sub(r"\bH2O\b", r"H\\textsubscript{2}O", tex)
    return tex


WHOLE_HEATING_VALUE_KEYS = frozenset({
    "fuel higher heating value",
    "char higher heating value",
    "fuel lower heating value",
    "char lower heating value",
})


def format_fixed_1dp(val: Any) -> str:
    """Format numeric values rounded to 1 decimal place while preserving trailing '.0'."""
    if val is None or isinstance(val, bool):
        return format_cell_tex(val)
    if isinstance(val, (int, float)):
        num = float(val)
        if not (num != num or num in (float("inf"), float("-inf"))):
            s = f"{round(num, 1):.1f}"
            return "0.0" if s == "-0.0" else s
        return format_cell_tex(val)
    raw = str(val).strip()
    if not raw or " " in raw:
        return format_cell_tex(val)
    try:
        num = float(raw)
        if not (num != num or num in (float("inf"), float("-inf"))):
            s = f"{round(num, 1):.1f}"
            return "0.0" if s == "-0.0" else s
    except ValueError:
        pass
    return format_cell_tex(val)


def get_fill_color(cell: openpyxl.cell.cell.Cell) -> str | None:
    """Map an Excel cell solid fill RGB to a LaTeX xcolor name if recognized."""
    if not cell.fill or not cell.fill.fill_type:
        return None
    rgb = getattr(cell.fill.start_color, "rgb", None)
    if not rgb or len(rgb) < 6:
        return None
    hex6 = rgb[-6:].upper()
    return FILL_TO_COLOR.get(hex6)


def build_merge_map(ws: openpyxl.worksheet.worksheet.Worksheet) -> dict[tuple[int, int], tuple[int, int]]:
    """Map top-left merged cell (r, c) -> (row_span, col_span), and covered cells -> (0, 0)."""
    merges: dict[tuple[int, int], tuple[int, int]] = {}
    for rng in ws.merged_cells.ranges:
        r0, c0, r1, c1 = rng.min_row, rng.min_col, rng.max_row, rng.max_col
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                if r == r0 and c == c0:
                    merges[(r, c)] = (r1 - r0 + 1, c1 - c0 + 1)
                else:
                    merges[(r, c)] = (0, 0)
    return merges


def parse_summary_table(ws: openpyxl.worksheet.worksheet.Worksheet) -> tuple[str, dict[str, str]]:
    """Parse 'ISO Report Table' into LaTeX tabular rows and extract tier ratings."""
    merges = build_merge_map(ws)
    lines: list[str] = [
        r"\rowcolor{TableHeaderGray}",
        r"\multicolumn{2}{|l|}{} & \multicolumn{4}{c|}{\textbf{Test Sequence Phase}} & \\ \cline{3-6}",
        r"\rowcolor{TableHeaderGray}",
        r"\multicolumn{2}{|l|}{\multirow{-2}{*}{\textbf{Metric}}} & \textbf{High} & \textbf{Medium} & \textbf{Low} & \textbf{Combined} & \multirow{-2}{*}{\textbf{Tier Rating}} \\ \hline",
    ]

    tiers = {"eff_no_char": "--", "eff_with_char": "--", "pm": "--", "co": "--"}
    r = 3
    while r <= ws.max_row:
        metric_raw = format_number(ws.cell(r, 1).value)
        if not metric_raw:
            r += 1
            continue

        row_span, _ = merges.get((r, 1), (1, 1))
        if row_span < 1:
            row_span = 1

        metric_tex = format_cell_tex(metric_raw)
        low_name = metric_raw.lower()

        # Single-row Safety / Durability entries (col 3..6 merged)
        if row_span == 1 and merges.get((r, 3), (1, 1))[1] == 4:
            sub_tex = format_cell_tex(ws.cell(r, 2).value)
            tier_tex = format_cell_tex(ws.cell(r, 7).value) or "N/A"
            lines.append(rf"{metric_tex} & {sub_tex} & \multicolumn{{4}}{{c|}}{{}} & {tier_tex} \\ \hline")
            r += 1
            continue

        # Check if Combined + Tier Rating (cols 6 & 7) are merged together
        comb_merged = merges.get((r, 6), (1, 1))[1] == 2
        if comb_merged:
            tier_tex = format_cell_tex(ws.cell(r, 6).value) or "N/A"
            for k in range(row_span):
                cur_r = r + k
                stat_raw = format_number(ws.cell(cur_r, 2).value)
                stat = format_cell_tex(stat_raw)
                fmt_fn = format_fixed_1dp if stat_raw.strip().lower() in ("mean", "sd") else format_cell_tex
                hi = fmt_fn(ws.cell(cur_r, 3).value)
                med = fmt_fn(ws.cell(cur_r, 4).value)
                lo = fmt_fn(ws.cell(cur_r, 5).value)
                m_cell = rf"\multirow{{{row_span}}}{{*}}{{\raggedright\arraybackslash {metric_tex}}}" if k == 0 else ""
                t_cell = (
                    rf"\multicolumn{{2}}{{c|}}{{\multirow{{{row_span}}}{{*}}{{{tier_tex}}}}}"
                    if k == 0
                    else r"\multicolumn{2}{c|}{}"
                )
                lines.append(rf"{m_cell} & {stat} & {hi} & {med} & {lo} & {t_cell} \\")
                lines.append(r"\cline{2-5}" if k < row_span - 1 else r"\hline")
        else:
            tier_tex = format_cell_tex(ws.cell(r, 7).value) or "N/A"
            if "without char" in low_name:
                tiers["eff_no_char"] = tier_tex
            elif "with char" in low_name:
                tiers["eff_with_char"] = tier_tex
            elif "pm2.5" in low_name:
                tiers["pm"] = tier_tex
            elif low_name.startswith("co "):
                tiers["co"] = tier_tex

            for k in range(row_span):
                cur_r = r + k
                stat_raw = format_number(ws.cell(cur_r, 2).value)
                stat = format_cell_tex(stat_raw)
                stat_low = stat_raw.strip().lower()
                if stat_low == "90% ci":
                    hi = format_ci_cell_tex(ws.cell(cur_r, 3).value, metric_raw, highlight_conservative=False)
                    med = format_ci_cell_tex(ws.cell(cur_r, 4).value, metric_raw, highlight_conservative=False)
                    lo = format_ci_cell_tex(ws.cell(cur_r, 5).value, metric_raw, highlight_conservative=False)
                    comb = format_ci_cell_tex(ws.cell(cur_r, 6).value, metric_raw, highlight_conservative=True)
                else:
                    fmt_fn = format_fixed_1dp if stat_low in ("mean", "sd") else format_cell_tex
                    hi = fmt_fn(ws.cell(cur_r, 3).value)
                    med = fmt_fn(ws.cell(cur_r, 4).value)
                    lo = fmt_fn(ws.cell(cur_r, 5).value)
                    comb = fmt_fn(ws.cell(cur_r, 6).value)
                m_cell = rf"\multirow{{{row_span}}}{{*}}{{\raggedright\arraybackslash {metric_tex}}}" if k == 0 else ""
                t_cell = rf"\multirow{{{row_span}}}{{*}}{{{tier_tex}}}" if k == 0 else ""
                lines.append(rf"{m_cell} & {stat} & {hi} & {med} & {lo} & {comb} & {t_cell} \\")
                lines.append(r"\cline{2-6}" if k < row_span - 1 else r"\hline")

        r += row_span

    return "\n".join(lines), tiers


def parse_power_sheet(
    ws: openpyxl.worksheet.worksheet.Worksheet,
    caption: str,
    label: str,
) -> tuple[str, dict[str, str]]:
    """Parse Low/Medium/High Power sheet into a single-page landscape table."""
    ncols = ws.max_column
    extra_cols = ncols - 3  # SD + Test 1..N
    col_spec = r"|>{\raggedright\arraybackslash}p{2.35in}|l|>{\columncolor{TableHeaderGray}}c|" + "|".join(["c"] * extra_cols) + "|"

    lines: list[str] = [
        r"\begin{table}[H]",
        r"\centering",
        r"\scriptsize",
        rf"\caption{{{caption}}}",
        rf"\label{{{label}}}",
        r"\setlength{\tabcolsep}{4pt}",
        r"\renewcommand{\arraystretch}{1.06}",
        rf"\begin{{tabular}}{{{col_spec}}}",
        r"\hline",
        r"\rowcolor{TableHeaderGray}",
    ]

    hdr = [rf"\textbf{{{format_cell_tex(ws.cell(1, c).value)}}}" for c in range(1, ncols + 1)]
    lines.append(" & ".join(hdr) + r" \\ \hline")

    extracted: dict[str, str] = {}
    for r in range(2, ws.max_row + 1):
        metric_key = format_number(ws.cell(r, 1).value).lower()
        val_fmt = format_cell_tex if metric_key in WHOLE_HEATING_VALUE_KEYS else format_fixed_1dp
        vals = [
            format_cell_tex(ws.cell(r, c).value) if c <= 2 else val_fmt(ws.cell(r, c).value)
            for c in range(1, ncols + 1)
        ]
        if not any(vals):
            continue
        lines.append(" & ".join(vals) + r" \\ \hline")

        mean_val = format_cell_tex(ws.cell(r, 3).value)
        if metric_key == "fuel moisture content (wet basis)":
            extracted["fuel_mc"] = mean_val
        elif metric_key == "fuel higher heating value":
            extracted["fuel_hhv"] = mean_val
        elif metric_key == "fuel lower heating value":
            extracted["fuel_lhv"] = mean_val
        elif metric_key == "char lower heating value":
            extracted["char_lhv"] = mean_val
        elif metric_key == "fuel effective heating value":
            extracted["fuel_ehv"] = mean_val

    lines.append(r"\end{tabular}")
    lines.append(r"\end{table}")
    return "\n".join(lines), extracted


def parse_dynamic_grid_rows(
    ws: openpyxl.worksheet.worksheet.Worksheet,
    ncols: int,
) -> list[str]:
    """Render rows with merged colspans and Excel shading into LaTeX table rows."""
    merges = build_merge_map(ws)
    out_rows: list[str] = []

    for r in range(1, ws.max_row + 1):
        # Check if row has any content or shading
        has_any = any(
            ws.cell(r, c).value is not None or get_fill_color(ws.cell(r, c)) is not None
            for c in range(1, ncols + 1)
        )
        if not has_any:
            continue

        row_cells: list[str] = []
        row_fills = [get_fill_color(ws.cell(r, c)) for c in range(1, ncols + 1)]
        uniform_fill = row_fills[0] if row_fills[0] and all(f == row_fills[0] for f in row_fills) else None

        c = 1
        is_banner_row = False
        while c <= ncols:
            _, cspan = merges.get((r, c), (1, 1))
            if cspan == 0:
                c += 1
                continue

            cell = ws.cell(r, c)
            tex = format_cell_tex(cell.value)
            fill = get_fill_color(cell)

            if cspan == ncols:
                is_banner_row = True
                bg = fill or "TableHeaderGray"
                row_cells.append(rf"\multicolumn{{{ncols}}}{{|l|}}{{\textbf{{{tex}}}}}")
                uniform_fill = bg
            elif cspan > 1:
                left_bar = "|" if c == 1 else ""
                if fill:
                    is_banner_row = True
                    row_cells.append(rf"\multicolumn{{{cspan}}}{{{left_bar}l|}}{{\cellcolor{{{fill}}}\textbf{{{tex}}}}}")
                else:
                    row_cells.append(rf"\multicolumn{{{cspan}}}{{{left_bar}l|}}{{{tex}}}")
            else:
                if fill and not uniform_fill:
                    cell_fmt = rf"\textbf{{{tex}}}" if tex else ""
                    row_cells.append(rf"\cellcolor{{{fill}}}{cell_fmt}")
                elif uniform_fill and c == 1 and tex:
                    row_cells.append(rf"\textbf{{{tex}}}")
                else:
                    row_cells.append(tex)
            c += cspan

        prefix = rf"\rowcolor{{{uniform_fill}}}" + "\n" if (uniform_fill and (is_banner_row or cspan == ncols or len(row_cells) == 1)) else ""
        # Use \rowcolor whenever all cells share the same non-null fill
        if uniform_fill:
            prefix = rf"\rowcolor{{{uniform_fill}}}" + "\n"
            # Avoid redundant \cellcolor when \rowcolor already applies
            cleaned = [re.sub(rf"\\cellcolor\{{{uniform_fill}\}}", "", rc) for rc in row_cells]
            out_rows.append(prefix + " & ".join(cleaned) + r" \\ \hline")
        else:
            out_rows.append(" & ".join(row_cells) + r" \\ \hline")

    return out_rows


def parse_bkg_carbon_table(
    ws: openpyxl.worksheet.worksheet.Worksheet,
    caption: str = "Background emissions and carbon balance results for each test.",
    label: str = "tab:bg-carbon",
) -> str:
    """Parse 'Bkg Em and Carbon Balance' sheet into Table 8 LaTeX block."""
    ncols = ws.max_column
    extra_cols = ncols - 2
    col_spec = r"|>{\raggedright\arraybackslash}p{2.3in}|l|" + "|".join(["c"] * extra_cols) + "|"
    lines = [
        r"\begin{table}[H]",
        r"\centering",
        r"\footnotesize",
        rf"\caption{{{caption}}}",
        rf"\label{{{label}}}",
        r"\setlength{\tabcolsep}{5pt}",
        r"\renewcommand{\arraystretch}{1.18}",
        rf"\begin{{tabular}}{{{col_spec}}}",
        r"\hline",
    ]
    lines.extend(parse_dynamic_grid_rows(ws, ncols))
    lines.extend([r"\end{tabular}", r"\end{table}"])
    return "\n".join(lines)


def parse_qc_longtable(
    ws: openpyxl.worksheet.worksheet.Worksheet,
    caption: str = r"Quality control metrics for the PM\textsubscript{2.5} gravimetric system, the dilution tunnel, the CO and CO\textsubscript{2} gas sensors, and environmental conditions",
    label: str = "tab:qc-metrics",
) -> str:
    """Parse 'Quality Control' sheet into landscape longtable (Table 9)."""
    ncols = ws.max_column
    extra_cols = ncols - 2
    col_spec = r"|>{\raggedright\arraybackslash}p{2.45in}|l|" + "|".join(["c"] * extra_cols) + "|"
    lines = [
        r"{\scriptsize",
        r"\setlength{\tabcolsep}{4pt}",
        r"\renewcommand{\arraystretch}{1.15}",
        rf"\begin{{longtable}}{{{col_spec}}}",
        rf"\caption{{{caption}}} \label{{{label}}} \\",
        r"\hline",
        r"\endfirsthead",
        rf"\multicolumn{{{ncols}}}{{r}}{{\footnotesize\itshape (Table \ref{{{label}}} continued from previous page)}} \\ \hline",
        r"\endhead",
        rf"\hline \multicolumn{{{ncols}}}{{r}}{{\footnotesize\itshape (Continued on next page)}} \\",
        r"\endfoot",
        r"\endlastfoot",
    ]
    lines.extend(parse_dynamic_grid_rows(ws, ncols))
    lines.extend([r"\end{longtable}", r"}"])
    return "\n".join(lines)


def discover_replicates(test_dir: Path) -> list[Path]:
    """Return ordered list of replicate directories matching ISOReport Test 1..N."""
    paths_csv = test_dir / "DataEntrySheetFilePaths.csv"
    replicates: list[Path] = []
    if paths_csv.exists():
        with paths_csv.open("r", newline="", encoding="utf-8-sig") as f:
            for row in csv.reader(f):
                if not row:
                    continue
                line = row[0].strip().strip('"')
                if not line:
                    continue
                p = Path(line)
                if p.exists():
                    replicates.append(p.parent)
                else:
                    # Fallback if folder was moved: resolve <test_dir>/<parent_name>/<filename>
                    candidate = test_dir / p.parent.name / p.name
                    if candidate.exists():
                        replicates.append(candidate.parent)
                    elif (test_dir / p.parent.name).is_dir():
                        replicates.append(test_dir / p.parent.name)
                    else:
                        print(f"[WARNING] Listed replicate path not found: {line}", file=sys.stderr)
    if not replicates:
        for child in sorted(test_dir.iterdir()):
            if child.is_dir() and list(child.glob("*_EnergyInputs.csv")):
                replicates.append(child)
    return replicates


def parse_energy_inputs(replicates: list[Path]) -> dict[str, Any]:
    """Extract environmental conditions, fuel info, tester, and date range from EnergyInputs CSVs."""
    temps: list[float] = []
    rhs: list[float] = []
    pressures: list[float] = []
    fuel_types: list[str] = []
    fuel_dims: list[str] = []
    fuel_mcs: list[str] = []
    testers: list[str] = []
    dates: list[str] = []
    stoves: list[str] = []

    for rep in replicates:
        csv_files = sorted(rep.glob("*_EnergyInputs.csv"))
        if not csv_files:
            continue
        kv: dict[str, str] = {}
        with csv_files[0].open(newline="", encoding="utf-8-sig") as f:
            for row in csv.reader(f):
                if len(row) >= 3:
                    kv[row[0].strip()] = row[2].strip()

        for key, bucket in (
            ("initial_air_temp", temps),
            ("final_air_temp", temps),
            ("initial_RH", rhs),
            ("final_RH", rhs),
            ("initial_pressure", pressures),
            ("final_pressure", pressures),
        ):
            v = kv.get(key, "")
            if v:
                try:
                    bucket.append(float(v))
                except ValueError:
                    pass

        for key, bucket in (
            ("fuel_type_1", fuel_types),
            ("fuel_dimensions_1", fuel_dims),
            ("fuel_mc_1", fuel_mcs),
            ("name_of_tester", testers),
            ("date", dates),
            ("stove_type/model", stoves),
        ):
            v = kv.get(key, "")
            if v:
                bucket.append(v)

    def fmt_range(vals: list[float], default_min: str, default_max: str) -> tuple[str, str]:
        if not vals:
            return default_min, default_max
        return format_number(min(vals)), format_number(max(vals))

    t_min, t_max = fmt_range(temps, "[T\\_min]", "[T\\_max]")
    rh_min, rh_max = fmt_range(rhs, "[RH\\_min]", "[RH\\_max]")
    p_min, p_max = fmt_range(pressures, "[P\\_min]", "[P\\_max]")

    unique_dates = list(dict.fromkeys(dates))
    date_range = unique_dates[0] if len(unique_dates) == 1 else (
        f"{unique_dates[0]} to {unique_dates[-1]}" if unique_dates else "[Test Date(s)]"
    )

    # Normalize fuel species abbreviation if 'df'
    fuel_raw = fuel_types[0] if fuel_types else "[Fuel Species]"
    if fuel_raw.lower() == "df":
        fuel_raw = "Douglas fir"

    return {
        "temp_min": t_min,
        "temp_max": t_max,
        "rh_min": rh_min,
        "rh_max": rh_max,
        "press_min": p_min,
        "press_max": p_max,
        "fuel_species": format_cell_tex(fuel_raw),
        "fuel_dims": format_cell_tex(fuel_dims[0]) if fuel_dims else "[Fuel Dimensions]",
        "fuel_mc": format_cell_tex(fuel_mcs[0]) if fuel_mcs else "[MC]",
        "tester": testers[0].title() if testers else "[Author Name]",
        "date_range": format_cell_tex(date_range),
        "stove": stoves[0].title() if stoves else "",
    }


def build_appendix_b_figures(
    replicates: list[Path],
    fig_dir: Path,
    file_prefix: str = "",
    label_prefix: str = "fig:co-co2",
    stove_label: str = "",
) -> str:
    """Copy *_subtractbkg1.png plots and emit Appendix B figure environments."""
    blocks: list[str] = []
    prefix_text = f"{escape_latex(stove_label)} -- " if stove_label else ""
    for idx, rep in enumerate(replicates, 1):
        folder = rep.name
        plots = sorted(rep.glob("*subtractbkg1.png"))
        caption = (
            rf"{prefix_text}Time resolved CO and CO\textsubscript{{2}} concentrations in the dilution tunnel "
            rf"for test replicate {idx} ({escape_latex(folder)})"
        )
        label = f"{label_prefix}-{idx}"

        if plots:
            dst_name = f"{file_prefix}fig_rep{idx}_{folder}_subtractbkg1.png"
            shutil.copy2(plots[0], fig_dir / dst_name)
            blocks.append(
                "\n".join([
                    r"\begin{figure}[H]",
                    r"  \centering",
                    rf"  \includegraphics[width=0.95\textwidth,height=4.0in,keepaspectratio]{{figures/{dst_name}}}",
                    rf"  \caption{{{caption}}}",
                    rf"  \label{{{label}}}",
                    r"\end{figure}",
                ])
            )
        else:
            print(
                f"[WARNING] Missing real-time CO/CO2 plot for {prefix_text}Test {idx} ({folder}): "
                f"no *subtractbkg1.png found in {rep}",
                file=sys.stderr,
            )
            blocks.append(
                "\n".join([
                    r"\begin{figure}[H]",
                    r"  \centering",
                    rf"  \fbox{{\parbox{{0.85\textwidth}}{{\centering\vspace{{1.0in}}\textcolor{{red!75!black}}{{\textbf{{Missing plot:}} \texttt{{{escape_latex(folder)}\_subtractbkg1.png}} not found in \texttt{{{escape_latex(folder)}/}}}}\vspace{{1.0in}}}}}}",
                    rf"  \caption{{{caption}}}",
                    rf"  \label{{{label}}}",
                    r"\end{figure}",
                ])
            )
    return "\n\n".join(blocks)


def find_stove_image_in_dir(fig_dir: Path) -> Path | None:
    """Return fig1_stove.{jpeg,jpg,png} (case-insensitive) inside fig_dir if present."""
    if not fig_dir.is_dir():
        return None
    exts = (".jpeg", ".jpg", ".png")
    candidates: dict[str, Path] = {}
    for entry in fig_dir.iterdir():
        if entry.is_file() and entry.stem.lower() == "fig1_stove" and entry.suffix.lower() in exts:
            candidates.setdefault(entry.suffix.lower(), entry)
    for ext in exts:
        if ext in candidates:
            return candidates[ext]
    return None


def copy_image_auto_orient(src: Path, dst: Path) -> None:
    """Copy an image, transposing JPEG EXIF orientation into pixels when Pillow is available."""
    if src.suffix.lower() in (".jpg", ".jpeg"):
        try:
            from PIL import Image, ImageOps
            transposed = None
            with Image.open(src) as im:
                if im.getexif().get(274, 1) != 1:
                    transposed = ImageOps.exif_transpose(im).copy()
            if transposed is not None:
                transposed.save(dst, quality=95)
                return
        except ImportError:
            pass
    if src.resolve() != dst.resolve():
        shutil.copy2(src, dst)


AUTO_METRIC_MACROS = (
    "TierEffNoChar",
    "TierEffWithChar",
    "TierPM",
    "TierCO",
    "NumReplicates",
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

METRICS_SECTION_COMMENT = "% Auto-populated summary & environmental metrics"


def find_existing_report_tex(output_dir: Path, expected_name: str) -> Path | None:
    """Locate an existing marker-bearing full report .tex file in output_dir."""
    if not output_dir.is_dir():
        return None
    expected = output_dir / f"{expected_name}.tex"
    if expected.is_file() and "exec_summary" not in expected.name.lower():
        txt = expected.read_text(encoding="utf-8", errors="replace")
        if "% === BEGIN AUTO:" in txt and "% === EXEC_SUMMARY_DOCUMENT ===" not in txt:
            return expected
    candidates = []
    for p in output_dir.glob("*.tex"):
        if not p.is_file() or "exec_summary" in p.name.lower():
            continue
        txt = p.read_text(encoding="utf-8", errors="replace")
        if "% === BEGIN AUTO:" in txt and "% === EXEC_SUMMARY_DOCUMENT ===" not in txt:
            candidates.append(p)
    if candidates:
        return max(candidates, key=lambda p: p.stat().st_mtime)
    return None


def extract_marker_block(text: str, marker: str) -> str | None:
    """Return content between '% === BEGIN AUTO: <marker> ===' and '% === END AUTO: <marker> ==='."""
    begin_tag = f"% === BEGIN AUTO: {marker} ==="
    end_tag = f"% === END AUTO: {marker} ==="
    pattern = re.compile(
        re.escape(begin_tag) + r"\r?\n(.*?)\r?\n" + re.escape(end_tag),
        flags=re.DOTALL,
    )
    match = pattern.search(text)
    return match.group(1) if match else None


def build_metrics_metadata_tex(
    tiers: dict[str, str],
    num_replicates: str,
    energy_meta: dict[str, Any],
    fuel_meta: dict[str, str],
) -> str:
    """Build the auto-populated summary & environmental metrics macro section."""
    return "\n".join([
        METRICS_SECTION_COMMENT,
        rf"\newcommand{{\TierEffNoChar}}{{{tiers['eff_no_char']}}}",
        rf"\newcommand{{\TierEffWithChar}}{{{tiers['eff_with_char']}}}",
        rf"\newcommand{{\TierPM}}{{{tiers['pm']}}}",
        rf"\newcommand{{\TierCO}}{{{tiers['co']}}}",
        rf"\newcommand{{\NumReplicates}}{{{num_replicates}}}",
        rf"\newcommand{{\TestDateRange}}{{{energy_meta['date_range']}}}",
        rf"\newcommand{{\LabTempMin}}{{{energy_meta['temp_min']}}}",
        rf"\newcommand{{\LabTempMax}}{{{energy_meta['temp_max']}}}",
        rf"\newcommand{{\LabRHMin}}{{{energy_meta['rh_min']}}}",
        rf"\newcommand{{\LabRHMax}}{{{energy_meta['rh_max']}}}",
        rf"\newcommand{{\LabPressMin}}{{{energy_meta['press_min']}}}",
        rf"\newcommand{{\LabPressMax}}{{{energy_meta['press_max']}}}",
        rf"\newcommand{{\FuelSpecies}}{{{energy_meta['fuel_species']}}}",
        rf"\newcommand{{\FuelDimensions}}{{{energy_meta['fuel_dims']}}}",
        rf"\newcommand{{\FuelMC}}{{{fuel_meta.get('fuel_mc', energy_meta['fuel_mc'])}}}",
        rf"\newcommand{{\FuelHHV}}{{{fuel_meta.get('fuel_hhv', '[HHV]')}}}",
        rf"\newcommand{{\FuelLHV}}{{{fuel_meta.get('fuel_lhv', '[LHV]')}}}",
        rf"\newcommand{{\CharLHV}}{{{fuel_meta.get('char_lhv', '[Char LHV]')}}}",
        rf"\newcommand{{\FuelEHV}}{{{fuel_meta.get('fuel_ehv', '[EHV]')}}}",
    ])


def replace_single_line_macro(header_text: str, macro: str, new_val_tex: str) -> str:
    """Replace an existing (optionally commented) single-line \\newcommand{\\<macro>}{...}."""
    new_line = rf"\newcommand{{\{macro}}}{{{new_val_tex}}}"
    pattern = re.compile(
        rf"^\s*%?\s*\\newcommand\{{\\{re.escape(macro)}\}}\{{.*\}}[ \t]*$",
        flags=re.MULTILINE,
    )
    if pattern.search(header_text):
        return pattern.sub(lambda _m: new_line, header_text, count=1)
    return f"{header_text.rstrip()}\n{new_line}"


_STOVE_FIGURE_BLOCK_RE = re.compile(
    r"\\newcommand\{\\StoveFigureBlock\}\{%\r?\n.*?\r?\n\}|\\newcommand\{\\StoveFigureBlock\}\{[^\n]*\}",
    flags=re.DOTALL,
)


def replace_stove_figure_block(header_text: str, stove_figure_block: str) -> str:
    """Replace \\newcommand{\\StoveFigureBlock}{...} with a clean multi-line block."""
    new_block = "\n".join([
        r"\newcommand{\StoveFigureBlock}{%",
        rf"  {stove_figure_block}%",
        r"}",
    ])
    if _STOVE_FIGURE_BLOCK_RE.search(header_text):
        return _STOVE_FIGURE_BLOCK_RE.sub(lambda _m: new_block, header_text, count=1)
    return f"{header_text.rstrip()}\n{new_block}"


def merge_existing_metadata(
    existing_block: str,
    metrics_tex: str,
    *,
    args: argparse.Namespace,
    stove_figure_block: str,
    has_resolved_stove_image: bool,
) -> str:
    """Preserve manual header edits in AUTO: METADATA while refreshing auto-populated metrics."""
    if METRICS_SECTION_COMMENT in existing_block:
        header_text = existing_block.split(METRICS_SECTION_COMMENT, 1)[0].rstrip()
    else:
        metric_line_re = re.compile(
            r"^\s*%?\s*\\newcommand\{\\(?:" + "|".join(AUTO_METRIC_MACROS) + r")\}\{"
        )
        kept = [line for line in existing_block.splitlines() if not metric_line_re.match(line)]
        header_text = "\n".join(kept).rstrip()

    for attr, macro in (
        ("stove_name", "StoveName"),
        ("client", "ClientName"),
        ("author", "ReportAuthor"),
        ("author_role", "ReportAuthorRole"),
        ("date", "ReportDate"),
        ("approver", "ReportApprover"),
        ("approver_role", "ReportApproverRole"),
        ("stove_caption", "StoveCaption"),
    ):
        val = getattr(args, attr)
        if val is not None:
            header_text = replace_single_line_macro(header_text, macro, escape_latex(val))

    if args.stove_image is not None:
        header_text = replace_stove_figure_block(header_text, stove_figure_block)
    elif has_resolved_stove_image:
        match = _STOVE_FIGURE_BLOCK_RE.search(header_text)
        existing_fig_block = match.group(0) if match else ""
        if r"\todo{" in existing_fig_block or stove_figure_block not in existing_fig_block:
            header_text = replace_stove_figure_block(header_text, stove_figure_block)

    return f"{header_text}\n\n{metrics_tex}"


def has_marker_block(text: str, marker: str) -> bool:
    """Return True if text contains a complete '% === BEGIN AUTO: <marker> ===' block."""
    begin_tag = f"% === BEGIN AUTO: {marker} ==="
    end_tag = f"% === END AUTO: {marker} ==="
    pattern = re.compile(
        re.escape(begin_tag) + r".*?" + re.escape(end_tag),
        flags=re.DOTALL,
    )
    return pattern.search(text) is not None


def extract_macro_values(block: str) -> dict[str, str]:
    """Parse single-line \\newcommand{\\<Name>}{<Value>} entries from a metadata block."""
    values: dict[str, str] = {}
    pattern = re.compile(r"^\s*\\newcommand\{\\([A-Za-z]+)\}\{(.*)\}[ \t]*$", flags=re.MULTILINE)
    for match in pattern.finditer(block):
        values[match.group(1)] = match.group(2)
    return values


def _is_placeholder_value(val: str) -> bool:
    s = val.strip()
    return not s or (s.startswith("[") and s.endswith("]"))


def replace_marker_block(text: str, marker: str, replacement: str) -> str:
    """Replace content between '% === BEGIN AUTO: <marker> ===' and '% === END AUTO: <marker> ==='."""
    begin_tag = f"% === BEGIN AUTO: {marker} ==="
    end_tag = f"% === END AUTO: {marker} ==="
    pattern = re.compile(
        re.escape(begin_tag) + r".*?" + re.escape(end_tag),
        flags=re.DOTALL,
    )
    if not pattern.search(text):
        raise ValueError(f"Template is missing marker block: {begin_tag} ... {end_tag}")
    new_block = f"{begin_tag}\n{replacement}\n{end_tag}"
    return pattern.sub(lambda _m: new_block, text, count=1)


def atomic_write_text(dst: Path, content: str) -> None:
    """Write UTF-8 text atomically via a temp file in dst.parent."""
    tmp_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=dst.parent,
            prefix=f".{dst.name}.",
            suffix=".tmp",
            delete=False,
        ) as f:
            tmp_name = f.name
            f.write(content)
        os.replace(tmp_name, dst)
        tmp_name = None
    finally:
        if tmp_name is not None:
            Path(tmp_name).unlink(missing_ok=True)


def atomic_copy_file(src: Path, dst: Path) -> None:
    """Copy a file atomically via a temp file in dst.parent."""
    tmp_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=dst.parent,
            prefix=f".{dst.name}.",
            suffix=".tmp",
            delete=False,
        ) as f:
            tmp_name = f.name
        shutil.copy2(src, tmp_name)
        os.replace(tmp_name, dst)
        tmp_name = None
    finally:
        if tmp_name is not None:
            Path(tmp_name).unlink(missing_ok=True)


def compile_tex_isolated(out_tex: Path, fig_dir: Path, output_dir: Path) -> int:
    """Compile out_tex with 3 pdflatex passes in an isolated temp directory and atomically copy PDF."""
    output_name = out_tex.stem
    with tempfile.TemporaryDirectory(prefix="lems_latex_build_") as tmp_build:
        build_dir = Path(tmp_build)
        shutil.copy2(out_tex, build_dir / out_tex.name)
        if fig_dir.is_dir():
            shutil.copytree(fig_dir, build_dir / "figures")
        for pass_num in range(1, 4):
            proc = subprocess.run(
                ["pdflatex", "-interaction=nonstopmode", out_tex.name],
                cwd=build_dir,
                capture_output=True,
                text=True,
            )
            if proc.returncode != 0:
                print(f"pdflatex pass {pass_num} failed:\n{proc.stdout[-2500:]}", file=sys.stderr)
                return proc.returncode
        log_file = build_dir / f"{output_name}.log"
        if log_file.exists():
            warnings = [
                line for line in log_file.read_text(errors="replace").splitlines()
                if any(k in line for k in ("Overfull", "Warning", "Error", "!"))
            ]
            if warnings:
                print("LaTeX warnings/notices:")
                for w in warnings[:20]:
                    print(" ", w)
            else:
                print("pdflatex build clean: 0 warnings, 0 errors.")
        built_pdf = build_dir / f"{output_name}.pdf"
        atomic_copy_file(built_pdf, output_dir / f"{output_name}.pdf")
    print(f"Generated PDF report: {output_dir / f'{output_name}.pdf'}")
    return 0


def main() -> int:
    script_dir = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(
        description="Import ISOReport.xlsx and LEMS plots into the ISO 19867-1 LaTeX template."
    )
    parser.add_argument("test_dir", type=Path, help="Path to the stove test directory (e.g., Kudya)")
    parser.add_argument("--template", type=Path, default=script_dir / "report_template.tex", help="Path to report_template.tex")
    parser.add_argument("--excel", type=Path, default=None, help="Path to ISOReport.xlsx (default: <test_dir>/ISOReport.xlsx)")
    parser.add_argument("--output-dir", type=Path, default=None, help="Output directory (default: <test_dir>)")
    parser.add_argument("--output-name", default=None, help="Output base filename without .tex (default: <stove_name>_report)")
    parser.add_argument("--stove-name", default=None, help="Stove name for title and prose")
    parser.add_argument("--client", default=None, help="Client organization name")
    parser.add_argument("--author", default=None, help="Report author name")
    parser.add_argument("--author-role", default=None, help="Report author title")
    parser.add_argument("--approver", default=None, help="Approver name")
    parser.add_argument("--approver-role", default=None, help="Approver title")
    parser.add_argument("--date", default=None, help="Report date (MM/DD/YYYY)")
    parser.add_argument("--stove-image", type=Path, default=None, help="Optional cover photo of the stove")
    parser.add_argument("--stove-caption", default=None, help="Optional Figure 1 caption")
    parser.add_argument(
        "--update-existing",
        action="store_true",
        help="Update an existing .tex report in output_dir in place, preserving manual edits outside data blocks and manual header metadata.",
    )
    parser.add_argument("--compile", action="store_true", help="Compile generated .tex with pdflatex (3 passes)")
    args = parser.parse_args()

    test_dir = args.test_dir.resolve()
    excel_path = (args.excel or (test_dir / "ISOReport.xlsx")).resolve()
    output_dir = (args.output_dir or test_dir).resolve()
    template_path = args.template.resolve()

    if not excel_path.exists():
        print(f"Error: Excel file not found: {excel_path}", file=sys.stderr)
        return 1
    if not template_path.exists():
        print(f"Error: Template file not found: {template_path}", file=sys.stderr)
        return 1

    wb = load_iso_workbook(excel_path)
    replicates = discover_replicates(test_dir)
    energy_meta = parse_energy_inputs(replicates)

    # Resolve stove name cleanly
    qc_stove = format_number(wb["Quality Control"].cell(2, 3).value) if "Quality Control" in wb.sheetnames else ""
    stove_name = args.stove_name or (qc_stove.title() if qc_stove else "") or energy_meta["stove"] or test_dir.name
    author = args.author or energy_meta["tester"]
    output_name = args.output_name or f"{re.sub(r'[^A-Za-z0-9_-]+', '_', stove_name)}_report"

    # Determine whether we are updating an existing report or creating a new one
    existing_tex = find_existing_report_tex(output_dir, output_name) if args.update_existing else None
    is_update = existing_tex is not None
    if is_update:
        assert existing_tex is not None
        out_tex = existing_tex
        output_name = existing_tex.stem
        tex_content = existing_tex.read_text(encoding="utf-8")
        print(f"Updating existing LaTeX report: {out_tex}")
    else:
        if args.update_existing:
            print(f"No existing report .tex found in {output_dir}; creating new report from template.")
        out_tex = output_dir / f"{output_name}.tex"
        tex_content = template_path.read_text(encoding="utf-8")

    def should_update(marker: str) -> bool:
        return has_marker_block(tex_content, marker)

    # Prepare figures directory inside output_dir
    fig_dir = output_dir / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    template_fig_dir = template_path.parent / "figures"
    for static_name in STATIC_TEMPLATE_FIGURES:
        src = template_fig_dir / static_name
        if src.exists():
            shutil.copy2(src, fig_dir / static_name)

    # Cover stove image: explicit --stove-image > output_dir/figures/fig1_stove.* > template figures/fig1_stove.*
    has_resolved_stove_image = False
    if args.stove_image:
        stove_img_src = args.stove_image.resolve()
        if not stove_img_src.exists():
            print(f"Error: Stove image not found: {stove_img_src}", file=sys.stderr)
            return 1
        cover_dst_name = f"fig1_stove{stove_img_src.suffix.lower()}"
        copy_image_auto_orient(stove_img_src, fig_dir / cover_dst_name)
        stove_figure_block = rf"\includegraphics[width=4.0in,height=3.9in,keepaspectratio]{{figures/{cover_dst_name}}}"
        has_resolved_stove_image = True
    else:
        out_stove_img = find_stove_image_in_dir(fig_dir)
        tmpl_stove_img = find_stove_image_in_dir(template_fig_dir)
        if out_stove_img is not None:
            copy_image_auto_orient(out_stove_img, out_stove_img)
            stove_figure_block = rf"\includegraphics[width=4.0in,height=3.9in,keepaspectratio]{{figures/{out_stove_img.name}}}"
            has_resolved_stove_image = True
        elif tmpl_stove_img is not None:
            cover_dst_name = f"fig1_stove{tmpl_stove_img.suffix.lower()}"
            copy_image_auto_orient(tmpl_stove_img, fig_dir / cover_dst_name)
            stove_figure_block = rf"\includegraphics[width=4.0in,height=3.9in,keepaspectratio]{{figures/{cover_dst_name}}}"
            has_resolved_stove_image = True
        else:
            stove_figure_block = (
                r"\fbox{\parbox{4.2in}{\centering\vspace{1.2in}"
                r"\todo{Insert photo of \StoveName{} (\texttt{--stove-image})}"
                r"\vspace{1.2in}}}"
            )

    stove_caption = (
        escape_latex(args.stove_caption)
        if args.stove_caption
        else r"\todo{Describe the \StoveName{} cookstove, cooking vessel, and configuration.}"
    )

    # Parse only the Excel sheets/plots needed for present marker blocks
    tiers = {"eff_no_char": "--", "eff_with_char": "--", "pm": "--", "co": "--"}
    summary_tex: str | None = None
    if (should_update("SUMMARY_TABLE") or should_update("METADATA")) and "ISO Report Table" in wb.sheetnames:
        summary_tex, tiers = parse_summary_table(wb["ISO Report Table"])

    fuel_meta: dict[str, str] = {}
    appendix_a_tex: str | None = None
    if should_update("APPENDIX_A_TABLES") or should_update("METADATA"):
        power_parts: list[str] = []
        if "Low Power" in wb.sheetnames:
            low_tex, _ = parse_power_sheet(wb["Low Power"], "Low-power test replicate results for performance and emissions", "tab:low-power")
            power_parts.append(low_tex)
        if "Medium Power" in wb.sheetnames:
            med_tex, _ = parse_power_sheet(wb["Medium Power"], "Medium-power test replicate results for performance and emissions", "tab:med-power")
            power_parts.append(med_tex)
        if "High Power" in wb.sheetnames:
            high_tex, fuel_meta = parse_power_sheet(wb["High Power"], "High-power test replicate results for performance and emissions", "tab:high-power")
            power_parts.append(high_tex)
        if should_update("APPENDIX_A_TABLES") and power_parts:
            appendix_a_tex = "\n\n\\clearpage\n".join(power_parts)

    appendix_b_tex: str | None = None
    if should_update("APPENDIX_B_FIGURES") and (replicates or not is_update):
        appendix_b_tex = build_appendix_b_figures(replicates, fig_dir)

    table8_tex: str | None = None
    if should_update("TABLE_8_BKG_CARBON") and "Bkg Em and Carbon Balance" in wb.sheetnames:
        table8_tex = parse_bkg_carbon_table(wb["Bkg Em and Carbon Balance"])

    table9_tex: str | None = None
    if should_update("TABLE_9_QC") and "Quality Control" in wb.sheetnames:
        table9_tex = parse_qc_longtable(wb["Quality Control"])

    num_replicates = str(len(replicates) if replicates else 5)
    effective_energy_meta = dict(energy_meta)
    existing_meta = extract_marker_block(tex_content, "METADATA") if is_update else None
    if is_update and not replicates and existing_meta is not None:
        existing_macros = extract_macro_values(existing_meta)
        if "NumReplicates" in existing_macros and not _is_placeholder_value(existing_macros["NumReplicates"]):
            num_replicates = existing_macros["NumReplicates"]
        for macro_name, meta_key in (
            ("TestDateRange", "date_range"),
            ("LabTempMin", "temp_min"),
            ("LabTempMax", "temp_max"),
            ("LabRHMin", "rh_min"),
            ("LabRHMax", "rh_max"),
            ("LabPressMin", "press_min"),
            ("LabPressMax", "press_max"),
            ("FuelSpecies", "fuel_species"),
            ("FuelDimensions", "fuel_dims"),
            ("FuelMC", "fuel_mc"),
        ):
            prev_val = existing_macros.get(macro_name, "")
            if not _is_placeholder_value(prev_val):
                effective_energy_meta[meta_key] = prev_val

    metrics_tex = build_metrics_metadata_tex(tiers, num_replicates, effective_energy_meta, fuel_meta)

    if is_update:
        if existing_meta is not None:
            metadata_tex: str | None = merge_existing_metadata(
                existing_meta,
                metrics_tex,
                args=args,
                stove_figure_block=stove_figure_block,
                has_resolved_stove_image=has_resolved_stove_image,
            )
        else:
            metadata_tex = None
    else:
        client = args.client if args.client is not None else "[Client Name]"
        author_role = args.author_role if args.author_role is not None else "Research and Design Engineer"
        approver = args.approver if args.approver is not None else "Sam Bentson"
        approver_role = args.approver_role if args.approver_role is not None else "Lab Manager"
        report_date = args.date if args.date is not None else dt.date.today().strftime("%m/%d/%Y")
        metadata_tex = "\n".join([
            rf"\newcommand{{\StoveName}}{{{escape_latex(stove_name)}}}",
            rf"\newcommand{{\ClientName}}{{{escape_latex(client)}}}",
            r"\newcommand{\ReportTitle}{Laboratory Testing of the \StoveName}",
            r"\newcommand{\ReportSubtitleOne}{In compliance with ISO 19867-1:2018}",
            r"\newcommand{\ReportSubtitleTwo}{Including fuel use and emissions}",
            rf"\newcommand{{\ReportAuthor}}{{{escape_latex(author)}}}",
            rf"\newcommand{{\ReportAuthorRole}}{{{escape_latex(author_role)}}}",
            rf"\newcommand{{\ReportDate}}{{{escape_latex(report_date)}}}",
            rf"\newcommand{{\ReportApprover}}{{{escape_latex(approver)}}}",
            rf"\newcommand{{\ReportApproverRole}}{{{escape_latex(approver_role)}}}",
            "",
            rf"\newcommand{{\StoveCaption}}{{{stove_caption}}}",
            r"\newcommand{\StoveFigureBlock}{%",
            rf"  {stove_figure_block}%",
            r"}",
            "",
            metrics_tex,
        ])

    tier_ranges_tex: str | None = None
    if should_update("TIER_RANGES_TABLE"):
        tier_ws = wb["Tier Ranges"] if "Tier Ranges" in wb.sheetnames else None
        tier_ranges_tex = parse_tier_ranges_table(tier_ws)

    block_replacements: tuple[tuple[str, str | None], ...] = (
        ("METADATA", metadata_tex),
        ("TIER_RANGES_TABLE", tier_ranges_tex),
        ("SUMMARY_TABLE", summary_tex),
        ("APPENDIX_A_TABLES", appendix_a_tex),
        ("APPENDIX_B_FIGURES", appendix_b_tex),
        ("TABLE_8_BKG_CARBON", table8_tex),
        ("TABLE_9_QC", table9_tex),
    )

    updated_markers: list[str] = []
    for marker, replacement in block_replacements:
        if not has_marker_block(tex_content, marker):
            context = "existing report" if is_update else f"template {template_path.name}"
            print(f"[INFO] Skipping omitted section in {context}: {marker}")
        elif is_update and marker == "APPENDIX_B_FIGURES" and not replicates:
            print("[INFO] No replicate folders found; keeping existing APPENDIX_B_FIGURES block.")
        elif replacement is None:
            print(f"[INFO] Skipping {marker}: required Excel sheet not found in {excel_path.name}.")
        else:
            tex_content = replace_marker_block(tex_content, marker, replacement)
            updated_markers.append(marker)

    if not updated_markers:
        print(f"Error: No recognizable AUTO marker blocks found in {out_tex if is_update else template_path}", file=sys.stderr)
        return 1

    # Warn if body prose references a Tier macro whose row is absent from ISO Report Table
    if "ISO Report Table" in wb.sheetnames:
        body_without_meta = re.sub(
            re.escape("% === BEGIN AUTO: METADATA ===") + r".*?" + re.escape("% === END AUTO: METADATA ==="),
            "",
            tex_content,
            flags=re.DOTALL,
        )
        for macro_name, tier_val in (
            ("TierEffNoChar", tiers["eff_no_char"]),
            ("TierEffWithChar", tiers["eff_with_char"]),
            ("TierPM", tiers["pm"]),
            ("TierCO", tiers["co"]),
        ):
            if tier_val == "--" and re.search(rf"\\{macro_name}(?![A-Za-z])", body_without_meta):
                print(
                    f"[WARNING] \\{macro_name} is referenced in the report text, but its matching row was not "
                    f"found in {excel_path.name} ('ISO Report Table'); value set to '--'.",
                    file=sys.stderr,
                )

    atomic_write_text(out_tex, tex_content)
    action_label = "Updated" if existing_tex is not None else "Generated"
    print(f"{action_label} LaTeX report: {out_tex}")

    if args.compile:
        return compile_tex_isolated(out_tex, fig_dir, output_dir)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
