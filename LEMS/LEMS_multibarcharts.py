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
from matplotlib.patches import Patch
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
    get_sorted_group_indices,
    get_sorted_indices_with_pairs,
    normalize_sort_order,
    has_pair_header_titles,
    get_pair_header_top_margin,
    get_pair_header_legend_y,
    load_step22_pair_diffs,
    draw_pair_percent_diffs,
    attach_hover_labels,
    merge_lp_cut_data_for_group,
    enable_dual_axis_keyboard_zoom,
    find_template_file,
    resolve_template_variables,
    DEFAULT_PLOT_WIDTH,
    DEFAULT_PLOT_HEIGHT,
    DEFAULT_FONT_SIZE,
    get_plot_identifier,
    resolve_l3_labels,
    configure_figure_save_defaults,
)


def _get_converted_bar_data(raw_data, raw_conf, src_unit, tgt_unit):
    selected_data = []
    confidence = []
    for odx in range(len(raw_data)):
        try:
            cval = convert_value(raw_data[odx], src_unit, tgt_unit)
            selected_data.append(float(cval))
        except:
            selected_data.append(0.0)

    for odx in range(len(raw_conf)):
        try:
            cconf = convert_value(raw_conf[odx], src_unit, tgt_unit)
            confidence.append(float(cconf))
        except:
            confidence.append(0.0)
    return selected_data, confidence


def _add_bar_hover_targets(ax, plot_data, plot_conf, positions, plot_tests, metric_name="", diffs_by_final_idx=None):
    import math
    hover_items = []
    for i, val in enumerate(plot_data):
        try:
            vf = float(val)
            if math.isnan(vf) or math.isinf(vf):
                continue
        except (ValueError, TypeError):
            continue
        conf_v = plot_conf[i] if plot_conf and i < len(plot_conf) else 0.0
        try:
            cf = float(conf_v)
            if math.isnan(cf) or math.isinf(cf):
                cf = 0.0
        except (ValueError, TypeError):
            cf = 0.0
        group_name = plot_tests[i] if i < len(plot_tests) else f"Group {i + 1}"
        header = f"{group_name} ({metric_name})" if metric_name else str(group_name)
        val_line = f"Mean: {vf:.4g} ± {cf:.4g}" if cf > 0 else f"Mean: {vf:.4g}"
        lines = [header, val_line]
        if diffs_by_final_idx and i in diffs_by_final_idx:
            for d in diffs_by_final_idx[i]:
                pct = d.get('pct')
                if pct is not None:
                    pct_str = f"{int(round(pct))}%" if abs(pct - round(pct)) < 0.05 else f"{pct:.1f}%"
                    init_lbl = d.get('init_label', d.get('init_code', 'Base'))
                    ci_str = ""
                    if d.get('low') is not None and d.get('high') is not None:
                        ci_str = f" [95% CI: {d['low']:+.1f}% to {d['high']:+.1f}%]"
                    lines.append(f"% Diff vs {init_lbl}: {pct_str}{ci_str}")
        text = "\n".join(lines)
        y_pts = [vf, vf * 0.5]
        x_pts = [positions[i]] * len(y_pts)
        sc = ax.scatter(x_pts, y_pts, s=260, alpha=0.0, zorder=20)
        hover_items.append((sc, [text] * len(y_pts), ""))
    return hover_items


def _render_and_save_single_barchart(plot_data, plot_conf, plot_tests, y_label, pair_groups, plot_filepath, logs,
                                     diffs_by_final_idx=None, show_diff_badge=False,
                                     figsize=None, font_size=None, identifier='name'):
    if figsize is None:
        figsize = (DEFAULT_PLOT_WIDTH, DEFAULT_PLOT_HEIGHT)
    if font_size is None:
        font_size = DEFAULT_FONT_SIZE

    fig, ax = plt.subplots(figsize=figsize)
    num_tests = len(plot_tests)
    try:
        ax.bar(range(num_tests), plot_data, yerr=plot_conf, color='#1f77b4', width=0.4, capsize=5)
    except:
        ax.bar(range(num_tests), plot_data, color='#1f77b4', width=0.4)

    if diffs_by_final_idx and show_diff_badge:
        draw_pair_percent_diffs(ax, diffs_by_final_idx, plot_data, x_offset=0)

    ax.set_ylabel(y_label, fontsize=font_size)
    ax.set_xlabel('Test Codes' if identifier == 'code' else 'Test Names', fontsize=font_size)
    tick_font = max(6, font_size - 2)
    if pair_groups:
        display_labels = format_plot_labels(plot_tests, max_width=18)
        ax.set_xticks(range(num_tests))
        ax.set_xticklabels(display_labels, rotation=45, ha='right', fontsize=tick_font)
        apply_pair_shading(ax, pair_groups, x_offset=0, num_tests=num_tests)
        top_margin = get_pair_header_top_margin(ax, pair_groups, has_legend=False)
        plt.subplots_adjust(top=top_margin, bottom=0.25)
    else:
        ax.set_xticks(range(num_tests))
        ax.set_xticklabels(plot_tests, rotation=45, ha='right', fontsize=tick_font)
        plt.tight_layout()
    ax.tick_params(axis='both', which='major', labelsize=tick_font)

    hover_items = _add_bar_hover_targets(
        ax, plot_data, plot_conf, list(range(num_tests)), plot_tests,
        diffs_by_final_idx=diffs_by_final_idx
    )
    attach_hover_labels(fig, hover_items)

    configure_figure_save_defaults(fig, plot_filepath)
    plt.savefig(plot_filepath, bbox_inches='tight')
    plt.show()

    line = 'Saved plot at: ' + plot_filepath
    print(line)
    logs.append(line)
    plt.close()


