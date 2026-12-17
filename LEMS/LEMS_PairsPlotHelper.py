# Helper utilities for pair-aware plotting in LEMS L3 (Steps 23-29)
import os
import csv
import math
import textwrap
import matplotlib
import matplotlib.pyplot as plt


def _resolve_unformatted_l2_path(path):
    """
    If path points to DataEntrySheetFilePaths.csv or a directory, resolve it to
    UnFormattedDataL2.csv in the same directory so paths copied from
    UnformattedDataL2FilePaths_DataEntrySheetFilePaths.csv work seamlessly.
    """
    if not path:
        return ''
    p = path.strip().strip('"')
    if os.path.basename(p).lower() == 'dataentrysheetfilepaths.csv':
        resolved = os.path.join(os.path.dirname(p), 'UnFormattedDataL2.csv')
        print(f"Note: Resolved DataEntrySheetFilePaths.csv path '{p}' -> '{resolved}'")
        return resolved
    if os.path.isdir(p):
        return os.path.join(p, 'UnFormattedDataL2.csv')
    return p


def load_pairs_csv(csv_path, identifier='name'):
    """
    Parses PairsUnformattedDataL2FilePaths.csv.

    Expected CSV columns (case-insensitive):
      - Group: test group name (e.g. US Stove VG2020)
      - Name: test description or pair group name
      - test_code: code of the test (e.g. 1B, 1R2)
      - data_key: data key or difference/pair syntax (e.g. 1B, 1R2, d1B/1R2)
      - path: path to UnFormattedDataL2.csv

    Returns:
      paths: list of UnFormattedDataL2.csv file paths (ordered)
      labels: list of test names/labels corresponding to paths
      pair_groups: list of pair group dictionaries:
              [{'name': str, 'start': int, 'end': int, 'indices': list, 'data_key': str}, ...]
              where start and end are 0-based indices into paths.
      test_groups: list of group dictionaries formed from the Group column:
              [{'name': str, 'start': int, 'end': int, 'indices': list, 'data_key': ''}, ...]
    """
    if not os.path.exists(csv_path):
        return [], [], [], []

    paths = []
    labels = []
    pair_groups = []
    test_groups = []
    current_test_group = None
    current_block_keys = {}
    all_keys_so_far = {}
    just_saw_pair_def = False

    with open(csv_path, 'r', newline='', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)
        idx = 0
        raw_rows = []
        for row in reader:
            # normalize row keys
            row_norm = {k.strip().lower(): v.strip() for k, v in row.items() if k}
            raw_rows.append(row_norm)

    # Process rows sequentially: track tests and pair definitions
    for row in raw_rows:
        path = _resolve_unformatted_l2_path(row.get('path', ''))
        name = row.get('name', '')
        test_code = row.get('test_code', '')
        data_key = row.get('data_key', '')
        group_col = row.get('group', '').strip()

        if path:
            if just_saw_pair_def:
                current_block_keys.clear()
                just_saw_pair_def = False

            paths.append(path)
            if str(identifier).strip().lower() == 'code':
                label = test_code if test_code else (name if name else f"Test {idx + 1}")
            else:
                label = name if name else (test_code if test_code else f"Test {idx + 1}")
            labels.append(label)

            if data_key:
                current_block_keys[data_key] = idx
                all_keys_so_far[data_key] = idx
            if test_code:
                current_block_keys[test_code] = idx
                all_keys_so_far[test_code] = idx

            # Track contiguous runs of identical non-empty Group values
            if group_col:
                if current_test_group and current_test_group['name'] == group_col:
                    current_test_group['end'] = idx
                    current_test_group['indices'].append(idx)
                else:
                    if current_test_group:
                        test_groups.append(current_test_group)
                    current_test_group = {
                        'name': group_col,
                        'start': idx,
                        'end': idx,
                        'indices': [idx],
                        'data_key': ''
                    }
            else:
                # Blank group becomes its own individual 1-test block
                if current_test_group:
                    test_groups.append(current_test_group)
                    current_test_group = None
                test_groups.append({
                    'name': '',
                    'start': idx,
                    'end': idx,
                    'indices': [idx],
                    'data_key': '',
                    'is_ungrouped': True
                })

            idx += 1
        elif data_key or test_code:
            raw_key = data_key or test_code
            # Match pair syntax like d1B/1R2 or 1B/1R2
            if '/' in raw_key or raw_key.lower().startswith('d'):
                just_saw_pair_def = True
                clean_key = raw_key.lstrip('dD')
                member_codes = [c.strip() for c in clean_key.split('/') if c.strip()]
                # Resolve member codes: prefer current_block_keys, fallback to all_keys_so_far
                indices = []
                for c in member_codes:
                    if c in current_block_keys:
                        indices.append(current_block_keys[c])
                    elif c in all_keys_so_far:
                        indices.append(all_keys_so_far[c])

                if indices:
                    group_name = name if name else raw_key
                    pair_groups.append({
                        'name': group_name,
                        'start': min(indices),
                        'end': max(indices),
                        'indices': indices,
                        'data_key': raw_key
                    })
                    if group_col:
                        if current_test_group:
                            test_groups.append(current_test_group)
                            current_test_group = None
                        idx_set = set(indices)
                        test_groups = [
                            g for g in test_groups
                            if not (g.get('is_ungrouped') and g.get('start') in idx_set)
                        ]
                        grp_title = group_name if group_col.lower() in ('1', 'y', 'yes', 'true', 'x') else group_col
                        existing_grp = next(
                            (g for g in test_groups if not g.get('is_ungrouped') and g.get('name') == grp_title),
                            None
                        )
                        if existing_grp is not None:
                            for i_val in indices:
                                if i_val not in existing_grp['indices']:
                                    existing_grp['indices'].append(i_val)
                            existing_grp['start'] = min(existing_grp['indices'])
                            existing_grp['end'] = max(existing_grp['indices'])
                            existing_grp.setdefault('sub_pairs', []).append({
                                'data_key': raw_key,
                                'indices': list(indices)
                            })
                        else:
                            test_groups.append({
                                'name': grp_title,
                                'start': min(indices),
                                'end': max(indices),
                                'indices': list(indices),
                                'data_key': raw_key,
                                'sub_pairs': [{'data_key': raw_key, 'indices': list(indices)}]
                            })

    if current_test_group:
        test_groups.append(current_test_group)

    return paths, labels, pair_groups, test_groups


def format_plot_labels(labels, max_width=18):
    """Wraps text in labels for cleaner display on x-axis."""
    formatted = []
    for lbl in labels:
        s = str(lbl).strip()
        if '\n' in s:
            formatted.append(s)
        else:
            wrapped = '\n'.join(textwrap.wrap(s, width=max_width))
            formatted.append(wrapped)
    return formatted


def has_pair_header_titles(pair_groups):
    """Returns True if any explicit pair/test group has a non-empty header title."""
    if not pair_groups:
        return False
    return any(
        not g.get('is_ungrouped') and str(g.get('name', '')).strip()
        for g in pair_groups
    )


def apply_pair_shading(ax, pair_groups, x_offset=1, num_tests=None, shade_color='#f2f2f2', show_titles=True, stagger_rows=None):
    """
    Applies alternating shading, divider lines, and top pair header boxes to a matplotlib Axes.

    Parameters:
      ax: matplotlib.axes.Axes
      pair_groups: list of group dicts with 'name', 'start', 'end'
      x_offset: 1 for 1-based coordinates (boxplots, scatter), 0 for 0-based coordinates (barcharts)
      num_tests: total count of tests; if None, derived from pair_groups
      shade_color: background color for alternating shaded pairs
      show_titles: whether to place group names in top header boxes
      stagger_rows: None (auto-detect collisions and stagger into 2 rows if needed),
                    1 (force single row), or 2 (force two staggered rows)
    """
    ax._pair_header_rows = 0
    ax._pair_header_top_pts = 0.0

    if not pair_groups:
        return

    explicit_groups = [g for g in pair_groups if not g.get('is_ungrouped')]
    if not explicit_groups:
        return

    if num_tests is None:
        num_tests = max(g['end'] for g in explicit_groups) + 1

    # Set x limits flush with pair boundaries
    x_min = (0 if x_offset == 0 else 1) - 0.5
    x_max = num_tests - 0.5 + (0 if x_offset == 0 else 1)
    ax.set_xlim(x_min, x_max)

    blended = matplotlib.transforms.blended_transform_factory(ax.transData, ax.transAxes)

    ax._pair_shading_spans = []
    ax._pair_shading_dividers = []

    titled_items = []

    for g_idx, group in enumerate(explicit_groups):
        start_idx = group['start']
        end_idx = group['end']
        group_name = group['name']

        x_left = (start_idx + x_offset) - 0.5
        x_right = (end_idx + x_offset) + 0.5
        x_center = (x_left + x_right) / 2.0

        # Alternating shading
        if g_idx % 2 == 0:
            span_art = ax.axvspan(x_left, x_right, facecolor=shade_color, edgecolor='none', zorder=0)
            ax._pair_shading_spans.append((span_art, x_left, x_right, shade_color))

        # Vertical divider between groups or between shaded groups and ungrouped tests
        if g_idx < len(explicit_groups) - 1 or end_idx < num_tests - 1:
            div_art = ax.axvline(x=x_right, color='#d0d0d0', linestyle='-', linewidth=1.0, zorder=1)
            ax._pair_shading_dividers.append((div_art, x_right))

        # Collect top header box info
        if show_titles and str(group_name).strip():
            box_face = '#e8e8e8' if (g_idx % 2 == 0) else '#ffffff'
            span_count = max(1, end_idx - start_idx + 1)
            wrap_width = 10 if span_count == 1 else max(16, 14 * span_count)
            wrapped_title = '\n'.join(textwrap.wrap(str(group_name), width=wrap_width)) if '\n' not in str(group_name) else str(group_name)
            titled_items.append((g_idx, x_center, wrapped_title, box_face))

    if not titled_items:
        return

    row0_y_pts = 6.0
    row0_trans = matplotlib.transforms.offset_copy(blended, fig=ax.figure, x=0, y=row0_y_pts, units='points')

    header_texts = []
    for _, x_center, wrapped_title, box_face in titled_items:
        txt = ax.text(
            x_center, 1.0, wrapped_title,
            transform=row0_trans,
            ha='center', va='bottom',
            fontsize=8.5, fontweight='bold', color='#333333',
            zorder=5,
            bbox=dict(
                boxstyle='square,pad=0.25',
                facecolor=box_face,
                edgecolor='#cccccc',
                linewidth=0.8
            )
        )
        header_texts.append(txt)

    dpi = float(ax.figure.dpi) if ax.figure is not None else 100.0
    bboxes = []
    measured_ok = False
    try:
        ax.figure.canvas.draw()
        renderer = ax.figure.canvas.get_renderer()
        for txt in header_texts:
            patch = txt.get_bbox_patch()
            bb = patch.get_window_extent(renderer) if patch is not None else txt.get_window_extent(renderer)
            bboxes.append(bb)
        measured_ok = len(bboxes) == len(header_texts)
    except Exception:
        measured_ok = False

    if not measured_ok:
        bboxes = []
        pt_to_px = dpi / 72.0
        for _, x_center, wrapped_title, _ in titled_items:
            lines = wrapped_title.splitlines() or ['']
            max_chars = max(len(line) for line in lines)
            est_w = max_chars * (8.5 * 0.62 * pt_to_px) + (8.0 * pt_to_px)
            est_h = len(lines) * (8.5 * 1.25 * pt_to_px) + (6.0 * pt_to_px)
            cx_px = ax.transData.transform((x_center, 0.0))[0]
            bboxes.append(matplotlib.transforms.Bbox.from_bounds(cx_px - est_w / 2.0, 0.0, est_w, est_h))

    if stagger_rows == 1 or len(titled_items) <= 1:
        use_stagger = False
    elif stagger_rows == 2:
        use_stagger = True
    else:
        if not measured_ok:
            use_stagger = len(titled_items) >= 2
        else:
            min_gap_px = 4.0 * dpi / 72.0
            use_stagger = any(
                bboxes[i].x1 + min_gap_px > bboxes[i + 1].x0
                for i in range(len(bboxes) - 1)
            )

    if use_stagger:
        row0_max_h_pts = max(bb.height * 72.0 / dpi for idx, bb in enumerate(bboxes) if idx % 2 == 0)
        row1_y_pts = row0_y_pts + row0_max_h_pts + 5.0
        row1_trans = matplotlib.transforms.offset_copy(blended, fig=ax.figure, x=0, y=row1_y_pts, units='points')

        for idx, txt in enumerate(header_texts):
            if idx % 2 == 1:
                txt.set_transform(row1_trans)
                x_center = titled_items[idx][1]
                ax.annotate(
                    '',
                    xy=(x_center, 1.0), xycoords=blended,
                    xytext=(x_center, 1.0), textcoords=row1_trans,
                    arrowprops=dict(arrowstyle='-', color='#b0b0b0', lw=0.8, shrinkA=0, shrinkB=0),
                    annotation_clip=False,
                    zorder=2,
                )

        row1_max_h_pts = max(bb.height * 72.0 / dpi for idx, bb in enumerate(bboxes) if idx % 2 == 1)
        ax._pair_header_rows = 2
        ax._pair_header_top_pts = row1_y_pts + row1_max_h_pts
    else:
        row0_max_h_pts = max(bb.height * 72.0 / dpi for bb in bboxes)
        ax._pair_header_rows = 1
        ax._pair_header_top_pts = row0_y_pts + row0_max_h_pts


def get_pair_header_top_margin(ax, pair_groups, has_legend=False):
    """Returns recommended figure top margin accounting for 0, 1, or 2 rows of pair header boxes."""
    rows = getattr(ax, '_pair_header_rows', 0)
    if rows == 0 and has_pair_header_titles(pair_groups):
        rows = 1

    if has_legend:
        if rows >= 2:
            return 0.72
        if rows == 1:
            return 0.80
        return 0.88

    if rows >= 2:
        return 0.76
    if rows == 1:
        return 0.82
    return 0.90


def get_pair_header_legend_y(ax, pair_groups, pad_pts=8.0):
    """
    Returns axes-fraction y coordinate for placing a legend with loc='lower left'
    cleanly above the highest pair header box (call after plt.subplots_adjust).
    """
    rows = getattr(ax, '_pair_header_rows', 0)
    if rows == 0 and has_pair_header_titles(pair_groups):
        rows = 1

    top_pts = getattr(ax, '_pair_header_top_pts', 0.0)
    axes_h_pts = ax.get_position().height * ax.figure.get_figheight() * 72.0
    if axes_h_pts > 0:
        return 1.0 + (top_pts + pad_pts) / axes_h_pts

    if rows >= 2:
        return 1.22
    if rows == 1:
        return 1.12
    return 1.03


# Unit conversion lookup table matching Step 31 (LEMS_CustomFormatted_L3.py)
UNIT_CONVERSIONS = {
    ('g/min', 'lb/hr'):   60.0 / 453.592,
    ('lb/hr', 'g/min'):   453.592 / 60.0,
    ('g',     'kg'):      0.001,
    ('kg',    'g'):       1000.0,
    ('g',     'lb'):      1.0 / 453.592,
    ('lb',    'g'):       453.592,
    ('kg',    'lb'):      1.0 / 0.45359237,
    ('lb',    'kg'):      0.45359237,
    ('mg',    'g'):       0.001,
    ('g',     'mg'):      1000.0,
    ('mg',    'kg'):      1e-6,
    ('kg',    'mg'):      1e6,
    ('mg/min','g/min'):   0.001,
    ('g/min', 'mg/min'):  1000.0,
    ('mg/hr', 'g/hr'):    0.001,
    ('g/hr',  'mg/hr'):   1000.0,
    ('kJ',    'MJ'):      0.001,
    ('MJ',    'kJ'):      1000.0,
    ('J',     'kJ'):      0.001,
    ('kJ',    'J'):       1000.0,
    ('J',     'MJ'):      1e-6,
    ('MJ',    'J'):       1e6,
    ('kJ/kg', 'MJ/kg'):   0.001,
    ('MJ/kg', 'kJ/kg'):   1000.0,
    ('W',     'kW'):      0.001,
    ('kW',    'W'):       1000.0,
    ('min',   'hr'):      1.0 / 60.0,
    ('hr',    'min'):     60.0,
    ('s',     'hr'):      1.0 / 3600.0,
    ('hr',    's'):       3600.0,
    ('s',     'min'):     1.0 / 60.0,
    ('min',   's'):       60.0,
    ('g/hr',  'lb/hr'):   1.0 / 453.592,
    ('lb/hr', 'g/hr'):    453.592,
    ('mg/MJ', 'g/MJ'):    0.001,
    ('g/MJ',  'mg/MJ'):   1000.0,
    ('mg/m3', 'ug/m3'):   1000.0,
    ('ug/m3', 'mg/m3'):   0.001,
    ('ppm',   '%'):       0.0001,
    ('%',     'ppm'):     10000.0,
}


def convert_value(val, from_units, to_units):
    """
    Apply unit conversion to a numeric value matching step 31 logic.
    Returns converted float value or original val if no conversion is needed or found.
    """
    if val is None or val == '':
        return val
    from_u = str(from_units).strip() if from_units else ''
    to_u = str(to_units).strip() if to_units else ''
    if not from_u or not to_u or from_u.lower() == to_u.lower():
        try:
            return float(val)
        except (ValueError, TypeError):
            return val
    factor = UNIT_CONVERSIONS.get((from_u, to_u))
    if factor is None:
        # Check case-insensitive / trimmed match
        from_clean = from_u.replace(' ', '').lower()
        to_clean = to_u.replace(' ', '').lower()
        for (f, t), fac in UNIT_CONVERSIONS.items():
            if f.replace(' ', '').lower() == from_clean and t.replace(' ', '').lower() == to_clean:
                factor = fac
                break
    if factor is None:
        try:
            return float(val)
        except (ValueError, TypeError):
            return val
    try:
        return float(val) * factor
    except (ValueError, TypeError):
        return val


def convert_uncertainty(val, from_units, to_units):
    """
    Apply unit conversion to an uncertainty value.
    Uses convert_value for multiplicative scaling, ensuring non-negative magnitude.
    """
    if val is None or val == '':
        return val
    try:
        converted = convert_value(val, from_units, to_units)
        return abs(float(converted))
    except (ValueError, TypeError):
        return val


