"""A query roster is a JSON list of strings, never a coerced identity source."""
import importlib.util
import csv
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('roster_shape_helpers',
    ROOT / 'tests/test_467_ingest_reads_gene_and_bgc_from_ledger.py')
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
HEAD = 'COH-1|BGC004|gene=ctg9_2|node=NODE_9_length_9000_cov_20|region=region001|aa=321'


@pytest.mark.parametrize('roster', [
    {'ctg9_2': 'not a query list'}, None, 42, [None], [{'gene': 'ctg9_2'}], [321], 'g', True,
    [HEAD, None], [None, HEAD], [HEAD, 321],
])
def test_malformed_roster_is_held_without_coercion(tmp_path, capsys, roster):
    fixture.result(tmp_path, 'COH-1', 'COH-1_panel',
        [dict(gene='region001', hit_rank=1, subject_acc='A1')])
    fixture.ledger(tmp_path, [('COH-1', 'COH-1_panel', roster, 'fetched')])
    assert fixture.stored(fixture.run(tmp_path)) == []
    assert 'left out: malformed lane query roster: 1 rows' in capsys.readouterr().out


def test_bad_panel_does_not_abort_a_separate_valid_panel(tmp_path, capsys):
    for panel in ['COH-1_bad', 'COH-1_good']:
        fixture.result(tmp_path, 'COH-1', panel,
            [dict(gene='region001', hit_rank=1, subject_acc=panel)])
    fixture.ledger(tmp_path, [('COH-1', 'COH-1_bad', None, 'fetched'),
                              ('COH-1', 'COH-1_good', [HEAD], 'fetched')])
    assert fixture.stored(fixture.run(tmp_path)) == [('COH-1', 'BGC004', 'ctg9_2', 321)]
    assert 'left out: malformed lane query roster: 1 rows' in capsys.readouterr().out


def test_string_list_still_binds_its_exact_query(tmp_path):
    fixture.result(tmp_path, 'COH-1', 'COH-1_panel',
        [dict(gene='region001', hit_rank=1, subject_acc='A1')])
    fixture.ledger(tmp_path, [('COH-1', 'COH-1_panel', [HEAD], 'fetched')])
    assert fixture.stored(fixture.run(tmp_path)) == [('COH-1', 'BGC004', 'ctg9_2', 321)]


@pytest.mark.parametrize('bad_index', [0, 1])
def test_invalid_json_record_cannot_be_discarded_to_make_one_query(tmp_path, capsys, bad_index):
    fixture.result(tmp_path, 'COH-1', 'COH-1_panel',
        [dict(gene='region001', hit_rank=1, subject_acc='A1')])
    fixture.ledger(tmp_path, [('COH-1', 'COH-1_panel', [HEAD], 'fetched'),
                              ('COH-1', 'COH-1_panel', [HEAD], 'fetched')])
    path = tmp_path / fixture.LANE / '_ledger.csv'
    with path.open(newline='') as handle:
        rows = list(csv.DictReader(handle))
    rows[bad_index]['query_roster'] = '[not-json'
    with path.open('w', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    assert fixture.stored(fixture.run(tmp_path)) == []
    assert 'left out: malformed lane query roster: 1 rows' in capsys.readouterr().out
