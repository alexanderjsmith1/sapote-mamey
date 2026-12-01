"""Default scratch selection preserves caller cache through all wrapper exits."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import types

import pytest

ROOT=Path(__file__).resolve().parents[1]


@pytest.fixture
def tool(monkeypatch,tmp_path):
    spec=importlib.util.spec_from_file_location('checkm2_temp_state_under_test',ROOT/'tools/checkm2_run.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    monkeypatch.setattr(module.importlib.util,'find_spec',lambda name:object())
    monkeypatch.setattr(module,'_version',lambda name:'1.1.0' if name=='checkm2' else '1.6.1')
    monkeypatch.setattr(module,'MAX_TMPDIR_CHARS',4096)
    default=tmp_path/'default';default.mkdir()
    monkeypatch.delenv('TMPDIR',raising=False)
    monkeypatch.setenv('TEMP',str(default));monkeypatch.setenv('TMP',str(default))
    monkeypatch.setattr(tempfile,'tempdir',None)
    module.test_default=default
    return module


@pytest.mark.parametrize('cache_kind',['cold','text','bytes'])
def test_real_default_selection_preserves_cache(tool,monkeypatch,cache_kind):
    cache=None if cache_kind=='cold' else str(tool.test_default)
    if cache_kind=='bytes':cache=tool.os.fsencode(cache)
    monkeypatch.setattr(tempfile,'tempdir',cache)
    assert tool.temp_folder([])==str(tool.test_default.resolve())
    assert tempfile.tempdir is cache
    assert 'TMPDIR' not in tool.os.environ


@pytest.mark.parametrize('floor',[0,-1])
def test_public_problems_preserves_cold_cache(tool,floor):
    reasons=tool.problems([],floor)
    assert bool(reasons)==(floor<0)
    assert tempfile.tempdir is None
    assert 'TMPDIR' not in tool.os.environ


@pytest.mark.parametrize('ready',[True,False])
def test_preflight_only_success_and_refusal_preserve_cold_cache(tool,monkeypatch,ready):
    if not ready:monkeypatch.setattr(tool,'_version',lambda name:None)
    before_argv=sys.argv
    assert tool.main(['--preflight-only','--min-free-gb','0'])==(0 if ready else 2)
    assert tempfile.tempdir is None and sys.argv is before_argv
    assert 'TMPDIR' not in tool.os.environ


@pytest.mark.parametrize('mode',['return','runtime','system_exit','import'])
def test_entrypoint_exits_restore_original_cold_state(tool,monkeypatch,mode):
    events=[]
    monkeypatch.setattr(tool.multiprocessing,'set_start_method',lambda method,**kw:events.append((method,kw)))
    parent=types.ModuleType('checkm2');child=types.ModuleType('checkm2.main')
    def entry():
        assert tempfile.gettempdir()==str(tool.test_default.resolve())
        assert tool.os.environ['TMPDIR']==str(tool.test_default.resolve())
        assert sys.argv==['checkm2','predict']
        if mode=='runtime':raise RuntimeError('synthetic entrypoint error')
        if mode=='system_exit':raise SystemExit(7)
        return 0
    if mode!='import':child.main=entry
    monkeypatch.setitem(sys.modules,'checkm2',parent);monkeypatch.setitem(sys.modules,'checkm2.main',child)
    before_argv=sys.argv
    command=['--min-free-gb','0','--','predict']
    if mode=='return':assert tool.main(command)==0
    else:
        error={'runtime':RuntimeError,'system_exit':SystemExit,'import':ImportError}[mode]
        with pytest.raises(error):tool.main(command)
    assert tempfile.tempdir is None and sys.argv is before_argv
    assert 'TMPDIR' not in tool.os.environ
    assert events==[('fork',{'force':True})]


def test_default_lookup_failure_restores_cache(tool,monkeypatch):
    def failed():
        tempfile.tempdir=str(tool.test_default)
        raise OSError('synthetic lookup failure after cache update')
    monkeypatch.setattr(tempfile,'gettempdir',failed)
    assert any('cannot be resolved' in p for p in tool.problems([],0))
    assert tempfile.tempdir is None


@pytest.mark.parametrize('selection',['explicit','environment'])
def test_explicit_and_environment_selection_preserve_cold_cache(tool,monkeypatch,selection):
    args=['--tmpdir',str(tool.test_default)] if selection=='explicit' else []
    if selection=='environment':monkeypatch.setenv('TMPDIR',str(tool.test_default))
    assert tool.temp_folder(args)==str(tool.test_default.resolve())
    assert tempfile.tempdir is None
