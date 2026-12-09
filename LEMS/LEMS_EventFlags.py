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


def ensure_event_flags_csv(eventpath):
    """Create `<testname>_EventFlags.csv` with `time,event_flag` header if missing."""
    if not eventpath:
        return False
    if os.path.isfile(eventpath):
        return True
    parent = os.path.dirname(eventpath)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(eventpath, 'w', newline='', encoding='utf-8') as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow(['time', 'event_flag'])
    print('Event flags file created: ' + eventpath)
    return True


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
    """Load `(datetime, datenum, event_flag)` tuples sorted by timestamp."""
    if not eventpath or not os.path.isfile(eventpath):
        return []

    events = []
    with open(eventpath, 'r', encoding='utf-8-sig', errors='replace') as csvfile:
        reader = csv.reader(csvfile)
        for row_idx, row in enumerate(reader):
            if not row:
                continue
            first_col = row[0].strip()
            if not first_col or first_col.startswith('#'):
                continue
            if row_idx == 0 and first_col.lower() in ('time', 'timestamp'):
                continue
            label = row[1].strip() if len(row) > 1 else ''
            if not label:
                continue
            dt_obj = _parse_event_time(first_col, reference_date=reference_date)
            if dt_obj is None:
                print(f"Warning: could not parse event time '{first_col}' in {eventpath}")
                continue
            events.append((dt_obj, float(mdates.date2num(dt_obj)), label))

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

    for idx, (dt_obj, ev_num, label) in enumerate(events):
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

        line = ax.axvline(
            x_val,
            color='#C0392B',
            linestyle='--',
            linewidth=1.2,
            alpha=0.8,
            zorder=6,
            visible=visible,
        )
        dot = ax.scatter(
            [x_val],
            [y_frac],
            transform=blended,
            color='#C0392B',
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
            color='#7B241C',
            ha='left',
            va='center',
            bbox=dict(
                boxstyle='round,pad=0.3',
                facecolor='#FDEDEC',
                edgecolor='#C0392B',
                linewidth=1.0,
                alpha=0.95,
            ),
            arrowprops=dict(arrowstyle='->', color='#C0392B', lw=1.0, shrinkA=0, shrinkB=3),
            zorder=9,
            visible=visible,
        )
        artists.extend([line, dot, ann])

    return artists


def attach_event_callout_toggle(fig, event_artists, initial_state=False, rect=None):
    """Attach an interactive Matplotlib CheckButtons widget to toggle event callouts ON/OFF."""
    if not event_artists:
        return None

    if rect is None:
        rect = [0.80, 0.12, 0.18, 0.11]

    check_ax = fig.add_axes(rect)
    check_ax.set_facecolor('#F4F6F7')
    for spine in check_ax.spines.values():
        spine.set_edgecolor('#BDC3C7')
        spine.set_linewidth(1.0)

    check = CheckButtons(check_ax, labels=['Event Callouts'], actives=[initial_state])
    for lbl in check.labels:
        lbl.set_fontsize(9)
        lbl.set_fontweight('bold')
        lbl.set_color('#2C3E50')

    def _on_toggle(_label):
        state = check.get_status()[0]
        for artist in event_artists:
            artist.set_visible(state)
        fig.canvas.draw_idle()

    check.on_clicked(_on_toggle)
    fig._event_callout_toggle = check
    fig._event_callout_toggle_ax = check_ax
    return check
