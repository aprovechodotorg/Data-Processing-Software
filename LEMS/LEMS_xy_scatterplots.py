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
import os
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.colors as mcolors
from matplotlib.lines import Line2D
import easygui
import LEMS_DataProcessing_IO as io
from LEMS_PairsPlotHelper import (
    DEFAULT_XY_COLORS,
    ensure_plot_selection_csv,
    load_plot_selection_csv,
    ensure_xy_plot_groups_csv,
    load_xy_plot_groups_csv,
    extract_individual_test_names,
    attach_hover_labels,
    merge_lp_cut_data_for_group,
    find_template_file,
    resolve_template_variables,
    convert_value,
    convert_uncertainty,
    load_group_uncertainties,
    get_y_axis_label,
    get_plot_dimensions_and_font,
    get_plot_identifier,
    resolve_l3_labels,
    configure_figure_save_defaults,
)


def _is_valid_number(val):
    if val is None or val == '':
        return False
    s = str(val).strip().lower()
    if s in ('nan', 'none', 'null', ''):
        return False
    try:
        f = float(val)
        return np.isfinite(f) and f != 0.0
    except (ValueError, TypeError):
        return False


def _extract_series_values(data_values, var_name, combined_info, display_names, target_units):
    """
    Returns (values_by_group, unc_by_group, unit_str, axis_label, clean_key)
    for either a single variable or an equivalent combined pair (e.g. Lambda/O2_1).
    Each entry in values_by_group[i] is a list of float-or-None per replicate j.
    """
    if combined_info:
        var_a, var_b, family, suffix = combined_info
        unit_a = data_values.get(var_a, {}).get('units', '') if var_a in data_values else ''
        unit_b = data_values.get(var_b, {}).get('units', '') if var_b in data_values else ''
        default_unit = 'lambda' if family == 'lambda' else '%'
        src_unit = unit_a or unit_b or default_unit
        tgt_unit = target_units.get(var_a) or target_units.get(var_b) or ''
        unit_str = tgt_unit if tgt_unit else src_unit

        clean_sfx = suffix.lstrip('_')
        phase_sfx = f" ({clean_sfx})" if clean_sfx else ""
        if family == 'lambda':
            default_display = f"Lambda / O2_1{phase_sfx}"
            clean_key = f"Lambda_O2_1{suffix}_combined"
        else:
            default_display = f"Oxygen Content, O2{phase_sfx}"
            clean_key = f"O2Percent{suffix}_combined"

        custom_name = display_names.get(var_a) or display_names.get(var_b)
        label_name = custom_name.strip() if custom_name and custom_name.strip() else default_display
        effective_unit = unit_str if unit_str else default_unit
        axis_label = f"{label_name} ({effective_unit})"

        raw_a = data_values[var_a]["values"] if var_a in data_values else []
        raw_b = data_values[var_b]["values"] if var_b in data_values else []
        unc_a = data_values[var_a].get("uncertainties", []) if var_a in data_values else []
        unc_b = data_values[var_b].get("uncertainties", []) if var_b in data_values else []

        num_groups = max(len(raw_a), len(raw_b))
        vals_out, uncs_out = [], []
        for i in range(num_groups):
            la = raw_a[i] if i < len(raw_a) else []
            lb = raw_b[i] if i < len(raw_b) else []
            ua = unc_a[i] if i < len(unc_a) else []
            ub = unc_b[i] if i < len(unc_b) else []
            n_reps = max(len(la), len(lb))
            v_row, u_row = [], []
            for j in range(n_reps):
                va = la[j] if j < len(la) else None
                vb = lb[j] if j < len(lb) else None
                chosen_v = None
                chosen_u = 0.0
                if _is_valid_number(va):
                    chosen_v = float(convert_value(va, src_unit, tgt_unit))
                    raw_u = ua[j] if j < len(ua) else ''
                    try:
                        cu = convert_uncertainty(raw_u, src_unit, tgt_unit)
                        chosen_u = float(cu) if cu not in ('', None) else 0.0
                    except (ValueError, TypeError):
                        chosen_u = 0.0
                elif _is_valid_number(vb):
                    chosen_v = float(convert_value(vb, src_unit, tgt_unit))
                    raw_u = ub[j] if j < len(ub) else ''
                    try:
                        cu = convert_uncertainty(raw_u, src_unit, tgt_unit)
                        chosen_u = float(cu) if cu not in ('', None) else 0.0
                    except (ValueError, TypeError):
                        chosen_u = 0.0
                v_row.append(chosen_v)
                u_row.append(chosen_u)
            vals_out.append(v_row)
            uncs_out.append(u_row)
        return vals_out, uncs_out, unit_str, axis_label, clean_key

    src_unit = data_values[var_name].get('units', '')
    tgt_unit = target_units.get(var_name, '')
    unit_str = tgt_unit if tgt_unit else src_unit
    axis_label = get_y_axis_label(var_name, src_unit, display_names, target_units)
    clean_key = "".join(c if c.isalnum() or c in ('_', '-') else '_' for c in var_name)

    raw_vals = data_values[var_name]["values"]
    raw_uncs = data_values[var_name].get("uncertainties", [])
    vals_out, uncs_out = [], []
    for i, row in enumerate(raw_vals):
        u_list = raw_uncs[i] if i < len(raw_uncs) else []
        v_row, u_row = [], []
        for j, val in enumerate(row):
            if _is_valid_number(val):
                try:
                    cv = float(convert_value(val, src_unit, tgt_unit))
                except (ValueError, TypeError):
                    cv = None
            else:
                cv = None
            raw_u = u_list[j] if j < len(u_list) else ''
            try:
                cu = convert_uncertainty(raw_u, src_unit, tgt_unit)
                cu_f = float(cu) if cu not in ('', None) else 0.0
            except (ValueError, TypeError):
                cu_f = 0.0
            v_row.append(cv)
            u_row.append(cu_f)
        vals_out.append(v_row)
        uncs_out.append(u_row)
    return vals_out, uncs_out, unit_str, axis_label, clean_key


