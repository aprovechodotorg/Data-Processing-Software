import csv
import os
import sys
import tempfile
import unittest

import matplotlib
matplotlib.use('Agg')

LEMS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
REPO_ROOT = os.path.abspath(os.path.join(LEMS_DIR, '..'))
if LEMS_DIR not in sys.path:
    sys.path.insert(0, LEMS_DIR)

from LEMSDataCruncher_L3 import _select_plot_mode
from LEMS_PairsPlotHelper import (
    get_sorted_group_indices,
    get_sorted_indices_with_pairs,
    load_plot_selection_csv,
    load_step22_pair_diffs,
    normalize_sort_order,
)


class TestPlotModePrompt(unittest.TestCase):
    def setUp(self):
        self.folder = '/tmp/l3_test_folder'
        self.l3_inputs = ['/tmp/a/UnFormattedDataL2.csv', '/tmp/b/UnFormattedDataL2.csv']
        self.l3_labels = ['Stove A', 'Stove B']
        self.pair_inputs = ['/tmp/a/UnFormattedDataL2.csv', '/tmp/b/UnFormattedDataL2.csv']
        self.pair_labels = ['Pair A', 'Pair B']
        self.shading_groups = [{'name': 'Pair 1', 'start': 0, 'end': 1, 'indices': [0, 1], 'data_key': 'dA/B'}]

    def test_both_defined_prompts_and_supports_pairs_and_default(self):
        for reply in ('1', ''):
            prompts = []

            def fake_input(msg):
                prompts.append(msg)
                return reply

            inputs, labels, groups, savefig, mode = _select_plot_mode(
                self.folder, 'L3PairsBoxPlot', 'L3BoxPlot',
                self.l3_inputs, self.l3_labels,
                self.pair_inputs, self.pair_labels, self.shading_groups,
                input_fn=fake_input,
            )
            self.assertEqual(len(prompts), 1)
            self.assertEqual(inputs, self.pair_inputs)
            self.assertEqual(labels, self.pair_labels)
            self.assertEqual(groups, self.shading_groups)
            self.assertEqual(savefig, os.path.join(self.folder, 'L3PairsBoxPlot'))
            self.assertEqual(mode, 'pairs')

    def test_both_defined_option_2_selects_ordered_list(self):
        prompts = []

        def fake_input(msg):
            prompts.append(msg)
            return '2'

        inputs, labels, groups, savefig, mode = _select_plot_mode(
            self.folder, 'L3PairsBoxPlot', 'L3BoxPlot',
            self.l3_inputs, self.l3_labels,
            self.pair_inputs, self.pair_labels, self.shading_groups,
            input_fn=fake_input,
        )
        self.assertEqual(len(prompts), 1)
        self.assertEqual(inputs, self.l3_inputs)
        self.assertEqual(labels, self.l3_labels)
        self.assertIsNone(groups)
        self.assertEqual(savefig, os.path.join(self.folder, 'L3BoxPlot'))
        self.assertEqual(mode, 'ordered')

    def test_both_defined_cancel_returns_none(self):
        inputs, labels, groups, savefig, mode = _select_plot_mode(
            self.folder, 'L3PairsBoxPlot', 'L3BoxPlot',
            self.l3_inputs, self.l3_labels,
            self.pair_inputs, self.pair_labels, self.shading_groups,
            input_fn=lambda _: 'b',
        )
        self.assertIsNone(inputs)
        self.assertIsNone(labels)
        self.assertIsNone(groups)
        self.assertIsNone(savefig)
        self.assertIsNone(mode)

    def test_both_defined_invalid_input_reprompts(self):
        responses = iter(['invalid', '2'])
        prompts = []

        def fake_input(msg):
            prompts.append(msg)
            return next(responses)

        inputs, labels, groups, savefig, mode = _select_plot_mode(
            self.folder, 'L3PairsBoxPlot', 'L3BoxPlot',
            self.l3_inputs, self.l3_labels,
            self.pair_inputs, self.pair_labels, self.shading_groups,
            input_fn=fake_input,
        )
        self.assertEqual(len(prompts), 2)
        self.assertEqual(mode, 'ordered')
        self.assertIsNone(groups)
        self.assertEqual(inputs, self.l3_inputs)

    def test_only_pairs_defined_skips_prompt(self):
        def fail_input(_):
            raise AssertionError('input_fn should not be called when only pairs are defined')

        inputs, labels, groups, savefig, mode = _select_plot_mode(
            self.folder, 'L3PairsBoxPlot', 'L3BoxPlot',
            [], [],
            self.pair_inputs, self.pair_labels, self.shading_groups,
            input_fn=fail_input,
        )
        self.assertEqual(mode, 'pairs')
        self.assertEqual(inputs, self.pair_inputs)
        self.assertEqual(groups, self.shading_groups)
        self.assertEqual(savefig, os.path.join(self.folder, 'L3PairsBoxPlot'))

    def test_only_ordered_defined_skips_prompt(self):
        def fail_input(_):
            raise AssertionError('input_fn should not be called when only ordered list is defined')

        inputs, labels, groups, savefig, mode = _select_plot_mode(
            self.folder, 'L3PairsBoxPlot', 'L3BoxPlot',
            self.l3_inputs, self.l3_labels,
            [], [], None,
            input_fn=fail_input,
        )
        self.assertEqual(mode, 'ordered')
        self.assertEqual(inputs, self.l3_inputs)
        self.assertIsNone(groups)
        self.assertEqual(savefig, os.path.join(self.folder, 'L3BoxPlot'))

    def test_load_step22_pair_diffs_guarded_when_pair_groups_none(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            pairs_csv = os.path.join(tmpdir, 'PairsUnformattedDataL2FilePaths.csv')
            with open(pairs_csv, 'w', newline='', encoding='utf-8') as f:
                w = csv.writer(f)
                w.writerow(['Group', 'Name', 'test_code', 'data_key', 'path'])
                w.writerow(['G1', 'Base', '1B', '1B', '/tmp/a/UnFormattedDataL2.csv'])
                w.writerow(['G1', 'Alt', '1R1', '1R1', '/tmp/b/UnFormattedDataL2.csv'])
                w.writerow(['G1', 'Diff', '', 'd1B/1R1', ''])

            step22_csv = os.path.join(tmpdir, 'PairsFormattedDataL3.csv')
            with open(step22_csv, 'w', newline='', encoding='utf-8') as f:
                w = csv.writer(f)
                w.writerow(['Variable', 'd1B/1R1 % Change', 'd1B/1R1 Low', 'd1B/1R1 High'])
                w.writerow(['firepower_carbon_cut_lp', '-25.0', '-30.0', '-20.0'])

            diffs_none, all_none = load_step22_pair_diffs(
                tmpdir, 'firepower_carbon_cut_lp',
                pair_groups=None, test_averages=[10.0, 7.5], test_labels=['Base', 'Alt'],
            )
            self.assertEqual(diffs_none, {})
            self.assertEqual(all_none, [])

            pair_groups = [{'name': 'G1', 'start': 0, 'end': 1, 'indices': [0, 1], 'data_key': 'd1B/1R1'}]
            diffs_ok, all_ok = load_step22_pair_diffs(
                tmpdir, 'firepower_carbon_cut_lp',
                pair_groups=pair_groups, test_averages=[10.0, 7.5], test_labels=['Base', 'Alt'],
            )
            self.assertIn(1, diffs_ok)
            self.assertEqual(len(all_ok), 1)
            self.assertEqual(all_ok[0]['pct'], -25.0)

    def test_scratch_plot_selection_sorting_plain_vs_pairs(self):
        plot_sel_path = os.path.join(REPO_ROOT, 'scratch', 'PlotSelection.csv')
        if not os.path.isfile(plot_sel_path):
            self.skipTest('scratch/PlotSelection.csv not found')

        _, _, _, plot_configs, _, _ = load_plot_selection_csv(
            plot_sel_path, return_plot_configs=True, return_sort=True, return_pct_diff=True
        )
        self.assertTrue(len(plot_configs) > 0)
        sort_order = plot_configs[0].get('sort', '')
        self.assertEqual(sort_order.lower(), 'smallest')

        series = [[30.0], [10.0], [20.0]]
        ordered_idxs, _, sort_mode_plain = get_sorted_indices_with_pairs(
            series, sort_order=sort_order, pair_groups=None
        )
        self.assertEqual(sort_mode_plain, 'plain')
        self.assertEqual(ordered_idxs, [1, 2, 0])

        pair_groups = [
            {'name': 'P1', 'start': 0, 'end': 1, 'indices': [0, 1], 'data_key': 'd0/1'},
            {'name': 'P2', 'start': 2, 'end': 2, 'indices': [2], 'data_key': ''},
        ]
        pair_idxs, _, sort_mode_pairs = get_sorted_indices_with_pairs(
            series, sort_order=sort_order, pair_groups=pair_groups
        )
        self.assertEqual(sort_mode_pairs, 'full_pairs')
        self.assertEqual(pair_idxs, [0, 1, 2])

    def test_normalize_sort_order(self):
        for val in ('smallest', 'Smallest', 'small', 'asc', 'ASCENDING'):
            self.assertEqual(normalize_sort_order(val), 'asc')
        for val in ('largest', 'Largest', 'large', 'big', 'biggest', 'desc', 'DESCENDING'):
            self.assertEqual(normalize_sort_order(val), 'desc')
        for val in ('', None, 'none', 'alphabetical', 123):
            self.assertIsNone(normalize_sort_order(val))

    def test_largest_to_smallest_sorting_plain_partial_and_nan(self):
        # Single numeric values with NaN / None / empty at the end in both directions
        vals = [10.0, float('nan'), 30.0, '', 20.0, None]
        self.assertEqual(get_sorted_group_indices(vals, sort_order='Largest'), [2, 4, 0, 1, 3, 5])
        self.assertEqual(get_sorted_group_indices(vals, sort_order='desc'), [2, 4, 0, 1, 3, 5])
        self.assertEqual(get_sorted_group_indices(vals, sort_order='Smallest'), [0, 4, 2, 1, 3, 5])

        # List-of-values (e.g. box/scatter plots) sorted by group mean descending, empty list at end
        list_vals = [[10.0, 12.0], [], [25.0, 35.0], [18.0, 22.0]]
        ordered, _, mode = get_sorted_indices_with_pairs(list_vals, sort_order='Largest', pair_groups=None)
        self.assertEqual(mode, 'plain')
        self.assertEqual(ordered, [2, 3, 0, 1])

        # Full pairs preserves original order
        full_pairs = [
            {'name': 'P1', 'start': 0, 'end': 1, 'indices': [0, 1], 'data_key': 'd0/1'},
            {'name': 'P2', 'start': 2, 'end': 3, 'indices': [2, 3], 'data_key': 'd2/3'},
        ]
        ordered_full, _, mode_full = get_sorted_indices_with_pairs(
            list_vals, sort_order='Largest', pair_groups=full_pairs
        )
        self.assertEqual(mode_full, 'full_pairs')
        self.assertEqual(ordered_full, [0, 1, 2, 3])

        # Partial pairs pins explicit pair on left and sorts remaining descending on right
        partial_pairs = [{'name': 'P1', 'start': 0, 'end': 1, 'indices': [0, 1], 'data_key': 'd0/1'}]
        partial_vals = [5.0, 8.0, 10.0, float('nan'), 30.0, 20.0]
        ordered_partial, remapped, mode_partial = get_sorted_indices_with_pairs(
            partial_vals, sort_order='Largest', pair_groups=partial_pairs
        )
        self.assertEqual(mode_partial, 'partial_pairs')
        self.assertEqual(ordered_partial, [0, 1, 4, 5, 2, 3])
        self.assertEqual(remapped[0]['indices'], [0, 1])

    def test_load_plot_selection_csv_largest_single_and_dual(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = os.path.join(tmpdir, 'PlotSelection.csv')
            with open(csv_path, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow(['Variable', 'Plotted', 'Name', 'Units', 'Axis', 'Plot Number', 'Sort'])
                writer.writerow(['CO_mass', '1', 'CO', 'g', '', '', 'largest'])
                writer.writerow(['PM_mass', '1', 'PM', 'mg', 'Left', '1', 'desc'])
                writer.writerow(['Eff', '1', 'Efficiency', '%', 'Right', '1', ''])
                writer.writerow(['Temp', '1', 'Temp', 'C', 'Left', '2', ''])
                writer.writerow(['Fuel', '1', 'Fuel', 'g', 'Right', '2', 'Largest'])

            _, _, _, plot_configs, sort_orders, _ = load_plot_selection_csv(
                csv_path, return_plot_configs=True, return_sort=True, return_pct_diff=True
            )
            self.assertEqual(sort_orders['CO_mass'], 'largest')
            self.assertEqual(normalize_sort_order(sort_orders['CO_mass']), 'desc')
            self.assertEqual(sort_orders['PM_mass'], 'desc')
            self.assertEqual(sort_orders['Fuel'], 'Largest')

            dual_1 = next(c for c in plot_configs if c.get('plot_num') == '1')
            self.assertEqual(dual_1['sort'], 'Largest')
            self.assertEqual(dual_1['sort_var'], 'PM_mass')

            dual_2 = next(c for c in plot_configs if c.get('plot_num') == '2')
            self.assertEqual(dual_2['sort'], 'Largest')
            self.assertEqual(dual_2['sort_var'], 'Fuel')

            single_co = next(c for c in plot_configs if c.get('variable') == 'CO_mass')
            self.assertEqual(single_co['sort'], 'largest')
            self.assertEqual(normalize_sort_order(single_co['sort']), 'desc')


if __name__ == '__main__':
    unittest.main()
