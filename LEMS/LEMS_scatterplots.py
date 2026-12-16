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
import easygui
from easygui import choicebox
from LEMS_PairsPlotHelper import (
    format_plot_labels,
    apply_pair_shading,
    get_pair_header_top_margin,
    extract_individual_test_names,
    attach_hover_labels,
    merge_lp_cut_data_for_group,
    load_step22_pair_diffs,
    draw_pair_percent_diffs,
    load_plot_selection_csv,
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
def LEMS_scatterplots(inputpath, savefigpath, logpath, labels=None, pair_groups=None, lp_inputpath=None, parameterspath=None, templatepath=None):
    # Set the default save directory for GUI interface of matplotlib
    folder_path = os.path.dirname(parameterspath) if parameterspath else (os.path.dirname(savefigpath) if savefigpath else os.path.dirname(logpath))
    plt.rcParams['savefig.directory'] = folder_path

    ver = '0.1'

    timestampobject = dt.now()  # get timestamp from operating system for log file
    timestampstring = timestampobject.strftime("%Y%m%d %H:%M:%S")

    line = 'LEMS_scatterplots v' + ver + '   ' + timestampstring  # Add to log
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
    folder_path = os.path.dirname(savefigpath)
    if templatepath is None:
        templatepath = find_template_file(folder_path)
    pairs_csv_path = os.path.join(folder_path, 'PairsUnformattedDataL2FilePaths.csv')
    if templatepath:
        resolve_template_variables(templatepath, inputpath, test, data_values, names, units, pairs_csv_path=pairs_csv_path, logs=logs)

    # Load display names and units from PlotSelection.csv if available
    display_names = {}
    target_units = {}
    if parameterspath and os.path.isfile(parameterspath):
        _, display_names, target_units = load_plot_selection_csv(parameterspath)
    else:
        plot_sel_cand = os.path.join(folder_path, 'PlotSelection.csv')
        if os.path.isfile(plot_sel_cand):
            _, display_names, target_units = load_plot_selection_csv(plot_sel_cand)

    selected_variable = easygui.choicebox("Select a variable to compare", choices=list(data_values.keys()))
    if selected_variable is None:
        line = 'Variable selection cancelled by user.'
        print(line)
        logs.append(line)
        io.write_logfile(logpath, logs)
        return

    src_unit = data_values[selected_variable].get('units', '')
    tgt_unit = target_units.get(selected_variable, '')
    unit_str = tgt_unit if tgt_unit else src_unit
    y_label = get_y_axis_label(selected_variable, src_unit, display_names, target_units)

    raw_data = data_values[selected_variable]["values"]
    raw_unc = data_values[selected_variable].get("uncertainties", [])
    selected_data = []
    selected_unc = []
    for odx in range(len(raw_data)):
        row = []
        unc_row = []
        u_list = raw_unc[odx] if odx < len(raw_unc) else []
        for idx in range(len(raw_data[odx])):
            val = raw_data[odx][idx]
            u_val = u_list[idx] if idx < len(u_list) else ''
            try:
                cval = convert_value(val, src_unit, tgt_unit)
                row.append(float(cval))
            except:
                row.append(0.0)
            try:
                cu = convert_uncertainty(u_val, src_unit, tgt_unit)
                unc_row.append(float(cu) if cu not in ('', None) else 0.0)
            except:
                unc_row.append(0.0)
        selected_data.append(row)
        selected_unc.append(unc_row)

    plot_sel_path = parameterspath if parameterspath else os.path.join(folder_path, 'PlotSelection.csv')
    identifier = get_plot_identifier(plot_sel_path, var_name=selected_variable, default='name')
    test = resolve_l3_labels(folder_path, inputpath=inputpath, identifier=identifier, fallback_labels=test, pair_groups=pair_groups)

    figsize, font_size = get_plot_dimensions_and_font(plot_sel_path, var_name=selected_variable)

    fig, ax = plt.subplots(figsize=figsize)
    hover_items = []
    points_per_group = []
    test_averages = []
    for i, data_list in enumerate(selected_data):
        num_list = []
        unc_list = []
        point_labels = []
        g_names = individual_test_names[i] if i < len(individual_test_names) else []
        u_group = selected_unc[i] if i < len(selected_unc) else []
        for j, data in enumerate(data_list):
            if data != 0 and str(data).strip().lower() not in ('nan', ''):
                try:
                    val_float = float(data)
                    num_list.append(val_float)
                    u_float = u_group[j] if j < len(u_group) else 0.0
                    unc_list.append(u_float)
                    t_name = g_names[j] if j < len(g_names) else f"Test {j + 1}"
                    point_labels.append((t_name, val_float, u_float))
                except:
                    pass
        avg_y = (sum(num_list) / len(num_list)) if num_list else None
        test_averages.append(avg_y)
        points_per_group.append((num_list, unc_list, point_labels))

    # Load Step 22 pair differences
    diffs_by_final_idx, _ = load_step22_pair_diffs(folder_path, selected_variable, pair_groups=pair_groups, test_averages=test_averages, test_labels=test)

    for i, (num_list, unc_list, point_labels) in enumerate(points_per_group):
        avg_y = test_averages[i]
        if num_list and avg_y is not None:
            x_values = [i + 1] * len(num_list)
            y_values = num_list
            sc = ax.scatter(x_values, y_values, color='blue')
            if any(u > 0 for u in unc_list):
                ax.errorbar(x_values, y_values, yerr=unc_list, fmt='none', ecolor='blue', elinewidth=1.5, capsize=4, alpha=0.7)
            hover_items.append((sc, point_labels, unit_str))

            sc_avg = ax.scatter(i + 1, avg_y, color='red', marker='_', s=1000)
            group_name = test[i] if i < len(test) else f"Group {i + 1}"

            diff_lines = []
            if i in diffs_by_final_idx:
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

    show_diff_badge = False
    if os.path.isfile(plot_sel_path):
        try:
            res = load_plot_selection_csv(plot_sel_path, return_pct_diff=True)
            pct_diff_flags = res[-1] if res else {}
            show_diff_badge = pct_diff_flags.get(selected_variable, False)
        except Exception:
            show_diff_badge = False
    else:
        show_diff_badge = True

    if diffs_by_final_idx and show_diff_badge:
        draw_pair_percent_diffs(ax, diffs_by_final_idx, test_averages, x_offset=1)

    ax.set_ylabel(y_label, fontsize=font_size)
    ax.set_xlabel('Test Codes' if identifier == 'code' else 'Test Names', fontsize=font_size)

    tick_font = max(6, font_size - 2)
    #set x-ticks to be test names
    if pair_groups:
        display_labels = format_plot_labels(test, max_width=18)
        ax.set_xticks(range(1, len(test) + 1))
        ax.set_xticklabels(display_labels, rotation=45, ha='right', fontsize=tick_font)
        apply_pair_shading(ax, pair_groups, x_offset=1, num_tests=len(test))
        top_margin = get_pair_header_top_margin(ax, pair_groups, has_legend=False)
        plt.subplots_adjust(bottom=0.25, top=top_margin, left=0.1, right=0.95)
    else:
        ax.set_xticks(range(1, len(test) + 1))
        ax.set_xticklabels(test, rotation=45, ha='right', fontsize=tick_font)
        plt.subplots_adjust(bottom=0.4, top=1, left=0.03, right=1)
    ax.tick_params(axis='both', which='major', labelsize=tick_font)
    plt.grid(axis='y', alpha=0.5)

    attach_hover_labels(fig, hover_items)

    var_clean = "".join(c if c.isalnum() or c in ('_', '-') else '_' for c in selected_variable)
    savefigpath = savefigpath + '_' + var_clean + '.png'
    configure_figure_save_defaults(fig, savefigpath)
    plt.savefig(savefigpath, format="png", bbox_inches="tight")
    plt.show()


    line = 'Saved plot at: ' + savefigpath
    print(line)
    logs.append(line)

    #print to log file
    io.write_logfile(logpath,logs)

    return savefigpath, selected_variable
