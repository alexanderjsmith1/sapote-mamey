"""Offline ingest must leave contradictory recorded query identities unresolved."""
import importlib.util
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('identity_conflict_helpers',
    ROOT / 'tests/test_467_ingest_reads_gene_and_bgc_from_ledger.py')
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)


def head(strain='COH-1', bgc='BGC004', length=321):
    return f'{strain}|{bgc}|gene=ctg9_2|node=NODE_9_length_9000_cov_20|region=region001|aa={length}'


@pytest.mark.parametrize('bgc,gene,length,heads', [
    ('BGC009', 'ctg9_2', '', [head()]),
    ('COH-1_panel', 'ctg9_2', '', [head(), head(bgc='BGC005', length=123)]),
    ('COH-1_panel', 'ctg9_2', '', [head(strain='COH-2')]),
    ('COH-1_panel', head(strain='COH-2'), '', [head()]),
    ('COH-1_panel', 'ctg9_2', 400, [head()]),
    ('COH-1_panel', 'ctg9_2', '', [head(), head(length=400)]),
    ('BGC009', head(), '', []),
])
def test_contradiction_is_left_out(tmp_path, capsys, bgc, gene, length, heads):
    fixture.result(tmp_path, 'COH-1', 'COH-1_panel',
        [dict(bgc_id=bgc, gene=gene, aa_length=length, hit_rank=1, subject_acc='A1')])
    fixture.ledger(tmp_path, [('COH-1', 'COH-1_panel', heads, 'fetched')])
    assert fixture.stored(fixture.run(tmp_path)) == []
    assert 'left out: conflicting recorded query identity' in capsys.readouterr().out


def test_consistent_duplicate_records_are_not_conflicts(tmp_path):
    fixture.result(tmp_path, 'COH-1', 'BGC004',
        [dict(gene='ctg9_2', aa_length=321, hit_rank=1, subject_acc='A1')])
    fixture.ledger(tmp_path, [('COH-1', 'BGC004', [head(), head()], 'fetched')])
    assert fixture.stored(fixture.run(tmp_path)) == [('COH-1', 'BGC004', 'ctg9_2', 321)]


def test_only_exact_gene_tag_is_used(tmp_path):
    query = head().replace('|gene=ctg9_2', '|note_gene=decoy|gene=ctg9_2')
    fixture.result(tmp_path, 'COH-1', 'COH-1_panel',
        [dict(gene=query, hit_rank=1, subject_acc='A1')])
    fixture.ledger(tmp_path, [('COH-1', 'COH-1_panel', [head()], 'fetched')])
    assert fixture.stored(fixture.run(tmp_path)) == [('COH-1', 'BGC004', 'ctg9_2', 321)]
