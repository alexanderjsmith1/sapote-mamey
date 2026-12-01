"""Length metadata is an exact token set, not the first numeric-looking substring."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('query_length_helpers', ROOT / 'tests/test_467_ingest_reads_gene_and_bgc_from_ledger.py')
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
STEM = 'COH-1|BGC004|gene=ctg9_2|node=NODE_9_length_9000_cov_20|region=region001'


def seed(root, tail):
    fixture.result(root, 'COH-1', 'COH-1_panel', [dict(gene='region001', hit_rank=1, subject_acc='A1')])
    fixture.ledger(root, [('COH-1', 'COH-1_panel', [STEM + ('|' + tail if tail else '')], 'fetched')])


@pytest.mark.parametrize('tail', [
    'aa=321|len=444', 'len=444|aa=321', 'aa=321|aa=444', 'len=321|len=444',
    'aa=321suffix', 'aa=', 'len=-1', 'len=NaN', 'aa=321|len=', 'len=9223372036854775808',
])
def test_malformed_or_conflicting_ledger_lengths_hold_the_result(tmp_path, capsys, tail):
    seed(tmp_path, tail)
    path = tmp_path / fixture.LANE / '_ledger.csv'
    before = path.read_bytes()
    assert fixture.stored(fixture.run(tmp_path)) == []
    assert 'left out: malformed or conflicting query length: 1 rows' in capsys.readouterr().out
    assert path.read_bytes() == before


@pytest.mark.parametrize('tail', ['aa=321|len=444', 'aa=321suffix'])
def test_tagged_result_header_length_conflicts_are_held_too(tmp_path, capsys, tail):
    fixture.result(tmp_path, 'COH-1', 'COH-1_panel', [dict(gene=STEM + '|' + tail, hit_rank=1, subject_acc='A1')])
    assert fixture.stored(fixture.run(tmp_path)) == []
    assert 'left out: malformed or conflicting query length: 1 rows' in capsys.readouterr().out


@pytest.mark.parametrize('tail,expected', [
    ('aa=321', 321), ('len=321', 321), ('aa=321|len=0321', 321), ('aa=0|len=0', 0),
    ('', None), ('aa=321 query annotation', 321), ('note-aa=777|aa=321', 321),
    ('other=len=777|len=321', 321),
])
def test_exact_agreeing_zero_missing_and_legacy_lengths_remain_supported(tmp_path, tail, expected):
    seed(tmp_path, tail)
    assert fixture.stored(fixture.run(tmp_path)) == [('COH-1', 'BGC004', 'ctg9_2', expected)]


def test_other_gene_length_does_not_poison_the_selected_query(tmp_path):
    fixture.result(tmp_path, 'COH-1', 'COH-1_panel', [dict(gene='ctg9_2', bgc_id='BGC004', hit_rank=1, subject_acc='A1')])
    other = STEM.replace('ctg9_2', 'ctg9_3') + '|aa=bad'
    fixture.ledger(tmp_path, [('COH-1', 'COH-1_panel', [STEM + '|aa=321', other], 'fetched')])
    assert fixture.stored(fixture.run(tmp_path)) == [('COH-1', 'BGC004', 'ctg9_2', 321)]


def test_valid_panel_continues_when_another_has_conflicting_lengths(tmp_path):
    seed(tmp_path, 'aa=321|len=444')
    fixture.result(tmp_path, 'COH-1', 'COH-1_good', [dict(gene='region001', hit_rank=1, subject_acc='A2')])
    fixture.ledger(tmp_path, [('COH-1', 'COH-1_panel', [STEM + '|aa=321|len=444'], 'fetched'),
                              ('COH-1', 'COH-1_good', [STEM + '|aa=321'], 'fetched')])
    assert fixture.stored(fixture.run(tmp_path)) == [('COH-1', 'BGC004', 'ctg9_2', 321)]
