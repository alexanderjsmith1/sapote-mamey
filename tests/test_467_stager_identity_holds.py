"""Synthetic source records and local output paths; no queries are submitted."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace as Obj
import pytest


@pytest.fixture
def tool():
    p = Path(__file__).resolve().parents[1] / 'tools/blastp_crawl/stage_bgc_queries.py'
    spec = importlib.util.spec_from_file_location('stager_identity', p)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod


def feature(locus='gene1', aa='MPEPTIDE'):
    return Obj(type='CDS', qualifiers={'locus_tag': [locus], 'translation': [aa], 'gene_kind': ['biosynthetic']})


def setup(tool, monkeypatch, *, repeated=False):
    bgcs = [Obj(source_gbk='one.region001.gbk', bgc_id='BGC001', contig='contig_one', region_number=1)]
    regions = [('one.region001.gbk', Obj(id='contig_one', features=[feature()]))]
    if repeated:
        bgcs.append(Obj(source_gbk='two.region001.gbk', bgc_id='BGC002', contig='contig_two', region_number=1))
        regions.append(('two.region001.gbk', Obj(id='contig_two', features=[feature()])))
    whole = [('whole.gbk', Obj(id='actual_contig', features=[feature('outside_gene')]))]
    monkeypatch.setattr(tool, 'parse_bgcs_from_zip', lambda _: bgcs)
    monkeypatch.setattr(tool, 'read_genbank_records', lambda _, **kw: regions if kw.get('region_only') else whole)


def test_conflicting_repeated_locus_does_not_select_first(tool, monkeypatch):
    setup(tool, monkeypatch, repeated=True)
    with pytest.raises(ValueError, match='IDENTITY_HOLD'):
        tool.plan('synthetic.zip', 'TEST')


def test_supplied_region_assignment_is_not_ignored(tool, monkeypatch):
    setup(tool, monkeypatch)
    with pytest.raises(ValueError, match='IDENTITY_HOLD'):
        tool.plan('synthetic.zip', 'TEST', [['gene1', 'BGC001', 'wrong_contig']])


def test_outside_region_contig_must_match_genome_record(tool, monkeypatch):
    setup(tool, monkeypatch)
    with pytest.raises(ValueError, match='IDENTITY_HOLD'):
        tool.plan('synthetic.zip', 'TEST', [['outside_gene', 'BGC001', 'wrong_contig']])


def test_valid_outside_assignment_keeps_region_unresolved(tool, monkeypatch):
    setup(tool, monkeypatch)
    rows, missing = tool.plan('synthetic.zip', 'TEST', [['outside_gene', 'BGC001', 'actual_contig']])
    assert rows == [('BGC001', 'actual_contig', '', 'outside_gene', 'MPEPTIDE')]
    assert not missing


def test_arbitrary_alias_is_not_a_directory_component(tool, tmp_path):
    with pytest.raises(ValueError, match='IDENTITY_HOLD'):
        tool.query_path(tmp_path / 'queue', 'TEST', '../../elsewhere', 'contig', 'gene')


def test_parent_strain_path_is_held_before_reading_inputs(tool, tmp_path):
    assert tool.main(['--zip', 'does-not-exist.zip', '--strain', '..', '--out', str(tmp_path / 'queue'), '--write']) == 2
    assert not (tmp_path / 'queue').exists()


def test_symlinked_bgc_target_cannot_escape_queue(tool, tmp_path, monkeypatch):
    out = tmp_path / 'queue'; (out / 'TEST').mkdir(parents=True)
    outside = tmp_path / 'outside'; outside.mkdir()
    (out / 'TEST/BGC001').symlink_to(outside, target_is_directory=True)
    monkeypatch.setattr(tool, 'plan', lambda *a: ([('BGC001', 'contig', 'region001', 'gene', 'MPEPTIDE')], []))
    assert tool.main(['--zip', 'synthetic.zip', '--strain', 'TEST', '--out', str(out), '--write']) == 2
    assert list(outside.iterdir()) == []
    assert not (out / 'STAGED_TEST.tsv').exists()


def test_header_delimiter_is_not_accepted_in_contig(tool, tmp_path):
    with pytest.raises(ValueError, match='IDENTITY_HOLD'):
        tool.query_path(tmp_path, 'TEST', 'BGC001', 'contig|region=wrong', 'gene')


def test_dangling_manifest_link_is_not_followed(tool, tmp_path, monkeypatch):
    out = tmp_path / 'queue'; out.mkdir()
    outside = tmp_path / 'outside.tsv'
    (out / 'STAGED_TEST.tsv').symlink_to(outside)
    monkeypatch.setattr(tool, 'plan', lambda *a: ([('BGC001', 'contig', 'region001', 'gene', 'MPEPTIDE')], []))
    assert tool.main(['--zip', 'synthetic.zip', '--strain', 'TEST', '--out', str(out), '--write']) == 2
    assert not outside.exists()
    assert not list(out.rglob('*.faa'))
