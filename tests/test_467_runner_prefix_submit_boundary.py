"""Generated queries with fake clock/transport; no BLASTp request is submitted.

RUN start refuses a query without the <strain>|<BGC>| prefix. Mid-run the lane has RIDs in flight, so such a
query is parked as submit_failed_parked and the lane goes on."""
from pathlib import Path
import hashlib
import pytest
from tests import test_443_blastp_crawl_runner as helper

FULL='AS-1|BGC001|gene=g0|aa=60'
BARE='gene=g0|aa=60'

def query(root,gene='g0',prefix=True):
    p=root/'Blastp RESULTS/_QUERIES_T/AS-1'/('AS-1_p0000' if gene=='g0' else 'AS-1_p0001')/f'AS-1__{gene}.faa';p.parent.mkdir(parents=True,exist_ok=True)
    head=f'AS-1|BGC001|gene={gene}|aa=60' if prefix else f'gene={gene}|aa=60'
    p.write_text('>'+head+'\n'+helper.NORMAL+'\n');return p

PARK_NOTE='not submitted: no <strain>|<BGC>| first-defline prefix in the buffer'

def parked(mod,gene):
    rows=[r for r in mod.load_ledger().values() if r['file'].endswith(f'AS-1__{gene}.faa')]
    return len(rows)==1 and rows[0]['status']=='submit_failed_parked' and rows[0]['note']==PARK_NOTE and rows[0]['rid']==''

def load(root,monkeypatch,strict=True):
    if strict:monkeypatch.setenv('RID_REQUIRE_BGC_PREFIX','1')
    else:monkeypatch.delenv('RID_REQUIRE_BGC_PREFIX',raising=False)
    return helper.load(root,monkeypatch)

@pytest.mark.parametrize('strict',[True,False])
def test_changed_file_after_startup_check_obeys_existing_policy(tmp_path,monkeypatch,strict):
    path=query(tmp_path);mod,clock,ncbi=load(tmp_path,monkeypatch,strict)
    original=mod.bgc_prefixed
    def checked_then_changed(p):
        result=original(p);p.write_text('>'+BARE+'\n'+helper.NORMAL+'\n');return result
    monkeypatch.setattr(mod,'bgc_prefixed',checked_then_changed)
    result=mod.cmd_run(helper.args(hours=0.5))
    assert result==0
    assert ncbi.submits==([] if strict else ['g0'])
    assert parked(mod,'g0')==strict


def test_rescanned_bare_query_is_parked_and_lane_keeps_polling(tmp_path,monkeypatch):
    query(tmp_path);mod,clock,ncbi=load(tmp_path,monkeypatch)
    original=ncbi.submit
    def add_late_query(text):
        result=original(text);query(tmp_path,'g1',prefix=False);return result
    monkeypatch.setattr(mod,'submit',add_late_query)
    assert mod.cmd_run(helper.args(hours=0.5,rescan_min=0.1))==0
    assert ncbi.submits==['g0']
    assert parked(mod,'g1')
    assert any(r['status']=='fetched' for r in mod.load_ledger().values() if r['file'].endswith('AS-1__g0.faa'))


def test_changed_retry_is_parked_not_submitted(tmp_path,monkeypatch):
    path=query(tmp_path);mod,clock,ncbi=load(tmp_path,monkeypatch);attempts=[]
    def failed_then_changed(text):
        attempts.append(text);path.write_text('>'+BARE+'\n'+helper.NORMAL+'\n')
        if len(attempts)==1:return '',0
        return ncbi.submit(text)
    monkeypatch.setattr(mod,'submit',failed_then_changed)
    assert mod.cmd_run(helper.args(hours=0.5))==0
    assert len(attempts)==1 and ncbi.submits==[]
    assert parked(mod,'g0')


def test_admission_uses_buffer_not_later_path_generation(tmp_path,monkeypatch):
    path=query(tmp_path);original_bytes=path.read_bytes();mod,clock,ncbi=load(tmp_path,monkeypatch)
    original=mod.unsearchable_reason;submitted=[]
    def replace_path_after_read(text,*args):
        path.write_text('>'+BARE+'\n'+helper.NORMAL+'\n');return original(text,*args)
    def record(text):submitted.append(text);return ncbi.submit(text)
    monkeypatch.setattr(mod,'unsearchable_reason',replace_path_after_read);monkeypatch.setattr(mod,'submit',record)
    assert mod.cmd_run(helper.args(hours=0.5))==0
    assert submitted==[original_bytes.decode()]
    row=next(iter(mod.load_ledger().values()));assert row['query_sha256']==hashlib.sha256(original_bytes).hexdigest()

@pytest.mark.parametrize('prefix',[False,True])
def test_original_startup_policy_retained(tmp_path,monkeypatch,prefix):
    query(tmp_path,prefix=prefix);mod,clock,ncbi=load(tmp_path,monkeypatch)
    assert mod.cmd_run(helper.args(hours=0.5))==(0 if prefix else 2)
    assert ncbi.submits==(['g0'] if prefix else [])
