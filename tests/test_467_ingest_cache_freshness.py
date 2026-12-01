"""Each command must read current ledger state, while retaining within-command lookup."""
import importlib.util
from pathlib import Path
import sqlite3
import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('freshness_helpers',
    ROOT / 'tests/test_467_ingest_reads_gene_and_bgc_from_ledger.py')
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
FIRST = 'COH-1|BGC004|gene=ctg9_2|node=NODE_9_length_9000_cov_20|region=region001|aa=321'
SECOND = 'COH-1|BGC005|gene=ctg9_2|node=NODE_9_length_9000_cov_20|region=region001|aa=123'


@pytest.mark.parametrize('initial,current', [([FIRST], [SECOND]), (None, [SECOND]),
                                           ([FIRST], None), ([FIRST], [])])
def test_second_main_uses_current_roster_without_manual_cache_clear(tmp_path, initial, current):
    fixture.tool._ledger_cache.clear()
    db = fixture.make_store(tmp_path)
    for rank, roster in enumerate([initial, current], 1):
        fixture.result(tmp_path, 'COH-1', 'COH-1_panel',
            [dict(gene='region001', hit_rank=1, subject_acc=f'A{rank}')])
        fixture.ledger(tmp_path, [('COH-1', 'COH-1_panel', roster, 'fetched')])
        assert fixture.tool.main(['--root', str(tmp_path), '--db', str(db), '--execute',
                                  '--source-workspace', 't-cache-regression']) == 0
    expected = []
    if initial:
        expected.append(('A1', 'BGC004', 'ctg9_2', 321))
    if current:
        expected.append(('A2', 'BGC005', 'ctg9_2', 123))
    with sqlite3.connect(db) as connection:
        assert connection.execute('SELECT subject_acc,bgc_id,gene,aa_length FROM hits ORDER BY subject_acc').fetchall() == expected


def test_one_command_binds_two_literal_genes_in_a_pooled_panel(tmp_path):
    other = 'COH-1|BGC005|gene=ctg10_1|node=NODE_10_length_8000_cov_20|region=region002|aa=123'
    fixture.result(tmp_path, 'COH-1', 'COH-1_pool',
        [dict(gene='ctg9_2', hit_rank=1, subject_acc='A1'),
         dict(gene='ctg10_1', hit_rank=1, subject_acc='A2')])
    fixture.ledger(tmp_path, [('COH-1', 'COH-1_pool', [FIRST, other], 'fetched')])
    assert fixture.stored(fixture.run(tmp_path)) == [('COH-1', 'BGC004', 'ctg9_2', 321),
                                                   ('COH-1', 'BGC005', 'ctg10_1', 123)]