def _render_and_save_dual_barchart(plot_data_l, plot_conf_l, plot_data_r, plot_conf_r, plot_tests,
                                    y_label_l, y_label_r, name_left, name_right,
                                    pair_groups, plot_filepath, logs,
                                    diffs_by_final_idx_left=None, diffs_by_final_idx_right=None,
                                    show_diff_badge_left=False, show_diff_badge_right=False,
                                    figsize=None, font_size=None, identifier='name'):
    if figsize is None:
        figsize = (DEFAULT_PLOT_WIDTH, DEFAULT_PLOT_HEIGHT)
    if font_size is None:
        font_size = DEFAULT_FONT_SIZE

    fig, ax1 = plt.subplots(figsize=figsize)
    ax2 = ax1.twinx()

    num_tests = len(plot_tests)
    indices = range(num_tests)
    pos_left = [i - 0.18 for i in indices]
    pos_right = [i + 0.18 for i in indices]

    try:
        ax1.bar(pos_left, plot_data_l, yerr=plot_conf_l, width=0.35, color='#1f77b4', capsize=4)
    except:
        ax1.bar(pos_left, plot_data_l, width=0.35, color='#1f77b4')

    try:
        ax2.bar(pos_right, plot_data_r, yerr=plot_conf_r, width=0.35, color='#ff7f0e', capsize=4)
    except:
        ax2.bar(pos_right, plot_data_r, width=0.35, color='#ff7f0e')

    if diffs_by_final_idx_left and show_diff_badge_left:
        draw_pair_percent_diffs(ax1, diffs_by_final_idx_left, plot_data_l, x_offset=0, x_delta=-0.18,
                                text_color='#1f77b4', box_edge_color='#1f77b4', fontsize=7.5)
    if diffs_by_final_idx_right and show_diff_badge_right:
        draw_pair_percent_diffs(ax2, diffs_by_final_idx_right, plot_data_r, x_offset=0, x_delta=+0.18,
                                text_color='#d62728', box_edge_color='#ff7f0e', fontsize=7.5)

    tick_font = max(6, font_size - 2)
    ax1.set_ylabel(y_label_l, color='#1f77b4', fontweight='bold', fontsize=font_size)
    ax1.tick_params(axis='y', labelcolor='#1f77b4', labelsize=tick_font)
    ax2.set_ylabel(y_label_r, color='#ff7f0e', fontweight='bold', fontsize=font_size)
    ax2.tick_params(axis='y', labelcolor='#ff7f0e', labelsize=tick_font)
    ax1.set_xlabel('Test Codes' if identifier == 'code' else 'Test Names', fontsize=font_size)
    ax1.tick_params(axis='x', labelsize=tick_font)

    ax1.set_xlim(-0.6, num_tests - 0.4)
    ax2.set_xlim(-0.6, num_tests - 0.4)

    if pair_groups:
        display_labels = format_plot_labels(plot_tests, max_width=18)
        ax1.set_xticks(range(num_tests))
        ax1.set_xticklabels(display_labels, rotation=45, ha='right', fontsize=tick_font)
        apply_pair_shading(ax1, pair_groups, x_offset=0, num_tests=num_tests)
        top_margin = get_pair_header_top_margin(ax1, pair_groups, has_legend=True)
        plt.subplots_adjust(top=top_margin, bottom=0.25, left=0.1, right=0.90)
    else:
        ax1.set_xticks(range(num_tests))
        ax1.set_xticklabels(plot_tests, rotation=45, ha='right', fontsize=tick_font)
        plt.subplots_adjust(top=0.88, bottom=0.4, left=0.1, right=0.90)

    ax1.grid(axis='y', alpha=0.3, linestyle='--')
    ax2.grid(False)

    legend_elements = [
        Patch(facecolor='#1f77b4', label=f"{name_left} (Left)"),
        Patch(facecolor='#ff7f0e', label=f"{name_right} (Right)")
    ]
    legend_y = get_pair_header_legend_y(ax1, pair_groups)
    ax1.legend(handles=legend_elements, loc='lower left', bbox_to_anchor=(0.0, legend_y), ncol=2, framealpha=0.8, fontsize=tick_font)

    hover_items = []
    hover_items.extend(_add_bar_hover_targets(
        ax1, plot_data_l, plot_conf_l, pos_left, plot_tests,
        metric_name=name_left, diffs_by_final_idx=diffs_by_final_idx_left
    ))
    hover_items.extend(_add_bar_hover_targets(
        ax2, plot_data_r, plot_conf_r, pos_right, plot_tests,
        metric_name=name_right, diffs_by_final_idx=diffs_by_final_idx_right
    ))
    attach_hover_labels(fig, hover_items)

    enable_dual_axis_keyboard_zoom(fig, ax1, ax2)
    hover_items = _add_bar_hover_targets(
        ax, plot_data, plot_conf, list(range(num_tests)), plot_tests,
        diffs_by_final_idx=diffs_by_final_idx
    )
    attach_hover_labels(fig, hover_items)

    configure_figure_save_defaults(fig, plot_filepath)
    plt.savefig(plot_filepath, bbox_inches='tight')
    plt.show()

    line = 'Saved dual-axis plot at: ' + plot_filepath
    print(line)
    logs.append(line)
    plt.close()


