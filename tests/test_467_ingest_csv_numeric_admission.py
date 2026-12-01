"""Explicit invalid numeric CSV evidence cannot become missing or poison insertion."""
import csv
import hashlib
import importlib.util
from pathlib import Path
import sqlite3

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('numeric_helpers', ROOT / 'tests/test_467_ingest_reads_gene_and_bgc_from_ledger.py')
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
NUMERIC = dict(aa_length='321', hit_rank='1', align_length='300', pct_identity='51.5',
               query_coverage='93.46', evalue='1e-30', bitscore='150.5', pct_positives='65.25')
COLS = list(NUMERIC)
BAD = [(field, value) for field in ('aa_length', 'hit_rank', 'align_length')
       for value in ('bad', '1.5', 'NaN', '9223372036854775808', '-9223372036854775809')]
BAD += [(field, value) for field in ('pct_identity', 'query_coverage', 'evalue', 'bitscore', 'pct_positives')
        for value in ('bad', 'NaN', 'inf', '-inf', '1e309', '1e-999')]


def result(root, rows):
    path = root / fixture.LANE / 'results/COH-1/BGC004/BGC004_blastp_top10_clustered.csv'
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', newline='', encoding='utf-8') as out:
        writer = csv.DictWriter(out, fieldnames=['strain', 'bgc_id', 'gene', 'subject_acc', *COLS])
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(strain='COH-1', bgc_id='BGC004', gene='ctg9_2', **row))
    return path


def values(db):
    with sqlite3.connect(db) as con:
        return con.execute('SELECT subject_acc,' + ','.join(COLS) + ' FROM hits ORDER BY subject_acc').fetchall()


@pytest.mark.parametrize('field,value', BAD)
def test_explicit_invalid_number_holds_only_its_row(tmp_path, capsys, field, value):
    path = result(tmp_path, [dict(NUMERIC, subject_acc='BAD', **{field: value}),
                             dict(NUMERIC, subject_acc='GOOD')])
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    db = fixture.run(tmp_path)
    assert values(db) == [('GOOD', 321, 1, 300, 51.5, 93.46, 1e-30, 150.5, 65.25)]
    assert 'left out: invalid numeric evidence: 1 rows' in capsys.readouterr().out
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before


def test_bad_csv_length_cannot_be_replaced_with_valid_ledger_length(tmp_path, capsys):
    result(tmp_path, [dict(NUMERIC, subject_acc='BAD', aa_length='321suffix')])
    fixture.ledger(tmp_path, [('COH-1', 'BGC004', ['COH-1|BGC004|gene=ctg9_2|aa=321'], 'fetched')])
    assert values(fixture.run(tmp_path)) == []
    assert 'left out: invalid numeric evidence: 1 rows' in capsys.readouterr().out


@pytest.mark.parametrize('field', COLS)
def test_blank_optional_number_remains_missing(tmp_path, field):
    result(tmp_path, [dict(NUMERIC, subject_acc='GOOD', **{field: '  '})])
    expected = [321, 1, 300, 51.5, 93.46, 1e-30, 150.5, 65.25]
    expected[COLS.index(field)] = None
    assert values(fixture.run(tmp_path)) == [('GOOD', *expected)]


def test_missing_numeric_columns_remain_optional(tmp_path):
    fixture.result(tmp_path, 'COH-1', 'BGC004', [dict(gene='ctg9_2', subject_acc='GOOD')])
    assert values(fixture.run(tmp_path)) == [('GOOD', *([None] * 8))]


def test_valid_zero_scientific_notation_and_integer_bound_are_preserved(tmp_path):
    row = dict(NUMERIC, subject_acc='GOOD', aa_length='0', hit_rank='01',
               align_length='9223372036854775807', pct_identity='0', query_coverage='100',
               evalue='0e-300', bitscore='1.5e2', pct_positives='100')
    result(tmp_path, [row])
    assert values(fixture.run(tmp_path)) == [('GOOD', 0, 1, 9223372036854775807, 0.0, 100.0, 0.0, 150.0, 100.0)]


def test_invalid_numeric_dry_run_keeps_store_bytes(tmp_path, capsys):
    result(tmp_path, [dict(NUMERIC, subject_acc='BAD', bitscore='inf')])
    db = fixture.make_store(tmp_path)
    before = db.read_bytes()
    assert fixture.tool.main(['--root', str(tmp_path), '--db', str(db)]) == 0
    assert 'NEW (strain,channel,gene,hit_rank,subject_acc) rows to add: 0' in capsys.readouterr().out
    assert db.read_bytes() == before


def test_smallest_subnormal_and_actual_signed_zero_are_retained(tmp_path):
    result(tmp_path, [dict(NUMERIC, subject_acc='GOOD', evalue='5e-324', bitscore='-0.0')])
    stored = values(fixture.run(tmp_path))
    assert stored[0][6] == 5e-324
    assert stored[0][7] == 0.0
