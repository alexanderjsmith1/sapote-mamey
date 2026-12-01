"""Synthetic reader controls; no biological identity or production claim."""
import csv
from pathlib import Path
import pytest
from mamey.modeb_subsections import gene_clusterblast


def package(path, values):
    with (path / 'TEST_4A2_ClusterBlast_per_gene.csv').open('w', newline='') as fh:
        writer = csv.DictWriter(fh, fieldnames=['bgc_id', 'reference', 'query_gene', 'pct_identity'])
        writer.writeheader()
        writer.writerows(dict(bgc_id='BGC001', reference='SYNTHETIC_REFERENCE', query_gene=f'g{i}',
                              pct_identity=value) for i, value in enumerate(values))
    return path


@pytest.mark.parametrize('missing', ['', 'NA', 'nan', 'inf', 'not available', 'bad value', '-1', '101'])
def test_missing_identity_does_not_become_zero(tmp_path, missing):
    out = gene_clusterblast(package(tmp_path, [80, missing]), 'BGC001')
    assert '| 2 | 80% |' in out
    assert '1 of 2 hit rows' in out


def test_all_missing_is_not_a_measured_zero(tmp_path):
    out = gene_clusterblast(package(tmp_path, ['', 'NA']), 'BGC001')
    assert '| 2 | not recorded |' in out
    assert '0 of 2 hit rows' in out


def test_real_zero_is_retained(tmp_path):
    out = gene_clusterblast(package(tmp_path, [0, 80]), 'BGC001')
    assert '| 2 | 40% |' in out
    assert 'Missing or invalid identities' not in out


def test_percent_text_uses_the_shared_missing_value_reader(tmp_path):
    out = gene_clusterblast(package(tmp_path, ['0%', '80%']), 'BGC001')
    assert '| 2 | 40% |' in out


def test_measured_zero_ranks_ahead_of_unrecorded_identity(tmp_path):
    path = tmp_path / 'TEST_4A2_ClusterBlast_per_gene.csv'
    path.write_text('bgc_id,reference,query_gene,pct_identity\n'
                    'BGC001,UNRECORDED,g1,\nBGC001,VALID_ZERO,g2,0\n')
    out = gene_clusterblast(tmp_path, 'BGC001')
    assert out.index('| VALID_ZERO') < out.index('| UNRECORDED')
