"""Ledger container metadata must agree with its file key, not pooled BGC aliases."""
import csv
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('ledger_container_helpers', ROOT / 'tests/test_467_ingest_reads_gene_and_bgc_from_ledger.py')
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
HEAD = 'COH-1|BGC004|gene=ctg9_2|node=NODE_9_length_9000_cov_20|region=region001|aa=321'


def seed(root, count=1):
    fixture.result(root, 'COH-1', 'COH-1_panel', [dict(gene='region001', hit_rank=1, subject_acc='A1')])
    fixture.ledger(root, [('COH-1', 'COH-1_panel', [HEAD], 'fetched')] * count)


def read(root):
    path = root / fixture.LANE / '_ledger.csv'
    with path.open(newline='') as stream:
        reader = csv.DictReader(stream)
        return path, reader.fieldnames, list(reader)


def write(path, fields, rows):
    with path.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


@pytest.mark.parametrize('field,value', [('strain', 'COH-2'), ('bgc', 'another_panel')])
@pytest.mark.parametrize('bad_index', [0, 1])
def test_fetched_container_conflict_stays_held_across_valid_history(tmp_path, capsys, field, value, bad_index):
    seed(tmp_path, 2)
    path, fields, rows = read(tmp_path)
    rows[bad_index][field] = value
    write(path, fields, rows)
    before = path.read_bytes()
    assert fixture.stored(fixture.run(tmp_path)) == []
    assert 'left out: conflicting lane ledger identity: 1 rows' in capsys.readouterr().out
    assert path.read_bytes() == before


@pytest.mark.parametrize('conflict_index', [0, 1])
def test_identity_conflict_is_not_downgraded_to_a_roster_error(tmp_path, capsys, conflict_index):
    seed(tmp_path, 2)
    path, fields, rows = read(tmp_path)
    rows[conflict_index]['strain'] = 'COH-2'
    rows[1 - conflict_index]['query_roster'] = '[broken-json'
    write(path, fields, rows)
    assert fixture.stored(fixture.run(tmp_path)) == []
    assert 'left out: conflicting lane ledger identity: 1 rows' in capsys.readouterr().out


def test_unfetched_history_does_not_poison_fetched_evidence(tmp_path):
    seed(tmp_path, 2)
    path, fields, rows = read(tmp_path)
    rows[0].update(strain='COH-2', bgc='other_panel', status='submitted')
    write(path, fields, rows)
    assert fixture.stored(fixture.run(tmp_path)) == [('COH-1', 'BGC004', 'ctg9_2', 321)]


def test_blank_optional_container_metadata_keeps_legacy_behavior(tmp_path):
    seed(tmp_path)
    path, fields, rows = read(tmp_path)
    rows[0].update(strain='', bgc='')
    write(path, fields, rows)
    assert fixture.stored(fixture.run(tmp_path)) == [('COH-1', 'BGC004', 'ctg9_2', 321)]


def test_absent_optional_container_columns_keep_legacy_behavior(tmp_path):
    seed(tmp_path)
    path, fields, rows = read(tmp_path)
    fields = [f for f in fields if f not in {'strain', 'bgc'}]
    write(path, fields, [{k: v for k, v in row.items() if k in fields} for row in rows])
    assert fixture.stored(fixture.run(tmp_path)) == [('COH-1', 'BGC004', 'ctg9_2', 321)]


def test_pool_folder_is_not_required_to_equal_query_bgc_alias(tmp_path):
    fixture.result(tmp_path, 'COH-1', 'COH-1_pool', [dict(gene='ctg9_2', bgc_id='BGC004', hit_rank=1, subject_acc='A1')])
    other = HEAD.replace('BGC004', 'BGC005').replace('ctg9_2', 'ctg9_3')
    fixture.ledger(tmp_path, [('COH-1', 'COH-1_pool', [HEAD, other], 'fetched')])
    assert fixture.stored(fixture.run(tmp_path)) == [('COH-1', 'BGC004', 'ctg9_2', 321)]


def test_separate_valid_panel_proceeds(tmp_path):
    seed(tmp_path)
    fixture.result(tmp_path, 'COH-1', 'COH-1_good', [dict(gene='region001', hit_rank=1, subject_acc='A2')])
    fixture.ledger(tmp_path, [('COH-1', 'COH-1_panel', [HEAD], 'fetched'), ('COH-1', 'COH-1_good', [HEAD], 'fetched')])
    path, fields, rows = read(tmp_path)
    rows[0]['strain'] = 'COH-2'
    write(path, fields, rows)
    assert fixture.stored(fixture.run(tmp_path)) == [('COH-1', 'BGC004', 'ctg9_2', 321)]


def test_next_command_rereads_repaired_container_metadata(tmp_path):
    seed(tmp_path)
    path, fields, rows = read(tmp_path)
    rows[0]['strain'] = 'COH-2'
    write(path, fields, rows)
    db = fixture.make_store(tmp_path)
    argv = ['--root', str(tmp_path), '--db', str(db), '--execute', '--source-workspace', 't-import']
    assert fixture.tool.main(argv) == 0
    assert fixture.stored(db) == []
    rows[0]['strain'] = 'COH-1'
    write(path, fields, rows)
    assert fixture.tool.main(argv) == 0
    assert fixture.stored(db) == [('COH-1', 'BGC004', 'ctg9_2', 321)]
