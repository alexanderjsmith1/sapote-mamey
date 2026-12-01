"""Tagged staged query headers must retain the actual gene during offline ingest."""
import importlib.util
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('tagged_ingest_helpers',
    ROOT / 'tests/test_467_ingest_reads_gene_and_bgc_from_ledger.py')
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)


@pytest.mark.parametrize('suffix', [
    '|node=NODE_9_length_9000_cov_20|region=region001|aa=321',
    '|aa=321|node=NODE_9_length_9000_cov_20',
    '|aa=321 query annotation',
    '',
])
def test_tagged_header_gets_gene_and_then_matches_ledger(tmp_path, suffix):
    head = 'COH-1|BGC004|gene=ctg9__2' + suffix
    fixture.result(tmp_path, 'COH-1', 'COH-1_p0001',
        [dict(gene=head, hit_rank=1, subject_acc='A1')])
    fixture.ledger(tmp_path, [('COH-1', 'COH-1_p0001',
        ['COH-1|BGC004|gene=ctg9__2|node=NODE_9_length_9000_cov_20|region=region001|aa=321'], 'fetched')])
    assert fixture.stored(fixture.run(tmp_path)) == [('COH-1', 'BGC004', 'ctg9__2', 321)]


def test_tagged_header_alone_does_not_invent_ledger_bgc_or_length(tmp_path):
    fixture.result(tmp_path, 'COH-1', 'COH-1_p0001', [dict(
        gene='COH-1|BGC004|gene=ctg9_2|aa=321', hit_rank=1, subject_acc='A1')])
    assert fixture.stored(fixture.run(tmp_path)) == [('COH-1', 'COH-1_p0001', 'ctg9_2', None)]


def test_legacy_defline_keeps_previous_locus_rule(tmp_path):
    fixture.result(tmp_path, 'COH-1', 'BGC004', [dict(
        gene='COH-1__BGC004__ctg9_2 aa=321', hit_rank=1, subject_acc='A1')])
    assert fixture.stored(fixture.run(tmp_path)) == [('COH-1', 'BGC004', 'ctg9_2', None)]
