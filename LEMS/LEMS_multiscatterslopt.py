#v0.0  Python3

#    Copyright (C) 2022 Aprovecho Research Center
#
#    This program is free software: you can redistribute it and/or modify
#    it under the terms of the GNU General Public License as published by
#    the Free Software Foundation, either version 3 of the License, or
#    (at your option) any later version.
#
#    This program is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#    GNU General Public License for more details.
#
#    You should have received a copy of the GNU General Public License
#    along with this program.  If not, see <http://www.gnu.org/licenses/>.
#
#    Contact: sam@aprovecho.org

from datetime import datetime as dt
import LEMS_DataProcessing_IO as io
import os
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
plt.rcParams.update({'font.size': 10}) #set font size
import easygui
import csv
from easygui import choicebox
from LEMS_PairsPlotHelper import (
    format_plot_labels,
    apply_pair_shading,
    ensure_plot_selection_csv,
    load_plot_selection_csv,
    get_y_axis_label,
    convert_value,
    convert_uncertainty,
    load_group_uncertainties,
    extract_individual_test_names,
    attach_hover_labels,
    merge_lp_cut_data_for_group,
    get_sorted_group_indices,
    get_sorted_indices_with_pairs,
    normalize_sort_order,
    has_pair_header_titles,
    get_pair_header_top_margin,
    get_pair_header_legend_y,
    compute_gradient_range,
    enable_dual_axis_keyboard_zoom,
    load_step22_pair_diffs,
    draw_pair_percent_diffs,
    find_template_file,
    resolve_template_variables,
    find_equivalent_metric_pairs,
    get_plot_dimensions_and_font,
    DEFAULT_PLOT_WIDTH,
    DEFAULT_PLOT_HEIGHT,
    DEFAULT_FONT_SIZE,
    get_plot_identifier,
    resolve_l3_labels,
    configure_figure_save_defaults,
)

_find_equivalent_metric_pairs = find_equivalent_metric_pairs


def _build_combined_metric_data(data_values, var_a, var_b, family, suffix, display_names, target_units, individual_test_names):
    """
    Builds points_per_group, unit_str, y_label, label_name, metric_key_clean for an equivalent metric pair.
    """
    unit_a = data_values.get(var_a, {}).get('units', '') if var_a in data_values else ''
    unit_b = data_values.get(var_b, {}).get('units', '') if var_b in data_values else ''
    default_unit = 'lambda' if family == 'lambda' else '%'

    src_unit = unit_a or unit_b or default_unit
    tgt_unit = target_units.get(var_a) or target_units.get(var_b) or ''
    unit_str = tgt_unit if tgt_unit else src_unit
    clean_sfx = suffix.lstrip('_')
    phase_suffix_label = f" ({clean_sfx})" if clean_sfx else ""

    if family == 'lambda':
        default_display = f"Lambda / O2_1{phase_suffix_label}"
        metric_key_clean = f"Lambda_O2_1{suffix}_combined"
    else:  # 'o2_percent'
        default_display = f"Oxygen Content, O2{phase_suffix_label}"
        metric_key_clean = f"O2Percent{suffix}_combined"

    custom_name = display_names.get(var_a) or display_names.get(var_b)
    label_name = custom_name.strip() if custom_name and custom_name.strip() else default_display
    effective_unit = unit_str if unit_str else default_unit
    y_label = f"{label_name} ({effective_unit})"

    converted_a = _get_converted_values(data_values[var_a]["values"], src_unit, tgt_unit) if var_a in data_values else []
    converted_b = _get_converted_values(data_values[var_b]["values"], src_unit, tgt_unit) if var_b in data_values else []
    unc_a = _get_converted_uncertainties(data_values[var_a].get("uncertainties", []), src_unit, tgt_unit) if var_a in data_values else []
    unc_b = _get_converted_uncertainties(data_values[var_b].get("uncertainties", []), src_unit, tgt_unit) if var_b in data_values else []

    points_per_group = []
    num_groups = max(len(converted_a), len(converted_b))
    for i in range(num_groups):
        num_list = []
        unc_list = []
        point_labels = []
        g_names = individual_test_names[i] if i < len(individual_test_names) else []

        data_list_a = converted_a[i] if i < len(converted_a) else []
        data_list_b = converted_b[i] if i < len(converted_b) else []
        unc_list_a = unc_a[i] if i < len(unc_a) else []
        unc_list_b = unc_b[i] if i < len(unc_b) else []
        max_tests = max(len(data_list_a), len(data_list_b))

        for j in range(max_tests):
            t_name = g_names[j] if j < len(g_names) else f"Test {j + 1}"
            val_a = None
            val_b = None
            if j < len(data_list_a):
                va = data_list_a[j]
                if va != 0 and str(va).strip().lower() not in ('nan', ''):
                    try:
                        val_a = float(va)
                    except:
                        pass
            if j < len(data_list_b):
                vb = data_list_b[j]
                if vb != 0 and str(vb).strip().lower() not in ('nan', ''):
                    try:
                        val_b = float(vb)
                    except:
                        pass

            # If both sensors are present for this test, default to Lambda (var_a)
            if val_a is not None:
                num_list.append(val_a)
                u_float = 0.0
                if j < len(unc_list_a) and unc_list_a[j] not in ('', None):
                    try:
                        u_float = float(unc_list_a[j])
                    except:
                        u_float = 0.0
                unc_list.append(u_float)
                point_labels.append((t_name, val_a, u_float))
            elif val_b is not None:
                num_list.append(val_b)
                u_float = 0.0
                if j < len(unc_list_b) and unc_list_b[j] not in ('', None):
                    try:
                        u_float = float(unc_list_b[j])
                    except:
                        u_float = 0.0
                unc_list.append(u_float)
                point_labels.append((t_name, val_b, u_float))

        points_per_group.append((num_list, unc_list, point_labels))

    return points_per_group, unit_str, y_label, label_name, metric_key_clean