def LEMS_multibarcharts(inputpath, parameterspath, savefigpath, logpath, labels=None, pair_groups=None, lp_inputpath=None, templatepath=None):
    ver = '0.0'

    timestampobject = dt.now()  # get timestamp from operating system for log file
    timestampstring = timestampobject.strftime("%Y%m%d %H:%M:%S")

    line = 'LEMS_multibarcharts v' + ver + '   ' + timestampstring  # Add to log
    print(line)
    logs = [line]

    header = ['units'] #establish header
    data_values = {} #nested dictionary. Keys are variable names
    test = [] #list of test names
    units = {}
    names = [] #list of variable names

    x = 0
    for i, path in enumerate(inputpath):

        # Pull each test name/number. Add to header
        directory, filename = os.path.split(path)
        datadirectory, testname = os.path.split(directory)
        if labels is not None and i < len(labels) and str(labels[i]).strip():
            testname = str(labels[i]).strip()
        header.append(testname)
        test.append(testname)

        # load in inputs from each energyoutput file
        [new_names, new_units, values, data] = io.load_L2_constant_inputs(path)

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

        line = 'loaded: ' + path
        print(line)
        logs.append(line)

        # Merge LP cut data from Step 21 if present
        merge_lp_cut_data_for_group(path, new_names, new_units, values, data, lp_inputpath=lp_inputpath, logs=logs)

        if (x == 0):  # If this is the first time through the loop, establish dictionary paths
            for name in names:
                try:
                    data_values[name] = {"units": units[name], "values": [values[name]],
                                         "average": [data["average"][name]], "confidence": [data["Interval"][name]],
                                         "N": [data["N"][name]], "stdev": [data["stdev"][name]],
                                         "High Tier": [data["High Tier"][name]], "Low Tier": [data["Low Tier"][name]],
                                         "COV": [data["COV"][name]], "CI": [data["CI"][name]]}
                except:
                    data_values[name] = {"units": units.get(name, ''), "values": [['']], "average": [''], "confidence": [''], "N": [''],
                                         "stdev": [''], "High Tier": [''], "Low Tier": [''], "COV": [''], "CI": ['']}
        else:
            for name in names:  # append values to dictionary
                try:
                    data_values[name]["values"].append(values[name])
                    data_values[name]["average"].append(data["average"][name])
                    data_values[name]["confidence"].append(data["Interval"][name])
                    data_values[name]["N"].append(data["N"][name])
                    data_values[name]["stdev"].append(data["stdev"][name])
                    data_values[name]["High Tier"].append(data["High Tier"][name])
                    data_values[name]["Low Tier"].append(data["Low Tier"][name])
                    data_values[name]["COV"].append(data["COV"][name])
                    data_values[name]["CI"].append(data["CI"][name])
                except:
                    data_values[name]["values"].append('')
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
        line = 'Parameter file created: ' + parameterspath
    else:
        line = 'Parameters file already exists: ' + parameterspath
    print(line)
    logs.append(line)

    # Load plot selection, display names, target units, structured plot configs, sort orders, and % diff flags
    plotnames, display_names, target_units, plot_configs, sort_orders, pct_diff_flags = load_plot_selection_csv(
        parameterspath, return_plot_configs=True, return_sort=True, return_pct_diff=True
    )

    base_savefigpath = savefigpath

    for cfg in plot_configs:
        if cfg['type'] == 'single':
            selected_variable = cfg['variable']
            if selected_variable not in data_values:
                line = f"Notice: Variable '{selected_variable}' selected in PlotSelection.csv not found in data; skipping."
                print(line)
                logs.append(line)
                continue

            src_unit = data_values[selected_variable]['units']
            tgt_unit = target_units.get(selected_variable, '')

            plot_data, plot_conf = _get_converted_bar_data(
                data_values[selected_variable]["average"],
                data_values[selected_variable]["confidence"],
                src_unit, tgt_unit
            )
            y_label = get_y_axis_label(selected_variable, src_unit, display_names, target_units)

            var_key_clean = "".join(c if c.isalnum() or c in ('_', '-') else '_' for c in selected_variable)
            if cfg.get('plot_num'):
                plot_filepath = f"{base_savefigpath}_Plot{cfg['plot_num']}_{var_key_clean}.png"
            else:
                plot_filepath = f"{base_savefigpath}_{var_key_clean}.png"

            plot_ident = cfg.get('identifier') or get_plot_identifier(parameterspath, var_name=selected_variable, default='name')
            plot_tests = resolve_l3_labels(folder_path, inputpath=inputpath, identifier=plot_ident, fallback_labels=test, pair_groups=pair_groups)

            var_sort = cfg['sort'] if 'sort' in cfg else sort_orders.get(selected_variable, '')
            sort_dir = normalize_sort_order(var_sort)
            sort_desc = 'largest to smallest' if sort_dir == 'desc' else 'smallest to largest'
            sorted_indices, remapped_pair_groups, sort_mode = get_sorted_indices_with_pairs(
                plot_data, sort_order=var_sort, pair_groups=pair_groups, inputpaths=inputpath
            )
            plot_pair_groups = remapped_pair_groups

            if sort_mode == 'full_pairs' and sort_dir is not None:
                line = f"Notice: Sorting is not available in pairs mode for '{selected_variable}'; preserving pair group order."
                print(line)
                logs.append(line)
            elif sort_mode in ('plain', 'partial_pairs'):
                if sorted_indices != list(range(len(plot_tests))):
                    plot_tests = [plot_tests[i] for i in sorted_indices]
                    plot_data = [plot_data[i] for i in sorted_indices]
                    plot_conf = [plot_conf[i] for i in sorted_indices]
                if sort_mode == 'partial_pairs' and sort_dir is not None:
                    line = f"Pinned pair group(s) on the left and sorted remaining test groups for '{selected_variable}' from {sort_desc}."
                    print(line)
                    logs.append(line)
                elif sort_mode == 'plain' and sort_dir is not None:
                    line = f"Sorted test groups for '{selected_variable}' from {sort_desc} (left to right)."
                    print(line)
                    logs.append(line)

            diffs_by_final_idx, _ = load_step22_pair_diffs(folder_path, selected_variable, pair_groups=plot_pair_groups, test_averages=plot_data, test_labels=plot_tests)
            show_diff_badge = cfg.get('pct_diff', False) or pct_diff_flags.get(selected_variable, False)
            _render_and_save_single_barchart(
                plot_data, plot_conf, plot_tests, y_label, plot_pair_groups, plot_filepath, logs,
                diffs_by_final_idx=diffs_by_final_idx, show_diff_badge=show_diff_badge,
                figsize=cfg.get('figsize'), font_size=cfg.get('font_size'),
                identifier=plot_ident
            )

        elif cfg['type'] == 'dual':
            var_left = cfg['left']
            var_right = cfg['right']
            if var_left not in data_values or var_right not in data_values:
                missing = [v for v in (var_left, var_right) if v not in data_values]
                line = f"Notice: Dual plot {cfg.get('plot_num', '')} metric(s) {missing} not found in data; skipping."
                print(line)
                logs.append(line)
                continue

            src_unit_l = data_values[var_left]['units']
            tgt_unit_l = target_units.get(var_left, '')
            plot_data_l, plot_conf_l = _get_converted_bar_data(
                data_values[var_left]["average"],
                data_values[var_left]["confidence"],
                src_unit_l, tgt_unit_l
            )
            y_label_l = get_y_axis_label(var_left, src_unit_l, display_names, target_units)

            src_unit_r = data_values[var_right]['units']
            tgt_unit_r = target_units.get(var_right, '')
            plot_data_r, plot_conf_r = _get_converted_bar_data(
                data_values[var_right]["average"],
                data_values[var_right]["confidence"],
                src_unit_r, tgt_unit_r
            )
            y_label_r = get_y_axis_label(var_right, src_unit_r, display_names, target_units)

            name_left = display_names.get(var_left) or var_left
            name_right = display_names.get(var_right) or var_right

            var_left_clean = "".join(c if c.isalnum() or c in ('_', '-') else '_' for c in var_left)
            var_right_clean = "".join(c if c.isalnum() or c in ('_', '-') else '_' for c in var_right)
            plot_num_str = f"_Plot{cfg['plot_num']}" if cfg.get('plot_num') else "_Dual"
            plot_filepath = f"{base_savefigpath}{plot_num_str}_{var_left_clean}_vs_{var_right_clean}.png"

            plot_ident = cfg.get('identifier') or get_plot_identifier(parameterspath, var_name=var_left, default='name')
            plot_tests = resolve_l3_labels(folder_path, inputpath=inputpath, identifier=plot_ident, fallback_labels=test, pair_groups=pair_groups)

            var_sort = cfg.get('sort', '')
            sort_metric = cfg.get('sort_var', '')
            sort_dir = normalize_sort_order(var_sort)
            sort_desc = 'largest to smallest' if sort_dir == 'desc' else 'smallest to largest'
            target_data = plot_data_r if sort_metric == var_right else plot_data_l
            sorted_indices, remapped_pair_groups, sort_mode = get_sorted_indices_with_pairs(
                target_data, sort_order=var_sort, pair_groups=pair_groups, inputpaths=inputpath
            )
            plot_pair_groups = remapped_pair_groups

            if sort_mode == 'full_pairs' and sort_dir is not None:
                line = f"Notice: Sorting is not available in pairs mode for Plot {cfg.get('plot_num', '')}; preserving pair group order."
                print(line)
                logs.append(line)
            elif sort_mode in ('plain', 'partial_pairs'):
                if sorted_indices != list(range(len(plot_tests))):
                    plot_tests = [plot_tests[i] for i in sorted_indices]
                    plot_data_l = [plot_data_l[i] for i in sorted_indices]
                    plot_conf_l = [plot_conf_l[i] for i in sorted_indices]
                    plot_data_r = [plot_data_r[i] for i in sorted_indices]
                    plot_conf_r = [plot_conf_r[i] for i in sorted_indices]
                if sort_mode == 'partial_pairs' and sort_dir is not None:
                    line = f"Pinned pair group(s) on the left and sorted remaining test groups for Plot {cfg.get('plot_num', '')} by '{sort_metric}' from {sort_desc}."
                    print(line)
                    logs.append(line)
                elif sort_mode == 'plain' and sort_dir is not None:
                    line = f"Sorted test groups for Plot {cfg.get('plot_num', '')} by '{sort_metric}' from {sort_desc} (left to right)."
                    print(line)
                    logs.append(line)

            notice = f"Generating dual Y-axis bar chart (Plot {cfg.get('plot_num', '')}): '{var_left}' (Left) vs '{var_right}' (Right)..."
            print(notice)
            logs.append(notice)

            diffs_l, _ = load_step22_pair_diffs(folder_path, var_left, pair_groups=plot_pair_groups, test_averages=plot_data_l, test_labels=plot_tests)
            diffs_r, _ = load_step22_pair_diffs(folder_path, var_right, pair_groups=plot_pair_groups, test_averages=plot_data_r, test_labels=plot_tests)
            show_diff_badge_l = cfg.get('pct_diff_left', False)
            show_diff_badge_r = cfg.get('pct_diff_right', False)
            if show_diff_badge_l or show_diff_badge_r:
                show_diff_badge_l = True
                show_diff_badge_r = True

            _render_and_save_dual_barchart(
                plot_data_l, plot_conf_l, plot_data_r, plot_conf_r, plot_tests,
                y_label_l, y_label_r, name_left, name_right, plot_pair_groups, plot_filepath, logs,
                diffs_by_final_idx_left=diffs_l, diffs_by_final_idx_right=diffs_r,
                show_diff_badge_left=show_diff_badge_l, show_diff_badge_right=show_diff_badge_r,
                figsize=cfg.get('figsize'), font_size=cfg.get('font_size'),
                identifier=plot_ident
            )

    #print to log file
    io.write_logfile(logpath,logs)