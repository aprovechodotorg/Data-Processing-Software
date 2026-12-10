# v0.0 Python3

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

import csv
import os
from datetime import datetime as dt
import matplotlib.colors as mcolors
import matplotlib.dates as mdates
import matplotlib.transforms as transforms
from matplotlib.widgets import CheckButtons


_DATETIME_FORMATS = (
    '%Y%m%d  %H:%M:%S',
    '%Y%m%d %H:%M:%S',
    '%Y-%m-%d %H:%M:%S',
    '%Y-%m-%d %H:%M',
    '%Y/%m/%d %H:%M:%S',
    '%m/%d/%Y %H:%M:%S',
)

_TIME_ONLY_FORMATS = (
    '%H:%M:%S',
    '%H:%M',
)

_DEFAULT_EDGE_COLOR = '#C0392B'
_DEFAULT_TEXT_COLOR = '#7B241C'
_DEFAULT_FACE_COLOR = '#FDEDEC'


def ensure_event_flags_csv(eventpath):
    """Create `<testname>_EventFlags.csv` with `time,event_flag,event_group,group_color` header if missing."""
    if not eventpath:
        return False
    if os.path.isfile(eventpath):
        return True
    parent = os.path.dirname(eventpath)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(eventpath, 'w', newline='', encoding='utf-8') as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow(['time', 'event_flag', 'event_group', 'group_color'])
    print('Event flags file created: ' + eventpath)
    return True


def _resolve_event_palette(color_str):
    """Return `(edge_color, text_color, face_color)` for a Matplotlib color or default red."""
    text = (color_str or '').strip()
    if not text:
        return _DEFAULT_EDGE_COLOR, _DEFAULT_TEXT_COLOR, _DEFAULT_FACE_COLOR
    if not mcolors.is_color_like(text):
        return _DEFAULT_EDGE_COLOR, _DEFAULT_TEXT_COLOR, _DEFAULT_FACE_COLOR
    rgb = mcolors.to_rgb(text)
    text_rgb = tuple(0.55 * c for c in rgb)
    face_rgb = tuple(0.12 * c + 0.88 for c in rgb)
    return text, text_rgb, face_rgb


def _parse_event_time(time_str, reference_date=None):
    """Parse a full timestamp or HH:MM[:SS] clock string into a datetime object."""
    text = time_str.strip()
    if not text:
        return None
    for fmt in _DATETIME_FORMATS:
        try:
            return dt.strptime(text, fmt)
        except ValueError:
            pass
    base_date = reference_date.date() if isinstance(reference_date, dt) else dt.today().date()
    for fmt in _TIME_ONLY_FORMATS:
        try:
            parsed_t = dt.strptime(text, fmt).time()
            return dt.combine(base_date, parsed_t)
        except ValueError:
            pass
    return None