def _get_converted_values(raw_data, src_unit, tgt_unit):
    """
    Converts a 2D list of numeric values from src_unit to tgt_unit
    without mutating the input structure.
    """
    converted = []
    for odx in range(len(raw_data)):
        row = []
        for idx in range(len(raw_data[odx])):
            try:
                cval = convert_value(raw_data[odx][idx], src_unit, tgt_unit)
                row.append(float(cval))
            except:
                row.append(0.0)
        converted.append(row)
    return converted


def _get_converted_uncertainties(raw_unc, src_unit, tgt_unit):
    """
    Converts a 2D list of uncertainty values from src_unit to tgt_unit
    without mutating the input structure.
    """
    converted = []
    for odx in range(len(raw_unc)):
        row = []
        for idx in range(len(raw_unc[odx])):
            try:
                cu = convert_uncertainty(raw_unc[odx][idx], src_unit, tgt_unit)
                row.append(float(cu) if cu not in ('', None) else 0.0)
            except:
                row.append(0.0)
        converted.append(row)
    return converted


def _build_points_per_group(converted_data, individual_test_names, converted_unc=None):
    """
    Extracts valid numeric data points, uncertainties, and per-point labels from converted 2D data list.
    """
    points_per_group = []
    for i, data_list in enumerate(converted_data):
        num_list = []
        unc_list = []
        point_labels = []
        g_names = individual_test_names[i] if i < len(individual_test_names) else []
        u_group = converted_unc[i] if (converted_unc and i < len(converted_unc)) else []
        for j, data in enumerate(data_list):
            try:
                if data != 0 and str(data).strip().lower() not in ('nan', ''):
                    val_float = float(data)
                    num_list.append(val_float)
                    u_float = 0.0
                    if j < len(u_group) and u_group[j] not in ('', None):
                        try:
                            u_float = float(u_group[j])
                        except:
                            u_float = 0.0
                    unc_list.append(u_float)
                    t_name = g_names[j] if j < len(g_names) else f"Test {j + 1}"
                    point_labels.append((t_name, val_float, u_float))
            except:
                pass
        points_per_group.append((num_list, unc_list, point_labels))
    return points_per_group


def _compute_group_averages(points_per_group):
    """Computes the arithmetic mean of values for each test group, or None if empty."""
    return [(sum(group[0]) / len(group[0])) if group[0] else None for group in points_per_group]


def _render_and_save_scatter(points_per_group, test_labels, unit_str, y_label, pair_groups, plot_filepath, logs,
                             diffs_by_final_idx=None, show_diff_badge=False,
                             figsize=None, font_size=None, identifier='name'):
    """
    Renders and saves a scatter plot figure with points, averages, shading, hover labels, and Step 22 pair difference badges.
    """
    if figsize is None:
        figsize = (DEFAULT_PLOT_WIDTH, DEFAULT_PLOT_HEIGHT)
    if font_size is None:
        font_size = DEFAULT_FONT_SIZE

    fig, ax = plt.subplots(figsize=figsize)
    hover_items = []
    test_averages = []

    for i, group_data in enumerate(points_per_group):
        if len(group_data) == 3:
            num_list, unc_list, point_labels = group_data
        else:
            num_list, point_labels = group_data
            unc_list = [0.0] * len(num_list)
        x_values = [i + 1] * len(num_list)
        y_values = num_list

        if num_list:
            sc = ax.scatter(x_values, y_values, color='blue')
            if any(u > 0 for u in unc_list):
                ax.errorbar(x_values, y_values, yerr=unc_list, fmt='none', ecolor='blue', elinewidth=1.5, capsize=4, alpha=0.7)
            hover_items.append((sc, point_labels, unit_str))
            avg_y = sum(y_values) / len(y_values)
            test_averages.append(avg_y)
            sc_avg = ax.scatter(i + 1, avg_y, color='red', marker='_', s=1000)
            group_name = test_labels[i] if i < len(test_labels) else f"Group {i + 1}"

            diff_lines = []
            if diffs_by_final_idx and i in diffs_by_final_idx:
                for d in diffs_by_final_idx[i]:
                    pct = d.get('pct')
                    if pct is not None:
                        pct_str = f"{int(round(pct))}%" if abs(pct - round(pct)) < 0.05 else f"{pct:.1f}%"
                        init_lbl = d.get('init_label', d.get('init_code', 'Base'))
                        ci_str = ""
                        if d.get('low') is not None and d.get('high') is not None:
                            ci_str = f" [95% CI: {d['low']:+.1f}% to {d['high']:+.1f}%]"
                        diff_lines.append(f"% Diff vs {init_lbl}: {pct_str}{ci_str}")
            extra_hover = "\n".join(diff_lines) if diff_lines else ""
            hover_items.append((sc_avg, [(f"{group_name} Average", avg_y, extra_hover)], unit_str))
        else:
            test_averages.append(None)

    if diffs_by_final_idx and show_diff_badge:
        draw_pair_percent_diffs(ax, diffs_by_final_idx, test_averages, x_offset=1)

    ax.set_ylabel(y_label, fontsize=font_size)
    ax.set_xlabel('Test Codes' if identifier == 'code' else 'Test Names', fontsize=font_size)

    tick_font = max(6, font_size - 2)
    if pair_groups:
        display_labels = format_plot_labels(test_labels, max_width=18)
        ax.set_xticks(range(1, len(test_labels) + 1))
        ax.set_xticklabels(display_labels, rotation=45, ha='right', fontsize=tick_font)
        apply_pair_shading(ax, pair_groups, x_offset=1, num_tests=len(test_labels))
        top_margin = get_pair_header_top_margin(ax, pair_groups, has_legend=False)
        plt.subplots_adjust(bottom=0.25, top=top_margin, left=0.1, right=0.95)
    else:
        ax.set_xticks(range(1, len(test_labels) + 1))
        ax.set_xticklabels(test_labels, rotation=45, ha='right', fontsize=tick_font)
        plt.subplots_adjust(bottom=0.4, top=1, left=0.03, right=1)
    ax.tick_params(axis='both', which='major', labelsize=tick_font)
    plt.grid(axis='y', alpha=0.5)

    attach_hover_labels(fig, hover_items)

    configure_figure_save_defaults(fig, plot_filepath)
    plt.savefig(plot_filepath, format="png", bbox_inches="tight")
    plt.show()

    line = 'Saved plot at: ' + plot_filepath
    print(line)
    logs.append(line)
    plt.close()


