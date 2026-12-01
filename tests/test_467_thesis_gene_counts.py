"""Saved counts must retain split genes, overlapping flags and source identity."""
import csv
import hashlib
import importlib.util
import json
from pathlib import Path
import pytest


@pytest.fixture
def tool():
    path = Path(__file__).resolve().parents[1] / 'tools/thesis_gene_counts.py'
    spec = importlib.util.spec_from_file_location('counts_reader', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def make_run(path, counts=None, locations=None):
    path.mkdir()
    counts = counts or dict(reference_genes=3, core=2, core_proteins=2, clear=1,
                           ambiguous=0, not_found=0, other=0, set_aside=1, split=1)
    (path / 'gap_rescue_receipt.json').write_text(json.dumps({
        'core': 'TEST / NODE_1_length_9000_cov_20 / region001 / BGC007',
        'reference': 'reference.gbk'}))
    with (path / 'gene_table_counts.tsv').open('w') as f:
        w = csv.DictWriter(f, fieldnames=list(counts), delimiter='\t')
        w.writeheader(); w.writerow(counts)
    locations = locations or ['BGC007, NODE_1 (core)',
        'split across BGC007, NODE_1 (core) + BGC008, NODE_2',
        'NODE_3, no antiSMASH region, other contig; paralog family']
    with (path / 'gene_table.tsv').open('w') as f:
        w = csv.DictWriter(f, fieldnames=['Reference gene', 'Location', 'Contig'], delimiter='\t')
        w.writeheader()
        for i, location in enumerate(locations):
            w.writerow({'Reference gene': str(i), 'Location': location, 'Contig': 'IGNORED_CONTIG_999'})
    return path


def test_split_and_overlap_are_preserved(tool, tmp_path):
    folder = make_run(tmp_path / 'run')
    result = tool.read_run(folder)
    assert result['counts']['reference_genes'] == 3
    assert result['counts']['core'] == 2
    assert result['counts']['set_aside'] == 1
    assert result['counts']['split'] == 1
    assert result['location_contig_labels'] == ['NODE_1', 'NODE_2', 'NODE_3']
    assert result['location_contig_label_count'] == 3
    source = result['sources']['gene_table.tsv']
    assert source['sha256'] == hashlib.sha256((folder / 'gene_table.tsv').read_bytes()).hexdigest()


@pytest.mark.parametrize('field,value', [('core', ''), ('split', '-1'), ('set_aside', 'unknown'), ('clear', '1.5')])
def test_bad_counts_are_not_zero(tool, tmp_path, field, value):
    c = dict(reference_genes=3, core=2, core_proteins=2, clear=1, ambiguous=0,
             not_found=0, other=0, set_aside=0, split=0)
    c[field] = value
    folder = make_run(tmp_path / 'run', c)
    with pytest.raises(ValueError, match='COUNTS_HOLD'):
        tool.read_run(folder)


def test_wrong_partition_and_truncated_table_refused(tool, tmp_path):
    folder = make_run(tmp_path / 'run', locations=['BGC007, NODE_1 (core)'])
    with pytest.raises(ValueError, match='TABLE_HOLD'):
        tool.read_run(folder)
    p = folder / 'gene_table_counts.tsv'
    p.write_text(p.read_text().replace('3\t2\t2\t1', '4\t2\t2\t1'))
    with pytest.raises(ValueError, match='partition'):
        tool.read_run(folder)


def test_unknown_location_is_explicit_hold(tool, tmp_path):
    result = tool.read_run(make_run(tmp_path / 'run', locations=['status future'] * 3))
    assert result['location_contig_label_count'] is None
    assert result['location_hold_rows'] == [1, 2, 3]


def test_no_output_or_source_overwrite(tool, tmp_path):
    folder = make_run(tmp_path / 'run')
    source = folder / 'gene_table.tsv'
    before = source.read_bytes()
    assert tool.main(['--run', str(folder), '--out', str(source)]) == 2
    assert source.read_bytes() == before


def test_identity_and_empty_rows_are_held(tool, tmp_path):
    folder = make_run(tmp_path / 'run')
    (folder / 'gap_rescue_receipt.json').write_text('{"core":"TEST / BGC007"}')
    with pytest.raises(ValueError, match='IDENTITY_HOLD'):
        tool.read_run(folder)


def test_shared_weaker_is_separate_from_other(tool, tmp_path):
    c = dict(reference_genes=3, core=1, core_proteins=1, clear=0, ambiguous=0,
             not_found=1, other=0, set_aside=0, split=0, shared_weaker=1)
    result = tool.read_run(make_run(tmp_path / 'run', c))
    assert result['counts'] == c


def test_counts_from_actual_renderer_producer(tool, tmp_path, monkeypatch):
    import sys
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'tools'))
    from gap_rescue_locus_map import count_summary
    rows = [dict(status='PRESENT_IN_CORE', best_locus='gene1'),
            dict(status='SHARED_WEAKER_MATCH', best_locus='gene1'),
            dict(status='MISSING_NOT_FOUND')]
    produced = count_summary(rows)
    assert produced['other'] == 0 and produced['shared_weaker'] == 1
    assert tool.read_run(make_run(tmp_path / 'run', produced))['counts'] == produced


def test_new_output_inside_bundle_is_refused(tool, tmp_path):
    folder = make_run(tmp_path / 'run')
    out = Path(tool.__file__).resolve().parents[1] / 'forbidden_counts.json'
    assert not out.exists()
    assert tool.main(['--run', str(folder), '--out', str(out)]) == 2
    assert not out.exists()