def load_group_uncertainties(unformatted_path, fallback_names=None, num_tests=0):
    """
    Loads companion UnFormattedDataL2_Uncertainty.csv for a given UnFormattedDataL2.csv path.
    Returns unc_dict mapping var_name -> list of uncertainty values per test.
    If the uncertainty file does not exist, returns empty lists.
    """
    import LEMS_DataProcessing_IO as io_helper
    if not unformatted_path:
        return {}
    base, ext = os.path.splitext(unformatted_path)
    unc_path = f"{base}_Uncertainty{ext}"
    if not os.path.isfile(unc_path):
        # Case insensitive search in directory
        parent_dir = os.path.dirname(unformatted_path)
        target_name = f"{os.path.basename(base)}_Uncertainty{ext}".lower()
        if os.path.isdir(parent_dir):
            for f in os.listdir(parent_dir):
                if f.lower() == target_name:
                    unc_path = os.path.join(parent_dir, f)
                    break

    if os.path.isfile(unc_path):
        try:
            _, _, unc_vals, _ = io_helper.load_L2_constant_inputs(unc_path)
            return unc_vals if isinstance(unc_vals, dict) else {}
        except Exception as e:
            print(f"Warning: Failed to load uncertainty file '{unc_path}': {e}")
            return {}

    # Fallback if file not found
    if fallback_names and num_tests > 0:
        return {name: [''] * num_tests for name in fallback_names}
    return {}


def find_lp_file_for_path(path, lp_inputpath=None):
    """
    Finds the corresponding UnFormattedDataL2_lp.csv for a given UnFormattedDataL2.csv path.
    1. Checks adjacent UnFormattedDataL2_lp.csv in the same directory (case-insensitive).
    2. Checks lp_inputpath list for a matching group directory or normalized path.
    """
    if not path:
        return None
    parent_dir = os.path.dirname(path)
    for fname in ('UnFormattedDataL2_lp.csv', 'UnformattedDataL2_lp.csv'):
        cand = os.path.join(parent_dir, fname)
        if os.path.isfile(cand):
            return cand

    if lp_inputpath:
        norm_parent = os.path.normcase(os.path.normpath(parent_dir))
        for lp_p in lp_inputpath:
            if not lp_p:
                continue
            lp_parent = os.path.normcase(os.path.normpath(os.path.dirname(lp_p)))
            if lp_parent == norm_parent and os.path.isfile(lp_p):
                return lp_p
            if os.path.basename(lp_parent).strip().lower() == os.path.basename(norm_parent).strip().lower() and os.path.isfile(lp_p):
                return lp_p
    return None


def merge_lp_cut_data_for_group(path, new_names, new_units, values, data, lp_inputpath=None, logs=None, uncertainties=None):
    """
    Checks for an LP cut data file (UnFormattedDataL2_lp.csv) corresponding to path.
    If found, loads metrics and adds them to new_names, new_units, values, and data
    with suffix '_cut_lp'. Specifically, firepower_carbon -> firepower_carbon_cut_lp.
    Also merges per-test uncertainties into uncertainties dict if provided.
    """
    import LEMS_DataProcessing_IO as io_helper

    lp_file = find_lp_file_for_path(path, lp_inputpath)
    if not lp_file:
        return []

    line = 'loaded LP cut data: ' + lp_file
    print(line)
    if logs is not None:
        logs.append(line)

    try:
        lp_names, lp_units, lp_vals, lp_dat = io_helper.load_L2_constant_inputs(lp_file)
    except Exception as e:
        err_line = f"Warning: could not load LP cut data from {lp_file}: {e}"
        print(err_line)
        if logs is not None:
            logs.append(err_line)
        return []

    lp_unc_vals = {}
    if uncertainties is not None and isinstance(uncertainties, dict):
        lp_unc_vals = load_group_uncertainties(lp_file)

    skip_set = {
        'all outputs', 'variable_name', 'test_name', 'test_number', 'date',
        'name_of_tester', 'location', 'stove_type/model', 'general_comments',
        'high_power_comments', 'medium_power_comments', 'low_power_comments',
        'fuel_type_1', 'fuel_type_2', 'time', 'id', 'phase', 'units',
        'datenumbers', 'average', 'test_code', 'emissions outputs cut periods'
    }

    added_vars = []
    for var in lp_names:
        if not var or var.strip().lower() in skip_set:
            continue
        renamed = f"{var}_cut_lp"
        if renamed not in new_names:
            new_names.append(renamed)
        added_vars.append(renamed)

        new_units[renamed] = lp_units.get(var, '')

        val_list = lp_vals.get(var, [])
        if not isinstance(val_list, list):
            val_list = [val_list]
        values[renamed] = val_list

        if uncertainties is not None and isinstance(uncertainties, dict):
            u_list = lp_unc_vals.get(var, [''] * len(val_list))
            if not isinstance(u_list, list):
                u_list = [u_list]
            uncertainties[renamed] = u_list

        for stat in ('average', 'Interval', 'N', 'stdev', 'High Tier', 'Low Tier', 'COV', 'CI'):
            if stat in data and isinstance(data[stat], dict):
                data[stat][renamed] = lp_dat.get(stat, {}).get(var, '')

    return added_vars


def get_default_display_name(name):
    """
    Returns a standardized default display name for recognized variables,
    generalizing across cut periods and phases (e.g. LP, HP, MP, L1, etc.).
    """
    if not name:
        return ''
    clean_name = name.strip()
    lower = clean_name.lower()

    def _extract_cut_phase(prefix):
        if lower == prefix:
            return ''
        if lower.startswith(prefix + '_'):
            phase = clean_name[len(prefix) + 1:].strip()
            if phase.lower() in ('lp', 'hp', 'mp'):
                return phase.upper()
            if phase.lower().startswith('l') and phase[1:].isdigit():
                return 'L' + phase[1:]
            return phase.upper() if len(phase) <= 3 else phase.title()
        return None

    # Cut period length / duration
    phase = _extract_cut_phase('seconds_cut')
    if phase is not None:
        return f"Cut Period Length ({phase})" if phase else "Cut Period Length"

    # Firepower Carbon cut periods
    phase = _extract_cut_phase('firepower_carbon_cut')
    if phase is not None:
        return f"Firepower Carbon (Cut {phase})" if phase else "Firepower Carbon (Cut)"

    # Firepower cut periods
    phase = _extract_cut_phase('firepower_cut')
    if phase is not None:
        return f"Firepower (Cut {phase})" if phase else "Firepower (Cut)"

    return ''


DEFAULT_PLOT_WIDTH = 8.5
DEFAULT_PLOT_HEIGHT = 4.5
DEFAULT_FONT_SIZE = 10.0


def ensure_plot_selection_csv(parameterspath, names, units=None):
    """
    Checks if PlotSelection.csv exists; if not, creates it with columns:
    Variable, Plotted, Name, Units, Axis, Plot Number, Sort, Gradient, Outlier, % Diff, Width, Height, Font Size, Identifier, R2.
    If it exists, normalizes it to the exact 15-column schema:
      - Strips any phantom/empty columns or trailing junk.
      - Repairs corrupted/overflow rows.
      - Ensures Axis is 'Left'/'Right'/'X'/'Y', Plot Number is clean, and Sort/Gradient/Outlier/% Diff/Width/Height/Font Size/Identifier/R2 are preserved.
      - Appends any missing variables from names with Plotted=0.
    Returns True if created or updated with new columns/variables, False if existed unchanged.
    """
    standard_header = [
        'Variable', 'Plotted', 'Name', 'Units', 'Axis', 'Plot Number',
        'Sort', 'Gradient', 'Outlier', '% Diff', 'Width', 'Height', 'Font Size', 'Identifier', 'R2'
    ]
    if os.path.isfile(parameterspath):
        raw_rows = []
        with open(parameterspath, 'r', newline='', encoding='utf-8-sig') as f:
            reader = csv.reader(f)
            for r in reader:
                if r and any(field.strip() for field in r):
                    raw_rows.append(r)

        if not raw_rows:
            raw_rows = [standard_header]

        header = raw_rows[0]
        header_lower = [c.strip().lower() for c in header]

        col_var = header_lower.index('variable') if 'variable' in header_lower else 0
        col_plot = header_lower.index('plotted') if 'plotted' in header_lower else 1
        col_name = header_lower.index('name') if 'name' in header_lower else 2
        col_unit = None
        if 'units' in header_lower:
            col_unit = header_lower.index('units')
        elif 'unit' in header_lower:
            col_unit = header_lower.index('unit')
        else:
            col_unit = 3

        col_axis = None
        for cand in ['axis', 'y-axis', 'y axis', 'yaxis']:
            if cand in header_lower:
                col_axis = header_lower.index(cand)
                break

        col_plot_num = None
        for cand in ['plot number', 'plot_number', 'plot no', 'plot no.', 'plot num', 'plot id', 'plot']:
            if cand in header_lower:
                col_plot_num = header_lower.index(cand)
                break

        col_sort = None
        for cand in ['sort', 'sorting', 'sort order', 'sort_order']:
            if cand in header_lower:
                col_sort = header_lower.index(cand)
                break

        col_gradient = None
        for cand in ['gradient', 'gradient color', 'gradient_color', 'color gradient', 'color']:
            if cand in header_lower:
                col_gradient = header_lower.index(cand)
                break

        col_outlier = None
        for cand in ['outlier', 'outliers', 'outlier filter', 'outlier_filter', 'rejection', 'outlier rejection']:
            if cand in header_lower:
                col_outlier = header_lower.index(cand)
                break

        col_pct_diff = None
        for cand in ['% diff', '%diff', 'percent diff', 'percent difference', '% change', 'pct diff', 'diff']:
            if cand in header_lower:
                col_pct_diff = header_lower.index(cand)
                break

        col_width = None
        for cand in ['width', 'w', 'fig_width', 'plot_width', 'plot width', 'width (in)', 'width(in)']:
            if cand in header_lower:
                col_width = header_lower.index(cand)
                break

        col_height = None
        for cand in ['height', 'h', 'fig_height', 'plot_height', 'plot height', 'height (in)', 'height(in)']:
            if cand in header_lower:
                col_height = header_lower.index(cand)
                break

        col_font_size = None
        for cand in ['font size', 'font_size', 'fontsize', 'font', 'font pt', 'font_pt', 'font size (pt)', 'font size(pt)']:
            if cand in header_lower:
                col_font_size = header_lower.index(cand)
                break

        col_identifier = None
        for cand in ['identifier', 'id', 'id type', 'identifier_type', 'label_type', 'label type', 'label']:
            if cand in header_lower:
                col_identifier = header_lower.index(cand)
                break

        col_r2 = None
        for cand in ['r2', 'r^2', 'r²', 'trendline', 'regression', 'fit']:
            if cand in header_lower:
                col_r2 = header_lower.index(cand)
                break

        file_updated = False
        if header != standard_header:
            file_updated = True

        clean_rows = []
        existing_vars = set()

        for r in raw_rows[1:]:
            var_name = r[col_var].strip() if len(r) > col_var else ''
            disp_name = r[col_name].strip() if col_name is not None and len(r) > col_name else ''
            if (not var_name and not disp_name) or var_name.lower() in ('variable',):
                continue

            plotted = r[col_plot].strip() if len(r) > col_plot else '0'
            if plotted not in ('0', '1'):
                plotted = '1' if plotted.lower() in ('true', 'yes', '1') else '0'

            u = r[col_unit].strip() if col_unit is not None and len(r) > col_unit else ''

            # Axis determination
            axis = 'Left'
            if col_axis is not None and len(r) > col_axis:
                cand_axis = r[col_axis].strip().lower()
                if cand_axis in ('right', 'r'):
                    axis = 'Right'
                elif cand_axis in ('left', 'l'):
                    axis = 'Left'
                elif cand_axis in ('x', 'x-axis', 'x axis', 'xaxis'):
                    axis = 'X'
                elif cand_axis in ('y', 'y-axis', 'y axis', 'yaxis'):
                    axis = 'Y'

            # Plot number determination
            plot_num = ''
            if col_plot_num is not None and len(r) > col_plot_num:
                cand_pnum = r[col_plot_num].strip()
                if cand_pnum and cand_pnum.lower() not in ('left', 'right', 'x', 'y', '0', 'none', 'nan', 'null'):
                    plot_num = cand_pnum

            # Sort determination
            sort_val = ''
            if col_sort is not None and len(r) > col_sort:
                cand_sort = r[col_sort].strip()
                sort_dir = normalize_sort_order(cand_sort)
                if sort_dir == 'asc':
                    sort_val = 'Smallest'
                elif sort_dir == 'desc':
                    sort_val = 'Largest'
                elif cand_sort and cand_sort.lower() not in ('0', 'none', 'nan', 'null', 'no'):
                    sort_val = cand_sort.capitalize()

            # Gradient determination
            gradient_val = ''
            if col_gradient is not None and len(r) > col_gradient:
                cand_grad = r[col_gradient].strip()
                if cand_grad and cand_grad.lower() not in ('0', 'none', 'nan', 'null', 'no'):
                    gradient_val = cand_grad.capitalize()

            # Outlier determination
            outlier_val = ''
            if col_outlier is not None and len(r) > col_outlier:
                cand_out = r[col_outlier].strip()
                if cand_out and cand_out.lower() not in ('0', 'none', 'nan', 'null', 'no'):
                    outlier_val = cand_out

            # % Diff determination
            pct_diff_val = ''
            if col_pct_diff is not None and len(r) > col_pct_diff:
                cand_pdiff = r[col_pct_diff].strip()
                if cand_pdiff in ('1', '0'):
                    pct_diff_val = cand_pdiff
                elif cand_pdiff.lower() in ('true', 'yes', 'y', 'on'):
                    pct_diff_val = '1'
                elif cand_pdiff.lower() in ('false', 'no', 'n', 'off'):
                    pct_diff_val = '0'

            # Width determination
            width_val = ''
            if col_width is not None and len(r) > col_width:
                cand_w = r[col_width].strip()
                if cand_w and cand_w.lower() not in ('0', 'none', 'nan', 'null', 'no'):
                    width_val = cand_w

            # Height determination
            height_val = ''
            if col_height is not None and len(r) > col_height:
                cand_h = r[col_height].strip()
                if cand_h and cand_h.lower() not in ('0', 'none', 'nan', 'null', 'no'):
                    height_val = cand_h

            # Font Size determination
            font_val = ''
            if col_font_size is not None and len(r) > col_font_size:
                cand_fs = r[col_font_size].strip()
                if cand_fs and cand_fs.lower() not in ('0', 'none', 'nan', 'null', 'no'):
                    font_val = cand_fs

            # Identifier determination
            identifier_val = ''
            if col_identifier is not None and len(r) > col_identifier:
                cand_id = r[col_identifier].strip()
                if cand_id:
                    identifier_val = cand_id

            # R2 determination
            r2_val = ''
            if col_r2 is not None and len(r) > col_r2:
                cand_r2 = r[col_r2].strip().lower()
                if cand_r2 in ('1', 'true', 'yes', 'y', 'on', 'overall', 'all'):
                    r2_val = 'overall'
                elif cand_r2 in ('group', 'groups', 'per_group', 'per group', 'by group'):
                    r2_val = 'group'

            # If this is the All Outputs row and dimensions/font are blank, populate system defaults
            if var_name.lower() in ('all outputs', 'all_outputs'):
                if not width_val:
                    width_val = str(DEFAULT_PLOT_WIDTH)
                if not height_val:
                    height_val = str(DEFAULT_PLOT_HEIGHT)
                if not font_val:
                    font_val = str(int(DEFAULT_FONT_SIZE) if DEFAULT_FONT_SIZE.is_integer() else DEFAULT_FONT_SIZE)

            expected_row = [
                var_name, plotted, disp_name, u, axis, plot_num,
                sort_val, gradient_val, outlier_val, pct_diff_val,
                width_val, height_val, font_val, identifier_val, r2_val
            ]
            if len(r) != 15 or r[:15] != expected_row:
                file_updated = True

            clean_rows.append(expected_row)
            if var_name:
                existing_vars.add(var_name.lower())
            if disp_name:
                existing_vars.add(disp_name.lower())

        for name in names:
            if name != 'time' and name != 'seconds' and name != 'ID' and name.strip().lower() not in existing_vars:
                u_val = units.get(name, '') if units else ''
                disp_name = get_default_display_name(name)
                clean_rows.append([name, '0', disp_name, u_val, 'Left', '', '', '', '', '', '', '', '', '', ''])
                existing_vars.add(name.strip().lower())
                file_updated = True

        if file_updated:
            with open(parameterspath, 'w', newline='', encoding='utf-8') as csvfile:
                writer = csv.writer(csvfile)
                writer.writerow(standard_header)
                writer.writerows(clean_rows)
            return True
        return False

    var = ['Variable']
    for name in names:
        if name != 'time' and name != 'seconds' and name != 'ID':
            var.append(name)
    rows = [standard_header]
    rows.append(['All Outputs', '0', '', 'units', 'Left', '', '', '', '', '', str(DEFAULT_PLOT_WIDTH), str(DEFAULT_PLOT_HEIGHT), str(int(DEFAULT_FONT_SIZE) if DEFAULT_FONT_SIZE.is_integer() else DEFAULT_FONT_SIZE), 'name', ''])
    for v in var[1:]:
        u = units.get(v, '') if units else ''
        disp_name = get_default_display_name(v)
        rows.append([v, '0', disp_name, u, 'Left', '', '', '', '', '', '', '', '', '', ''])
    with open(parameterspath, 'w', newline='', encoding='utf-8') as csvfile:
        writer = csv.writer(csvfile)
        writer.writerows(rows)
    return True


def find_equivalent_metric_pairs(plotnames):
    """
    Identifies pairs of equivalent metrics in plotnames:
      - Lambda & O2_1 (with matching phase suffix, e.g. '', '_hp', '_lp', '_mp', '_L1', etc.)
      - SenO2Percent & O2_1_per (with matching phase suffix)
    Returns list of tuples: (var_primary, var_secondary, family, suffix)
    """
    pairs = []
    name_map = {name.strip().lower(): name for name in plotnames}

    # Family 1: Lambda & O2_1
    for name in plotnames:
        lower_name = name.strip().lower()
        if lower_name.startswith('lambda'):
            suffix = lower_name[6:]  # part after 'lambda'
            target_key = f"o2_1{suffix}"
            if target_key in name_map:
                o2_name = name_map[target_key]
                pairs.append((name, o2_name, 'lambda', suffix))

    # Family 2: SenO2Percent & O2_1_per
    for name in plotnames:
        lower_name = name.strip().lower()
        if lower_name.startswith('seno2percent'):
            suffix = lower_name[12:]  # part after 'seno2percent'
            target_key = f"o2_1_per{suffix}"
            if target_key in name_map:
                o2_name = name_map[target_key]
                pairs.append((name, o2_name, 'o2_percent', suffix))

    return pairs

