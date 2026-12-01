"""Malformed query tags must not become a fabricated gene or abort unrelated rows."""
import importlib.util
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('malformed_ingest_helpers',
    ROOT / 'tests/test_467_ingest_reads_gene_and_bgc_from_ledger.py')
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
HEAD = 'COH-1|BGC004|gene=ctg9_2|node=NODE_9_length_9000_cov_20|region=region001|aa=321'


@pytest.mark.parametrize('query', [
    HEAD.replace('|gene=ctg9_2', '|gene=ctg9_2|gene=other_gene'),
    HEAD.replace('|gene=ctg9_2', '|gene=ctg9_2|gene=ctg9_2'),
    HEAD.replace('|gene=ctg9_2', '|gene='),
])
def test_malformed_row_header_is_held(tmp_path, capsys, query):
    fixture.result(tmp_path, 'COH-1', 'COH-1_panel',
        [dict(gene=query, hit_rank=1, subject_acc='A1')])
    fixture.ledger(tmp_path, [('COH-1', 'COH-1_panel', [HEAD], 'fetched')])
    assert fixture.stored(fixture.run(tmp_path)) == []
    assert 'left out: malformed query gene tag' in capsys.readouterr().out


@pytest.mark.parametrize('query', [
    HEAD.replace('|gene=ctg9_2', '|gene=ctg9_2|gene=other_gene'),
    HEAD.replace('|gene=ctg9_2', '|gene=ctg9_2|gene=ctg9_2'),
    HEAD.replace('|gene=ctg9_2', '|gene='),
    '',
])
def test_region_row_cannot_take_gene_from_malformed_query(tmp_path, capsys, query):
    fixture.result(tmp_path, 'COH-1', 'COH-1_panel',
        [dict(gene='region001', hit_rank=1, subject_acc='A1')])
    fixture.ledger(tmp_path, [('COH-1', 'COH-1_panel', [query], 'fetched')])
    assert fixture.stored(fixture.run(tmp_path)) == []
    assert 'left out: malformed query gene tag' in capsys.readouterr().out


def test_literal_gene_is_not_bound_through_duplicate_tags(tmp_path, capsys):
    fixture.result(tmp_path, 'COH-1', 'COH-1_panel',
        [dict(gene='ctg9_2', hit_rank=1, subject_acc='A1')])
    bad = HEAD.replace('|gene=ctg9_2', '|gene=ctg9_2|gene=other_gene')
    fixture.ledger(tmp_path, [('COH-1', 'COH-1_panel', [bad], 'fetched')])
    assert fixture.stored(fixture.run(tmp_path)) == []
    assert 'left out: malformed query gene tag' in capsys.readouterr().out


def test_empty_unrelated_record_does_not_abort_a_bound_literal_gene(tmp_path):
    fixture.result(tmp_path, 'COH-1', 'COH-1_panel',
        [dict(gene='ctg9_2', hit_rank=1, subject_acc='A1')])
    fixture.ledger(tmp_path, [('COH-1', 'COH-1_panel', ['', HEAD], 'fetched')])
    assert fixture.stored(fixture.run(tmp_path)) == [('COH-1', 'BGC004', 'ctg9_2', 321)]
