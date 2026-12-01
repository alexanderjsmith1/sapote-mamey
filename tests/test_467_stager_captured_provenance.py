"""Opt-in producer provenance on generated archives; no searches or research data."""
import hashlib
import importlib.util
import json
from pathlib import Path
import pytest
from tests.test_467_stager_qualifier_conflicts import archive

@pytest.fixture
def tool():
    p=Path(__file__).resolve().parents[1]/'tools/blastp_crawl/stage_bgc_queries.py';s=importlib.util.spec_from_file_location('stager_capture',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

def setup(tmp_path,kind='region'):
    source=archive(tmp_path,kind,'translation',['MPEPTIDE']);out=tmp_path/'queue'
    args=['--zip',str(source),'--strain','TEST','--out',str(out),'--write']
    loci=None
    if kind=='genome':
        loci=tmp_path/'loci.tsv';loci.write_bytes(b'outside_gene\tBGC001\tcontig_one\r\n');args+=['--loci',str(loci)]
    return source,out,args,loci

POLICY=['--capture-source','--max-archive-bytes','100000','--max-members','10','--max-total-uncompressed-bytes','100000']

def invoke(tool,args):
    # Older CLI refuses unknown flags via argparse; this is a failed feature control.
    try:return tool.main(args)
    except SystemExit as exc:return exc.code

@pytest.mark.parametrize('kind',['region','genome'])
@pytest.mark.parametrize('expected',[False,True])
def test_receipt_binds_consumed_inputs_and_outputs(tool,tmp_path,kind,expected):
    source,out,args,loci=setup(tmp_path,kind);digest=hashlib.sha256(source.read_bytes()).hexdigest();extra=['--expected-sha256',digest] if expected else []
    assert invoke(tool,args+POLICY+extra)==0
    receipt=json.loads((out/'STAGED_TEST.provenance.json').read_text())
    assert receipt['schema']=='sapote.blastp-staging-provenance.v1'
    assert receipt['source']['sha256']==digest
    assert receipt['source']['expected_sha256']==(digest if expected else None)
    assert receipt['source']['version_binding']==('CALLER_EXPECTED_HASH_MATCH' if expected else 'CONSUMED_BYTES_ONLY')
    assert receipt['source_completeness']=='NOT_ESTABLISHED'
    assert receipt['physical_linkage']=='NOT_ESTABLISHED'
    assert receipt['queries'][0]['membership_evidence']==('REGION_RECORD' if kind=='region' else 'CALLER_ASSIGNED_OUTSIDE_REGION')
    if loci:assert receipt['loci']['sha256']==hashlib.sha256(loci.read_bytes()).hexdigest()
    else:assert receipt['loci'] is None
    for row in [receipt['manifest'],*receipt['queries']]:
        payload=(out/row['path']).read_bytes();assert row['sha256']==hashlib.sha256(payload).hexdigest() and row['bytes']==len(payload)
    assert receipt['queries'][0]['region']==('region001' if kind=='region' else '')


def test_legacy_route_retains_seven_fields_and_no_receipt(tool,tmp_path):
    source,out,args,_=setup(tmp_path)
    assert tool.main(args)==0
    assert not (out/'STAGED_TEST.provenance.json').exists()
    assert (out/'STAGED_TEST.tsv').read_text().splitlines()[0].split('\t')==['strain','bgc_id','contig','region','locus_tag','aa','query_file']

@pytest.mark.parametrize('extra',[['--capture-source'],['--max-members','10'],['--expected-sha256','0'*64],POLICY+['--expected-sha256','0'*64],['--capture-source','--max-archive-bytes','0','--max-members','10','--max-total-uncompressed-bytes','100000']])
def test_incomplete_invalid_or_unmatched_policy_refuses_without_output(tool,tmp_path,extra):
    _,out,args,_=setup(tmp_path)
    assert invoke(tool,args+extra)==2
    assert not out.exists()


def test_replaced_source_after_capture_cannot_change_consumed_query(tool,tmp_path,monkeypatch):
    source,out,args,_=setup(tmp_path);before=source.read_bytes();original=tool.plan
    def replace_after_capture(snapshot,*args,**kwargs):
        assert type(snapshot).__name__=='ArchiveSnapshot'
        source.write_bytes(b'replaced after capture')
        return original(snapshot,*args,**kwargs)
    monkeypatch.setattr(tool,'plan',replace_after_capture)
    assert invoke(tool,args+POLICY)==0
    receipt=json.loads((out/'STAGED_TEST.provenance.json').read_text());assert receipt['source']['sha256']==hashlib.sha256(before).hexdigest()
    assert next(out.rglob('*.faa')).read_text().endswith('\nMPEPTIDE\n')
    assert source.read_bytes()!=before

@pytest.mark.parametrize('dangling',[False,True])
def test_existing_receipt_is_never_overwritten(tool,tmp_path,dangling):
    _,out,args,_=setup(tmp_path);out.mkdir();receipt=out/'STAGED_TEST.provenance.json'
    if dangling:receipt.symlink_to(tmp_path/'absent.json')
    else:receipt.write_bytes(b'retained')
    assert invoke(tool,args+POLICY)==2
    assert not (out/'STAGED_TEST.tsv').exists() and not list(out.rglob('*.faa'))
    assert receipt.is_symlink() if dangling else receipt.read_bytes()==b'retained'


def test_capture_dry_run_writes_nothing(tool,tmp_path):
    _,out,args,_=setup(tmp_path);args.remove('--write')
    assert invoke(tool,args+POLICY)==0
    assert not out.exists()

@pytest.mark.parametrize('flag',['--max-archive-bytes','--max-members','--max-total-uncompressed-bytes'])
def test_each_explicit_capture_budget_is_enforced(tool,tmp_path,flag):
    _,out,args,_=setup(tmp_path);policy=POLICY.copy();policy[policy.index(flag)+1]='1'
    assert invoke(tool,args+policy)==2
    assert not out.exists()

@pytest.mark.parametrize('kind',['region','genome'])
def test_capture_preserves_legacy_query_and_table_bytes(tool,tmp_path,kind):
    _,legacy,args,_=setup(tmp_path,kind);assert tool.main(args)==0
    captured=tmp_path/'captured';args[args.index('--out')+1]=str(captured)
    assert invoke(tool,args+POLICY)==0
    relative=sorted(p.relative_to(legacy) for p in legacy.rglob('*.faa'))
    assert relative and all((legacy/p).read_bytes()==(captured/p).read_bytes() for p in relative)
    assert (legacy/'STAGED_TEST.tsv').read_bytes()==(captured/'STAGED_TEST.tsv').read_bytes()
