"""Recursive result discovery must recover evidence from the actual runner lane."""
import csv
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('runner_discovery_helpers', ROOT / 'tests/test_467_ingest_reads_gene_and_bgc_from_ledger.py')
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
HEAD = 'COH-1|BGC004|gene=right_gene|node=NODE_9_length_9000_cov_20|region=region001|aa=321'
EXPECTED = [('COH-1', 'BGC004', 'right_gene', 321)]


def seed(root, depth=1, complete=False):
    row = dict(gene='right_gene' if complete else 'region001', hit_rank=1, subject_acc='A1')
    if complete:
        row.update(bgc_id='BGC004', aa_length=321)
    fixture.result(root, 'COH-1', 'COH-1_panel', [row])
    fixture.ledger(root, [('COH-1', 'COH-1_panel', [HEAD], 'fetched')])
    original = next((root / fixture.LANE / 'results').rglob('*.csv'))
    target = original.parent.joinpath(*(['extra'] * depth), original.name)
    target.parent.mkdir(parents=True, exist_ok=True)
    original.rename(target)
    return target


def unrelated_ledger(path, malformed=False):
    target = path.parents[3] / '_ledger.csv'
    if malformed:
        target.write_text('duplicate,duplicate\none,two\n')
    else:
        a, b = path.parts[-3:-1]
        bad = HEAD.replace('BGC004', 'BGC009').replace('right_gene', 'wrong_gene').replace('aa=321', 'aa=444')
        with target.open('w', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=['strain', 'bgc', 'file', 'status', 'query_roster'])
            writer.writeheader()
            writer.writerow(dict(strain=a, bgc=b, file=f'{a}/{b}/query.faa', status='fetched', query_roster=json.dumps([bad])))
    return target


@pytest.mark.parametrize('depth', [1, 2])
def test_deep_result_uses_lane_and_first_two_result_components(tmp_path, depth):
    path = seed(tmp_path, depth)
    before = path.read_bytes()
    assert fixture.stored(fixture.run(tmp_path)) == EXPECTED
    assert path.read_bytes() == before


@pytest.mark.parametrize('malformed', [False, True])
def test_unrelated_parent_ledger_neither_supplies_nor_blocks_evidence(tmp_path, malformed):
    path = seed(tmp_path)
    other = unrelated_ledger(path, malformed)
    before = other.read_bytes()
    assert fixture.stored(fixture.run(tmp_path)) == EXPECTED
    assert other.read_bytes() == before


def test_unrelated_ledger_is_not_opened(tmp_path, monkeypatch):
    path = seed(tmp_path)
    other = unrelated_ledger(path)
    native = Path.open
    def checked(self, *args, **kwargs):
        assert self != other, 'Recovery opened a ledger outside the identified lane'
        return native(self, *args, **kwargs)
    monkeypatch.setattr(Path, 'open', checked)
    assert fixture.stored(fixture.run(tmp_path)) == EXPECTED


@pytest.mark.parametrize('layout', ['missing_panel', 'direct_results'])
def test_complete_shallow_csv_rows_keep_existing_admission(tmp_path, layout):
    path = seed(tmp_path, 0, complete=True)
    destination = tmp_path / fixture.LANE / 'results'
    if layout == 'missing_panel':
        destination /= 'COH-1'
    destination /= path.name
    path.rename(destination)
    assert fixture.stored(fixture.run(tmp_path)) == EXPECTED


def test_nearest_lane_inside_another_workspace_is_selected(tmp_path):
    root = tmp_path / 'Blastp RESULTS/_OUTER/results/outer/container/workspace'
    seed(root)
    assert fixture.stored(fixture.run(root)) == EXPECTED


def test_shallow_region_gene_keeps_missing_context_hold(tmp_path):
    path = seed(tmp_path, 0)
    path.rename(tmp_path / fixture.LANE / 'results' / path.name)
    assert fixture.stored(fixture.run(tmp_path)) == []


def test_complete_deep_rows_remain_admitted(tmp_path):
    seed(tmp_path, 2, complete=True)
    assert fixture.stored(fixture.run(tmp_path)) == EXPECTED
