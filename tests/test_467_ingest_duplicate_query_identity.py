"""Conflicting identity depth at one raw key must not choose its first new row."""
import importlib.util
from pathlib import Path
import sqlite3

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('duplicate_identity_helpers',ROOT/'tests/test_467_ingest_recorded_exact_locus.py')
fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)


def rows(kind):
    a=fixture.row()
    b=fixture.row()
    if kind=='alias':
        b['bgc_id']='BGC005';b['exact_locus_identity']=fixture.EXACT.replace('BGC004','BGC005')
    elif kind=='length':a['aa_length']='100';b['aa_length']='200'
    elif kind=='missing_length':a['aa_length']='';b['aa_length']='200'
    elif kind=='physical':
        b['region']='region002';b['exact_locus_identity']=fixture.EXACT.replace('region001','region002')
    return a,b


@pytest.mark.parametrize('kind',['alias','length','missing_length','physical'])
@pytest.mark.parametrize('reverse',[False,True])
def test_conflicting_new_identity_is_held_in_both_orders(tmp_path,capsys,kind,reverse):
    pair=list(rows(kind))
    if reverse:pair.reverse()
    path=fixture.source(tmp_path,pair);before=path.read_bytes()
    assert fixture.subjects(fixture.fixture.run(tmp_path))==[]
    out=capsys.readouterr().out
    assert 'left out: ambiguous incoming query identity: 2 rows' in out
    assert 'rows to add: 0  across 0 strains' in out
    assert path.read_bytes()==before


def test_conflict_is_sticky_and_does_not_poison_another_raw_key(tmp_path,capsys):
    a,b=rows('alias');good=fixture.row('OTHER')
    fixture.source(tmp_path,[a,b,a,good])
    stored=fixture.subjects(fixture.fixture.run(tmp_path))
    assert [(r[0],r[1]) for r in stored]==[('OTHER','BGC004')]
    assert 'left out: ambiguous incoming query identity: 3 rows' in capsys.readouterr().out


def test_identical_identity_duplicates_remain_a_single_raw_hit(tmp_path,capsys):
    a=fixture.row();fixture.source(tmp_path,[a,a])
    assert len(fixture.subjects(fixture.fixture.run(tmp_path)))==1
    assert 'ambiguous incoming' not in capsys.readouterr().out


def test_incomplete_and_complete_claims_at_one_key_are_not_equated(tmp_path,capsys):
    # Different files permit true absent-column legacy depth alongside rich depth.
    rich=fixture.row();fixture.source(tmp_path,[rich])
    legacy=dict(rich)
    for key in fixture.RICH:legacy.pop(key)
    path=tmp_path/'strain_data/COH-1/blastp_nr_SYNTH/COH-1_nr_top10_ZLEGACY.csv'
    import csv
    with path.open('w',newline='') as out:
        writer=csv.DictWriter(out,fieldnames=list(legacy));writer.writeheader();writer.writerow(legacy)
    assert fixture.subjects(fixture.fixture.run(tmp_path))==[]
    assert 'left out: ambiguous incoming query identity: 2 rows' in capsys.readouterr().out


@pytest.mark.parametrize('kind',['alias','length','missing_length'])
def test_existing_raw_identity_difference_is_reported_without_rewriting_history(tmp_path,capsys,kind):
    a,b=rows(kind);fixture.source(tmp_path,[a]);db=fixture.fixture.run(tmp_path)
    with sqlite3.connect(db) as con:before=con.execute('SELECT * FROM hits').fetchall()
    capsys.readouterr();fixture.source(tmp_path,[b])
    assert fixture.fixture.tool.main(['--root',str(tmp_path),'--db',str(db),'--execute','--source-workspace','t-import'])==0
    assert 'left out: differing stored query identity: 1 rows' in capsys.readouterr().out
    with sqlite3.connect(db) as con:assert con.execute('SELECT * FROM hits').fetchall()==before


def test_exact_existing_raw_duplicate_is_not_reinserted_or_upgraded(tmp_path,capsys):
    a=fixture.row();fixture.source(tmp_path,[a]);db=fixture.fixture.run(tmp_path);capsys.readouterr()
    assert fixture.fixture.tool.main(['--root',str(tmp_path),'--db',str(db),'--execute','--source-workspace','t-import'])==0
    assert len(fixture.subjects(db))==1
    assert 'differing stored' not in capsys.readouterr().out


def test_multiple_stored_identities_do_not_select_a_matching_one(tmp_path,capsys):
    a=fixture.row();fixture.source(tmp_path,[a]);db=fixture.fixture.run(tmp_path)
    with sqlite3.connect(db) as con:
        old=list(con.execute('SELECT * FROM hits').fetchone())
        old[2]='BGC005'
        con.execute('INSERT INTO hits VALUES ('+','.join('?' for _ in old)+')',old)
        before=con.execute('SELECT * FROM hits ORDER BY rowid').fetchall()
    capsys.readouterr()
    assert fixture.fixture.tool.main(['--root',str(tmp_path),'--db',str(db),'--execute','--source-workspace','t-import'])==0
    assert 'left out: differing stored query identity: 1 rows' in capsys.readouterr().out
    with sqlite3.connect(db) as con:assert con.execute('SELECT * FROM hits ORDER BY rowid').fetchall()==before