def _compute_linear_fit(xs, ys):
    """
    Computes linear regression y = m*x + b and R^2.
    Returns (slope, intercept, r2) or None if fewer than 2 points or zero X variance.
    """
    if len(xs) < 2:
        return None
    x_arr = np.asarray(xs, dtype=float)
    y_arr = np.asarray(ys, dtype=float)
    if np.std(x_arr) == 0:
        return None
    slope, intercept = np.polyfit(x_arr, y_arr, 1)
    y_pred = slope * x_arr + intercept
    ss_res = np.sum((y_arr - y_pred) ** 2)
    ss_tot = np.sum((y_arr - np.mean(y_arr)) ** 2)
    if ss_tot == 0:
        r2 = 1.0 if ss_res == 0 else 0.0
    else:
        r2 = 1.0 - (ss_res / ss_tot)
    return float(slope), float(intercept), float(r2)


def _safe_color(color_str, fallback):
    if color_str and mcolors.is_color_like(color_str):
        return color_str
    return fallback


def _render_and_save_xy_scatter(
    x_vals_by_group, x_uncs_by_group, x_unit, x_label,
    y_vals_by_group, y_uncs_by_group, y_unit, y_label,
    test_labels, individual_test_names,
    group_cfg_by_test, group_colors,
    plot_filepath, logs,
    r2_mode='', figsize=None, font_size=10.0, show_plot=True
):
    if figsize is None:
        figsize = (8.5, 4.5)
    fig, ax = plt.subplots(figsize=figsize)
    hover_items = []

    # Accumulate points grouped by legend group name for clean legend & per-group R2
    # Preserve order of appearance
    ordered_groups = []
    grouped_series = {}  # group_name -> dict of xs, ys, xerrs, yerrs, hover, color, marker

    for i, t_label in enumerate(test_labels):
        cfg = group_cfg_by_test.get(str(t_label).strip().lower())
        if cfg is not None and not cfg.get('include', True):
            continue

        group_name = cfg['group'] if cfg else str(t_label).strip()
        default_col = DEFAULT_XY_COLORS[len(ordered_groups) % len(DEFAULT_XY_COLORS)]
        raw_color = (cfg['color'] if cfg and cfg.get('color') else group_colors.get(group_name.lower(), ''))
        color = _safe_color(raw_color, default_col)
        marker = (cfg['marker'] if cfg and cfg.get('marker') else 'o')

        x_list = x_vals_by_group[i] if i < len(x_vals_by_group) else []
        y_list = y_vals_by_group[i] if i < len(y_vals_by_group) else []
        xu_list = x_uncs_by_group[i] if i < len(x_uncs_by_group) else []
        yu_list = y_uncs_by_group[i] if i < len(y_uncs_by_group) else []
        rep_names = individual_test_names[i] if i < len(individual_test_names) else []

        n_reps = min(len(x_list), len(y_list))
        for j in range(n_reps):
            xv = x_list[j]
            yv = y_list[j]
            if xv is None or yv is None:
                continue
            xu = xu_list[j] if j < len(xu_list) else 0.0
            yu = yu_list[j] if j < len(yu_list) else 0.0
            rep_name = rep_names[j] if j < len(rep_names) else f"Test {j + 1}"

            x_unc_txt = f" ± {xu:.4g}" if xu > 0 else ""
            y_unc_txt = f" ± {yu:.4g}" if yu > 0 else ""
            x_u_sfx = f" {x_unit}" if x_unit else ""
            y_u_sfx = f" {y_unit}" if y_unit else ""
            header_txt = f"{group_name} ({t_label} — {rep_name})" if group_name != t_label else f"{t_label} — {rep_name}"
            hover_txt = (
                f"{header_txt}\n"
                f"X: {xv:.4g}{x_unc_txt}{x_u_sfx}\n"
                f"Y: {yv:.4g}{y_unc_txt}{y_u_sfx}"
            )

            # Group key keeps distinct markers separate if user intentionally chose different markers in same group
            series_key = (group_name, color, marker)
            if series_key not in grouped_series:
                ordered_groups.append(series_key)
                grouped_series[series_key] = {
                    'group_name': group_name,
                    'color': color,
                    'marker': marker,
                    'xs': [],
                    'ys': [],
                    'xerrs': [],
                    'yerrs': [],
                    'hover': [],
                }
            bucket = grouped_series[series_key]
            bucket['xs'].append(xv)
            bucket['ys'].append(yv)
            bucket['xerrs'].append(xu)
            bucket['yerrs'].append(yu)
            bucket['hover'].append(hover_txt)

    all_xs = []
    all_ys = []
    legend_handles = []
    per_group_points = {}  # group_name -> {'xs': [], 'ys': [], 'color': str}

    for series_key in ordered_groups:
        bucket = grouped_series[series_key]
        xs = bucket['xs']
        ys = bucket['ys']
        xerrs = bucket['xerrs']
        yerrs = bucket['yerrs']
        color = bucket['color']
        marker = bucket['marker']
        gname = bucket['group_name']

        if not xs:
            continue

        all_xs.extend(xs)
        all_ys.extend(ys)
        if gname not in per_group_points:
            per_group_points[gname] = {'xs': [], 'ys': [], 'color': color}
        per_group_points[gname]['xs'].extend(xs)
        per_group_points[gname]['ys'].extend(ys)

        try:
            sc = ax.scatter(xs, ys, color=color, marker=marker, s=45, alpha=0.88, edgecolors='#222222', linewidths=0.4, zorder=3)
        except Exception:
            sc = ax.scatter(xs, ys, color=color, marker='o', s=45, alpha=0.88, edgecolors='#222222', linewidths=0.4, zorder=3)

        has_xerr = any(u > 0 for u in xerrs)
        has_yerr = any(u > 0 for u in yerrs)
        if has_xerr or has_yerr:
            ax.errorbar(
                xs, ys,
                xerr=xerrs if has_xerr else None,
                yerr=yerrs if has_yerr else None,
                fmt='none', ecolor=color, elinewidth=1.2, capsize=3, alpha=0.6, zorder=2
            )

        hover_items.append((sc, bucket['hover'], ''))

        lbl = gname
        if r2_mode == 'group':
            fit = _compute_linear_fit(xs, ys)
            if fit is not None:
                slope, intercept, r2_val = fit
                lbl = f"{gname} (R² = {r2_val:.3f})"
        legend_handles.append(
            Line2D([0], [0], marker=marker, color='w', label=lbl,
                   markerfacecolor=color, markeredgecolor='#222222', markeredgewidth=0.4, markersize=7)
        )

    if not all_xs:
        plt.close(fig)
        line = f"Warning: No valid paired (X, Y) data points found for '{x_label}' vs '{y_label}'; skipping plot."
        print(line)
        logs.append(line)
        return None

    # Optional linear regression & R^2
    if r2_mode == 'overall':
        fit = _compute_linear_fit(all_xs, all_ys)
        if fit is not None:
            slope, intercept, r2_val = fit
            x_line = np.linspace(min(all_xs), max(all_xs), 100)
            y_line = slope * x_line + intercept
            sign = '+' if intercept >= 0 else '-'
            fit_label = f"Linear fit: y = {slope:.3g}x {sign} {abs(intercept):.3g} (R² = {r2_val:.3f})"
            ax.plot(x_line, y_line, color='#333333', linestyle='--', linewidth=1.6, zorder=4)
            legend_handles.append(Line2D([0], [0], color='#333333', linestyle='--', linewidth=1.6, label=fit_label))
    elif r2_mode == 'group':
        for gname, gdata in per_group_points.items():
            fit = _compute_linear_fit(gdata['xs'], gdata['ys'])
            if fit is not None:
                slope, intercept, _ = fit
                x_line = np.linspace(min(gdata['xs']), max(gdata['xs']), 100)
                y_line = slope * x_line + intercept
                ax.plot(x_line, y_line, color=gdata['color'], linestyle='--', linewidth=1.4, alpha=0.85, zorder=4)

    tick_font = max(6, font_size - 2)
    ax.set_xlabel(x_label, fontsize=font_size)
    ax.set_ylabel(y_label, fontsize=font_size)
    ax.tick_params(axis='both', which='major', labelsize=tick_font)
    ax.grid(True, alpha=0.4)

    if legend_handles:
        ax.legend(
            handles=legend_handles,
            fontsize=max(6, font_size - 2),
            frameon=True,
            framealpha=0.9,
            loc='best'
        )

    attach_hover_labels(fig, hover_items)
    configure_figure_save_defaults(fig, plot_filepath)
    plt.tight_layout()
    plt.savefig(plot_filepath, format="png", bbox_inches="tight")
    if show_plot:
        plt.show()
    else:
        plt.close(fig)

    line = 'Saved X-Y scatter plot at: ' + plot_filepath
    print(line)
    logs.append(line)
    return plot_filepath


