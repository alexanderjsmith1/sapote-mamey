"""Ambiguous CSV structure cannot choose which saved identity is ingested."""
import csv
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('csv_admission_helpers', ROOT / 'tests/test_467_ingest_reads_gene_and_bgc_from_ledger.py')
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
HEAD = 'COH-1|BGC004|gene=ctg9_2|node=NODE_9_length_9000_cov_20|region=region001|aa=321'


def seed(root):
    fixture.result(root, 'COH-1', 'COH-1_panel', [dict(gene='region001', hit_rank=1, subject_acc='A1')])
    fixture.ledger(root, [('COH-1', 'COH-1_panel', [HEAD], 'fetched')])


def source(root, kind):
    if kind == 'ledger':
        return root / fixture.LANE / '_ledger.csv'
    return next((root / fixture.LANE / 'results').rglob('*.csv'))


def rows(path):
    with path.open(newline='') as stream:
        return list(csv.reader(stream))


def save(path, data):
    with path.open('w', newline='') as stream:
        csv.writer(stream).writerows(data)


@pytest.mark.parametrize('kind', ['result', 'ledger'])
@pytest.mark.parametrize('damage', ['duplicate_primary', 'duplicate_identity', 'blank_header', 'padded_header', 'extra_cell', 'missing_cell', 'bad_quote'])
def test_ambiguous_csv_is_held_without_partial_insertion(tmp_path, kind, damage):
    seed(tmp_path)
    path = source(tmp_path, kind)
    data = rows(path)
    if damage.startswith('duplicate'):
        name = (('gene' if kind == 'result' else 'query_roster') if damage == 'duplicate_primary'
                else ('strain' if kind == 'result' else 'file'))
        index = data[0].index(name)
        data[0].insert(index, name)
        for row in data[1:]:
            row.insert(index, 'conflicting_source_value')
    elif damage == 'blank_header':
        data[0].append('')
        for row in data[1:]:
            row.append('unbound')
    elif damage == 'padded_header':
        name = 'subject_def' if kind == 'result' else 'strain'
        data[0][data[0].index(name)] = ' ' + name
    elif damage in ('extra_cell', 'missing_cell'):
        bad = data[1].copy()
        if damage == 'extra_cell':
            bad.append('unbound')
        else:
            bad.pop()
        data.append(bad)
    save(path, data)
    if damage == 'bad_quote':
        with path.open('a') as stream:
            stream.write('"unterminated')
    before = path.read_bytes()
    assert fixture.stored(fixture.run(tmp_path)) == []
    assert path.read_bytes() == before


def test_unreadable_ledger_text_is_not_replaced_into_an_identity_source(tmp_path):
    seed(tmp_path)
    path = source(tmp_path, 'ledger')
    with path.open('ab') as stream:
        stream.write(b'\xff,ignored,ignored,ignored,ignored\n')
    before = path.read_bytes()
    assert fixture.stored(fixture.run(tmp_path)) == []
    assert path.read_bytes() == before


@pytest.mark.parametrize('kind', ['result', 'ledger'])
def test_utf8_bom_keeps_valid_identity_fields(tmp_path, kind):
    seed(tmp_path)
    path = source(tmp_path, kind)
    path.write_bytes(b'\xef\xbb\xbf' + path.read_bytes())
    assert fixture.stored(fixture.run(tmp_path)) == [('COH-1', 'BGC004', 'ctg9_2', 321)]


@pytest.mark.parametrize('kind', ['result', 'ledger'])
def test_quoted_multiline_metadata_remains_valid(tmp_path, kind):
    seed(tmp_path)
    path = source(tmp_path, kind)
    data = rows(path)
    if kind == 'result':
        data[1][data[0].index('subject_def')] = 'quoted, metadata\nwith "detail"'
    else:
        data[0].append('notes')
        data[1].append('quoted, metadata\nwith "detail"')
    save(path, data)
    assert fixture.stored(fixture.run(tmp_path)) == [('COH-1', 'BGC004', 'ctg9_2', 321)]


def test_valid_bare_gene_rollup_does_not_require_a_ledger(tmp_path):
    fixture.result(tmp_path, 'COH-1', 'COH-1_panel', [dict(gene='ctg9_2', bgc_id='BGC004', aa_length=321, hit_rank=1, subject_acc='A1')])
    assert fixture.stored(fixture.run(tmp_path)) == [('COH-1', 'BGC004', 'ctg9_2', 321)]


def test_blank_optional_value_remains_valid(tmp_path):
    seed(tmp_path)
    path = source(tmp_path, 'result')
    data = rows(path)
    data[1][data[0].index('subject_def')] = ''
    save(path, data)
    assert fixture.stored(fixture.run(tmp_path)) == [('COH-1', 'BGC004', 'ctg9_2', 321)]


def test_bad_ledger_lane_does_not_abort_a_separate_valid_lane(tmp_path):
    seed(tmp_path)
    bad = source(tmp_path, 'ledger')
    data = rows(bad)
    data[0].append('query_roster')
    data[1].append(data[1][-1])
    save(bad, data)
    other = tmp_path / 'generated_other'
    seed(other)
    good = source(other, 'result')
    good_data = rows(good)
    good_data[1][good_data[0].index('subject_acc')] = 'A2'
    save(good, good_data)
    (other / fixture.LANE).rename(tmp_path / 'Blastp RESULTS/_SECOND_LANE')
    assert fixture.stored(fixture.run(tmp_path)) == [('COH-1', 'BGC004', 'ctg9_2', 321)]
