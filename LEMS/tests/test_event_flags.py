import csv
import os
import sys
import tempfile
import unittest
from datetime import datetime as dt

import matplotlib
matplotlib.use('Agg')
import matplotlib.dates as mdates
import matplotlib.pyplot as plt

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from LEMS_EventFlags import (
    add_event_callouts,
    attach_event_callout_toggle,
    ensure_event_flags_csv,
    load_event_flags,
)


class TestEventFlags(unittest.TestCase):
    def test_ensure_creates_template_csv(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = os.path.join(tmpdir, 'Test01_EventFlags.csv')
            self.assertFalse(os.path.isfile(csv_path))
            self.assertTrue(ensure_event_flags_csv(csv_path))
            self.assertTrue(os.path.isfile(csv_path))
            with open(csv_path, 'r', encoding='utf-8') as f:
                rows = list(csv.reader(f))
            self.assertEqual(rows, [['time', 'event_flag']])

    def test_load_event_flags_parses_mixed_formats_and_sorts(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = os.path.join(tmpdir, 'Test01_EventFlags.csv')
            with open(csv_path, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow(['time', 'event_flag'])
                writer.writerow(['# comment line', 'ignored'])
                writer.writerow(['10:15:00', 'Fuel Added'])
                writer.writerow(['10:03', 'Ignition'])
                writer.writerow(['20261209  10:20:30', 'Boil'])
                writer.writerow(['2026-12-09 10:25:00', 'Door Opened'])
                writer.writerow(['', 'Missing Time'])
                writer.writerow(['10:30:00', ''])
                writer.writerow(['not-a-time', 'Bad Row'])

            ref = dt(2026, 12, 9, 10, 0, 0)
            events = load_event_flags(csv_path, reference_date=ref)
            self.assertEqual([lbl for _, _, lbl in events], ['Ignition', 'Fuel Added', 'Boil', 'Door Opened'])
            self.assertEqual(events[0][0], dt(2026, 12, 9, 10, 3, 0))
            self.assertEqual(events[2][0], dt(2026, 12, 9, 10, 20, 30))

    def test_add_callouts_hidden_by_default_and_toggleable(self):
        t0 = dt(2026, 12, 9, 10, 0, 0)
        t1 = dt(2026, 12, 9, 10, 30, 0)
        x0 = mdates.date2num(t0)
        x1 = mdates.date2num(t1)

        events = [
            (dt(2026, 12, 9, 9, 55, 0), mdates.date2num(dt(2026, 12, 9, 9, 55, 0)), 'Before Range'),
            (dt(2026, 12, 9, 10, 5, 0), mdates.date2num(dt(2026, 12, 9, 10, 5, 0)), 'Ignition'),
            (dt(2026, 12, 9, 10, 12, 0), mdates.date2num(dt(2026, 12, 9, 10, 12, 0)), 'Refuel'),
            (dt(2026, 12, 9, 10, 45, 0), mdates.date2num(dt(2026, 12, 9, 10, 45, 0)), 'After Range'),
        ]

        fig, ax = plt.subplots()
        ax.plot([x0, x1], [10, 100])

        artists = add_event_callouts(ax, events, x0, x1, visible=False)
        # 2 in-range events * 3 artists (vline, scatter, annotation)
        self.assertEqual(len(artists), 6)
        self.assertTrue(all(not a.get_visible() for a in artists))

        check = attach_event_callout_toggle(fig, artists, initial_state=False)
        self.assertIsNotNone(check)
        self.assertFalse(check.get_status()[0])

        # Toggle ON
        check.set_active(0)
        self.assertTrue(check.get_status()[0])
        self.assertTrue(all(a.get_visible() for a in artists))

        # Toggle OFF
        check.set_active(0)
        self.assertFalse(check.get_status()[0])
        self.assertTrue(all(not a.get_visible() for a in artists))
        plt.close(fig)

    def test_elapsed_hours_mode_for_grid_plots(self):
        t0 = dt(2026, 12, 9, 10, 0, 0)
        t1 = dt(2026, 12, 9, 12, 0, 0)
        x0 = mdates.date2num(t0)
        x1 = mdates.date2num(t1)
        ev_t = dt(2026, 12, 9, 11, 0, 0)
        events = [(ev_t, mdates.date2num(ev_t), 'Midpoint')]

        fig, ax = plt.subplots()
        ax.plot([0.0, 2.0], [0, 50])
        artists = add_event_callouts(ax, events, x0, x1, elapsed_hours_base=x0, visible=True)
        self.assertEqual(len(artists), 3)
        # First artist is axvline; xdata should be 1.0 hour
        self.assertAlmostEqual(artists[0].get_xdata()[0], 1.0, places=5)
        plt.close(fig)


if __name__ == '__main__':
    unittest.main()
