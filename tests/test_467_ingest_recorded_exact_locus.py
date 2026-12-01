"""Richer dated-rollup claims must validate without changing the alias store role."""
import csv
import importlib.util
from pathlib import Path
import sqlite3

import pytest
from mamey.exact_identity import exact_locus_display

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('exact_rollup_helpers', ROOT / 'tests/test_467_ingest_reads_gene_and_bgc_from_ledger.py')
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
NODE = 'NODE_9_length_9000_cov_20'
EXACT = exact_locus_display('COH-1', NODE, 'region001', 'BGC004')
RICH = dict(full_node_or_contig=NODE, region='region001', exact_locus_identity=EXACT)
BAD = [dict(full_node_or_contig='NODE_9'), dict(full_node_or_contig=''), dict(region='region000'),
       dict(region=''), dict(exact_locus_identity=''), dict(exact_locus_identity='BGC004'),
       dict(exact_locus_identity=EXACT+' '), dict(exact_locus_identity=EXACT.replace('region001','region002')),
       dict(exact_locus_identity=EXACT.replace('COH-1','COH-2')),
       dict(exact_locus_identity=EXACT.replace('BGC004','BGC005')),
       dict(exact_locus_identity=EXACT.replace(NODE,NODE+'0')),
       dict(Contig=NODE+'0'), dict(Region='region002'), dict(BGC_ID='BGC005'), dict(strain_id='COH-2')]


def source(root, rows, fields=None):
    path = root / 'strain_data/COH-1/blastp_nr_SYNTH/COH-1_nr_top10_SYNTH.csv'
    path.parent.mkdir(parents=True,exist_ok=True)
    if fields is None:
        fields=list(dict.fromkeys(['strain','bgc_id','gene','hit_rank','subject_acc','channel',
                                  *RICH,*(key for row in rows for key in row)]))
    with path.open('w',newline='',encoding='utf-8') as handle:
        writer=csv.DictWriter(handle,fieldnames=fields);writer.writeheader()
        for row in rows:writer.writerow(row)
    return path


def row(acc='GOOD',**changes):
    return dict(dict(strain='COH-1',bgc_id='BGC004',gene='ctg9_2',hit_rank=1,
                     subject_acc=acc,channel='ncbi_nr',**RICH),**changes)


def subjects(db):
    with sqlite3.connect(db) as con:
        return con.execute('SELECT subject_acc,bgc_id,source_file FROM hits ORDER BY subject_acc').fetchall()


@pytest.mark.parametrize('changes',BAD)
def test_invalid_rich_claim_holds_only_its_row(tmp_path,capsys,changes):
    # Extra synonyms must also be supplied consistently in the valid row.
    good=row()
    for key in changes.keys()-RICH.keys():
        good[key]={'Contig':NODE,'Region':'region001','BGC_ID':'BGC004','strain_id':'COH-1'}[key]
    path=source(tmp_path,[row('BAD',**changes),good]);before=path.read_bytes()
    stored=subjects(fixture.run(tmp_path))
    assert [(r[0],r[1]) for r in stored]==[('GOOD','BGC004')]
    assert 'left out: invalid recorded exact locus: 1 rows' in capsys.readouterr().out
    assert path.read_bytes()==before


@pytest.mark.parametrize('missing',['full_node_or_contig','region','exact_locus_identity'])
def test_partial_declared_rich_schema_is_not_silently_treated_as_legacy(tmp_path,capsys,missing):
    item=row();item.pop(missing)
    source(tmp_path,[item],fields=list(item))
    assert subjects(fixture.run(tmp_path))==[]
    assert 'left out: invalid recorded exact locus: 1 rows' in capsys.readouterr().out


def test_valid_claim_keeps_alias_and_preserved_source_locator(tmp_path):
    path=source(tmp_path,[row()]);before=path.read_bytes()
    assert subjects(fixture.run(tmp_path))==[('GOOD','BGC004',path.relative_to(tmp_path).as_posix())]
    assert path.read_bytes()==before
    assert EXACT in path.read_text()


def test_legacy_alias_only_rows_retain_the_existing_raw_store_contract(tmp_path):
    item=row()
    for key in RICH:item.pop(key)
    source(tmp_path,[item],fields=list(item))
    assert [(r[0],r[1]) for r in subjects(fixture.run(tmp_path))]==[('GOOD','BGC004')]


def test_nonstandard_but_valid_recorded_alias_is_not_replaced_by_ledger(tmp_path,capsys):
    path=tmp_path/fixture.LANE/'results/COH-1/panel/panel_blastp_top10_clustered.csv'
    path.parent.mkdir(parents=True)
    item=row(bgc_id='query-panel',exact_locus_identity=exact_locus_display('COH-1',NODE,'region001','query-panel'))
    item.pop('channel')
    with path.open('w',newline='') as h:
        w=csv.DictWriter(h,fieldnames=list(item));w.writeheader();w.writerow(item)
    fixture.ledger(tmp_path,[('COH-1','panel',['COH-1|BGC004|gene=ctg9_2|aa=321'],'fetched')])
    assert subjects(fixture.run(tmp_path))==[]
    assert 'left out: conflicting recorded query identity: 1 rows' in capsys.readouterr().out