def _render_and_save_dual_scatter(points_left, points_right, test_labels, unit_left, unit_right,
                                  y_label_left, y_label_right, pair_groups, plot_filepath, logs,
                                  name_left, name_right,
                                  gradient_right=None, outlier_right=None,
                                  diffs_by_final_idx_left=None, diffs_by_final_idx_right=None,
                                  show_diff_badge_left=False, show_diff_badge_right=False,
                                  figsize=None, font_size=None, identifier='name'):
    """
    Renders and saves a dual Y-axis scatter plot figure using ax1 (Left) and ax2 = ax1.twinx() (Right).
    Offsets Left points to x - 0.12 and Right points to x + 0.12 to prevent overlap.
    Supports gradient color mapping on the secondary axis (Right) with customizable outlier rejection.
    Displays Step 22 pair difference badges on both axes.
    """
    if figsize is None:
        figsize = (DEFAULT_PLOT_WIDTH, DEFAULT_PLOT_HEIGHT)
    if font_size is None:
        font_size = DEFAULT_FONT_SIZE

    fig, ax1 = plt.subplots(figsize=figsize)
    ax2 = ax1.twinx()
    hover_items = []
    test_averages_l = []
    test_averages_r = []

    # Check if gradient coloring is requested for the right series
    use_gradient = False
    cmap_r = None
    norm_r = None
    if gradient_right and str(gradient_right).strip().lower() in ('green', 'green_red', 'green to red', 'green-red'):
        use_gradient = True
        all_right_y = []
        for group_data in points_right:
            all_right_y.extend(group_data[0])

        vmin_r, vmax_r, outlier_cnt = compute_gradient_range(all_right_y, outlier_right)
        from matplotlib.colors import LinearSegmentedColormap, Normalize
        # Green at bottom of axis, transitioning to Amber in middle, and Red at top of axis
        cmap_r = LinearSegmentedColormap.from_list('green_to_red', ['#2ca02c', '#f1c40f', '#d62728'])
        norm_r = Normalize(vmin=vmin_r, vmax=vmax_r, clip=True)

        filter_note = f" ({outlier_right} SD filter: {outlier_cnt} point(s) clipped)" if outlier_right and outlier_cnt > 0 else ""
        notice = f"Applied 'Green' gradient to secondary axis '{name_right}' [min={vmin_r:.4g}, max={vmax_r:.4g}]{filter_note}."
        print(notice)
        logs.append(notice)

    # 1. Left series (ax1)
    for i, group_data in enumerate(points_left):
        if len(group_data) == 3:
            num_list, unc_list, point_labels = group_data
        else:
            num_list, point_labels = group_data
            unc_list = [0.0] * len(num_list)
        x_values = [(i + 1) - 0.12] * len(num_list)
        y_values = num_list
        if num_list:
            sc1 = ax1.scatter(x_values, y_values, color='#1f77b4', marker='o')
            if any(u > 0 for u in unc_list):
                ax1.errorbar(x_values, y_values, yerr=unc_list, fmt='none', ecolor='#1f77b4', elinewidth=1.5, capsize=4, alpha=0.7, zorder=3)
            hover_items.append((sc1, point_labels, unit_left))
            avg_y = sum(y_values) / len(y_values)
            test_averages_l.append(avg_y)
            sc_avg1 = ax1.scatter((i + 1) - 0.12, avg_y, color='red', marker='_', s=600)
            group_name = test_labels[i] if i < len(test_labels) else f"Group {i + 1}"

            diff_lines = []
            if diffs_by_final_idx_left and i in diffs_by_final_idx_left:
                for d in diffs_by_final_idx_left[i]:
                    pct = d.get('pct')
                    if pct is not None:
                        pct_str = f"{int(round(pct))}%" if abs(pct - round(pct)) < 0.05 else f"{pct:.1f}%"
                        init_lbl = d.get('init_label', d.get('init_code', 'Base'))
                        ci_str = ""
                        if d.get('low') is not None and d.get('high') is not None:
                            ci_str = f" [95% CI: {d['low']:+.1f}% to {d['high']:+.1f}%]"
                        diff_lines.append(f"% Diff vs {init_lbl}: {pct_str}{ci_str}")
            extra_hover = "\n".join(diff_lines) if diff_lines else ""
            hover_items.append((sc_avg1, [(f"{group_name} ({name_left}) Avg", avg_y, extra_hover)], unit_left))
        else:
            test_averages_l.append(None)

    # 2. Right series (ax2)
    for i, group_data in enumerate(points_right):
        if len(group_data) == 3:
            num_list, unc_list, point_labels = group_data
        else:
            num_list, point_labels = group_data
            unc_list = [0.0] * len(num_list)
        x_values = [(i + 1) + 0.12] * len(num_list)
        y_values = num_list
        if num_list:
            if use_gradient:
                colors = cmap_r(norm_r(y_values))
                sc2 = ax2.scatter(x_values, y_values, c=colors, marker='s', edgecolors='#333333', linewidths=0.5, s=40)
                if any(u > 0 for u in unc_list):
                    ax2.errorbar(x_values, y_values, yerr=unc_list, fmt='none', ecolor='#d62728', elinewidth=1.5, capsize=4, alpha=0.7, zorder=3)
            else:
                sc2 = ax2.scatter(x_values, y_values, color='#ff7f0e', marker='s')
                if any(u > 0 for u in unc_list):
                    ax2.errorbar(x_values, y_values, yerr=unc_list, fmt='none', ecolor='#ff7f0e', elinewidth=1.5, capsize=4, alpha=0.7, zorder=3)
            hover_items.append((sc2, point_labels, unit_right))
            avg_y = sum(y_values) / len(y_values)
            test_averages_r.append(avg_y)
            sc_avg2 = ax2.scatter((i + 1) + 0.12, avg_y, color='#d62728', marker='_', s=600)
            group_name = test_labels[i] if i < len(test_labels) else f"Group {i + 1}"

            diff_lines = []
            if diffs_by_final_idx_right and i in diffs_by_final_idx_right:
                for d in diffs_by_final_idx_right[i]:
                    pct = d.get('pct')
                    if pct is not None:
                        pct_str = f"{int(round(pct))}%" if abs(pct - round(pct)) < 0.05 else f"{pct:.1f}%"
                        init_lbl = d.get('init_label', d.get('init_code', 'Base'))
                        ci_str = ""
                        if d.get('low') is not None and d.get('high') is not None:
                            ci_str = f" [95% CI: {d['low']:+.1f}% to {d['high']:+.1f}%]"
                        diff_lines.append(f"% Diff vs {init_lbl}: {pct_str}{ci_str}")
            extra_hover = "\n".join(diff_lines) if diff_lines else ""
            hover_items.append((sc_avg2, [(f"{group_name} ({name_right}) Avg", avg_y, extra_hover)], unit_right))
        else:
            test_averages_r.append(None)

    if diffs_by_final_idx_left and show_diff_badge_left:
        draw_pair_percent_diffs(ax1, diffs_by_final_idx_left, test_averages_l, x_offset=1, x_delta=-0.12,
                                text_color='#1f77b4', box_edge_color='#1f77b4', fontsize=7.5)
    if diffs_by_final_idx_right and show_diff_badge_right:
        draw_pair_percent_diffs(ax2, diffs_by_final_idx_right, test_averages_r, x_offset=1, x_delta=+0.12,
                                text_color='#d62728', box_edge_color='#ff7f0e', fontsize=7.5)

    tick_font = max(6, font_size - 2)

    ax1.set_ylabel(y_label_left, color='#1f77b4', fontweight='bold', fontsize=font_size)
    ax1.tick_params(axis='y', labelcolor='#1f77b4', labelsize=tick_font)
    ax2.set_ylabel(y_label_right, color='#ff7f0e', fontweight='bold', fontsize=font_size)
    ax2.tick_params(axis='y', labelcolor='#ff7f0e', labelsize=tick_font)
    ax1.set_xlabel('Test Codes' if identifier == 'code' else 'Test Names', fontsize=font_size)

    num_tests = len(test_labels)
    ax1.set_xlim(0.4, num_tests + 0.6)
    ax2.set_xlim(0.4, num_tests + 0.6)

    if pair_groups:
        display_labels = format_plot_labels(test_labels, max_width=18)
        ax1.set_xticks(range(1, num_tests + 1))
        ax1.set_xticklabels(display_labels, rotation=45, ha='right', fontsize=tick_font)
        apply_pair_shading(ax1, pair_groups, x_offset=1, num_tests=num_tests)
        top_margin = get_pair_header_top_margin(ax1, pair_groups, has_legend=True)
        plt.subplots_adjust(bottom=0.25, top=top_margin, left=0.1, right=0.90)
    else:
        ax1.set_xticks(range(1, num_tests + 1))
        ax1.set_xticklabels(test_labels, rotation=45, ha='right', fontsize=tick_font)
        plt.subplots_adjust(bottom=0.4, top=0.88, left=0.1, right=0.90)

    ax1.tick_params(axis='x', which='major', labelsize=tick_font)
    ax1.grid(axis='y', alpha=0.3, linestyle='--')
    ax2.grid(False)

    right_label = f"{name_right} (Right, Green→Red)" if use_gradient else f"{name_right} (Right)"
    legend_elements = [
        Line2D([0], [0], marker='o', color='w', label=f"{name_left} (Left)", markerfacecolor='#1f77b4', markersize=8),
        Line2D([0], [0], color='red', lw=2, label=f"{name_left} Avg"),
        Line2D([0], [0], marker='s', color='w', label=right_label, markerfacecolor='#2ca02c' if use_gradient else '#ff7f0e', markeredgecolor='#333333' if use_gradient else 'none', markersize=8),
        Line2D([0], [0], color='#d62728', lw=2, linestyle='--', label=f"{name_right} Avg"),
    ]
    legend_y = get_pair_header_legend_y(ax1, pair_groups)
    ax1.legend(handles=legend_elements, loc='lower left', bbox_to_anchor=(0.0, legend_y), ncol=4, framealpha=0.8, fontsize=max(6, font_size - 2))

    attach_hover_labels(fig, hover_items)

    enable_dual_axis_keyboard_zoom(fig, ax1, ax2)
    configure_figure_save_defaults(fig, plot_filepath)
    plt.savefig(plot_filepath, format="png", bbox_inches="tight")
    plt.show()

    line = 'Saved dual-axis plot at: ' + plot_filepath
    print(line)
    logs.append(line)
    plt.close()