_find_equivalent_metric_pairs = find_equivalent_metric_pairs


def _group_axis_variables(var_list):
    """
    Groups variables in var_list, identifying equivalent metric pairs
    (e.g. Lambda & O2_1, or SenO2Percent & O2_1_per).
    Returns a list of items, where each item is either:
      - ('single', var_name)
      - ('combined', var_a, var_b, family, suffix)
    """
    pairs = find_equivalent_metric_pairs(var_list)
    consumed = set()
    grouped = []
    for var_a, var_b, family, suffix in pairs:
        grouped.append(('combined', var_a, var_b, family, suffix))
        consumed.add(var_a)
        consumed.add(var_b)
    for v in var_list:
        if v not in consumed:
            grouped.append(('single', v))
    return grouped


def load_plot_selection_csv(parameterspath, return_plot_configs=False, return_sort=False, return_pct_diff=False):
    """
    Reads PlotSelection.csv.
    Returns:
      plotnames: list of variable names selected to be plotted (Plotted == 1)
      display_names: dict mapping variable name -> display name (from Name column, or empty string)
      target_units: dict mapping variable name -> target units (from Units column, or empty string)
      plot_configs (if return_plot_configs=True): list of plot config dicts for rendering:
        - {'type': 'dual', 'plot_num': str, 'left': var_left, 'right': var_right, 'sort': str, 'sort_var': str,
           'gradient_left': str, 'gradient_right': str, 'outlier_left': str, 'outlier_right': str,
           'pct_diff_left': bool, 'pct_diff_right': bool}
        - {'type': 'single', 'plot_num': str, 'variable': var, 'axis': str, 'sort': str, 'gradient': str,
           'outlier': str, 'pct_diff': bool}
      sort_orders (if return_sort=True): dict mapping variable name -> sort order (e.g. 'Smallest' or 'Largest')
      pct_diff_flags (if return_pct_diff=True): dict mapping variable name -> bool (% Diff enabled)
    """
    plotnames = []
    display_names = {}
    target_units = {}
    sort_orders = {}
    gradient_colors = {}
    outlier_filters = {}
    pct_diff_flags = {}
    plot_configs = []
    if not os.path.isfile(parameterspath):
        res = [plotnames, display_names, target_units]
        if return_plot_configs:
            res.append(plot_configs)
        if return_sort:
            res.append(sort_orders)
        if return_pct_diff:
            res.append(pct_diff_flags)
        return tuple(res)

    grouped_numbered = {}  # plot_num -> {'left': [], 'right': [], 'x': [], 'y': []}
    ordered_plot_nums = []
    unnumbered = []
    unnumbered_x = []
    unnumbered_y = []
    plot_item_meta = {}
    plotted_vars = set()

    with open(parameterspath, 'r', newline='', encoding='utf-8-sig') as f:
        reader = csv.reader(f)
        header_row = None
        col_var = 0
        col_plot = 1
        col_name = 2
        col_unit = 3
        col_axis = None
        col_plot_num = None
        col_sort = None
        col_gradient = None
        col_outlier = None
        col_pct_diff = None
        col_width = None
        col_height = None
        col_font_size = None
        col_identifier = None
        col_r2 = None

        global_width = DEFAULT_PLOT_WIDTH
        global_height = DEFAULT_PLOT_HEIGHT
        global_font_size = DEFAULT_FONT_SIZE
        global_identifier = 'name'
        global_r2 = ''
        custom_widths = {}
        custom_heights = {}
        custom_font_sizes = {}
        custom_identifiers = {}

        for row in reader:
            if not row or not any(field.strip() for field in row):
                continue
            name = row[0].strip()
            if header_row is None:
                # First non-empty row: check if header
                if name.lower() == 'variable':
                    header_row = [c.strip().lower() for c in row]
                    if 'variable' in header_row:
                        col_var = header_row.index('variable')
                    if 'plotted' in header_row:
                        col_plot = header_row.index('plotted')
                    if 'name' in header_row:
                        col_name = header_row.index('name')
                    if 'units' in header_row:
                        col_unit = header_row.index('units')
                    elif 'unit' in header_row:
                        col_unit = header_row.index('unit')
                    else:
                        col_unit = 3 if len(header_row) > 3 else None

                    for cand in ['axis', 'y-axis', 'y axis', 'yaxis']:
                        if cand in header_row:
                            col_axis = header_row.index(cand)
                            break

                    for cand in ['plot number', 'plot_number', 'plot no', 'plot no.', 'plot num', 'plot id', 'plot']:
                        if cand in header_row:
                            col_plot_num = header_row.index(cand)
                            break

                    for cand in ['sort', 'sorting', 'sort order', 'sort_order']:
                        if cand in header_row:
                            col_sort = header_row.index(cand)
                            break

                    for cand in ['gradient', 'gradient color', 'gradient_color', 'color gradient', 'color']:
                        if cand in header_row:
                            col_gradient = header_row.index(cand)
                            break

                    for cand in ['outlier', 'outliers', 'outlier filter', 'outlier_filter', 'rejection', 'outlier rejection']:
                        if cand in header_row:
                            col_outlier = header_row.index(cand)
                            break

                    for cand in ['% diff', '%diff', 'percent diff', 'percent difference', '% change', 'pct diff', 'diff']:
                        if cand in header_row:
                            col_pct_diff = header_row.index(cand)
                            break

                    col_width = None
                    for cand in ['width', 'w', 'fig_width', 'plot_width', 'plot width', 'width (in)', 'width(in)']:
                        if cand in header_row:
                            col_width = header_row.index(cand)
                            break

                    col_height = None
                    for cand in ['height', 'h', 'fig_height', 'plot_height', 'plot height', 'height (in)', 'height(in)']:
                        if cand in header_row:
                            col_height = header_row.index(cand)
                            break

                    col_font_size = None
                    for cand in ['font size', 'font_size', 'fontsize', 'font', 'font pt', 'font_pt', 'font size (pt)', 'font size(pt)']:
                        if cand in header_row:
                            col_font_size = header_row.index(cand)
                            break

                    col_identifier = None
                    for cand in ['identifier', 'id', 'id type', 'identifier_type', 'label_type', 'label type', 'label']:
                        if cand in header_row:
                            col_identifier = header_row.index(cand)
                            break

                    col_r2 = None
                    for cand in ['r2', 'r^2', 'r²', 'trendline', 'regression', 'fit']:
                        if cand in header_row:
                            col_r2 = header_row.index(cand)
                            break
                    continue
                else:
                    header_row = []

            var_name = row[col_var].strip() if len(row) > col_var else ''
            disp_name = row[col_name].strip() if col_name is not None and len(row) > col_name else ''
            if not var_name and not disp_name:
                continue

            var_key = var_name if var_name else disp_name

            plotted_val = row[col_plot].strip() if len(row) > col_plot else '0'
            t_unit = row[col_unit].strip() if col_unit is not None and len(row) > col_unit else ''

            axis_val = row[col_axis].strip() if col_axis is not None and len(row) > col_axis else ''
            axis_low = axis_val.lower()
            if axis_low in ('right', 'r'):
                axis = 'Right'
            elif axis_low in ('x', 'x-axis', 'x axis', 'xaxis'):
                axis = 'X'
            elif axis_low in ('y', 'y-axis', 'y axis', 'yaxis'):
                axis = 'Y'
            else:
                axis = 'Left'

            p_num = row[col_plot_num].strip() if col_plot_num is not None and len(row) > col_plot_num else ''
            if p_num and p_num.lower() in ('0', 'none', 'nan', 'null', 'left', 'right', 'x', 'y'):
                p_num = ''

            sort_val = row[col_sort].strip() if col_sort is not None and len(row) > col_sort else ''
            if sort_val and sort_val.lower() in ('0', 'none', 'nan', 'null', 'no'):
                sort_val = ''

            gradient_val = row[col_gradient].strip() if col_gradient is not None and len(row) > col_gradient else ''
            if gradient_val and gradient_val.lower() in ('0', 'none', 'nan', 'null', 'no'):
                gradient_val = ''

            outlier_val = row[col_outlier].strip() if col_outlier is not None and len(row) > col_outlier else ''
            if outlier_val and outlier_val.lower() in ('0', 'none', 'nan', 'null', 'no'):
                outlier_val = ''

            pct_diff_val = row[col_pct_diff].strip() if col_pct_diff is not None and len(row) > col_pct_diff else ''
            is_pct_diff = pct_diff_val.lower() in ('1', 'true', 'yes', 'y', 'on')

            # Width, Height, Font Size determination
            w_str = row[col_width].strip() if col_width is not None and len(row) > col_width else ''
            h_str = row[col_height].strip() if col_height is not None and len(row) > col_height else ''
            fs_str = row[col_font_size].strip() if col_font_size is not None and len(row) > col_font_size else ''

            # Identifier determination
            id_str = row[col_identifier].strip() if col_identifier is not None and len(row) > col_identifier else ''
            row_ident = id_str.lower() if id_str.lower() in ('code', 'name') else ''

            # R2 determination
            r2_raw = row[col_r2].strip().lower() if col_r2 is not None and len(row) > col_r2 else ''
            if r2_raw in ('1', 'true', 'yes', 'y', 'on', 'overall', 'all'):
                row_r2 = 'overall'
            elif r2_raw in ('group', 'groups', 'per_group', 'per group', 'by group'):
                row_r2 = 'group'
            else:
                row_r2 = ''

            def _to_pos_float(v):
                if not v:
                    return None
                try:
                    f = float(v)
                    return f if f > 0 else None
                except (ValueError, TypeError):
                    return None

            row_w = _to_pos_float(w_str)
            row_h = _to_pos_float(h_str)
            row_fs = _to_pos_float(fs_str)

            if var_name.lower() in ('all outputs', 'all_outputs', '__default__', 'default'):
                if row_w is not None:
                    global_width = row_w
                if row_h is not None:
                    global_height = row_h
                if row_fs is not None:
                    global_font_size = row_fs
                if row_ident:
                    global_identifier = row_ident
                if row_r2:
                    global_r2 = row_r2

            if row_ident:
                custom_identifiers[var_key] = row_ident
                if var_name:
                    custom_identifiers[var_name] = row_ident
                if disp_name:
                    custom_identifiers[disp_name] = row_ident

            if row_w is not None:
                custom_widths[var_key] = row_w
                if var_name:
                    custom_widths[var_name] = row_w
                if disp_name:
                    custom_widths[disp_name] = row_w
            if row_h is not None:
                custom_heights[var_key] = row_h
                if var_name:
                    custom_heights[var_name] = row_h
                if disp_name:
                    custom_heights[disp_name] = row_h
            if row_fs is not None:
                custom_font_sizes[var_key] = row_fs
                if var_name:
                    custom_font_sizes[var_name] = row_fs
                if disp_name:
                    custom_font_sizes[disp_name] = row_fs

            row_meta = {
                'var_key': var_key,
                'var_name': var_name,
                'disp_name': disp_name if disp_name else var_key,
                'target_unit': t_unit,
                'axis': axis,
                'plot_num': p_num,
                'sort': sort_val,
                'gradient': gradient_val,
                'outlier': outlier_val,
                'pct_diff': is_pct_diff,
                'width': row_w,
                'height': row_h,
                'font_size': row_fs,
                'identifier': row_ident or global_identifier,
                'r2': row_r2,
            }

            if plotted_val == '1':
                if axis in ('Left', 'Right'):
                    plotnames.append(var_key)
                plotted_vars.add(var_key)
                if var_name:
                    plotted_vars.add(var_name)
                if disp_name:
                    plotted_vars.add(disp_name)

                if p_num:
                    if p_num not in grouped_numbered:
                        grouped_numbered[p_num] = {'left': [], 'right': [], 'x': [], 'y': []}
                        ordered_plot_nums.append(p_num)
                    if axis == 'Right':
                        grouped_numbered[p_num]['right'].append(var_key)
                    elif axis == 'X':
                        grouped_numbered[p_num]['x'].append(var_key)
                    elif axis == 'Y':
                        grouped_numbered[p_num]['y'].append(var_key)
                    else:
                        grouped_numbered[p_num]['left'].append(var_key)

                    for key in [(p_num, axis, var_key), (p_num, var_key)]:
                        plot_item_meta[key] = row_meta
                    if var_name:
                        plot_item_meta[(p_num, axis, var_name)] = row_meta
                        plot_item_meta[(p_num, var_name)] = row_meta
                    if disp_name:
                        plot_item_meta[(p_num, axis, disp_name)] = row_meta
                        plot_item_meta[(p_num, disp_name)] = row_meta
                else:
                    if axis == 'X':
                        unnumbered_x.append(row_meta)
                    elif axis == 'Y':
                        unnumbered_y.append(row_meta)
                    else:
                        unnumbered.append(row_meta)

                display_names[var_key] = disp_name if disp_name else var_key
                target_units[var_key] = t_unit
                if sort_val:
                    sort_orders[var_key] = sort_val
                elif var_key not in sort_orders:
                    sort_orders[var_key] = ''

                if gradient_val:
                    gradient_colors[var_key] = gradient_val
                elif var_key not in gradient_colors:
                    gradient_colors[var_key] = ''

                if outlier_val:
                    outlier_filters[var_key] = outlier_val
                elif var_key not in outlier_filters:
                    outlier_filters[var_key] = ''

                pct_diff_flags[var_key] = is_pct_diff
                if var_name:
                    pct_diff_flags[var_name] = is_pct_diff
                if disp_name:
                    pct_diff_flags[disp_name] = is_pct_diff

                if row_w is not None:
                    custom_widths[var_key] = row_w
                    if var_name:
                        custom_widths[var_name] = row_w
                    if disp_name:
                        custom_widths[disp_name] = row_w
                if row_h is not None:
                    custom_heights[var_key] = row_h
                    if var_name:
                        custom_heights[var_name] = row_h
                    if disp_name:
                        custom_heights[disp_name] = row_h
                if row_fs is not None:
                    custom_font_sizes[var_key] = row_fs
                    if var_name:
                        custom_font_sizes[var_name] = row_fs
                    if disp_name:
                        custom_font_sizes[disp_name] = row_fs
            else:
                # Unplotted row: only populate defaults for variables not yet plotted
                if var_key not in plotted_vars:
                    if var_key not in display_names:
                        display_names[var_key] = disp_name if disp_name else var_key
                    if var_key not in target_units and t_unit:
                        target_units[var_key] = t_unit
                    if var_key not in sort_orders and sort_val:
                        sort_orders[var_key] = sort_val
                    if var_key not in gradient_colors and gradient_val:
                        gradient_colors[var_key] = gradient_val
                    if var_key not in outlier_filters and outlier_val:
                        outlier_filters[var_key] = outlier_val
                    if var_key not in pct_diff_flags:
                        pct_diff_flags[var_key] = False
                        if var_name:
                            pct_diff_flags[var_name] = False
                        if disp_name:
                            pct_diff_flags[disp_name] = False
                    if row_w is not None and var_key not in custom_widths:
                        custom_widths[var_key] = row_w
                    if row_h is not None and var_key not in custom_heights:
                        custom_heights[var_key] = row_h
                    if row_fs is not None and var_key not in custom_font_sizes:
                        custom_font_sizes[var_key] = row_fs

    # Build plot_configs
    # 1. Numbered plots
    for p_num in ordered_plot_nums:
        group = grouped_numbered[p_num]
        lefts = group['left']
        rights = group['right']
        if lefts and rights:
            left_items = _group_axis_variables(lefts)
            right_items = _group_axis_variables(rights)
            # Dual Y-axis plot(s) for this plot number
            for l_item in left_items:
                for r_item in right_items:
                    if l_item[0] == 'combined':
                        _, l_var_a, l_var_b, l_family, l_suffix = l_item
                        l_var = l_var_a
                        left_combined = (l_var_a, l_var_b, l_family, l_suffix)
                        meta_la = plot_item_meta.get((p_num, 'Left', l_var_a)) or plot_item_meta.get((p_num, l_var_a)) or {}
                        meta_lb = plot_item_meta.get((p_num, 'Left', l_var_b)) or plot_item_meta.get((p_num, l_var_b)) or {}
                        sort_l = ((meta_la.get('sort') or meta_lb.get('sort') or '') if ('sort' in meta_la or 'sort' in meta_lb) else (sort_orders.get(l_var_a, '') or sort_orders.get(l_var_b, ''))).strip()
                        pct_diff_l = meta_la.get('pct_diff', False) or meta_lb.get('pct_diff', False) or pct_diff_flags.get(l_var_a, False) or pct_diff_flags.get(l_var_b, False)
                        grad_l = (meta_la.get('gradient') or meta_lb.get('gradient') or gradient_colors.get(l_var_a, '') or gradient_colors.get(l_var_b, '')).strip()
                        outlier_l = (meta_la.get('outlier') or meta_lb.get('outlier') or outlier_filters.get(l_var_a, '') or outlier_filters.get(l_var_b, '')).strip()
                        w_l = meta_la.get('width') or meta_lb.get('width')
                        h_l = meta_la.get('height') or meta_lb.get('height')
                        fs_l = meta_la.get('font_size') or meta_lb.get('font_size')
                    else:
                        l_var = l_item[1]
                        left_combined = None
                        meta_l = plot_item_meta.get((p_num, 'Left', l_var)) or plot_item_meta.get((p_num, l_var)) or {}
                        sort_l = (meta_l.get('sort', '') if 'sort' in meta_l else sort_orders.get(l_var, '')).strip()
                        pct_diff_l = meta_l.get('pct_diff') if 'pct_diff' in meta_l else pct_diff_flags.get(l_var, False)
                        grad_l = (meta_l.get('gradient') or gradient_colors.get(l_var, '')).strip()
                        outlier_l = (meta_l.get('outlier') or outlier_filters.get(l_var, '')).strip()
                        w_l = meta_l.get('width')
                        h_l = meta_l.get('height')
                        fs_l = meta_l.get('font_size')

                    if r_item[0] == 'combined':
                        _, r_var_a, r_var_b, r_family, r_suffix = r_item
                        r_var = r_var_a
                        right_combined = (r_var_a, r_var_b, r_family, r_suffix)
                        meta_ra = plot_item_meta.get((p_num, 'Right', r_var_a)) or plot_item_meta.get((p_num, r_var_a)) or {}
                        meta_rb = plot_item_meta.get((p_num, 'Right', r_var_b)) or plot_item_meta.get((p_num, r_var_b)) or {}
                        sort_r = ((meta_ra.get('sort') or meta_rb.get('sort') or '') if ('sort' in meta_ra or 'sort' in meta_rb) else (sort_orders.get(r_var_a, '') or sort_orders.get(r_var_b, ''))).strip()
                        pct_diff_r = meta_ra.get('pct_diff', False) or meta_rb.get('pct_diff', False) or pct_diff_flags.get(r_var_a, False) or pct_diff_flags.get(r_var_b, False)
                        grad_r = (meta_ra.get('gradient') or meta_rb.get('gradient') or gradient_colors.get(r_var_a, '') or gradient_colors.get(r_var_b, '')).strip()
                        outlier_r = (meta_ra.get('outlier') or meta_rb.get('outlier') or outlier_filters.get(r_var_a, '') or outlier_filters.get(r_var_b, '')).strip()
                        w_r = meta_ra.get('width') or meta_rb.get('width')
                        h_r = meta_ra.get('height') or meta_rb.get('height')
                        fs_r = meta_ra.get('font_size') or meta_rb.get('font_size')
                    else:
                        r_var = r_item[1]
                        right_combined = None
                        meta_r = plot_item_meta.get((p_num, 'Right', r_var)) or plot_item_meta.get((p_num, r_var)) or {}
                        sort_r = (meta_r.get('sort', '') if 'sort' in meta_r else sort_orders.get(r_var, '')).strip()
                        pct_diff_r = meta_r.get('pct_diff') if 'pct_diff' in meta_r else pct_diff_flags.get(r_var, False)
                        grad_r = (meta_r.get('gradient') or gradient_colors.get(r_var, '')).strip()
                        outlier_r = (meta_r.get('outlier') or outlier_filters.get(r_var, '')).strip()
                        w_r = meta_r.get('width')
                        h_r = meta_r.get('height')
                        fs_r = meta_r.get('font_size')

                    plot_sort = ''
                    sort_var = ''
                    dir_l = normalize_sort_order(sort_l)
                    dir_r = normalize_sort_order(sort_r)
                    if dir_l is not None:
                        plot_sort = 'Smallest' if dir_l == 'asc' else 'Largest'
                        sort_var = l_var
                    elif dir_r is not None:
                        plot_sort = 'Smallest' if dir_r == 'asc' else 'Largest'
                        sort_var = r_var

                    show_pct = pct_diff_l or pct_diff_r

                    w_d = w_l or w_r or custom_widths.get(l_var) or custom_widths.get(r_var) or global_width
                    h_d = h_l or h_r or custom_heights.get(l_var) or custom_heights.get(r_var) or global_height
                    fs_d = fs_l or fs_r or custom_font_sizes.get(l_var) or custom_font_sizes.get(r_var) or global_font_size

                    plot_configs.append({
                        'type': 'dual',
                        'plot_num': p_num,
                        'left': l_var,
                        'left_combined': left_combined,
                        'right': r_var,
                        'right_combined': right_combined,
                        'sort': plot_sort,
                        'sort_var': sort_var,
                        'gradient_left': grad_l,
                        'gradient_right': grad_r,
                        'outlier_left': outlier_l,
                        'outlier_right': outlier_r,
                        'pct_diff_left': show_pct,
                        'pct_diff_right': show_pct,
                        'width': w_d,
                        'height': h_d,
                        'figsize': (w_d, h_d),
                        'font_size': fs_d,
                        'identifier': meta_l.get('identifier') or meta_r.get('identifier') or custom_identifiers.get(l_var) or custom_identifiers.get(r_var) or global_identifier,
                    })
        elif lefts:
            left_items = _group_axis_variables(lefts)
            for l_item in left_items:
                if l_item[0] == 'combined':
                    _, l_var_a, l_var_b, l_family, l_suffix = l_item
                    l_var = l_var_a
                    l_comb = (l_var_a, l_var_b, l_family, l_suffix)
                    meta_la = plot_item_meta.get((p_num, 'Left', l_var_a)) or plot_item_meta.get((p_num, l_var_a)) or {}
                    meta_lb = plot_item_meta.get((p_num, 'Left', l_var_b)) or plot_item_meta.get((p_num, l_var_b)) or {}
                    sort_val = ((meta_la.get('sort') or meta_lb.get('sort') or '') if ('sort' in meta_la or 'sort' in meta_lb) else (sort_orders.get(l_var_a, '') or sort_orders.get(l_var_b, ''))).strip()
                    grad_val = (meta_la.get('gradient') or meta_lb.get('gradient') or gradient_colors.get(l_var_a, '') or gradient_colors.get(l_var_b, '')).strip()
                    out_val = (meta_la.get('outlier') or meta_lb.get('outlier') or outlier_filters.get(l_var_a, '') or outlier_filters.get(l_var_b, '')).strip()
                    pdiff_val = meta_la.get('pct_diff', False) or meta_lb.get('pct_diff', False) or pct_diff_flags.get(l_var_a, False) or pct_diff_flags.get(l_var_b, False)
                    w_s = meta_la.get('width') or meta_lb.get('width') or custom_widths.get(l_var) or global_width
                    h_s = meta_la.get('height') or meta_lb.get('height') or custom_heights.get(l_var) or global_height
                    fs_s = meta_la.get('font_size') or meta_lb.get('font_size') or custom_font_sizes.get(l_var) or global_font_size
                    id_s = meta_la.get('identifier') or meta_lb.get('identifier') or custom_identifiers.get(l_var) or global_identifier
                else:
                    l_var = l_item[1]
                    l_comb = None
                    meta_l = plot_item_meta.get((p_num, 'Left', l_var)) or plot_item_meta.get((p_num, l_var)) or {}
                    sort_val = (meta_l.get('sort', '') if 'sort' in meta_l else sort_orders.get(l_var, '')).strip()
                    grad_val = (meta_l.get('gradient') or gradient_colors.get(l_var, '')).strip()
                    out_val = (meta_l.get('outlier') or outlier_filters.get(l_var, '')).strip()
                    pdiff_val = meta_l.get('pct_diff') if 'pct_diff' in meta_l else pct_diff_flags.get(l_var, False)
                    w_s = meta_l.get('width') or custom_widths.get(l_var) or global_width
                    h_s = meta_l.get('height') or custom_heights.get(l_var) or global_height
                    fs_s = meta_l.get('font_size') or custom_font_sizes.get(l_var) or global_font_size
                    id_s = meta_l.get('identifier') or custom_identifiers.get(l_var) or global_identifier

                plot_configs.append({
                    'type': 'single',
                    'plot_num': p_num,
                    'variable': l_var,
                    'combined': l_comb,
                    'axis': 'Left',
                    'sort': sort_val,
                    'gradient': grad_val,
                    'outlier': out_val,
                    'pct_diff': pdiff_val,
                    'width': w_s,
                    'height': h_s,
                    'figsize': (w_s, h_s),
                    'font_size': fs_s,
                    'identifier': id_s,
                })
        elif rights:
            right_items = _group_axis_variables(rights)
            for r_item in right_items:
                if r_item[0] == 'combined':
                    _, r_var_a, r_var_b, r_family, r_suffix = r_item
                    r_var = r_var_a
                    r_comb = (r_var_a, r_var_b, r_family, r_suffix)
                    meta_ra = plot_item_meta.get((p_num, 'Right', r_var_a)) or plot_item_meta.get((p_num, r_var_a)) or {}
                    meta_rb = plot_item_meta.get((p_num, 'Right', r_var_b)) or plot_item_meta.get((p_num, r_var_b)) or {}
                    sort_val = ((meta_ra.get('sort') or meta_rb.get('sort') or '') if ('sort' in meta_ra or 'sort' in meta_rb) else (sort_orders.get(r_var_a, '') or sort_orders.get(r_var_b, ''))).strip()
                    grad_val = (meta_ra.get('gradient') or meta_rb.get('gradient') or gradient_colors.get(r_var_a, '') or gradient_colors.get(r_var_b, '')).strip()
                    out_val = (meta_ra.get('outlier') or meta_rb.get('outlier') or outlier_filters.get(r_var_a, '') or outlier_filters.get(r_var_b, '')).strip()
                    pdiff_val = meta_ra.get('pct_diff', False) or meta_rb.get('pct_diff', False) or pct_diff_flags.get(r_var_a, False) or pct_diff_flags.get(r_var_b, False)
                    w_s = meta_ra.get('width') or meta_rb.get('width') or custom_widths.get(r_var) or global_width
                    h_s = meta_ra.get('height') or meta_rb.get('height') or custom_heights.get(r_var) or global_height
                    fs_s = meta_ra.get('font_size') or meta_rb.get('font_size') or custom_font_sizes.get(r_var) or global_font_size
                    id_s = meta_ra.get('identifier') or meta_rb.get('identifier') or custom_identifiers.get(r_var) or global_identifier
                else:
                    r_var = r_item[1]
                    r_comb = None
                    meta_r = plot_item_meta.get((p_num, 'Right', r_var)) or plot_item_meta.get((p_num, r_var)) or {}
                    sort_val = (meta_r.get('sort', '') if 'sort' in meta_r else sort_orders.get(r_var, '')).strip()
                    grad_val = (meta_r.get('gradient') or gradient_colors.get(r_var, '')).strip()
                    out_val = (meta_r.get('outlier') or outlier_filters.get(r_var, '')).strip()
                    pdiff_val = meta_r.get('pct_diff') if 'pct_diff' in meta_r else pct_diff_flags.get(r_var, False)
                    w_s = meta_r.get('width') or custom_widths.get(r_var) or global_width
                    h_s = meta_r.get('height') or custom_heights.get(r_var) or global_height
                    fs_s = meta_r.get('font_size') or custom_font_sizes.get(r_var) or global_font_size
                    id_s = meta_r.get('identifier') or custom_identifiers.get(r_var) or global_identifier

                plot_configs.append({
                    'type': 'single',
                    'plot_num': p_num,
                    'variable': r_var,
                    'combined': r_comb,
                    'axis': 'Right',
                    'sort': sort_val,
                    'gradient': grad_val,
                    'outlier': out_val,
                    'pct_diff': pdiff_val,
                    'width': w_s,
                    'height': h_s,
                    'figsize': (w_s, h_s),
                    'font_size': fs_s,
                    'identifier': id_s,
                })

        # X-Y scatter plot pairs for this plot number
        xs = group.get('x', [])
        ys = group.get('y', [])
        if xs and ys:
            x_items = _group_axis_variables(xs)
            y_items = _group_axis_variables(ys)
            for x_item in x_items:
                for y_item in y_items:
                    if x_item[0] == 'combined':
                        _, x_var_a, x_var_b, x_family, x_suffix = x_item
                        x_var = x_var_a
                        x_combined = (x_var_a, x_var_b, x_family, x_suffix)
                        meta_xa = plot_item_meta.get((p_num, 'X', x_var_a)) or plot_item_meta.get((p_num, x_var_a)) or {}
                        meta_xb = plot_item_meta.get((p_num, 'X', x_var_b)) or plot_item_meta.get((p_num, x_var_b)) or {}
                        outlier_x = (meta_xa.get('outlier') or meta_xb.get('outlier') or outlier_filters.get(x_var_a, '') or outlier_filters.get(x_var_b, '')).strip()
                        r2_x = meta_xa.get('r2') or meta_xb.get('r2') or ''
                        w_x = meta_xa.get('width') or meta_xb.get('width')
                        h_x = meta_xa.get('height') or meta_xb.get('height')
                        fs_x = meta_xa.get('font_size') or meta_xb.get('font_size')
                        id_x = meta_xa.get('identifier') or meta_xb.get('identifier')
                    else:
                        x_var = x_item[1]
                        x_combined = None
                        meta_x = plot_item_meta.get((p_num, 'X', x_var)) or plot_item_meta.get((p_num, x_var)) or {}
                        outlier_x = (meta_x.get('outlier') or outlier_filters.get(x_var, '')).strip()
                        r2_x = meta_x.get('r2') or ''
                        w_x = meta_x.get('width')
                        h_x = meta_x.get('height')
                        fs_x = meta_x.get('font_size')
                        id_x = meta_x.get('identifier')

                    if y_item[0] == 'combined':
                        _, y_var_a, y_var_b, y_family, y_suffix = y_item
                        y_var = y_var_a
                        y_combined = (y_var_a, y_var_b, y_family, y_suffix)
                        meta_ya = plot_item_meta.get((p_num, 'Y', y_var_a)) or plot_item_meta.get((p_num, y_var_a)) or {}
                        meta_yb = plot_item_meta.get((p_num, 'Y', y_var_b)) or plot_item_meta.get((p_num, y_var_b)) or {}
                        outlier_y = (meta_ya.get('outlier') or meta_yb.get('outlier') or outlier_filters.get(y_var_a, '') or outlier_filters.get(y_var_b, '')).strip()
                        r2_y = meta_ya.get('r2') or meta_yb.get('r2') or ''
                        w_y = meta_ya.get('width') or meta_yb.get('width')
                        h_y = meta_ya.get('height') or meta_yb.get('height')
                        fs_y = meta_ya.get('font_size') or meta_yb.get('font_size')
                        id_y = meta_ya.get('identifier') or meta_yb.get('identifier')
                    else:
                        y_var = y_item[1]
                        y_combined = None
                        meta_y = plot_item_meta.get((p_num, 'Y', y_var)) or plot_item_meta.get((p_num, y_var)) or {}
                        outlier_y = (meta_y.get('outlier') or outlier_filters.get(y_var, '')).strip()
                        r2_y = meta_y.get('r2') or ''
                        w_y = meta_y.get('width')
                        h_y = meta_y.get('height')
                        fs_y = meta_y.get('font_size')
                        id_y = meta_y.get('identifier')

                    w_xy = w_x or w_y or custom_widths.get(x_var) or custom_widths.get(y_var) or global_width
                    h_xy = h_x or h_y or custom_heights.get(x_var) or custom_heights.get(y_var) or global_height
                    fs_xy = fs_x or fs_y or custom_font_sizes.get(x_var) or custom_font_sizes.get(y_var) or global_font_size
                    id_xy = id_x or id_y or custom_identifiers.get(x_var) or custom_identifiers.get(y_var) or global_identifier
                    r2_xy = r2_x or r2_y or global_r2

                    plot_configs.append({
                        'type': 'xy',
                        'plot_num': p_num,
                        'x': x_var,
                        'x_combined': x_combined,
                        'y': y_var,
                        'y_combined': y_combined,
                        'outlier_x': outlier_x,
                        'outlier_y': outlier_y,
                        'r2': r2_xy,
                        'width': w_xy,
                        'height': h_xy,
                        'figsize': (w_xy, h_xy),
                        'font_size': fs_xy,
                        'identifier': id_xy,
                    })

    # 2. Unnumbered plots (independent single plots)
    for item in unnumbered:
        var_name = item['var_key']
        axis = item['axis']
        w_u = item.get('width') or custom_widths.get(var_name) or global_width
        h_u = item.get('height') or custom_heights.get(var_name) or global_height
        fs_u = item.get('font_size') or custom_font_sizes.get(var_name) or global_font_size
        id_u = item.get('identifier') or custom_identifiers.get(var_name) or global_identifier

        plot_configs.append({
            'type': 'single',
            'plot_num': '',
            'variable': var_name,
            'axis': axis,
            'sort': item.get('sort') or sort_orders.get(var_name, '').strip(),
            'gradient': item.get('gradient') or gradient_colors.get(var_name, '').strip(),
            'outlier': item.get('outlier') or outlier_filters.get(var_name, '').strip(),
            'pct_diff': item.get('pct_diff', False) or pct_diff_flags.get(var_name, False),
            'width': w_u,
            'height': h_u,
            'figsize': (w_u, h_u),
            'font_size': fs_u,
            'identifier': id_u,
        })

    # 3. Unnumbered X-Y pairs (if user set Axis=X and Axis=Y without Plot Number)
    if unnumbered_x and unnumbered_y:
        for xm in unnumbered_x:
            for ym in unnumbered_y:
                x_var = xm['var_key']
                y_var = ym['var_key']
                w_xy = xm.get('width') or ym.get('width') or custom_widths.get(x_var) or custom_widths.get(y_var) or global_width
                h_xy = xm.get('height') or ym.get('height') or custom_heights.get(x_var) or custom_heights.get(y_var) or global_height
                fs_xy = xm.get('font_size') or ym.get('font_size') or custom_font_sizes.get(x_var) or custom_font_sizes.get(y_var) or global_font_size
                id_xy = xm.get('identifier') or ym.get('identifier') or custom_identifiers.get(x_var) or custom_identifiers.get(y_var) or global_identifier
                r2_xy = xm.get('r2') or ym.get('r2') or global_r2
                plot_configs.append({
                    'type': 'xy',
                    'plot_num': '',
                    'x': x_var,
                    'x_combined': None,
                    'y': y_var,
                    'y_combined': None,
                    'outlier_x': xm.get('outlier') or outlier_filters.get(x_var, '').strip(),
                    'outlier_y': ym.get('outlier') or outlier_filters.get(y_var, '').strip(),
                    'r2': r2_xy,
                    'width': w_xy,
                    'height': h_xy,
                    'figsize': (w_xy, h_xy),
                    'font_size': fs_xy,
                    'identifier': id_xy,
                })

    res = [plotnames, display_names, target_units]
    if return_plot_configs:
        res.append(plot_configs)
    if return_sort:
        res.append(sort_orders)
    if return_pct_diff:
        res.append(pct_diff_flags)
    return tuple(res)


