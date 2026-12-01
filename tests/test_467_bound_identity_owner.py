"""Source-index presentation validation never establishes physical identity."""
import json
from pathlib import Path
import os
import subprocess
import sys
import pytest
from mamey.bgc_citation_gate import check_bound_mentions
from mamey.exact_identity import exact_locus_display, ExactLocusIdentityError

GOOD='TEST / NODE_7_length_9000_cov_20 / region003 / BGC002'
BAD=[GOOD.replace('NODE_7_length_9000_cov_20', value) for value in ['NODE_7','node_7','?','null','NaN','unsafe|contig','bad\ncontig','bad\tcontig']]+[GOOD.replace('region003',value) for value in ['region000','region3']]+[GOOD.replace('TEST','?')]

@pytest.mark.parametrize('identity',BAD)
def test_source_index_cannot_self_certify_owner_refused_identity(identity):
    with pytest.raises(ExactLocusIdentityError):exact_locus_display(*identity.split(' / '))
    with pytest.raises(ValueError,match='IDENTITY_INDEX_HOLD'):
        check_bound_mentions(identity+'; BGC002.',[identity],passage_strain=identity.split(' / ')[0])

@pytest.mark.parametrize('contig',['contig_alpha','ctg2_8'])
def test_generic_full_contigs_and_raw_alias_case_retained(contig):
    identity=GOOD.replace('NODE_7_length_9000_cov_20',contig).replace('BGC002','bgc002')
    assert exact_locus_display(*identity.split(' / '))==identity
    assert check_bound_mentions(identity+'; BGC002.',[identity],passage_strain='TEST')==[]
    findings=check_bound_mentions('BGC002',[identity])
    assert findings[0]['expected']==[identity]

@pytest.mark.parametrize('identity',[GOOD.replace('TEST',' TEST'),GOOD.replace('region003','REGION003'),GOOD.replace('BGC002','alias002')])
def test_existing_strict_grammar_still_refuses(identity):
    with pytest.raises(ValueError,match='IDENTITY_INDEX_HOLD'):check_bound_mentions(identity,[identity])

@pytest.mark.parametrize('invalid',[True,False])
def test_actual_cli_refuses_invalid_index_without_findings_receipt(tmp_path,invalid):
    identity=BAD[0] if invalid else GOOD
    passage=tmp_path/'passage.txt';index=tmp_path/'identities.json';passage.write_text(identity+'; BGC002.');index.write_text(json.dumps([identity]))
    tool=Path(__file__).resolve().parents[1]/'tools/thesis_identity_check.py'
    env=os.environ.copy();env.pop('PYTHONPATH',None)
    result=subprocess.run([sys.executable,'-B',str(tool),str(passage),'--identities',str(index),'--passage-strain','TEST'],cwd=tmp_path,env=env,capture_output=True,text=True)
    if invalid:
        assert result.returncode==2 and result.stdout=='' and 'IDENTITY_INDEX_HOLD' in result.stderr
    else:
        assert result.returncode==0 and result.stderr==''
        report=json.loads(result.stdout);assert report['findings']==[]
        import hashlib
        assert report['sources']['identities']['sha256']==hashlib.sha256(index.read_bytes()).hexdigest()