def load_event_flags(eventpath, reference_date=None):
    """Load `(datetime, datenum, event_flag, event_group, group_color)` tuples sorted by timestamp.

    Supports group color definitions placed in rows without a timestamp/event_flag
    (e.g. `,,bypass,orange`) as well as inline `group_color` values on event rows.
    """
    if not eventpath or not os.path.isfile(eventpath):
        return []

    raw_rows = []
    time_idx, flag_idx, group_idx, color_idx = 0, 1, 2, 3

    with open(eventpath, 'r', encoding='utf-8-sig', errors='replace') as csvfile:
        reader = csv.reader(csvfile)
        for row_idx, row in enumerate(reader):
            if not row:
                continue
            first_col = row[0].strip()
            if first_col.startswith('#'):
                continue
            if row_idx == 0 and first_col.lower() in ('time', 'timestamp'):
                header_map = {col.strip().lower(): idx for idx, col in enumerate(row)}
                time_idx = header_map.get('time', header_map.get('timestamp', 0))
                flag_idx = header_map.get('event_flag', 1)
                group_idx = header_map.get('event_group', 2)
                color_idx = header_map.get('group_color', 3)
                continue
            raw_rows.append(row)

    def _cell(row, idx):
        return row[idx].strip() if idx < len(row) else ''

    # Pass 1: collect group -> color definitions (including header/palette rows with no time/event_flag)
    group_colors = {}
    warned_colors = set()
    for row in raw_rows:
        group = _cell(row, group_idx)
        color = _cell(row, color_idx)
        if group and color:
            if mcolors.is_color_like(color):
                group_colors.setdefault(group.lower(), color)
            elif color not in warned_colors:
                print(f"Warning: invalid group_color '{color}' for group '{group}' in {eventpath}; using default")
                warned_colors.add(color)

    # Pass 2: parse event rows
    events = []
    for row in raw_rows:
        time_str = _cell(row, time_idx)
        label = _cell(row, flag_idx)
        if not time_str or not label:
            continue
        dt_obj = _parse_event_time(time_str, reference_date=reference_date)
        if dt_obj is None:
            print(f"Warning: could not parse event time '{time_str}' in {eventpath}")
            continue
        group = _cell(row, group_idx)
        inline_color = _cell(row, color_idx)
        if inline_color:
            if mcolors.is_color_like(inline_color):
                color = inline_color
            else:
                if inline_color not in warned_colors:
                    print(f"Warning: invalid group_color '{inline_color}' in {eventpath}; using default")
                    warned_colors.add(inline_color)
                color = group_colors.get(group.lower(), '') if group else ''
        else:
            color = group_colors.get(group.lower(), '') if group else ''
        events.append((dt_obj, float(mdates.date2num(dt_obj)), label, group, color))

    events.sort(key=lambda item: item[1])
    return events


def add_event_callouts(ax, events, x_start, x_end, elapsed_hours_base=None, visible=False):
    """Draw vertical event markers and staggered callout boxes onto `ax`."""
    if not events:
        return []

    blended = transforms.blended_transform_factory(ax.transData, ax.transAxes)
    tiers = (0.92, 0.81, 0.70)

    if elapsed_hours_base is not None:
        span = max((x_end - x_start) * 24.0, 1e-6)
    else:
        span = max(x_end - x_start, 1e-6)

    last_x_for_tier = [-1e9] * len(tiers)
    artists = []
    eps = 1e-9
    seen_legend_labels = set()

    for idx, event in enumerate(events):
        if len(event) >= 5:
            dt_obj, ev_num, label, event_group, group_color = event[:5]
        elif len(event) == 4:
            dt_obj, ev_num, label, event_group = event
            group_color = ''
        else:
            dt_obj, ev_num, label = event
            event_group = ''
            group_color = ''

        if ev_num < (x_start - eps) or ev_num > (x_end + eps):
            continue

        x_val = (ev_num - elapsed_hours_base) * 24.0 if elapsed_hours_base is not None else ev_num

        tier_idx = None
        for ti in range(len(tiers)):
            if (x_val - last_x_for_tier[ti]) > 0.16 * span:
                tier_idx = ti
                break
        if tier_idx is None:
            tier_idx = idx % len(tiers)
        last_x_for_tier[tier_idx] = x_val
        y_frac = tiers[tier_idx]

        edge_color, text_color, face_color = _resolve_event_palette(group_color)
        legend_label = f"Event Flag: {event_group}" if event_group else "Event Flags"
        line_label = legend_label if legend_label not in seen_legend_labels else None
        seen_legend_labels.add(legend_label)

        line = ax.axvline(
            x_val,
            color=edge_color,
            linestyle='--',
            linewidth=1.2,
            alpha=0.8,
            zorder=6,
            visible=visible,
            label=line_label,
        )
        dot = ax.scatter(
            [x_val],
            [y_frac],
            transform=blended,
            color=edge_color,
            s=24,
            zorder=8,
            visible=visible,
        )
        ann = ax.annotate(
            f"{label}\n({dt_obj.strftime('%H:%M:%S')})",
            xy=(x_val, y_frac),
            xycoords=blended,
            xytext=(8, -2),
            textcoords='offset points',
            fontsize=8,
            fontweight='semibold',
            color=text_color,
            ha='left',
            va='center',
            bbox=dict(
                boxstyle='round,pad=0.3',
                facecolor=face_color,
                edgecolor=edge_color,
                linewidth=1.0,
                alpha=0.95,
            ),
            arrowprops=dict(arrowstyle='->', color=edge_color, lw=1.0, shrinkA=0, shrinkB=3),
            zorder=9,
            visible=visible,
        )
        for artist in (line, dot, ann):
            artist._event_group = event_group
            artist._event_color = edge_color
        artists.extend([line, dot, ann])

    return artists


