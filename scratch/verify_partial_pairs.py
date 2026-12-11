import os
import sys
import tempfile
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
plt.show = lambda *args, **kwargs: None

REPO_LEMS = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'LEMS'))
sys.path.insert(0, REPO_LEMS)

from LEMS_PairsPlotHelper import (
    load_pairs_csv,
    get_sorted_indices_with_pairs,
    has_pair_header_titles,
)
from LEMS_multiboxplots import _render_and_save_dual_boxplot
from LEMS_multibarcharts import _render_and_save_dual_barchart
from LEMS_multiscatterslopt import _render_and_save_dual_scatter


def test_group_csv_and_dedup():
    csv_content = """Group,Name,test_code,data_key,path
Staged UpDraft S,Natural,3B,3B,/data/3B/UnFormattedDataL2.csv
Staged UpDraft S,Forced,3R1,3R1,/data/3R1/UnFormattedDataL2.csv
,Staged UpDraft S,,d3B/3R1,
,Natural,3B,3B,/data/3B/UnFormattedDataL2.csv
,Forced,3R2,3R2,/data/3R2/UnFormattedDataL2.csv
,Staged CrossDraft S,,d3B/3R2,
,Natural,4B,4B,/data/4B/UnFormattedDataL2.csv
,Forced,4R,4R,/data/4R/UnFormattedDataL2.csv
,Staged CrossDraft L,,d4B/4R,
,Natural,5B,5B,/data/5B/UnFormattedDataL2.csv
,Forced,5R1,5R1,/data/5R1/UnFormattedDataL2.csv
,Boosted Catalytic,,d5B/5R1,
"""
    with tempfile.NamedTemporaryFile('w', suffix='.csv', delete=False) as tf:
        tf.write(csv_content)
        tf_path = tf.name
    try:
        paths, labels, pair_groups, test_groups = load_pairs_csv(tf_path, identifier='code')
        # Simulate LEMSDataCruncher_L3 priority: test_groups has named group -> use test_groups
        assert any(g.get('name') for g in test_groups), "Expected named test_group"
        assert len(paths) == 8
        # Values: 3B=6.6, 3R1=15.7, 3B(dup)=6.6, 3R2=6.7, 4B=8.2, 4R=8.2, 5B=4.9, 5R1=4.4
        vals = [6.6, 15.7, 6.6, 6.7, 8.2, 8.2, 4.9, 4.4]
        ordered, remapped, mode = get_sorted_indices_with_pairs(
            vals, sort_order='Smallest', pair_groups=test_groups, inputpaths=paths
        )
        assert mode == 'partial_pairs', f"Expected partial_pairs, got {mode}"
        ordered_codes = [labels[i] for i in ordered]
        # 3B and 3R1 pinned on left; duplicate 3B excluded; remaining sorted: 5R1(4.4), 5B(4.9), 3R2(6.7), 4B(8.2), 4R(8.2)
        assert ordered_codes == ['3B', '3R1', '5R1', '5B', '3R2', '4B', '4R'], f"Got {ordered_codes}"
        assert len(remapped) == 1
        assert remapped[0]['start'] == 0 and remapped[0]['end'] == 1
        assert remapped[0]['name'] == 'Staged UpDraft S'
        assert has_pair_header_titles(remapped) is True
        print("PASS: test_group_csv_and_dedup")
    finally:
        os.unlink(tf_path)


def test_single_d_pair_csv():
    csv_content = """Name,test_code,data_key,path
Natural,3B,3B,/data/3B/UnFormattedDataL2.csv
Forced,3R1,3R1,/data/3R1/UnFormattedDataL2.csv
"Staged UpDraft, S",,d3B/3R1,
Sirocco 12mm,5R1,5R1,/data/5R1/UnFormattedDataL2.csv
Sirocco Base,5B,5B,/data/5B/UnFormattedDataL2.csv
Sirocco 3mm,5R2,5R2,/data/5R2/UnFormattedDataL2.csv
"""
    with tempfile.NamedTemporaryFile('w', suffix='.csv', delete=False) as tf:
        tf.write(csv_content)
        tf_path = tf.name
    try:
        paths, labels, pair_groups, test_groups = load_pairs_csv(tf_path, identifier='code')
        vals = [6.6, 15.7, 4.4, 4.9, 5.2]
        ordered, remapped, mode = get_sorted_indices_with_pairs(
            vals, sort_order='Smallest', pair_groups=pair_groups, inputpaths=paths
        )
        assert mode == 'partial_pairs'
        assert [labels[i] for i in ordered] == ['3B', '3R1', '5R1', '5B', '5R2']
        assert len(remapped) == 1 and remapped[0]['name'] == 'Staged UpDraft, S'
        print("PASS: test_single_d_pair_csv")
    finally:
        os.unlink(tf_path)