DEFAULT_XY_COLORS = [
    '#1f77b4', '#ff7f0e', '#2ca02c', '#d62728', '#9467bd',
    '#8c564b', '#e377c2', '#7f7f7f', '#bcbd22', '#17becf',
    '#393b79', '#637939', '#8c6d31', '#843c39', '#7b4173',
    '#3182bd', '#e6550d', '#31a354', '#756bb1', '#636363',
]


def ensure_xy_plot_groups_csv(groups_csv_path, test_labels, pair_groups=None):
    """
    Ensures XYPlotGroups.csv exists with columns:
      Test, Group, Color, Marker, Include

    - If the file does not exist, creates it with one row per entry in test_labels.
      If pair_groups is provided, pre-populates Group from the matching pair group name
      so related tests share a color/legend group by default.
    - If the file already exists, preserves user edits to Group, Color, Marker, and Include,
      and appends any newly discovered test_labels with default colors.
    Returns True if created or updated, False if unchanged.
    """
    header = ['Test', 'Group', 'Color', 'Marker', 'Include']

    # Map test index -> pair group name when available
    idx_to_group = {}
    if pair_groups:
        for pg in pair_groups:
            gname = str(pg.get('name', '')).strip()
            if not gname:
                continue
            for idx in pg.get('indices', []):
                idx_to_group[idx] = gname

    existing_rows = []
    existing_by_test = {}
    group_color_map = {}
    file_exists = os.path.isfile(groups_csv_path)

    if file_exists:
        with open(groups_csv_path, 'r', newline='', encoding='utf-8-sig') as f:
            reader = csv.reader(f)
            raw_rows = [r for r in reader if r and any(c.strip() for c in r)]

        if raw_rows:
            hdr_lower = [c.strip().lower() for c in raw_rows[0]]
            has_header = 'test' in hdr_lower
            data_rows = raw_rows[1:] if has_header else raw_rows
            col_test = hdr_lower.index('test') if has_header and 'test' in hdr_lower else 0
            col_group = hdr_lower.index('group') if has_header and 'group' in hdr_lower else 1
            col_color = hdr_lower.index('color') if has_header and 'color' in hdr_lower else 2
            col_marker = hdr_lower.index('marker') if has_header and 'marker' in hdr_lower else 3
            col_include = hdr_lower.index('include') if has_header and 'include' in hdr_lower else 4

            for r in data_rows:
                t_val = r[col_test].strip() if len(r) > col_test else ''
                if not t_val:
                    continue
                g_val = r[col_group].strip() if len(r) > col_group else ''
                if not g_val:
                    g_val = t_val
                c_val = r[col_color].strip() if len(r) > col_color else ''
                m_val = r[col_marker].strip() if len(r) > col_marker else ''
                if not m_val:
                    m_val = 'o'
                inc_raw = r[col_include].strip().lower() if len(r) > col_include else '1'
                inc_val = '0' if inc_raw in ('0', 'false', 'no', 'n', 'off') else '1'

                if c_val and g_val.lower() not in group_color_map:
                    group_color_map[g_val.lower()] = c_val

                row_clean = [t_val, g_val, c_val, m_val, inc_val]
                existing_rows.append(row_clean)
                existing_by_test[t_val.lower()] = row_clean

    updated = not file_exists
    next_color_idx = len(group_color_map)

    # Fill any blank colors in existing rows from group_color_map or palette
    for row in existing_rows:
        g_key = row[1].lower()
        if not row[2]:
            if g_key in group_color_map:
                row[2] = group_color_map[g_key]
            else:
                row[2] = DEFAULT_XY_COLORS[next_color_idx % len(DEFAULT_XY_COLORS)]
                group_color_map[g_key] = row[2]
                next_color_idx += 1
            updated = True

    # Append any new test labels
    for i, t_lbl in enumerate(test_labels):
        t_clean = str(t_lbl).strip()
        if not t_clean:
            continue
        if t_clean.lower() in existing_by_test:
            continue
        g_default = idx_to_group.get(i, t_clean)
        g_key = g_default.lower()
        if g_key in group_color_map:
            color_val = group_color_map[g_key]
        else:
            color_val = DEFAULT_XY_COLORS[next_color_idx % len(DEFAULT_XY_COLORS)]
            group_color_map[g_key] = color_val
            next_color_idx += 1
        new_row = [t_clean, g_default, color_val, 'o', '1']
        existing_rows.append(new_row)
        existing_by_test[t_clean.lower()] = new_row
        updated = True

    if updated:
        parent = os.path.dirname(groups_csv_path)
        if parent and not os.path.isdir(parent):
            os.makedirs(parent, exist_ok=True)
        with open(groups_csv_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(header)
            writer.writerows(existing_rows)
        return True
    return False


def load_xy_plot_groups_csv(groups_csv_path):
    """
    Loads XYPlotGroups.csv and returns:
      - test_config: dict mapping test_label.lower() ->
            {'test': str, 'group': str, 'color': str, 'marker': str, 'include': bool}
      - group_colors: dict mapping group_name.lower() -> first non-empty color for that group
    """
    test_config = {}
    group_colors = {}
    if not groups_csv_path or not os.path.isfile(groups_csv_path):
        return test_config, group_colors

    with open(groups_csv_path, 'r', newline='', encoding='utf-8-sig') as f:
        reader = csv.reader(f)
        raw_rows = [r for r in reader if r and any(c.strip() for c in r)]

    if not raw_rows:
        return test_config, group_colors

    hdr_lower = [c.strip().lower() for c in raw_rows[0]]
    has_header = 'test' in hdr_lower
    data_rows = raw_rows[1:] if has_header else raw_rows
    col_test = hdr_lower.index('test') if has_header and 'test' in hdr_lower else 0
    col_group = hdr_lower.index('group') if has_header and 'group' in hdr_lower else 1
    col_color = hdr_lower.index('color') if has_header and 'color' in hdr_lower else 2
    col_marker = hdr_lower.index('marker') if has_header and 'marker' in hdr_lower else 3
    col_include = hdr_lower.index('include') if has_header and 'include' in hdr_lower else 4

    for r in data_rows:
        t_val = r[col_test].strip() if len(r) > col_test else ''
        if not t_val:
            continue
        g_val = r[col_group].strip() if len(r) > col_group else ''
        if not g_val:
            g_val = t_val
        c_val = r[col_color].strip() if len(r) > col_color else ''
        m_val = r[col_marker].strip() if len(r) > col_marker else ''
        if not m_val:
            m_val = 'o'
        inc_raw = r[col_include].strip().lower() if len(r) > col_include else '1'
        inc_bool = inc_raw not in ('0', 'false', 'no', 'n', 'off')

        if c_val and g_val.lower() not in group_colors:
            group_colors[g_val.lower()] = c_val

        test_config[t_val.lower()] = {
            'test': t_val,
            'group': g_val,
            'color': c_val,
            'marker': m_val,
            'include': inc_bool,
        }

    return test_config, group_colors


def get_plot_dimensions_and_font(parameterspath=None, var_name=None, plot_config=None,
                                 default_size=(DEFAULT_PLOT_WIDTH, DEFAULT_PLOT_HEIGHT),
                                 default_font=DEFAULT_FONT_SIZE):
    """
    Returns ((width, height), font_size) for a given variable or plot configuration.
    Priority:
      1. plot_config ('figsize', 'font_size' or 'width'/'height') if provided
      2. Specific variable row in parameterspath (PlotSelection.csv)
      3. Global 'All Outputs' row in parameterspath
      4. Default fallback: (8.5, 4.5) in, 10.0 pt font
    """
    if plot_config:
        w = plot_config.get('width')
        h = plot_config.get('height')
        fs = plot_config.get('font_size')
        if w is not None and h is not None:
            figsize = (float(w), float(h))
        else:
            figsize = plot_config.get('figsize', default_size)
        return figsize, (float(fs) if fs is not None else default_font)

    if parameterspath and os.path.isfile(parameterspath):
        try:
            with open(parameterspath, 'r', newline='', encoding='utf-8-sig') as f:
                reader = csv.reader(f)
                header = None
                col_var = 0
                col_name = 2
                col_w = None
                col_h = None
                col_fs = None
                var_w, var_h, var_fs = None, None, None
                glob_w, glob_h, glob_fs = None, None, None

                target_key = str(var_name).strip().lower() if var_name else None

                for row in reader:
                    if not row or not any(field.strip() for field in row):
                        continue
                    if header is None:
                        if row[0].strip().lower() == 'variable':
                            header = [c.strip().lower() for c in row]
                            if 'variable' in header:
                                col_var = header.index('variable')
                            if 'name' in header:
                                col_name = header.index('name')
                            for cand in ['width', 'w', 'fig_width', 'plot_width', 'plot width', 'width (in)', 'width(in)']:
                                if cand in header:
                                    col_w = header.index(cand)
                                    break
                            for cand in ['height', 'h', 'fig_height', 'plot_height', 'plot height', 'height (in)', 'height(in)']:
                                if cand in header:
                                    col_h = header.index(cand)
                                    break
                            for cand in ['font size', 'font_size', 'fontsize', 'font', 'font pt', 'font_pt', 'font size (pt)', 'font size(pt)']:
                                if cand in header:
                                    col_fs = header.index(cand)
                                    break
                        continue

                    r_var = row[col_var].strip() if len(row) > col_var else ''
                    r_name = row[col_name].strip() if col_name is not None and len(row) > col_name else ''
                    w_s = row[col_w].strip() if col_w is not None and len(row) > col_w else ''
                    h_s = row[col_h].strip() if col_h is not None and len(row) > col_h else ''
                    fs_s = row[col_fs].strip() if col_fs is not None and len(row) > col_fs else ''

                    def _num(val):
                        if not val:
                            return None
                        try:
                            f = float(val)
                            return f if f > 0 else None
                        except:
                            return None

                    w_val, h_val, fs_val = _num(w_s), _num(h_s), _num(fs_s)

                    if r_var.lower() in ('all outputs', 'all_outputs', '__default__', 'default'):
                        if w_val is not None:
                            glob_w = w_val
                        if h_val is not None:
                            glob_h = h_val
                        if fs_val is not None:
                            glob_fs = fs_val

                    if target_key and (r_var.lower() == target_key or r_name.lower() == target_key):
                        if w_val is not None:
                            var_w = w_val
                        if h_val is not None:
                            var_h = h_val
                        if fs_val is not None:
                            var_fs = fs_val

                final_w = var_w if var_w is not None else (glob_w if glob_w is not None else default_size[0])
                final_h = var_h if var_h is not None else (glob_h if glob_h is not None else default_size[1])
                final_fs = var_fs if var_fs is not None else (glob_fs if glob_fs is not None else default_font)
                return (final_w, final_h), final_fs
        except Exception:
            pass

    return default_size, default_font


def get_plot_identifier(parameterspath=None, var_name=None, plot_config=None, default='name'):
    """
    Returns 'code' or 'name' for the given variable or plot configuration.
    Priority:
      1. plot_config.get('identifier') if provided
      2. Specific variable row in parameterspath (PlotSelection.csv)
      3. Global 'All Outputs' row in parameterspath
      4. Default fallback: 'name'
    """
    if plot_config:
        ident = plot_config.get('identifier')
        if ident and str(ident).strip().lower() in ('code', 'name'):
            return str(ident).strip().lower()

    target_key = str(var_name).strip().lower() if var_name else ''
    glob_ident = None
    var_ident = None

    if parameterspath and os.path.isfile(parameterspath):
        try:
            with open(parameterspath, 'r', newline='', encoding='utf-8-sig') as f:
                reader = csv.reader(f)
                header = None
                col_var = 0
                col_name = None
                col_id = None
                for row in reader:
                    if not row or not any(field.strip() for field in row):
                        continue
                    if header is None:
                        if row[0].strip().lower() == 'variable':
                            header = [c.strip().lower() for c in row]
                            if 'variable' in header:
                                col_var = header.index('variable')
                            if 'name' in header:
                                col_name = header.index('name')
                            for cand in ['identifier', 'id', 'id type', 'identifier_type', 'label_type', 'label type', 'label']:
                                if cand in header:
                                    col_id = header.index(cand)
                                    break
                        continue

                    r_var = row[col_var].strip() if len(row) > col_var else ''
                    r_name = row[col_name].strip() if col_name is not None and len(row) > col_name else ''
                    r_id = row[col_id].strip().lower() if col_id is not None and len(row) > col_id else ''

                    if r_id in ('code', 'name'):
                        if r_var.lower() in ('all outputs', 'all_outputs', '__default__', 'default'):
                            glob_ident = r_id
                        if target_key and (r_var.lower() == target_key or r_name.lower() == target_key):
                            var_ident = r_id
        except Exception:
            pass

    if var_ident:
        return var_ident
    if glob_ident:
        return glob_ident
    return default.lower() if default in ('code', 'name') else 'name'


def resolve_l3_labels(folder_path, inputpath=None, identifier='name', fallback_labels=None, pair_groups=None):
    """
    Resolves x-axis labels for test groups based on the requested identifier ('code' or 'name').
    Reads from:
      1. PairsUnformattedDataL2FilePaths.csv (if pair_groups or pairs file exists)
      2. UnformattedDataL2FilePaths_DataEntrySheetFilePaths.csv (master manifest)
      3. fallback_labels (if provided)
      4. Fallback to folder name of each input file.

    If identifier is 'code': uses Code column (fallback to Name, then folder name).
    If identifier is 'name': uses Name column (fallback to Code, then folder name).
    """
    ident = str(identifier).strip().lower() if identifier else 'name'
    if ident not in ('code', 'name'):
        ident = 'name'

    labels_by_dir = {}
    labels_by_path = {}
    ordered_labels = []
    ordered_paths = []

    # 1. Check PairsUnformattedDataL2FilePaths.csv if pair_groups is provided
    if pair_groups:
        pairs_csv = os.path.join(folder_path, 'PairsUnformattedDataL2FilePaths.csv') if folder_path else None
        if pairs_csv and os.path.isfile(pairs_csv):
            try:
                with open(pairs_csv, 'r', newline='', encoding='utf-8-sig') as f:
                    reader = csv.DictReader(f)
                    p_idx = 0
                    for row in reader:
                        r_norm = {k.strip().lower(): v.strip() for k, v in row.items() if k}
                        p_val = r_norm.get('path', '')
                        if not p_val:
                            continue
                        t_code = r_norm.get('test_code', '')
                        t_name = r_norm.get('name', '')
                        d_key = r_norm.get('data_key', '')
                        resolved_p = _resolve_unformatted_l2_path(p_val)
                        norm_p = os.path.normcase(os.path.normpath(resolved_p))
                        p_dir = os.path.normcase(os.path.normpath(os.path.dirname(resolved_p)))

                        if ident == 'code':
                            lbl = t_code or t_name or d_key or f"Test {p_idx + 1}"
                        else:
                            lbl = t_name or t_code or d_key or f"Test {p_idx + 1}"

                        labels_by_dir[p_dir] = lbl
                        labels_by_path[norm_p] = lbl
                        ordered_labels.append(lbl)
                        ordered_paths.append(norm_p)
                        p_idx += 1
            except Exception:
                pass

    # 2. Check master manifest UnformattedDataL2FilePaths_DataEntrySheetFilePaths.csv
    if not ordered_labels or not pair_groups:
        manifest_csv = os.path.join(folder_path, 'UnformattedDataL2FilePaths_DataEntrySheetFilePaths.csv') if folder_path else None
        if manifest_csv and os.path.isfile(manifest_csv):
            try:
                with open(manifest_csv, 'r', newline='', encoding='utf-8-sig') as f:
                    rows = [r for r in csv.reader(f)]
                if rows:
                    header_lower = [h.strip().lower() for h in rows[0]]
                    path_col = header_lower.index('path') if 'path' in header_lower else 0
                    name_col = header_lower.index('name') if 'name' in header_lower else None
                    code_col = header_lower.index('code') if 'code' in header_lower else None
                    m_idx = 0
                    for row in rows[1:]:
                        if not row or not any(field.strip() for field in row):
                            continue
                        g_path = row[path_col].strip().strip('"') if len(row) > path_col else ''
                        if not g_path:
                            continue
                        g_name = row[name_col].strip().strip('"') if name_col is not None and len(row) > name_col else ''
                        g_code = row[code_col].strip().strip('"') if code_col is not None and len(row) > code_col else ''
                        resolved_g = _resolve_unformatted_l2_path(g_path)
                        g_dir = os.path.normcase(os.path.normpath(os.path.dirname(resolved_g)))
                        folder_fallback = os.path.basename(g_dir)
                        u_path = os.path.normcase(os.path.normpath(os.path.join(g_dir, 'UnFormattedDataL2.csv')))

                        if ident == 'code':
                            lbl = g_code or g_name or folder_fallback or f"Test {m_idx + 1}"
                        else:
                            lbl = g_name or g_code or folder_fallback or f"Test {m_idx + 1}"

                        if g_dir not in labels_by_dir:
                            labels_by_dir[g_dir] = lbl
                        if u_path not in labels_by_path:
                            labels_by_path[u_path] = lbl
                        ordered_labels.append(lbl)
                        ordered_paths.append(u_path)
                        m_idx += 1
            except Exception:
                pass

    if inputpath:
        final_labels = []
        for i, p in enumerate(inputpath):
            resolved_p = _resolve_unformatted_l2_path(p)
            norm_p = os.path.normcase(os.path.normpath(resolved_p))
            norm_d = os.path.normcase(os.path.normpath(os.path.dirname(resolved_p)))
            # Priority 1: When pair_groups is active and path positionally matches pairs CSV,
            # use the exact row label for this test without being overwritten by duplicates.
            if pair_groups and i < len(ordered_paths) and norm_p == ordered_paths[i] and i < len(ordered_labels):
                final_labels.append(ordered_labels[i])
            elif pair_groups and len(inputpath) == len(ordered_labels) and i < len(ordered_labels) and ordered_labels[i]:
                final_labels.append(ordered_labels[i])
            elif norm_p in labels_by_path:
                final_labels.append(labels_by_path[norm_p])
            elif norm_d in labels_by_dir:
                final_labels.append(labels_by_dir[norm_d])
            elif i < len(ordered_labels) and ordered_labels[i]:
                final_labels.append(ordered_labels[i])
            elif fallback_labels and i < len(fallback_labels) and fallback_labels[i]:
                final_labels.append(fallback_labels[i])
            else:
                final_labels.append(os.path.basename(os.path.dirname(resolved_p)) or f"Test {i + 1}")
        return final_labels

    if ordered_labels:
        return ordered_labels
    if fallback_labels:
        return list(fallback_labels)
    return []


def exclude_artist_from_save(fig, artist):
    """
    Ensures that the given artist (e.g. an interactive status text or notification badge)
    is visible during interactive GUI viewing, but is temporarily hidden whenever the
    figure is saved to disk (via plt.savefig, fig.savefig, canvas.print_figure, or the
    GUI toolbar Save button).
    """
    if artist is not None:
        if not hasattr(fig, '_excluded_save_artists'):
            fig._excluded_save_artists = []
        if artist not in fig._excluded_save_artists:
            fig._excluded_save_artists.append(artist)

        try:
            artist.set_in_layout(False)
        except Exception:
            pass

        # Ensure artist itself knows not to draw during saving
        if not getattr(artist, '_exclude_save_wrapped', False):
            orig_artist_draw = artist.draw
            def safe_artist_draw(renderer):
                if getattr(fig, '_is_saving_figure', False):
                    return
                return orig_artist_draw(renderer)
            artist.draw = safe_artist_draw
            artist._exclude_save_wrapped = True

    # Wrap fig.savefig if not already wrapped
    if not getattr(fig, '_save_exclusion_wrapped', False):
        orig_savefig = fig.savefig

        def safe_savefig(*args, **kwargs):
            fig._is_saving_figure = True
            # Dynamically include any text artists that match notification badges
            for t in list(getattr(fig, 'texts', [])):
                if "Active Toolbar Axis" in str(t.get_text()) and t not in fig._excluded_save_artists:
                    fig._excluded_save_artists.append(t)

            prev_states = [(a, a.get_visible()) for a in getattr(fig, '_excluded_save_artists', [])]
            for a, _ in prev_states:
                try:
                    a.set_visible(False)
                except Exception:
                    pass
            try:
                return orig_savefig(*args, **kwargs)
            finally:
                fig._is_saving_figure = False
                for a, vis in prev_states:
                    try:
                        a.set_visible(vis)
                    except Exception:
                        pass
                if hasattr(fig, 'canvas') and fig.canvas is not None:
                    try:
                        fig.canvas.draw_idle()
                    except Exception:
                        pass

        fig.savefig = safe_savefig
        fig._save_exclusion_wrapped = True

    # Also wrap fig.canvas.print_figure if canvas exists
    if hasattr(fig, 'canvas') and fig.canvas is not None:
        if not getattr(fig.canvas, '_save_exclusion_wrapped', False):
            orig_print_figure = fig.canvas.print_figure

            def safe_print_figure(*args, **kwargs):
                fig._is_saving_figure = True
                for t in list(getattr(fig, 'texts', [])):
                    if "Active Toolbar Axis" in str(t.get_text()) and t not in getattr(fig, '_excluded_save_artists', []):
                        fig._excluded_save_artists.append(t)

                prev_states = [(a, a.get_visible()) for a in getattr(fig, '_excluded_save_artists', [])]
                for a, _ in prev_states:
                    try:
                        a.set_visible(False)
                    except Exception:
                        pass
                try:
                    return orig_print_figure(*args, **kwargs)
                finally:
                    fig._is_saving_figure = False
                    for a, vis in prev_states:
                        try:
                            a.set_visible(vis)
                        except Exception:
                            pass
                    if hasattr(fig, 'canvas') and fig.canvas is not None:
                        try:
                            fig.canvas.draw_idle()
                        except Exception:
                            pass

            fig.canvas.print_figure = safe_print_figure
            fig.canvas._save_exclusion_wrapped = True

    # Also wrap toolbar.save_figure if toolbar exists on canvas
    if hasattr(fig, 'canvas') and fig.canvas is not None and getattr(fig.canvas, 'toolbar', None) is not None:
        toolbar = fig.canvas.toolbar
        if not getattr(toolbar, '_save_exclusion_wrapped', False):
            orig_toolbar_save = toolbar.save_figure

            def safe_toolbar_save(*args, **kwargs):
                fig._is_saving_figure = True
                for t in list(getattr(fig, 'texts', [])):
                    if "Active Toolbar Axis" in str(t.get_text()) and t not in getattr(fig, '_excluded_save_artists', []):
                        fig._excluded_save_artists.append(t)

                prev_states = [(a, a.get_visible()) for a in getattr(fig, '_excluded_save_artists', [])]
                for a, _ in prev_states:
                    try:
                        a.set_visible(False)
                    except Exception:
                        pass
                try:
                    return orig_toolbar_save(*args, **kwargs)
                finally:
                    fig._is_saving_figure = False
                    for a, vis in prev_states:
                        try:
                            a.set_visible(vis)
                        except Exception:
                            pass
                    if hasattr(fig, 'canvas') and fig.canvas is not None:
                        try:
                            fig.canvas.draw_idle()
                        except Exception:
                            pass

            toolbar.save_figure = safe_toolbar_save
            toolbar._save_exclusion_wrapped = True


def configure_figure_save_defaults(fig, savefigpath):
    """
    Configures Matplotlib figure and canvas defaults so that when the user
    clicks the 'Save' button in the plot window toolbar:
      - The file dialog defaults to the exact folder of savefigpath.
      - The file dialog defaults to the exact filename of savefigpath.
      - Interactive status badges (such as active toolbar axis notifications) are excluded from the saved plot.
    """
    if not savefigpath:
        return
    try:
        abs_path = os.path.abspath(savefigpath)
        target_dir = os.path.dirname(abs_path)
        base_name = os.path.basename(abs_path)
        if not base_name.lower().endswith('.png'):
            base_name += '.png'

        matplotlib.rcParams['savefig.directory'] = target_dir
        title_name = os.path.splitext(base_name)[0]
        if hasattr(fig, 'canvas') and fig.canvas is not None:
            if getattr(fig.canvas, 'manager', None) is not None:
                try:
                    fig.canvas.manager.set_window_title(title_name)
                except Exception:
                    pass
            try:
                fig.canvas.get_default_filename = lambda: base_name
            except Exception:
                pass

        exclude_artist_from_save(fig, None)
        # Ensure any existing or future status texts containing toolbar notifications are excluded from save
        for t in list(getattr(fig, 'texts', [])):
            if "Active Toolbar Axis" in str(t.get_text()):
                exclude_artist_from_save(fig, t)

    except Exception:
        pass


def normalize_sort_order(sort_order):
    """
    Normalizes a PlotSelection.csv Sort value to 'asc', 'desc', or None.
    """
    if not sort_order or not isinstance(sort_order, str):
        return None
    s = sort_order.strip().lower()
    if s in ('smallest', 'small', 'asc', 'ascending'):
        return 'asc'
    if s in ('largest', 'large', 'big', 'biggest', 'desc', 'descending'):
        return 'desc'
    return None


def _get_sort_metric_val(item, descending=False):
    if isinstance(item, (list, tuple)):
        valid = []
        for x in item:
            try:
                if x is not None and str(x).strip().lower() not in ('nan', '', 'none', 'null'):
                    val = float(x)
                    if not math.isnan(val):
                        valid.append(val)
            except (ValueError, TypeError):
                pass
        if valid:
            avg = sum(valid) / len(valid)
            return (0, -avg if descending else avg)
        return (1, 0)
    else:
        try:
            if item is not None and str(item).strip().lower() not in ('nan', '', 'none', 'null'):
                val = float(item)
                if not math.isnan(val):
                    return (0, -val if descending else val)
        except (ValueError, TypeError):
            pass
        return (1, 0)


def get_sorted_group_indices(series_values, sort_order=None, pair_groups=None):
    """
    Returns indices for ordering test groups along the x-axis.
    - If pair_groups is present and non-empty, sorting is disabled (returns original order).
    - If sort_order is 'smallest' (or 'ascending', etc.), returns indices sorted from
      smallest to largest value from left to right.
    - If sort_order is 'largest' (or 'descending', etc.), returns indices sorted from
      largest to smallest value from left to right.
    - series_values is a list corresponding to each test group. Each element can be:
        - a single numeric value (e.g. average/mean for bar charts)
        - a list/array of numeric values (e.g. data points for box plots / scatter plots)
      For lists of values, the mean of the numeric entries is used as the representative value.
      Empty/NaN values are sorted to the end.
    """
    num_groups = len(series_values)
    original_indices = list(range(num_groups))

    if pair_groups:
        return original_indices

    direction = normalize_sort_order(sort_order)
    if direction is None:
        return original_indices

    descending = (direction == 'desc')
    return sorted(original_indices, key=lambda idx: _get_sort_metric_val(series_values[idx], descending=descending))


def get_sorted_indices_with_pairs(series_values, sort_order=None, pair_groups=None, inputpaths=None):
    """
    Orders test groups supporting three modes:
      1. Plain mode (no explicit pair/test groups): sorts all groups if sort_order is ascending or descending.
      2. Full pairs mode (all groups belong to explicit pairs/groups): preserves original order.
      3. Partial pairs / "pair against all" mode (some groups are explicitly paired/grouped and
         remaining groups are ungrouped): pins explicit pair/group indices on the left, deduplicates
         remaining ungrouped indices by path (excluding paths already in explicit groups), and
         sorts the remaining indices on the right when sort_order is ascending or descending.

    Returns:
      (ordered_indices, remapped_pair_groups, mode)
      where mode is one of 'plain', 'full_pairs', 'partial_pairs'.
    """
    num_groups = len(series_values)
    original_indices = list(range(num_groups))
    explicit_groups = [g for g in (pair_groups or []) if not g.get('is_ungrouped')]

    if not explicit_groups:
        ordered = get_sorted_group_indices(series_values, sort_order=sort_order, pair_groups=None)
        return ordered, pair_groups, 'plain'

    pinned_indices = []
    pinned_set = set()
    for g in explicit_groups:
        orig_idxs = g.get('indices') or list(range(g['start'], g['end'] + 1))
        for idx in orig_idxs:
            if 0 <= idx < num_groups and idx not in pinned_set:
                pinned_indices.append(idx)
                pinned_set.add(idx)

    unpaired_indices = [i for i in original_indices if i not in pinned_set]
    if not unpaired_indices:
        return original_indices, pair_groups, 'full_pairs'

    def _norm_path_key(p):
        return str(p).strip().replace('\\', '/').rstrip('/').lower()

    seen_paths = set()
    if inputpaths:
        for i in pinned_indices:
            if i < len(inputpaths) and inputpaths[i]:
                seen_paths.add(_norm_path_key(inputpaths[i]))

    deduped_unpaired = []
    for i in unpaired_indices:
        if inputpaths and i < len(inputpaths) and inputpaths[i]:
            pk = _norm_path_key(inputpaths[i])
            if pk in seen_paths:
                continue
            seen_paths.add(pk)
        deduped_unpaired.append(i)

    direction = normalize_sort_order(sort_order)
    if direction is not None:
        descending = (direction == 'desc')
        deduped_unpaired = sorted(deduped_unpaired, key=lambda idx: _get_sort_metric_val(series_values[idx], descending=descending))

    ordered_indices = pinned_indices + deduped_unpaired
    old_to_new = {old_idx: new_idx for new_idx, old_idx in enumerate(ordered_indices)}
    remapped_groups = []
    for g in explicit_groups:
        orig_idxs = g.get('indices') or list(range(g['start'], g['end'] + 1))
        new_idxs = [old_to_new[i] for i in orig_idxs if i in old_to_new]
        if new_idxs:
            ng = dict(g)
            ng['indices'] = new_idxs
            ng['start'] = min(new_idxs)
            ng['end'] = max(new_idxs)
            if g.get('sub_pairs'):
                remapped_sub = []
                for sp in g['sub_pairs']:
                    sp_new = [old_to_new[i] for i in sp.get('indices', []) if i in old_to_new]
                    if len(sp_new) >= 2:
                        remapped_sub.append({
                            'data_key': sp.get('data_key', ''),
                            'indices': sp_new
                        })
                ng['sub_pairs'] = remapped_sub
            remapped_groups.append(ng)

    return ordered_indices, remapped_groups, 'partial_pairs'


def get_y_axis_label(variable, units, display_names=None, target_units=None):
    """
    Returns formatted y-axis label using display name if available, falling back to variable name.
    Uses target_units if specified and non-empty, otherwise units (source units).
    Includes (units) if effective unit is non-empty.
    """
    if display_names and variable in display_names and display_names[variable].strip():
        label_name = display_names[variable].strip()
    else:
        label_name = variable

    eff_units = ""
    if target_units and variable in target_units and target_units[variable].strip():
        eff_units = target_units[variable].strip()
    elif units is not None:
        eff_units = str(units).strip()

    if eff_units:
        return f"{label_name} ({eff_units})"
    else:
        return label_name


def extract_individual_test_names(new_names, values):
    """
    Extracts individual test names from an L2 data dictionary.
    Uses column header from new_names[0] and test_name row if available.
    """
    header_key = new_names[0] if new_names else None
    col_names = values.get(header_key, []) if header_key else []
    desc_names = values.get('test_name', [])

    result = []
    for idx, cname in enumerate(col_names):
        cname_str = str(cname).strip() if cname is not None else ''
        desc_str = str(desc_names[idx]).strip() if (desc_names and idx < len(desc_names) and desc_names[idx] is not None) else ''
        if cname_str and desc_str and desc_str != cname_str and desc_str.lower() != 'nan':
            result.append(f"{cname_str} ({desc_str})")
        elif cname_str:
            result.append(cname_str)
        elif desc_str and desc_str.lower() != 'nan':
            result.append(desc_str)
        else:
            result.append(f"Test {idx + 1}")
    return result


def compute_gradient_range(all_values, outlier_spec=None):
    """
    Computes (vmin, vmax, outlier_count) for a list/array of numeric values.
    If outlier_spec is specified (e.g. '5x', '5sd', '3.5x'), parses the multiplier k
    and excludes points with |y - mean| > k * std when determining vmin and vmax.
    Non-outlier points are used to set the color scale min (vmin) and max (vmax).
    """
    import re
    import math

    valid_vals = []
    for v in all_values:
        try:
            if v is not None and str(v).strip().lower() not in ('nan', '', 'none', 'null'):
                vf = float(v)
                if not math.isnan(vf) and not math.isinf(vf):
                    valid_vals.append(vf)
        except (ValueError, TypeError):
            pass

    if not valid_vals:
        return 0.0, 1.0, 0

    if len(valid_vals) == 1:
        return valid_vals[0] - 1.0, valid_vals[0] + 1.0, 0

    # Parse outlier_spec if present (e.g. '5x' -> 5.0)
    k_mult = None
    if outlier_spec and isinstance(outlier_spec, str) and outlier_spec.strip():
        m = re.search(r'([0-9]+(?:\.[0-9]+)?)', outlier_spec.strip())
        if m:
            try:
                k_mult = float(m.group(1))
            except ValueError:
                k_mult = None

    if k_mult is not None and k_mult > 0:
        mean_y = sum(valid_vals) / len(valid_vals)
        variance = sum((y - mean_y) ** 2 for y in valid_vals) / (len(valid_vals) - 1 if len(valid_vals) > 1 else 1)
        std_y = math.sqrt(variance)

        if std_y > 1e-12:
            threshold = k_mult * std_y
            filtered_vals = [y for y in valid_vals if abs(y - mean_y) <= threshold]
            outlier_count = len(valid_vals) - len(filtered_vals)
            if filtered_vals:
                vmin = min(filtered_vals)
                vmax = max(filtered_vals)
                if vmin == vmax:
                    vmax = vmin + 1.0
                return vmin, vmax, outlier_count

    vmin = min(valid_vals)
    vmax = max(valid_vals)
    if vmin == vmax:
        vmax = vmin + 1.0
    return vmin, vmax, 0


def attach_hover_labels(fig, hover_items):
    """
    Attaches interactive hover tooltips to a matplotlib Figure.
    hover_items: list of (scatter_collection, point_info_list, units_str)
                 where point_info_list has entries like (name, value) or "label_str".
    Supports both single axes and dual Y-axes (twinx).
    When hovering over a data point:
      - For individual test points: shows "{test_name}\nValue: {value} {units}"
      - For group average points: shows "{group_name} Average = {value} {units}"
    """
    if not hover_items or not hasattr(fig, 'canvas'):
        return None

    ax_scatters = {}
    ax_annot_map = {}
    for item in hover_items:
        if len(item) == 2:
            sc, labels = item
            units = ""
        else:
            sc, labels, units = item
        ax = getattr(sc, 'axes', None)
        if ax is None:
            continue
        ax_scatters.setdefault(ax, []).append((sc, labels, units))

    for ax in ax_scatters:
        annot = ax.annotate(
            "",
            xy=(0, 0),
            xytext=(15, 15),
            textcoords="offset points",
            bbox=dict(boxstyle="round,pad=0.4", fc="#ffffdd", ec="#555555", lw=0.8, alpha=0.95),
            arrowprops=dict(arrowstyle="->", connectionstyle="arc3,rad=0", color="#555555", lw=0.8),
            fontsize=9,
            zorder=1000,
        )
        annot.set_visible(False)
        exclude_artist_from_save(fig, annot)
        ax_annot_map[ax] = annot

    def on_hover(event):
        if event.x is None or event.y is None:
            return

        # Determine all candidate axes that enclose the cursor
        # (Crucial for twinx where event.inaxes only points to the top axes)
        candidate_axes = []
        if event.inaxes in ax_scatters:
            candidate_axes.append(event.inaxes)
        for ax in ax_scatters:
            if ax not in candidate_axes:
                try:
                    if ax.bbox.contains(event.x, event.y):
                        candidate_axes.append(ax)
                except Exception:
                    pass

        if not candidate_axes:
            changed = False
            for annot in ax_annot_map.values():
                if annot.get_visible():
                    annot.set_visible(False)
                    changed = True
            if changed:
                fig.canvas.draw_idle()
            return

        # Check for hit across candidate axes
        hit = False
        hit_ax = None
        for cand_ax in candidate_axes:
            for sc, labels, units in ax_scatters[cand_ax]:
                cont, ind = sc.contains(event)
                if cont:
                    offsets = sc.get_offsets()
                    indices = ind.get('ind', [])
                    if len(indices) == 0:
                        continue
                    pos = offsets[indices[0]]
                    current_annot = ax_annot_map[cand_ax]
                    current_annot.xy = (pos[0], pos[1])

                    lines = []
                    for k in indices:
                        if k < len(labels):
                            info = labels[k]
                            if isinstance(info, (tuple, list)):
                                name, val = info[0], info[1]
                                val_str = f"{val:.4g}" if isinstance(val, (int, float)) else str(val)
                                u_str = f" {units}".rstrip() if units else ""
                                if "average" in str(name).lower():
                                    extra_str = f"\n{info[2]}" if len(info) >= 3 and info[2] else ""
                                    lines.append(f"{name} = {val_str}{u_str}{extra_str}")
                                else:
                                    unc_str = ""
                                    extra_str = ""
                                    if len(info) >= 3 and info[2] is not None and info[2] != '':
                                        try:
                                            u_num = float(info[2])
                                            if u_num > 0:
                                                unc_str = f" ± {u_num:.4g}"
                                            elif not isinstance(info[2], (int, float)):
                                                extra_str = f"\n{info[2]}"
                                        except (ValueError, TypeError):
                                            extra_str = f"\n{info[2]}"
                                    if len(info) >= 4 and info[3]:
                                        extra_str = f"\n{info[3]}"
                                    lines.append(f"{name}\nValue: {val_str}{unc_str}{u_str}{extra_str}")
                            else:
                                lines.append(str(info))

                    dedup_lines = []
                    for ln in lines:
                        if ln not in dedup_lines:
                            dedup_lines.append(ln)
                    tooltip_text = "\n---\n".join(dedup_lines) if len(dedup_lines) > 1 else (dedup_lines[0] if dedup_lines else "")
                    current_annot.set_text(tooltip_text)

                    # Adjust offset so tooltip stays inside visible axes
                    xlim = cand_ax.get_xlim()
                    ylim = cand_ax.get_ylim()
                    x_span = xlim[1] - xlim[0]
                    y_span = ylim[1] - ylim[0]
                    x_norm = (pos[0] - xlim[0]) / x_span if x_span != 0 else 0.5
                    y_norm = (pos[1] - ylim[0]) / y_span if y_span != 0 else 0.5

                    x_off = -15 if x_norm > 0.7 else 15
                    y_off = -15 if y_norm > 0.7 else 15
                    current_annot.set_position((x_off, y_off))
                    current_annot.set_ha('right' if x_norm > 0.7 else 'left')
                    current_annot.set_va('top' if y_norm > 0.7 else 'bottom')

                    if not current_annot.get_visible():
                        current_annot.set_visible(True)

                    hit = True
                    hit_ax = cand_ax
                    break
            if hit:
                break

        # Hide annotations on any other axes
        changed = False
        for ax, annot in ax_annot_map.items():
            if ax != hit_ax and annot.get_visible():
                annot.set_visible(False)
                changed = True

        if hit or changed:
            fig.canvas.draw_idle()

    cid = fig.canvas.mpl_connect('motion_notify_event', on_hover)
    fig._hover_cid = cid
    return cid


def enable_dual_axis_keyboard_zoom(fig, ax1, ax2, initial_active='right'):
    """
    Enables keyboard toggling between dual Y-axes for interactive Matplotlib navigation
    (Zoom-to-Rectangle, Pan, and reset tools).

    Keybindings:
      '1' or 'l' / 'L': Target the LEFT Y-axis (ax1)
      '2' or 'r' / 'R': Target the RIGHT Y-axis (ax2)

    When an axis is active, toolbar interactions (drag-to-zoom, pan) specifically
    modify that axis's Y limits without changing the other Y-axis.
    """
    if not hasattr(fig, 'canvas'):
        return None

    # Transparent background patches so switching z-orders doesn't mask either axis
    ax1.patch.set_visible(False)
    ax2.patch.set_visible(False)

    # Move pair shading spans and dividers onto a dedicated background twin axes (zorder=1)
    # so raising ax1 above ax2 (pressing '1') never covers right-axis (ax2) data.
    shading_spans = getattr(ax1, '_pair_shading_spans', None) or []
    shading_dividers = getattr(ax1, '_pair_shading_dividers', None) or []
    if shading_spans or shading_dividers:
        ax_bg = ax1.twinx()
        ax_bg.set_zorder(1)
        ax_bg.set_axis_off()
        ax_bg.set_navigate(False)
        ax_bg.patch.set_visible(False)
        for span_art, xl, xr, fc in shading_spans:
            try:
                span_art.remove()
            except Exception:
                pass
            ax_bg.axvspan(xl, xr, facecolor=fc, edgecolor='none', zorder=0)
        for div_art, xr in shading_dividers:
            try:
                div_art.remove()
            except Exception:
                pass
            ax_bg.axvline(x=xr, color='#d0d0d0', linestyle='-', linewidth=1.0, zorder=1)
        ax1._pair_shading_spans = []
        ax1._pair_shading_dividers = []
        fig._pair_shading_bg_ax = ax_bg

    badge_style = dict(boxstyle='round,pad=0.35', lw=1.0, alpha=0.92)

    status_text = fig.text(
        0.5, 0.015,
        "",
        ha='center', va='bottom', fontsize=8.5, fontweight='bold',
        bbox=badge_style,
        zorder=2000
    )
    status_text._exclude_from_save = True
    exclude_artist_from_save(fig, status_text)
    fig._dual_axis_status_text = status_text

    def update_state(active):
        if active == 'left':
            ax1.set_zorder(10)
            ax2.set_zorder(9)
            status_text.set_text("Active Toolbar Axis: [1] LEFT (Blue)  |  Press '1' (Left) or '2' (Right) to switch")
            status_text.set_color('#0b4f8a')
            status_text.set_bbox(dict(boxstyle='round,pad=0.35', fc='#d1ecf1', ec='#1f77b4', lw=1.0, alpha=0.92))
            msg = "[Dual-Axis Zoom] Toolbar active on: LEFT axis (ax1)"
        else:
            ax2.set_zorder(10)
            ax1.set_zorder(9)
            status_text.set_text("Active Toolbar Axis: [2] RIGHT (Orange)  |  Press '1' (Left) or '2' (Right) to switch")
            status_text.set_color('#a04000')
            status_text.set_bbox(dict(boxstyle='round,pad=0.35', fc='#ffe8d6', ec='#ff7f0e', lw=1.0, alpha=0.92))
            msg = "[Dual-Axis Zoom] Toolbar active on: RIGHT axis (ax2)"

        exclude_artist_from_save(fig, status_text)

        if getattr(fig.canvas, 'manager', None) is not None:
            try:
                cur_title = fig.canvas.manager.get_window_title() or "Plot"
                base_title = cur_title.split("  [Active:")[0]
                tag = "LEFT Y (1)" if active == 'left' else "RIGHT Y (2)"
                fig.canvas.manager.set_window_title(f"{base_title}  [Active: {tag}]")
            except Exception:
                pass

        if hasattr(fig.canvas, 'toolbar') and fig.canvas.toolbar is not None:
            try:
                fig.canvas.toolbar.set_message(msg)
            except Exception:
                pass

        fig.canvas.draw_idle()
        print(msg)

    # Set initial state
    update_state('left' if initial_active == 'left' else 'right')

    def on_key(event):
        if event.key in ('1', 'l', 'L'):
            update_state('left')
        elif event.key in ('2', 'r', 'R'):
            update_state('right')

    cid = fig.canvas.mpl_connect('key_press_event', on_key)
    fig._dual_axis_key_cid = cid
    return cid


def find_template_file(folder_path):
    """
    Looks in folder_path for FormattedCutTableL3_template_md.xlsx or similar template files.
    Returns the absolute path if found, or None.
    """
    if not folder_path or not os.path.isdir(folder_path):
        return None

    preferred = [
        os.path.join(folder_path, 'FormattedCutTableL3_template_md.xlsx'),
        os.path.join(folder_path, 'FormattedCutTableL3_template.xlsx'),
        os.path.join(folder_path, 'FormattedCutTableL3_template_md_1.xlsx'),
    ]
    for p in preferred:
        if os.path.isfile(p):
            return p

    import glob
    candidates = glob.glob(os.path.join(folder_path, '*FormattedCutTableL3*template*.xlsx'))
    candidates = [c for c in candidates if not os.path.basename(c).startswith('~$')]
    if candidates:
        return candidates[0]
    return None


def resolve_template_variables(template_path, inputpath, test_labels, data_values, names, units, pairs_csv_path=None, logs=None):
    """
    Reads FormattedCutTableL3_template_md.xlsx to identify rows where a custom variable name
    is assigned to different thermocouples/variables per stove model / test block.

    For each such row (matched by the 'Name' or 'Metrics' column in the template):
      - Determines which variable is defined for each test in inputpath
      - Assembles the values and statistics from data_values across tests into a unified composite entry
      - Inserts the composite variable into data_values, names, and units.

    Returns:
      list of added composite variable names.
    """
    if not template_path or not os.path.isfile(template_path):
        return []

    import openpyxl
    try:
        wb = openpyxl.load_workbook(template_path, data_only=True)
    except Exception as e:
        msg = f"Notice: Could not load template {template_path}: {e}"
        print(msg)
        if logs is not None:
            logs.append(msg)
        return []

    sheet = wb.active
    header_row_idx = None
    for r in range(1, min(15, sheet.max_row + 1)):
        for c in range(1, sheet.max_column + 1):
            v = sheet.cell(row=r, column=c).value
            if v and str(v).strip().lower().startswith('data_key'):
                header_row_idx = r
                break
        if header_row_idx is not None:
            break

    if header_row_idx is None:
        return []

    # Find data_key columns
    data_key_cols = []
    for c in range(1, sheet.max_column + 1):
        v = sheet.cell(row=header_row_idx, column=c).value
        if v and str(v).strip().lower().startswith('data_key'):
            data_key_cols.append(c)
    data_key_cols.sort()

    if not data_key_cols:
        return []

    IGNORED_HEADERS = {'metrics', 'operation', 'test_code', 'variable_name', 'all outputs', 'name', 'units', 'data_key', 'data_source', 'sig_figs', 'data_type'}

    configs = []
    for idx, dk_col in enumerate(data_key_cols):
        next_dk_col = data_key_cols[idx + 1] if idx + 1 < len(data_key_cols) else sheet.max_column + 1

        units_col = None
        sig_figs_col = None
        data_type_col = None
        data_source_col = None

        # Look backwards up to 5 cols for units, sig_figs, data_type
        for c in range(max(1, dk_col - 5), dk_col):
            v = sheet.cell(row=header_row_idx, column=c).value
            if v:
                vs = str(v).strip().lower()
                if vs.startswith('units'):
                    units_col = c
                elif vs.startswith('sig_figs'):
                    sig_figs_col = c
                elif vs.startswith('data_type'):
                    data_type_col = c

        # Look forwards up to 3 cols for data_source
        last_meta_col = dk_col
        for c in range(dk_col + 1, min(next_dk_col, dk_col + 4)):
            v = sheet.cell(row=header_row_idx, column=c).value
            if v:
                vs = str(v).strip().lower()
                if vs.startswith('data_source'):
                    data_source_col = c
                    last_meta_col = max(last_meta_col, c)

        block_end_col = next_dk_col
        for c in range(last_meta_col + 1, next_dk_col):
            v = sheet.cell(row=header_row_idx, column=c).value
            if v:
                vs = str(v).strip().lower()
                if any(vs.startswith(prefix) for prefix in ['units', 'sig_figs', 'data_type', 'data_key', 'data_source']):
                    block_end_col = c
                    break

        t_name_keys = {}
        for c in range(last_meta_col + 1, block_end_col):
            cell_val = sheet.cell(row=header_row_idx, column=c).value
            if cell_val is not None:
                vs = str(cell_val).strip()
                if vs and vs.lower() not in IGNORED_HEADERS:
                    t_name_keys[vs] = c

        configs.append({
            'data_key_col': dk_col,
            'units_col': units_col,
            'sig_figs_col': sig_figs_col,
            'data_type_col': data_type_col,
            'data_source_col': data_source_col,
            'template_name_keys': t_name_keys
        })

    # Find Name column
    name_col = None
    metrics_col = None
    phase_col = None
    for c in range(1, data_key_cols[0]):
        for r in range(1, header_row_idx + 1):
            cv = sheet.cell(row=r, column=c).value
            if cv:
                cs = str(cv).strip().lower()
                if cs == 'name' and name_col is None:
                    name_col = c
                elif cs in ('metrics', 'metric') and metrics_col is None:
                    metrics_col = c
                elif cs in ('phase', 'operation') and phase_col is None:
                    phase_col = c

    if name_col is None:
        name_col = metrics_col
    if phase_col is None and metrics_col is not None and metrics_col + 1 < data_key_cols[0]:
        phase_col = metrics_col + 1

    # Load pairs info if pairs_csv_path exists
    pairs_info = []
    if pairs_csv_path and os.path.isfile(pairs_csv_path):
        try:
            with open(pairs_csv_path, 'r', newline='', encoding='utf-8-sig') as pf:
                for row in csv.DictReader(pf):
                    if row.get('path'):
                        pairs_info.append({
                            'path': row.get('path', '').strip(),
                            'test_code': row.get('test_code', '').strip(),
                            'name': row.get('Name', '').strip(),
                            'group': row.get('Group', '').strip(),
                            'data_key': row.get('data_key', '').strip()
                        })
        except:
            pass

    # Map each test index i in inputpath to a config in configs
    test_idx_to_config = {}
    for i, p in enumerate(inputpath):
        p_norm = os.path.normpath(p).lower()
        test_code = ''
        p_name = ''
        p_group = ''
        p_data_key = ''
        for pi in pairs_info:
            if os.path.normpath(pi['path']).lower() == p_norm:
                test_code = pi['test_code']
                p_name = pi['name']
                p_group = pi['group']
                p_data_key = pi['data_key']
                break
        if not test_code and i < len(pairs_info):
            test_code = pairs_info[i]['test_code']
            p_name = pairs_info[i]['name']
            p_group = pairs_info[i]['group']
            p_data_key = pairs_info[i]['data_key']

        lbl = str(test_labels[i]).strip() if (test_labels and i < len(test_labels)) else ''
        folder_name = os.path.basename(os.path.dirname(p)).strip()

        matched_cfg = None
        # Try matching test_code or data_key or label
        for cfg in configs:
            keys_lower = {k.lower(): k for k in cfg['template_name_keys']}
            for cand in [test_code, p_data_key, lbl, p_name, folder_name]:
                if cand and cand.lower() in keys_lower:
                    matched_cfg = cfg
                    break
            if matched_cfg:
                break

        # Check rows 1 and 2 of template above the columns of this block
        if not matched_cfg:
            for cfg in configs:
                for col_idx in cfg['template_name_keys'].values():
                    for top_r in range(1, header_row_idx):
                        cell_v = str(sheet.cell(row=top_r, column=col_idx).value or '').strip().lower()
                        for cand in [lbl, p_name, p_group, folder_name]:
                            if cand and cand.lower() == cell_v:
                                matched_cfg = cfg
                                break
                        if matched_cfg:
                            break
                    if matched_cfg:
                        break
                if matched_cfg:
                    break

        # Fallback: by index if count matches
        if not matched_cfg and i < len(configs):
            matched_cfg = configs[i]

        test_idx_to_config[i] = matched_cfg

    added_variables = []
    # Scan template rows for non-empty Name or Metrics
    for r in range(header_row_idx + 1, sheet.max_row + 1):
        name_val = sheet.cell(row=r, column=name_col).value if name_col else None
        if not name_val and metrics_col and metrics_col != name_col:
            name_val = sheet.cell(row=r, column=metrics_col).value

        if not name_val:
            continue

        row_name = str(name_val).strip()
        if not row_name or row_name.lower() in IGNORED_HEADERS:
            continue

        # Check if there is any data_key value in this row
        has_data_key = any(
            sheet.cell(row=r, column=cfg['data_key_col']).value for cfg in configs
        )
        if not has_data_key:
            continue

        phase_str = ''
        if phase_col:
            pv = sheet.cell(row=r, column=phase_col).value
            if pv:
                phase_str = str(pv).strip().lower()

        phase_suffix = ''
        if 'cold start' in phase_str or phase_str == 'l1':
            phase_suffix = '_L1'
        elif 'high power' in phase_str or phase_str == 'hp':
            phase_suffix = '_hp'
        elif 'medium power' in phase_str or phase_str == 'mp':
            phase_suffix = '_mp'
        elif 'low power' in phase_str or phase_str == 'lp':
            phase_suffix = '_lp'
        elif 'l5' in phase_str:
            phase_suffix = '_L5'

        comp_values = []
        comp_uncertainties = []
        comp_averages = []
        comp_confidences = []
        comp_Ns = []
        comp_stdevs = []
        comp_highs = []
        comp_lows = []
        comp_covs = []
        comp_cis = []
        comp_unit = ''

        for i in range(len(inputpath)):
            cfg = test_idx_to_config.get(i)
            if not cfg:
                comp_values.append([''])
                comp_uncertainties.append([''])
                comp_averages.append('')
                comp_confidences.append('')
                comp_Ns.append('')
                comp_stdevs.append('')
                comp_highs.append('')
                comp_lows.append('')
                comp_covs.append('')
                comp_cis.append('')
                continue

            var_key_cell = sheet.cell(row=r, column=cfg['data_key_col']).value
            if not var_key_cell:
                comp_values.append([''])
                comp_uncertainties.append([''])
                comp_averages.append('')
                comp_confidences.append('')
                comp_Ns.append('')
                comp_stdevs.append('')
                comp_highs.append('')
                comp_lows.append('')
                comp_covs.append('')
                comp_cis.append('')
                continue

            var_key_str = str(var_key_cell).strip()
            ds = ''
            if cfg.get('data_source_col'):
                dsv = sheet.cell(row=r, column=cfg['data_source_col']).value
                if dsv:
                    ds = str(dsv).strip().lower()

            candidates = [var_key_str]
            if ds == 'lp':
                candidates.insert(0, f"{var_key_str}_cut_lp")
                candidates.insert(1, f"{var_key_str}_lp")
            if phase_suffix and not var_key_str.endswith(phase_suffix):
                candidates.append(f"{var_key_str}{phase_suffix}")
                if ds == 'lp':
                    candidates.insert(0, f"{var_key_str}_cut{phase_suffix}")

            matched_var = None
            for cand in candidates:
                if cand in data_values:
                    matched_var = cand
                    break
                cand_lower = cand.lower()
                for k in data_values:
                    if k.lower() == cand_lower:
                        matched_var = k
                        break
                if matched_var:
                    break

            if matched_var:
                if not comp_unit and data_values[matched_var].get('units'):
                    comp_unit = data_values[matched_var]['units']

                v_list = data_values[matched_var]['values'][i] if i < len(data_values[matched_var]['values']) else ['']
                comp_values.append(v_list)
                u_list = data_values[matched_var]['uncertainties'][i] if ('uncertainties' in data_values[matched_var] and i < len(data_values[matched_var]['uncertainties'])) else ['']
                comp_uncertainties.append(u_list)
                comp_averages.append(data_values[matched_var]['average'][i] if i < len(data_values[matched_var]['average']) else '')
                comp_confidences.append(data_values[matched_var]['confidence'][i] if i < len(data_values[matched_var]['confidence']) else '')
                comp_Ns.append(data_values[matched_var]['N'][i] if i < len(data_values[matched_var]['N']) else '')
                comp_stdevs.append(data_values[matched_var]['stdev'][i] if i < len(data_values[matched_var]['stdev']) else '')
                comp_highs.append(data_values[matched_var]['High Tier'][i] if i < len(data_values[matched_var]['High Tier']) else '')
                comp_lows.append(data_values[matched_var]['Low Tier'][i] if i < len(data_values[matched_var]['Low Tier']) else '')
                comp_covs.append(data_values[matched_var]['COV'][i] if i < len(data_values[matched_var]['COV']) else '')
                comp_cis.append(data_values[matched_var]['CI'][i] if i < len(data_values[matched_var]['CI']) else '')
            else:
                comp_values.append([''])
                comp_uncertainties.append([''])
                comp_averages.append('')
                comp_confidences.append('')
                comp_Ns.append('')
                comp_stdevs.append('')
                comp_highs.append('')
                comp_lows.append('')
                comp_covs.append('')
                comp_cis.append('')

        # Template units check
        if configs[0].get('units_col'):
            u_val = sheet.cell(row=r, column=configs[0]['units_col']).value
            if u_val and str(u_val).strip() and str(u_val).strip() != '#':
                comp_unit = str(u_val).strip()

        data_values[row_name] = {
            "units": comp_unit,
            "values": comp_values,
            "uncertainties": comp_uncertainties,
            "average": comp_averages,
            "confidence": comp_confidences,
            "N": comp_Ns,
            "stdev": comp_stdevs,
            "High Tier": comp_highs,
            "Low Tier": comp_lows,
            "COV": comp_covs,
            "CI": comp_cis
        }
        if row_name not in names:
            names.append(row_name)
        units[row_name] = comp_unit
        added_variables.append(row_name)

        log_line = f"Resolved template variable '{row_name}' with units '{comp_unit}' across {len(inputpath)} tests."
        print(log_line)
        if logs is not None:
            logs.append(log_line)

    return added_variables


def load_step22_pair_diffs(folder_path, variable_name, pair_groups=None, test_averages=None, test_labels=None, pairs_csv_path=None):
    """
    Loads percent difference calculations from Step 22 output (PairsFormattedDataL3.csv)
    for a given variable_name. If PairsFormattedDataL3.csv is missing or does not contain
    the variable, falls back to computing % change on-the-fly using pair_groups /
    PairsUnformattedDataL2FilePaths.csv and test_averages.

    Returns:
      diffs_by_final_idx: dict mapping final_idx (0-based) -> list of diff dicts:
        [{
          'pair_key': str (e.g. 'd1B/1R1'),
          'init_code': str (e.g. '1B'),
          'final_code': str (e.g. '1R1'),
          'init_idx': int,
          'final_idx': int,
          'init_label': str,
          'final_label': str,
          'pct': float or None,
          'high': float or None,
          'low': float or None,
        }, ...]
      all_diffs: flat list of all diff dicts.
    """
    all_diffs = []
    diffs_by_final_idx = {}

    if not folder_path or not variable_name:
        return diffs_by_final_idx, all_diffs
    if not pair_groups:
        return diffs_by_final_idx, all_diffs

    if pairs_csv_path is None:
        pairs_csv_path = os.path.join(folder_path, 'PairsUnformattedDataL2FilePaths.csv')

    key_to_idx = {}
    code_to_name = {}
    idx_to_code = {}
    idx_to_name = {}
    pair_defs_from_csv = []
    pair_key_to_indices = {}

    if os.path.isfile(pairs_csv_path):
        try:
            with open(pairs_csv_path, 'r', newline='', encoding='utf-8-sig') as f:
                reader = csv.DictReader(f)
                test_idx = 0
                current_block_keys = {}
                all_keys_so_far = {}
                just_saw_pair = False
                for row in reader:
                    row_norm = {k.strip().lower(): v.strip() for k, v in row.items() if k}
                    path_val = row_norm.get('path', '')
                    t_code = row_norm.get('test_code', '')
                    d_key = row_norm.get('data_key', '')
                    name_val = row_norm.get('name', '')

                    if path_val:
                        if just_saw_pair:
                            current_block_keys.clear()
                            just_saw_pair = False

                        if d_key:
                            key_to_idx[d_key] = test_idx
                            current_block_keys[d_key] = test_idx
                            all_keys_so_far[d_key] = test_idx
                            code_to_name[d_key] = name_val or t_code or d_key
                        if t_code:
                            key_to_idx[t_code] = test_idx
                            current_block_keys[t_code] = test_idx
                            all_keys_so_far[t_code] = test_idx
                            code_to_name[t_code] = name_val or t_code
                        idx_to_code[test_idx] = t_code or d_key or f"Test {test_idx + 1}"
                        idx_to_name[test_idx] = name_val or t_code or f"Test {test_idx + 1}"
                        test_idx += 1
                    else:
                        raw_k = d_key or t_code
                        if '/' in raw_k or raw_k.lower().startswith('d'):
                            just_saw_pair = True
                            clean_k = raw_k.lstrip('dD')
                            parts = clean_k.split('/')
                            if len(parts) == 2:
                                i_code = parts[0].strip()
                                f_code = parts[1].strip()
                                i_idx = current_block_keys.get(i_code, all_keys_so_far.get(i_code))
                                f_idx = current_block_keys.get(f_code, all_keys_so_far.get(f_code))
                                pair_defs_from_csv.append((raw_k, i_code, f_code, i_idx, f_idx))
                                if i_idx is not None and f_idx is not None:
                                    pair_key_to_indices[clean_k] = (i_idx, f_idx)
                                    pair_key_to_indices[raw_k] = (i_idx, f_idx)
        except Exception as e:
            print(f"Notice: Failed to parse pairs CSV {pairs_csv_path}: {e}")

    explicit_pair_groups = []
    for g in (pair_groups or []):
        if isinstance(g, dict) and not g.get('is_ungrouped'):
            if g.get('sub_pairs'):
                for sp in g['sub_pairs']:
                    sp_idxs = sp.get('indices', [])
                    if len(sp_idxs) >= 2:
                        explicit_pair_groups.append({
                            'name': g.get('name', ''),
                            'data_key': sp.get('data_key', ''),
                            'indices': sp_idxs
                        })
            elif len(g.get('indices', [])) >= 2:
                explicit_pair_groups.append(g)

    # Pass 1: Try reading from PairsFormattedDataL3.csv (Step 22 output)
    step22_path = os.path.join(folder_path, 'PairsFormattedDataL3.csv')
    found_in_step22 = False

    if os.path.isfile(step22_path):
        try:
            with open(step22_path, 'r', newline='', encoding='utf-8-sig') as f:
                reader = list(csv.reader(f))

            if reader:
                header_row = reader[0]
                pair_col_map = {}
                for c_idx, col_name in enumerate(header_row):
                    c_name = col_name.strip()
                    if c_name.endswith('% Change'):
                        pkey = c_name[:-len('% Change')].strip()
                        pair_col_map.setdefault(pkey, {})['pct_col'] = c_idx
                    elif c_name.endswith('High'):
                        pkey = c_name[:-len('High')].strip()
                        pair_col_map.setdefault(pkey, {})['high_col'] = c_idx
                    elif c_name.endswith('Low'):
                        pkey = c_name[:-len('Low')].strip()
                        pair_col_map.setdefault(pkey, {})['low_col'] = c_idx

                target_norm = variable_name.strip().lower()
                target_clean = target_norm.split('(')[0].strip()

                suffixes = ('_l1', '_hp', '_mp', '_lp', '_l5', '_full')
                t_suffix = next((s for s in suffixes if target_clean.endswith(s)), '')
                t_base = target_clean[:-len(t_suffix)] if t_suffix else target_clean

                exact_row = None
                fuzzy_row = None

                for row in reader[1:]:
                    if not row or len(row) < 2:
                        continue
                    var_cell = row[0].strip()
                    if var_cell.lower() in ('confidence', 'n', 'interval'):
                        break

                    var_cell_norm = var_cell.lower()
                    var_cell_clean = var_cell_norm.split('(')[0].strip()

                    if var_cell_norm == target_norm or var_cell_clean == target_clean:
                        exact_row = row
                        break

                    if fuzzy_row is None:
                        v_suffix = next((s for s in suffixes if var_cell_clean.endswith(s)), '')
                        # Never cross-match conflicting phase suffixes (e.g. _l1/_hp vs _lp)
                        if t_suffix and v_suffix and t_suffix != v_suffix:
                            continue
                        v_base = var_cell_clean[:-len(v_suffix)] if v_suffix else var_cell_clean
                        if (
                            v_base == t_base or
                            target_norm.startswith(var_cell_clean) or
                            var_cell_clean.startswith(target_clean)
                        ):
                            fuzzy_row = row

                matched_row = exact_row if exact_row is not None else fuzzy_row
                if matched_row is not None:
                    row = matched_row
                    found_in_step22 = True
                    for pkey, cols in pair_col_map.items():
                        pct_col = cols.get('pct_col')
                        pct_val = None
                        if pct_col is not None and pct_col < len(row):
                            pct_str = row[pct_col].strip()
                            try:
                                pct_val = float(pct_str)
                            except (ValueError, TypeError):
                                pct_val = None

                        high_val = None
                        high_col = cols.get('high_col')
                        if high_col is not None and high_col < len(row):
                            try:
                                high_val = float(row[high_col].strip())
                            except (ValueError, TypeError):
                                pass

                        low_val = None
                        low_col = cols.get('low_col')
                        if low_col is not None and low_col < len(row):
                            try:
                                low_val = float(row[low_col].strip())
                            except (ValueError, TypeError):
                                pass

                        clean_k = pkey.lstrip('dD')
                        parts = clean_k.split('/')
                        if len(parts) == 2:
                            init_code, final_code = parts[0].strip(), parts[1].strip()
                            init_idx = None
                            final_idx = None

                            # Priority 1: explicit pair_groups passed from caller (handles remapped/partial-pair indices)
                            if explicit_pair_groups:
                                matched_explicit = False
                                for g in explicit_pair_groups:
                                    gk = (g.get('data_key', '') or g.get('name', '')).lstrip('dD')
                                    if gk == clean_k:
                                        init_idx = g['indices'][0]
                                        final_idx = g['indices'][1]
                                        matched_explicit = True
                                        break
                                if not matched_explicit:
                                    continue
                            else:
                                # Priority 2: resolved pair_key_to_indices from sequential CSV parse
                                if clean_k in pair_key_to_indices:
                                    init_idx, final_idx = pair_key_to_indices[clean_k]
                                elif pkey in pair_key_to_indices:
                                    init_idx, final_idx = pair_key_to_indices[pkey]

                                # Priority 3: fallback to key_to_idx
                                if init_idx is None:
                                    init_idx = key_to_idx.get(init_code)
                                if final_idx is None:
                                    final_idx = key_to_idx.get(final_code)

                            if init_idx is not None and final_idx is not None:
                                diff_info = {
                                    'pair_key': pkey,
                                    'init_code': init_code,
                                    'final_code': final_code,
                                    'init_idx': init_idx,
                                    'final_idx': final_idx,
                                    'init_label': (test_labels[init_idx] if test_labels and init_idx < len(test_labels)
                                                   else idx_to_name.get(init_idx, code_to_name.get(init_code, init_code))),
                                    'final_label': (test_labels[final_idx] if test_labels and final_idx < len(test_labels)
                                                    else idx_to_name.get(final_idx, code_to_name.get(final_code, final_code))),
                                    'pct': pct_val,
                                    'high': high_val,
                                    'low': low_val,
                                }
                                all_diffs.append(diff_info)
                                diffs_by_final_idx.setdefault(final_idx, []).append(diff_info)
        except Exception as e:
            print(f"Notice: Failed reading Step 22 pair differences from {step22_path}: {e}")

    # Pass 2: Fallback to on-the-fly calculation if not found in Step 22 file (or if explicit pair_groups had no Step 22 match)
    if (not found_in_step22 or (explicit_pair_groups and not diffs_by_final_idx)) and test_averages is not None:
        candidate_pairs = []
        if explicit_pair_groups:
            for g in explicit_pair_groups:
                indices = g.get('indices', [])
                if len(indices) == 2:
                    raw_k = g.get('data_key', '') or g.get('name', '')
                    clean_k = raw_k.lstrip('dD')
                    parts = clean_k.split('/')
                    i_code = parts[0].strip() if len(parts) == 2 else idx_to_code.get(indices[0], f"Test {indices[0]+1}")
                    f_code = parts[1].strip() if len(parts) == 2 else idx_to_code.get(indices[1], f"Test {indices[1]+1}")
                    candidate_pairs.append((raw_k, i_code, f_code, indices[0], indices[1]))
                elif len(indices) > 2:
                    base_idx = indices[0]
                    base_code = idx_to_code.get(base_idx, f"Test {base_idx+1}")
                    for f_idx in indices[1:]:
                        f_code = idx_to_code.get(f_idx, f"Test {f_idx+1}")
                        pair_key = f"d{base_code}/{f_code}"
                        candidate_pairs.append((pair_key, base_code, f_code, base_idx, f_idx))
        elif pair_defs_from_csv:
            for item in pair_defs_from_csv:
                raw_k, i_code, f_code = item[0], item[1], item[2]
                i_idx = item[3] if len(item) > 3 else None
                f_idx = item[4] if len(item) > 4 else None
                if i_idx is None:
                    i_idx = key_to_idx.get(i_code)
                if f_idx is None:
                    f_idx = key_to_idx.get(f_code)
                if i_idx is not None and f_idx is not None:
                    candidate_pairs.append((raw_k, i_code, f_code, i_idx, f_idx))
        elif pair_groups:
            for g_num, g in enumerate(pair_groups):
                if isinstance(g, str):
                    i_idx = g_num * 2
                    f_idx = g_num * 2 + 1
                    i_code = idx_to_code.get(i_idx, f"Test {i_idx+1}")
                    f_code = idx_to_code.get(f_idx, f"Test {f_idx+1}")
                    raw_k = f"d{i_code}/{f_code}"
                    candidate_pairs.append((raw_k, i_code, f_code, i_idx, f_idx))

        for pkey, init_code, final_code, init_idx, final_idx in candidate_pairs:
            if init_idx < len(test_averages) and final_idx < len(test_averages):
                avg_i = test_averages[init_idx]
                avg_f = test_averages[final_idx]
                pct_val = None
                if avg_i is not None and avg_f is not None:
                    try:
                        avg_i_f = float(avg_i)
                        avg_f_f = float(avg_f)
                        if avg_i_f != 0:
                            pct_val = round(((avg_f_f - avg_i_f) / avg_i_f) * 100.0, 1)
                    except (ValueError, TypeError, ZeroDivisionError):
                        pass

                diff_info = {
                    'pair_key': pkey,
                    'init_code': init_code,
                    'final_code': final_code,
                    'init_idx': init_idx,
                    'final_idx': final_idx,
                    'init_label': (test_labels[init_idx] if test_labels and init_idx < len(test_labels)
                                   else idx_to_name.get(init_idx, code_to_name.get(init_code, init_code))),
                    'final_label': (test_labels[final_idx] if test_labels and final_idx < len(test_labels)
                                    else idx_to_name.get(final_idx, code_to_name.get(final_code, final_code))),
                    'pct': pct_val,
                    'high': None,
                    'low': None,
                }
                all_diffs.append(diff_info)
                diffs_by_final_idx.setdefault(final_idx, []).append(diff_info)

    return diffs_by_final_idx, all_diffs


def draw_pair_percent_diffs(ax, diffs_by_final_idx, test_averages, x_offset=1, x_delta=0.0,
                            text_color='#222222', box_edge_color='#cccccc', box_face_color='#ffffff',
                            fontsize=8.0):
    """
    Renders an annotation badge above each comparison test's average marker.

    Parameters:
      ax: matplotlib Axes
      diffs_by_final_idx: dict mapping final_idx -> list of diff dicts
      test_averages: list of average y-values [avg_0, avg_1, ...]
      x_offset: coordinate base (1 for 1-based scatter plots)
      x_delta: horizontal offset for dual-axis (e.g. -0.12 for Left, +0.12 for Right)
      text_color: color of the annotation text
      box_edge_color: border color of the badge
      box_face_color: background fill color of the badge
      fontsize: size of badge font
    """
    if not diffs_by_final_idx or not test_averages:
        return

    ylim = ax.get_ylim()
    y_range = ylim[1] - ylim[0] if ylim[1] != ylim[0] else 1.0

    for final_idx, diff_list in diffs_by_final_idx.items():
        if final_idx >= len(test_averages):
            continue
        avg_y = test_averages[final_idx]
        if avg_y is None:
            continue
        try:
            avg_y_val = float(avg_y)
        except (ValueError, TypeError):
            continue

        lines = []
        for d in diff_list:
            pct = d.get('pct')
            if pct is None:
                continue
            if abs(pct - round(pct)) < 0.05:
                pct_str = f"{int(round(pct))}%"
            else:
                pct_str = f"{pct:.1f}%"
            lines.append(f"Δ {pct_str}")

        if not lines:
            continue

        badge_text = "\n".join(lines)
        x_pos = (final_idx + x_offset) + x_delta

        is_near_top = (avg_y_val - ylim[0]) > 0.88 * y_range
        y_offset_pts = -14 if is_near_top else 14
        va = 'top' if is_near_top else 'bottom'

        ax.annotate(
            badge_text,
            xy=(x_pos, avg_y_val),
            xytext=(0, y_offset_pts),
            textcoords='offset points',
            ha='center',
            va=va,
            fontsize=fontsize,
            fontweight='bold',
            color=text_color,
            bbox=dict(
                boxstyle='round,pad=0.22',
                facecolor=box_face_color,
                edgecolor=box_edge_color,
                alpha=0.90,
                linewidth=0.8
            ),
            zorder=10
        )






