"""Saved count receipt display identities must pass the existing shared owner."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
from mamey.exact_identity import ExactLocusIdentityError, exact_locus_display

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('count_identity_helpers',ROOT/'tests/test_467_thesis_gene_counts.py')
fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)
CORE='TEST / NODE_1_length_9000_cov_20 / region001 / BGC007'
BAD=[(1,'NODE_1'),(1,'node_1'),(2,'region000'),(2,'region1'),(1,'?'),(1,'null'),
     (1,'NaN'),(0,'?'),(1,'contig|other'),(1,'contig'+chr(10)+'other'),(1,'contig'+chr(9)+'other')]


@pytest.fixture
def tool():
    spec=importlib.util.spec_from_file_location('count_identity_under_test',ROOT/'tools/thesis_gene_counts.py')
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m


def core(folder,identity):
    path=folder/'gap_rescue_receipt.json';value=json.loads(path.read_text());value['core']=identity
    path.write_text(json.dumps(value))


@pytest.mark.parametrize('index,value',BAD)
def test_owner_refused_receipt_is_not_exported_as_complete_identity(tool,tmp_path,index,value):
    folder=fixture.make_run(tmp_path/'run');parts=CORE.split(' / ');parts[index]=value
    with pytest.raises(ExactLocusIdentityError):exact_locus_display(*parts)
    core(folder,' / '.join(parts));before={name:(folder/name).read_bytes() for name in tool.FILES}
    with pytest.raises(ValueError,match='IDENTITY_HOLD'):tool.read_run(folder)
    assert all((folder/name).read_bytes()==data for name,data in before.items())


def test_cli_identity_refusal_creates_no_output(tool,tmp_path,capsys):
    folder=fixture.make_run(tmp_path/'run');core(folder,CORE.replace('NODE_1_length_9000_cov_20','NODE_1'))
    out=tmp_path/'result.json'
    assert tool.main(['--run',str(folder),'--out',str(out)])==2
    assert not out.exists() and 'IDENTITY_HOLD' in capsys.readouterr().err


@pytest.mark.parametrize('node',['synthetic_contig_7','test_scaffold.1'])
def test_owner_admitted_generic_contigs_preserve_identity_and_counts(tool,tmp_path,node):
    folder=fixture.make_run(tmp_path/'run');identity=exact_locus_display('TEST',node,'region001','BGC007');core(folder,identity)
    result=tool.read_run(folder)
    assert result['identity']==identity and result['counts']['reference_genes']==3
    assert result['location_contig_labels']==['NODE_1','NODE_2','NODE_3']
    assert 'not a full-contig' in result['contig_scope']


@pytest.mark.parametrize('identity',[CORE.replace('TEST /',' TEST /'),CORE.replace(' / region001',' / region001 ')])
def test_existing_padding_refusal_is_not_normalized_away(tool,tmp_path,identity):
    folder=fixture.make_run(tmp_path/'run');core(folder,identity)
    with pytest.raises(ValueError,match='IDENTITY_HOLD'):tool.read_run(folder)


@pytest.mark.parametrize('value',['True','NaN','1e0'])
def test_existing_noninteger_count_refusal_remains(tool,tmp_path,value):
    counts=dict(reference_genes=3,core=2,core_proteins=2,clear=1,ambiguous=0,not_found=0,other=0,set_aside=1,split=value)
    folder=fixture.make_run(tmp_path/'run',counts=counts)
    with pytest.raises(ValueError,match='COUNTS_HOLD'):tool.read_run(folder)


def test_cli_valid_run_from_unrelated_cwd_remains_supported(tmp_path):
    folder=fixture.make_run(tmp_path/'run');cwd=tmp_path/'elsewhere';cwd.mkdir()
    env=dict(os.environ);env.pop('PYTHONPATH',None)
    result=subprocess.run([sys.executable,'-B',str(ROOT/'tools/thesis_gene_counts.py'),'--run',str(folder)],cwd=cwd,env=env,capture_output=True,text=True)
    assert result.returncode==0,result.stderr
    assert json.loads(result.stdout)['runs'][0]['identity']==CORE