def test_modes_plain_and_full_pairs():
    vals = [10.0, 2.0, 5.0]
    ordered, _, mode = get_sorted_indices_with_pairs(vals, sort_order='Smallest', pair_groups=None)
    assert mode == 'plain' and ordered == [1, 2, 0]

    full_groups = [
        {'name': 'P1', 'start': 0, 'end': 1, 'indices': [0, 1]},
        {'name': 'P2', 'start': 2, 'end': 2, 'indices': [2]},
    ]
    ordered2, _, mode2 = get_sorted_indices_with_pairs(vals, sort_order='Smallest', pair_groups=full_groups)
    assert mode2 == 'full_pairs' and ordered2 == [0, 1, 2]
    print("PASS: test_modes_plain_and_full_pairs")


def test_render_13_stoves_plots():
    # Replicate the 13 stoves from the reference image, with 3B & 3R1 as the shaded pair on the left
    # and the remaining 11 stoves sorted smallest-to-largest on the right (including 2B with missing right data)
    raw = [
        ('3B',  [6.3, 6.6, 6.8],  [6.0, 12.0, 13.0]),
        ('3R1', [14.4, 15.7, 16.7], [3.0, 4.7, 5.5]),
        ('5R1', [3.4, 4.2, 5.6],  [10.2, 13.0, 16.0]),
        ('5B',  [3.6, 4.3, 6.9],  [11.4, 13.3, 19.2]),
        ('5R2', [4.5, 5.0, 6.4],  [11.3, 15.5, 19.9]),
        ('3R2', [6.5, 6.6, 7.2],  [7.0, 8.3, 9.5]),
        ('1B',  [6.2, 7.7, 9.9],  [5.2, 7.5, 11.4]),
        ('2R',  [7.7, 8.1, 8.2],  [3.0, 3.4, 3.6]),
        ('4R',  [7.3, 7.9, 9.5],  [6.3, 8.5, 10.6]),
        ('1R2', [8.7, 9.2, 10.1], [6.9, 7.1, 7.3]),
        ('1R1', [8.5, 9.1, 10.5], [4.1, 5.0, 5.2]),
        ('0B',  [9.1, 10.1, 14.9], [7.5, 10.7, 13.4]),
        ('2B',  [12.7, 12.7, 12.7], []),
    ]
    labels = [r[0] for r in raw]
    data_l = [r[1] for r in raw]
    data_r = [r[2] for r in raw]
    pair_groups = [{'name': 'Staged UpDraft, S', 'start': 0, 'end': 1, 'indices': [0, 1], 'data_key': 'd3B/3R1'}]

    ordered, remapped, mode = get_sorted_indices_with_pairs(data_l, sort_order='Smallest', pair_groups=pair_groups)
    assert mode == 'partial_pairs'
    labels = [labels[i] for i in ordered]
    data_l = [data_l[i] for i in ordered]
    data_r = [data_r[i] for i in ordered]

    out_dir = os.path.dirname(__file__)
    logs = []

    box_path = os.path.join(out_dir, 'verify_partial_pair_dual_boxplot.png')
    _render_and_save_dual_boxplot(
        data_l, data_r, labels,
        'Firepower Carbon LP Gasifier (kW)', 'Burn Time Low Power (hr)',
        'Firepower Carbon LP Gasifier', 'Burn Time Low Power',
        remapped, box_path, logs, figsize=(10.5, 5.0), font_size=10, identifier='code'
    )
    assert os.path.exists(box_path)

    bar_l = [sum(x) / len(x) for x in data_l]
    bar_r = [sum(x) / len(x) if x else float('nan') for x in data_r]
    conf_l = [0.5] * len(bar_l)
    conf_r = [0.5 if x else 0.0 for x in data_r]
    bar_path = os.path.join(out_dir, 'verify_partial_pair_dual_barchart.png')
    _render_and_save_dual_barchart(
        bar_l, conf_l, bar_r, conf_r, labels,
        'Firepower Carbon LP Gasifier (kW)', 'Burn Time Low Power (hr)',
        'Firepower Carbon LP Gasifier', 'Burn Time Low Power',
        remapped, bar_path, logs, figsize=(10.5, 5.0), font_size=10, identifier='code'
    )
    assert os.path.exists(bar_path)

    pts_l = [(vals, [(f'{lbl} {j}', v, '') for j, v in enumerate(vals)]) for lbl, vals in zip(labels, data_l)]
    pts_r = [(vals, [(f'{lbl} {j}', v, '') for j, v in enumerate(vals)]) for lbl, vals in zip(labels, data_r)]
    scat_path = os.path.join(out_dir, 'verify_partial_pair_dual_scatter.png')
    _render_and_save_dual_scatter(
        pts_l, pts_r, labels, 'kW', 'hr',
        'Firepower Carbon LP Gasifier (kW)', 'Burn Time Low Power (hr)',
        remapped, scat_path, logs,
        'Firepower Carbon LP Gasifier', 'Burn Time Low Power',
        figsize=(10.5, 5.0), font_size=10, identifier='code'
    )
    assert os.path.exists(scat_path)
    print("PASS: test_render_13_stoves_plots")


if __name__ == '__main__':
    test_group_csv_and_dedup()
    test_single_d_pair_csv()
    test_modes_plain_and_full_pairs()
    test_render_13_stoves_plots()
    print("ALL TESTS PASSED")