def attach_event_callout_toggle(fig, event_artists, initial_state=False, rect=None):
    """Attach an interactive Matplotlib CheckButtons widget to toggle event callouts ON/OFF.

    When events define `event_group` values, provides a master `Event Callouts` toggle
    plus per-group checkboxes colored with each group's assigned color.
    """
    if not event_artists:
        return None

    if rect is None:
        rect = [0.80, 0.12, 0.18, 0.11]
    else:
        rect = list(rect)

    # Collect unique groups and their display colors in order of appearance
    named_groups = []
    group_color_map = {}
    has_ungrouped = False
    for artist in event_artists:
        grp = getattr(artist, '_event_group', '') or ''
        if grp:
            if grp not in group_color_map:
                named_groups.append(grp)
                group_color_map[grp] = getattr(artist, '_event_color', _DEFAULT_EDGE_COLOR)
        else:
            has_ungrouped = True

    if named_groups:
        group_keys = list(named_groups)
        if has_ungrouped:
            group_keys.append('Other')
            group_color_map['Other'] = _DEFAULT_EDGE_COLOR
        labels = ['Event Flags'] + group_keys
        rect[3] = min(0.55, max(rect[3], 0.042 * len(labels) + 0.025))
    else:
        group_keys = []
        labels = ['Event Flags']

    check_ax = fig.add_axes(rect)
    check_ax.set_facecolor('#F4F6F7')
    for spine in check_ax.spines.values():
        spine.set_edgecolor('#BDC3C7')
        spine.set_linewidth(1.0)

    check = CheckButtons(check_ax, labels=labels, actives=[initial_state] * len(labels))
    for i, lbl in enumerate(check.labels):
        lbl.set_fontsize(9 if i == 0 else 8)
        lbl.set_fontweight('bold' if i == 0 else 'semibold')
        if i == 0:
            lbl.set_color('#2C3E50')
        else:
            _, text_color, _ = _resolve_event_palette(group_color_map.get(labels[i], ''))
            lbl.set_color(text_color)

    syncing = [False]

    def _artist_group_key(artist):
        grp = getattr(artist, '_event_group', '') or ''
        return grp if grp else 'Other'

    def _on_toggle(clicked_label):
        if syncing[0]:
            return
        if not group_keys:
            state = check.get_status()[0]
            for artist in event_artists:
                artist.set_visible(state)
            fig.canvas.draw_idle()
            return

        statuses = list(check.get_status())
        if clicked_label == 'Event Flags':
            master_state = statuses[0]
            syncing[0] = True
            try:
                for idx in range(1, len(labels)):
                    if statuses[idx] != master_state:
                        check.set_active(idx)
            finally:
                syncing[0] = False
            for artist in event_artists:
                artist.set_visible(master_state)
        else:
            idx = labels.index(clicked_label)
            group_state = statuses[idx]
            for artist in event_artists:
                if _artist_group_key(artist) == clicked_label:
                    artist.set_visible(group_state)
            all_on = all(statuses[1:])
            if statuses[0] != all_on:
                syncing[0] = True
                try:
                    check.set_active(0)
                finally:
                    syncing[0] = False
        fig.canvas.draw_idle()

    check.on_clicked(_on_toggle)
    fig._event_callout_toggle = check
    fig._event_callout_toggle_ax = check_ax
    return check
