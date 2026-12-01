"""Synthetic CLI checks: reported medians must match an even-n arithmetic median."""
import importlib.util
import json
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]


def load(name, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / 'tools'))
    spec = importlib.util.spec_from_file_location('median_behavior_' + name, ROOT / 'tools' / (name + '.py'))
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod


def test_lead_board_console_median_uses_actual_board_sizes(tmp_path, monkeypatch, capsys):
    tool = load('lead_board', monkeypatch)
    bgcs = [dict(sid=sid, bgc_id=f'BGC{i:03d}', products='NRPS', edge_status='Interior',
                 length_kb=10, contig='test_contig', region='region001')
            for sid, count in [('TEST_A', 2), ('TEST_B', 4)] for i in range(count)]
    (tmp_path / 'bgc_data.json').write_text(json.dumps({'bgcs': bgcs}))
    monkeypatch.setattr('sys.argv', ['lead_board.py', '--banked-dir', str(tmp_path)])
    tool.main()
    assert 'median 3;' in capsys.readouterr().out


def test_placement_support_console_medians(tmp_path, monkeypatch, capsys):
    tool = load('query_support_table', monkeypatch)
    placements = dict(fields=['edge_num', 'like_weight_ratio', 'pendant_length'], placements=[
        {'n': ['TEST_A'], 'p': [[1, 0.2, 0.1]]}, {'n': ['TEST_B'], 'p': [[1, 0.8, 0.1]]}])
    (tmp_path / 'epa_result.jplace').write_text(json.dumps(placements))
    (tmp_path / 'query.aligned.fasta').write_text('>TEST_A\nA---\n>TEST_B\nAAA-\n')
    monkeypatch.setattr('sys.argv', ['query_support_table.py', str(tmp_path), str(tmp_path), str(tmp_path / 'out.tsv')])
    tool.main()
    output = capsys.readouterr().out
    assert 'median=0.500' in output
    assert 'median=50.0%' in output