def LEMS_multiscaterplots(inputpath, parameterspath, savefigpath, logpath, labels=None, pair_groups=None, lp_inputpath=None, templatepath=None):
    ver = '0.0'
    folder_path = os.path.dirname(parameterspath) if parameterspath else (os.path.dirname(savefigpath) if savefigpath else os.path.dirname(logpath))
    plt.rcParams['savefig.directory'] = folder_path

    timestampobject = dt.now()  # get timestamp from operating system for log file
    timestampstring = timestampobject.strftime("%Y%m%d %H:%M:%S")

    line = 'LEMS_multiscatterplots v' + ver + '   ' + timestampstring  # Add to log
    print(line)
    logs = [line]

    header = ['units'] #establish header
    data_values = {} #nested dictionary. Keys are variable names
    test = [] #list of test names
    units = {}
    names = [] #list of variable names


    x = 0
    individual_test_names = []
    for i, path in enumerate(inputpath):

        # Pull each test name/number. Add to header
        test_dir, filename = os.path.split(path)
        datadirectory, testname = os.path.split(test_dir)
        if labels is not None and i < len(labels) and str(labels[i]).strip():
            testname = str(labels[i]).strip()
        header.append(testname)
        test.append(testname)

        # load in inputs from each energyoutput file
        [new_names, new_units, values, data] = io.load_L2_constant_inputs(path)
        individual_test_names.append(extract_individual_test_names(new_names, values))

        # Merge LP cut data from Step 21 if present
        merge_lp_cut_data_for_group(path, new_names, new_units, values, data, lp_inputpath=lp_inputpath, logs=None)

        # Make a complete list of all variable names from all tests
        for n, name in enumerate(new_names):
            if name not in names:  # If this is a new name, insert it into the ist of names
                names.insert(n, name)
                units[name] = new_units[name]

    for path in inputpath:
        # load in inputs from each energyoutput file
        [new_names, new_units, values, data] = io.load_L2_constant_inputs(path)
        unc_values = load_group_uncertainties(path, fallback_names=new_names, num_tests=len(values.get(new_names[0], [])) if new_names else 0)

        line = 'loaded: ' + path
        print(line)
        logs.append(line)

        # Merge LP cut data from Step 21 if present
        merge_lp_cut_data_for_group(path, new_names, new_units, values, data, lp_inputpath=lp_inputpath, logs=logs, uncertainties=unc_values)

        if (x == 0):  # If this is the first time through the loop, establish dictionary paths
            for name in names:
                try:
                    data_values[name] = {"units": units[name], "values": [values[name]],
                                         "uncertainties": [unc_values.get(name, [''])],
                                         "average": [data["average"][name]], "confidence": [data["Interval"][name]],
                                         "N": [data["N"][name]], "stdev": [data["stdev"][name]],
                                         "High Tier": [data["High Tier"][name]], "Low Tier": [data["Low Tier"][name]],
                                         "COV": [data["COV"][name]], "CI": [data["CI"][name]]}
                except:
                    data_values[name] = {"units": units.get(name, ''), "values": [['']], "uncertainties": [['']], "average": [''], "confidence": [''], "N": [''],
                                         "stdev": [''], "High Tier": [''], "Low Tier": [''], "COV": [''], "CI": ['']}
        else:
            for name in names:  # append values to dictionary
                try:
                    data_values[name]["values"].append(values[name])
                    data_values[name]["uncertainties"].append(unc_values.get(name, ['']))
                    data_values[name]["average"].append(data["average"][name])
                    data_values[name]["confidence"].append(data["Interval"][name])
                    data_values[name]["N"].append(data["N"][name])
                    data_values[name]["stdev"].append(data["stdev"][name])
                    data_values[name]["High Tier"].append(data["High Tier"][name])
                    data_values[name]["Low Tier"].append(data["Low Tier"][name])
                    data_values[name]["COV"].append(data["COV"][name])
                    data_values[name]["CI"].append(data["CI"][name])
                except:
                    data_values[name]["values"].append([''])
                    data_values[name]["uncertainties"].append([''])
                    data_values[name]["average"].append('')
                    data_values[name]["confidence"].append('')
                    data_values[name]["N"].append('')
                    data_values[name]["stdev"].append('')
                    data_values[name]["High Tier"].append('')
                    data_values[name]["Low Tier"].append('')
                    data_values[name]["COV"].append('')
                    data_values[name]["CI"].append('')
        x += 1

    # Resolve custom template variables (e.g. combustion temperatures mapped across varying thermocouples)
    folder_path = os.path.dirname(parameterspath) if parameterspath else os.path.dirname(savefigpath)
    if templatepath is None:
        templatepath = find_template_file(folder_path)
    pairs_csv_path = os.path.join(folder_path, 'PairsUnformattedDataL2FilePaths.csv')
    if templatepath:
        resolve_template_variables(templatepath, inputpath, test, data_values, names, units, pairs_csv_path=pairs_csv_path, logs=logs)

    # Check / create parameters csv
    created = ensure_plot_selection_csv(parameterspath, names, units)
    if created:
        line = 'Parameter file created/updated: ' + parameterspath
    else:
        line = 'Parameters file already exists: ' + parameterspath
    print(line)
    logs.append(line)

    # Load plot selection, display names, target units, structured plot configs, sort orders, and % Diff flags
    plotnames, display_names, target_units, plot_configs, sort_orders, pct_diff_flags = load_plot_selection_csv(
        parameterspath, return_plot_configs=True, return_sort=True, return_pct_diff=True
    )

    base_savefigpath = savefigpath
    numbered_combined_pairs = set()

    # 1. Generate scatter plots according to plot_configs (single-axis and dual-axis)
    for cfg in plot_configs:
        if cfg['type'] == 'single':
            comb = cfg.get('combined')
            if comb:
                c_a, c_b, c_fam, c_sfx = comb
                if cfg.get('plot_num'):
                    numbered_combined_pairs.add((c_a.lower(), c_b.lower()))
                    numbered_combined_pairs.add((c_b.lower(), c_a.lower()))
                if c_a not in data_values and c_b not in data_values:
                    line = f"Notice: Combined metric ({c_a}, {c_b}) selected in PlotSelection.csv not found in data; skipping."
                    print(line)
                    logs.append(line)
                    continue
                points_per_group, unit_str, y_label, label_name, var_key_clean = _build_combined_metric_data(
                    data_values, c_a, c_b, c_fam, c_sfx, display_names, target_units, individual_test_names
                )
                lookup_var = c_a
                selected_variable = c_a
            else:
                selected_variable = cfg['variable']
                if selected_variable not in data_values:
                    line = f"Notice: Variable '{selected_variable}' selected in PlotSelection.csv not found in data; skipping."
                    print(line)
                    logs.append(line)
                    continue

                src_unit = data_values[selected_variable]['units']
                tgt_unit = target_units.get(selected_variable, '')
                unit_str = tgt_unit if tgt_unit else src_unit

                converted_data = _get_converted_values(data_values[selected_variable]["values"], src_unit, tgt_unit)
                converted_unc = _get_converted_uncertainties(data_values[selected_variable].get("uncertainties", []), src_unit, tgt_unit)
                points_per_group = _build_points_per_group(converted_data, individual_test_names, converted_unc)
                y_label = get_y_axis_label(selected_variable, src_unit, display_names, target_units)

                var_key_clean = "".join(c if c.isalnum() or c in ('_', '-') else '_' for c in selected_variable)
                lookup_var = selected_variable

            if cfg.get('plot_num'):
                plot_filepath = f"{base_savefigpath}_Plot{cfg['plot_num']}_{var_key_clean}.png"
            else:
                plot_filepath = f"{base_savefigpath}_{var_key_clean}.png"

            plot_ident = cfg.get('identifier') or get_plot_identifier(parameterspath, var_name=selected_variable, default='name')
            plot_tests = resolve_l3_labels(folder_path, inputpath=inputpath, identifier=plot_ident, fallback_labels=test, pair_groups=pair_groups)
            plot_points = list(points_per_group)

            var_sort = cfg['sort'] if 'sort' in cfg else sort_orders.get(selected_variable, '')
            sort_dir = normalize_sort_order(var_sort)
            sort_desc = 'largest to smallest' if sort_dir == 'desc' else 'smallest to largest'
            series_vals = [p[0] for p in plot_points]
            sorted_indices, remapped_pair_groups, sort_mode = get_sorted_indices_with_pairs(
                series_vals, sort_order=var_sort, pair_groups=pair_groups, inputpaths=inputpath
            )
            plot_pair_groups = remapped_pair_groups

            if sort_mode == 'full_pairs' and sort_dir is not None:
                line = f"Notice: Sorting is not available in pairs mode for '{var_key_clean}'; preserving pair group order."
                print(line)
                logs.append(line)
            elif sort_mode in ('plain', 'partial_pairs'):
                if sorted_indices != list(range(len(plot_tests))):
                    plot_tests = [plot_tests[i] for i in sorted_indices]
                    plot_points = [plot_points[i] for i in sorted_indices]
                if sort_mode == 'partial_pairs' and sort_dir is not None:
                    line = f"Pinned pair group(s) on the left and sorted remaining test groups for '{var_key_clean}' from {sort_desc}."
                    print(line)
                    logs.append(line)
                elif sort_mode == 'plain' and sort_dir is not None:
                    line = f"Sorted test groups for '{var_key_clean}' from {sort_desc} (left to right)."
                    print(line)
                    logs.append(line)

            t_avgs = _compute_group_averages(plot_points)
            diffs_by_final_idx, _ = load_step22_pair_diffs(folder_path, lookup_var, pair_groups=plot_pair_groups, test_averages=t_avgs, test_labels=plot_tests)
            show_diff_badge = cfg.get('pct_diff', False)
            _render_and_save_scatter(plot_points, plot_tests, unit_str, y_label, plot_pair_groups, plot_filepath, logs,
                                     diffs_by_final_idx=diffs_by_final_idx, show_diff_badge=show_diff_badge,
                                     figsize=cfg.get('figsize'), font_size=cfg.get('font_size'),
                                     identifier=plot_ident)

        elif cfg['type'] == 'dual':
            var_left = cfg['left']
            var_right = cfg['right']
            left_comb = cfg.get('left_combined')
            right_comb = cfg.get('right_combined')

            if left_comb and cfg.get('plot_num'):
                l_a, l_b, _, _ = left_comb
                numbered_combined_pairs.add((l_a.lower(), l_b.lower()))
                numbered_combined_pairs.add((l_b.lower(), l_a.lower()))
            if right_comb and cfg.get('plot_num'):
                r_a, r_b, _, _ = right_comb
                numbered_combined_pairs.add((r_a.lower(), r_b.lower()))
                numbered_combined_pairs.add((r_b.lower(), r_a.lower()))

            # Verify presence in data_values
            if left_comb:
                l_a, l_b, _, _ = left_comb
                if l_a not in data_values and l_b not in data_values:
                    line = f"Notice: Dual plot {cfg.get('plot_num', '')} left combined metrics ({l_a}, {l_b}) not found in data; skipping."
                    print(line)
                    logs.append(line)
                    continue
            elif var_left not in data_values:
                line = f"Notice: Dual plot {cfg.get('plot_num', '')} metric '{var_left}' not found in data; skipping."
                print(line)
                logs.append(line)
                continue

            if right_comb:
                r_a, r_b, _, _ = right_comb
                if r_a not in data_values and r_b not in data_values:
                    line = f"Notice: Dual plot {cfg.get('plot_num', '')} right combined metrics ({r_a}, {r_b}) not found in data; skipping."
                    print(line)
                    logs.append(line)
                    continue
            elif var_right not in data_values:
                line = f"Notice: Dual plot {cfg.get('plot_num', '')} metric '{var_right}' not found in data; skipping."
                print(line)
                logs.append(line)
                continue

            # Load Left axis data
            if left_comb:
                l_a, l_b, l_fam, l_sfx = left_comb
                points_l, unit_str_l, y_label_l, name_left, var_left_clean = _build_combined_metric_data(
                    data_values, l_a, l_b, l_fam, l_sfx, display_names, target_units, individual_test_names
                )
                lookup_var_l = l_a
            else:
                src_unit_l = data_values[var_left]['units']
                tgt_unit_l = target_units.get(var_left, '')
                unit_str_l = tgt_unit_l if tgt_unit_l else src_unit_l
                converted_l = _get_converted_values(data_values[var_left]["values"], src_unit_l, tgt_unit_l)
                converted_unc_l = _get_converted_uncertainties(data_values[var_left].get("uncertainties", []), src_unit_l, tgt_unit_l)
                points_l = _build_points_per_group(converted_l, individual_test_names, converted_unc_l)
                y_label_l = get_y_axis_label(var_left, src_unit_l, display_names, target_units)
                name_left = display_names.get(var_left) or var_left
                var_left_clean = "".join(c if c.isalnum() or c in ('_', '-') else '_' for c in var_left)
                lookup_var_l = var_left

            # Load Right axis data
            if right_comb:
                r_a, r_b, r_fam, r_sfx = right_comb
                points_r, unit_str_r, y_label_r, name_right, var_right_clean = _build_combined_metric_data(
                    data_values, r_a, r_b, r_fam, r_sfx, display_names, target_units, individual_test_names
                )
                lookup_var_r = r_a
            else:
                src_unit_r = data_values[var_right]['units']
                tgt_unit_r = target_units.get(var_right, '')
                unit_str_r = tgt_unit_r if tgt_unit_r else src_unit_r
                converted_r = _get_converted_values(data_values[var_right]["values"], src_unit_r, tgt_unit_r)
                converted_unc_r = _get_converted_uncertainties(data_values[var_right].get("uncertainties", []), src_unit_r, tgt_unit_r)
                points_r = _build_points_per_group(converted_r, individual_test_names, converted_unc_r)
                y_label_r = get_y_axis_label(var_right, src_unit_r, display_names, target_units)
                name_right = display_names.get(var_right) or var_right
                var_right_clean = "".join(c if c.isalnum() or c in ('_', '-') else '_' for c in var_right)
                lookup_var_r = var_right

            plot_num_str = f"_Plot{cfg['plot_num']}" if cfg.get('plot_num') else "_Dual"
            plot_filepath = f"{base_savefigpath}{plot_num_str}_{var_left_clean}_vs_{var_right_clean}.png"

            plot_ident = cfg.get('identifier') or get_plot_identifier(parameterspath, var_name=var_left, default='name')
            plot_tests = resolve_l3_labels(folder_path, inputpath=inputpath, identifier=plot_ident, fallback_labels=test, pair_groups=pair_groups)
            plot_points_l = list(points_l)
            plot_points_r = list(points_r)

            var_sort = cfg.get('sort', '')
            sort_metric = cfg.get('sort_var', '')
            sort_dir = normalize_sort_order(var_sort)
            sort_desc = 'largest to smallest' if sort_dir == 'desc' else 'smallest to largest'
            target_points = plot_points_r if sort_metric in (var_right, lookup_var_r) else plot_points_l
            series_vals = [p[0] for p in target_points]
            sorted_indices, remapped_pair_groups, sort_mode = get_sorted_indices_with_pairs(
                series_vals, sort_order=var_sort, pair_groups=pair_groups, inputpaths=inputpath
            )
            plot_pair_groups = remapped_pair_groups

            if sort_mode == 'full_pairs' and sort_dir is not None:
                line = f"Notice: Sorting is not available in pairs mode for Plot {cfg.get('plot_num', '')}; preserving pair group order."
                print(line)
                logs.append(line)
            elif sort_mode in ('plain', 'partial_pairs'):
                if sorted_indices != list(range(len(plot_tests))):
                    plot_tests = [plot_tests[i] for i in sorted_indices]
                    plot_points_l = [plot_points_l[i] for i in sorted_indices]
                    plot_points_r = [plot_points_r[i] for i in sorted_indices]
                if sort_mode == 'partial_pairs' and sort_dir is not None:
                    line = f"Pinned pair group(s) on the left and sorted remaining test groups for Plot {cfg.get('plot_num', '')} by '{sort_metric}' from {sort_desc}."
                    print(line)
                    logs.append(line)
                elif sort_mode == 'plain' and sort_dir is not None:
                    line = f"Sorted test groups for Plot {cfg.get('plot_num', '')} by '{sort_metric}' from {sort_desc} (left to right)."
                    print(line)
                    logs.append(line)

            notice = f"Generating dual Y-axis plot (Plot {cfg.get('plot_num', '')}): '{var_left_clean}' (Left) vs '{var_right_clean}' (Right)..."
            print(notice)
            logs.append(notice)

            t_avgs_l = _compute_group_averages(plot_points_l)
            diffs_l, _ = load_step22_pair_diffs(folder_path, lookup_var_l, pair_groups=plot_pair_groups, test_averages=t_avgs_l, test_labels=plot_tests)
            t_avgs_r = _compute_group_averages(plot_points_r)
            diffs_r, _ = load_step22_pair_diffs(folder_path, lookup_var_r, pair_groups=plot_pair_groups, test_averages=t_avgs_r, test_labels=plot_tests)

            show_diff_badge_l = cfg.get('pct_diff_left', False)
            show_diff_badge_r = cfg.get('pct_diff_right', False)
            # If one is selected, both diffs can show
            if show_diff_badge_l or show_diff_badge_r:
                show_diff_badge_l = True
                show_diff_badge_r = True

            _render_and_save_dual_scatter(
                plot_points_l, plot_points_r, plot_tests, unit_str_l, unit_str_r,
                y_label_l, y_label_r, plot_pair_groups, plot_filepath, logs,
                name_left, name_right,
                gradient_right=cfg.get('gradient_right'),
                outlier_right=cfg.get('outlier_right'),
                diffs_by_final_idx_left=diffs_l,
                diffs_by_final_idx_right=diffs_r,
                show_diff_badge_left=show_diff_badge_l,
                show_diff_badge_right=show_diff_badge_r,
                figsize=cfg.get('figsize'),
                font_size=cfg.get('font_size'),
                identifier=plot_ident
            )

    # 2. Check for equivalent metric pairs (Lambda & O2_1, or SenO2Percent & O2_1_per)
    equivalent_pairs = _find_equivalent_metric_pairs(plotnames)
    for var_a, var_b, family, suffix in equivalent_pairs:
        # Option 1: If this equivalent pair was already rendered in a numbered plot (dual or single),
        # suppress the standalone unnumbered plot.
        pair_key = (var_a.lower(), var_b.lower())
        if pair_key in numbered_combined_pairs:
            continue
        if var_a not in data_values or var_b not in data_values:
            continue

        points_per_group, unit_str, y_label, label_name, plot_identifier = _build_combined_metric_data(
            data_values, var_a, var_b, family, suffix, display_names, target_units, individual_test_names
        )

        notice = f"Generating combined plot for equivalent metrics '{var_a}' and '{var_b}'..."
        print(notice)
        logs.append(notice)

        plot_ident = get_plot_identifier(parameterspath, var_name=var_a, default='name')
        plot_tests = resolve_l3_labels(folder_path, inputpath=inputpath, identifier=plot_ident, fallback_labels=test, pair_groups=pair_groups)
        plot_points = list(points_per_group)

        sort_a = sort_orders.get(var_a, '').strip()
        sort_b = sort_orders.get(var_b, '').strip()
        pair_sort = sort_a if normalize_sort_order(sort_a) is not None else sort_b
        sort_dir = normalize_sort_order(pair_sort)
        sort_desc = 'largest to smallest' if sort_dir == 'desc' else 'smallest to largest'
        series_vals = [p[0] for p in plot_points]
        sorted_indices, remapped_pair_groups, sort_mode = get_sorted_indices_with_pairs(
            series_vals, sort_order=pair_sort, pair_groups=pair_groups, inputpaths=inputpath
        )
        plot_pair_groups = remapped_pair_groups

        if sort_mode == 'full_pairs' and sort_dir is not None:
            line = f"Notice: Sorting is not available in pairs mode for combined plot '{plot_identifier}'; preserving pair group order."
            print(line)
            logs.append(line)
        elif sort_mode in ('plain', 'partial_pairs'):
            if sorted_indices != list(range(len(plot_tests))):
                plot_tests = [plot_tests[i] for i in sorted_indices]
                plot_points = [plot_points[i] for i in sorted_indices]
            if sort_mode == 'partial_pairs' and sort_dir is not None:
                line = f"Pinned pair group(s) on the left and sorted remaining test groups for combined plot '{plot_identifier}' from {sort_desc}."
                print(line)
                logs.append(line)
            elif sort_mode == 'plain' and sort_dir is not None:
                line = f"Sorted test groups for combined plot '{plot_identifier}' from {sort_desc} (left to right)."
                print(line)
                logs.append(line)

        out_file = f"{base_savefigpath}_{plot_identifier}.png"
        t_avgs = _compute_group_averages(plot_points)
        diffs_by_final_idx, _ = load_step22_pair_diffs(folder_path, var_a, pair_groups=plot_pair_groups, test_averages=t_avgs, test_labels=plot_tests)
        show_diff_badge = pct_diff_flags.get(var_a, False) or pct_diff_flags.get(var_b, False)
        equiv_figsize, equiv_font = get_plot_dimensions_and_font(parameterspath, var_name=var_a)
        _render_and_save_scatter(plot_points, plot_tests, unit_str, y_label, plot_pair_groups, out_file, logs,
                                 diffs_by_final_idx=diffs_by_final_idx, show_diff_badge=show_diff_badge,
                                 figsize=equiv_figsize, font_size=equiv_font,
                                 identifier=plot_ident)


    #print to log file
    io.write_logfile(logpath,logs)