def LEMS_xy_scatterplots(
    inputpath, parameterspath, groupspath, savefigpath, logpath,
    labels=None, pair_groups=None, lp_inputpath=None, templatepath=None,
    show_plot=True
):
    """
    Generates traditional X-vs-Y scatter plots of L3/L2 replicate data, colored and grouped
    using XYPlotGroups.csv and configured via PlotSelection.csv (Axis = 'X' and 'Y', optional 'R2').
    """
    folder_path = os.path.dirname(parameterspath) if parameterspath else (
        os.path.dirname(savefigpath) if savefigpath else os.path.dirname(logpath)
    )
    plt.rcParams['savefig.directory'] = folder_path

    ver = '0.1'
    timestampstring = dt.now().strftime("%Y%m%d %H:%M:%S")
    line = 'LEMS_xy_scatterplots v' + ver + '   ' + timestampstring
    print(line)
    logs = [line]

    data_values = {}
    test = []
    units = {}
    names = []
    individual_test_names = []

    for i, path in enumerate(inputpath):
        test_dir, _ = os.path.split(path)
        _, testname = os.path.split(test_dir)
        if labels is not None and i < len(labels) and str(labels[i]).strip():
            testname = str(labels[i]).strip()
        test.append(testname)

        [new_names, new_units, values, data] = io.load_L2_constant_inputs(path)
        individual_test_names.append(extract_individual_test_names(new_names, values))

        merge_lp_cut_data_for_group(path, new_names, new_units, values, data, lp_inputpath=lp_inputpath, logs=None)

        for n, name in enumerate(new_names):
            if name not in names:
                names.insert(n, name)
                units[name] = new_units[name]

    for idx_path, path in enumerate(inputpath):
        [new_names, new_units, values, data] = io.load_L2_constant_inputs(path)
        unc_values = load_group_uncertainties(
            path, fallback_names=new_names,
            num_tests=len(values.get(new_names[0], [])) if new_names else 0
        )

        line = 'loaded: ' + path
        print(line)
        logs.append(line)

        merge_lp_cut_data_for_group(
            path, new_names, new_units, values, data,
            lp_inputpath=lp_inputpath, logs=logs, uncertainties=unc_values
        )

        if idx_path == 0:
            for name in names:
                try:
                    data_values[name] = {
                        "units": units[name],
                        "values": [values[name]],
                        "uncertainties": [unc_values.get(name, [''])],
                        "average": [data["average"][name]],
                        "confidence": [data["Interval"][name]],
                        "N": [data["N"][name]],
                        "stdev": [data["stdev"][name]],
                        "High Tier": [data["High Tier"][name]],
                        "Low Tier": [data["Low Tier"][name]],
                        "COV": [data["COV"][name]],
                        "CI": [data["CI"][name]],
                    }
                except Exception:
                    data_values[name] = {
                        "units": units.get(name, ''),
                        "values": [['']],
                        "uncertainties": [['']],
                        "average": [''],
                        "confidence": [''],
                        "N": [''],
                        "stdev": [''],
                        "High Tier": [''],
                        "Low Tier": [''],
                        "COV": [''],
                        "CI": [''],
                    }
        else:
            for name in names:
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
                except Exception:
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

    # Resolve custom template variables
    if templatepath is None:
        templatepath = find_template_file(folder_path)
    pairs_csv_path = os.path.join(folder_path, 'PairsUnformattedDataL2FilePaths.csv')
    if templatepath:
        resolve_template_variables(
            templatepath, inputpath, test, data_values, names, units,
            pairs_csv_path=pairs_csv_path, logs=logs
        )

    # Ensure PlotSelection.csv and load plot configs
    created_ps = ensure_plot_selection_csv(parameterspath, names, units)
    line = ('Parameter file created/updated: ' if created_ps else 'Parameters file already exists: ') + parameterspath
    print(line)
    logs.append(line)

    _, display_names, target_units, plot_configs = load_plot_selection_csv(
        parameterspath, return_plot_configs=True
    )

    # Resolve labels and ensure XYPlotGroups.csv
    default_ident = get_plot_identifier(parameterspath, default='name')
    resolved_labels = resolve_l3_labels(
        folder_path, inputpath=inputpath, identifier=default_ident,
        fallback_labels=test, pair_groups=pair_groups
    )

    created_grp = ensure_xy_plot_groups_csv(groupspath, resolved_labels, pair_groups=pair_groups)
    line = ('X-Y plot groups config created/updated: ' if created_grp else 'X-Y plot groups config loaded: ') + groupspath
    print(line)
    logs.append(line)

    group_cfg_by_test, group_colors = load_xy_plot_groups_csv(groupspath)

    xy_configs = [cfg for cfg in plot_configs if cfg.get('type') == 'xy']

    # Interactive fallback if no X/Y pairs are configured in PlotSelection.csv yet
    if not xy_configs:
        notice = (
            "No X-Y pairs (Axis='X' and Axis='Y' with Plotted=1) found in PlotSelection.csv. "
            "Prompting for interactive X and Y variable selection..."
        )
        print(notice)
        logs.append(notice)

        choices = list(data_values.keys())
        sel_x = easygui.choicebox("Select a variable for the X-axis", title="X-Y Scatter Plot", choices=choices)
        if sel_x is None:
            line = 'X-axis variable selection cancelled by user.'
            print(line)
            logs.append(line)
            io.write_logfile(logpath, logs)
            return []

        sel_y = easygui.choicebox("Select a variable for the Y-axis", title="X-Y Scatter Plot", choices=choices)
        if sel_y is None:
            line = 'Y-axis variable selection cancelled by user.'
            print(line)
            logs.append(line)
            io.write_logfile(logpath, logs)
            return []

        r2_choice = easygui.buttonbox(
            "Include linear regression trendline and R²?",
            title="R² Trendline Option",
            choices=["None", "Overall R²", "Per-Group R²"]
        )
        r2_mode = 'overall' if r2_choice == "Overall R²" else ('group' if r2_choice == "Per-Group R²" else '')

        figsize, font_size = get_plot_dimensions_and_font(parameterspath, var_name=sel_y)
        xy_configs = [{
            'type': 'xy',
            'plot_num': '',
            'x': sel_x,
            'x_combined': None,
            'y': sel_y,
            'y_combined': None,
            'r2': r2_mode,
            'figsize': figsize,
            'font_size': font_size,
            'identifier': default_ident,
        }]

    saved_paths = []
    for cfg in xy_configs:
        x_var = cfg['x']
        y_var = cfg['y']
        x_comb = cfg.get('x_combined')
        y_comb = cfg.get('y_combined')

        if not x_comb and x_var not in data_values:
            line = f"Notice: X variable '{x_var}' selected in PlotSelection.csv not found in data; skipping."
            print(line)
            logs.append(line)
            continue
        if not y_comb and y_var not in data_values:
            line = f"Notice: Y variable '{y_var}' selected in PlotSelection.csv not found in data; skipping."
            print(line)
            logs.append(line)
            continue

        x_vals, x_uncs, x_unit, x_label, x_clean = _extract_series_values(
            data_values, x_var, x_comb, display_names, target_units
        )
        y_vals, y_uncs, y_unit, y_label, y_clean = _extract_series_values(
            data_values, y_var, y_comb, display_names, target_units
        )

        plot_ident = cfg.get('identifier') or default_ident
        plot_labels = resolve_l3_labels(
            folder_path, inputpath=inputpath, identifier=plot_ident,
            fallback_labels=test, pair_groups=pair_groups
        )

        p_num = cfg.get('plot_num', '')
        if p_num:
            plot_filepath = f"{savefigpath}_Plot{p_num}_{x_clean}_vs_{y_clean}.png"
        else:
            plot_filepath = f"{savefigpath}_{x_clean}_vs_{y_clean}.png"

        figsize, font_size = get_plot_dimensions_and_font(parameterspath, var_name=y_var, plot_config=cfg)
        out = _render_and_save_xy_scatter(
            x_vals, x_uncs, x_unit, x_label,
            y_vals, y_uncs, y_unit, y_label,
            plot_labels, individual_test_names,
            group_cfg_by_test, group_colors,
            plot_filepath, logs,
            r2_mode=cfg.get('r2', ''),
            figsize=figsize,
            font_size=font_size,
            show_plot=show_plot
        )
        if out:
            saved_paths.append(out)

    io.write_logfile(logpath, logs)
    return saved_paths
