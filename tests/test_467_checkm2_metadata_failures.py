"""Unavailable compatibility metadata is a refusal, never entrypoint execution."""
import importlib.util
import sys
import tempfile
from pathlib import Path

import pytest

ROOT=Path(__file__).resolve().parents[1]
PACKAGES=('checkm2','scikit-learn')
VERSIONS={'checkm2':'1.1.0','scikit-learn':'1.6.1'}


@pytest.fixture
def tool(monkeypatch,tmp_path):
    spec=importlib.util.spec_from_file_location('checkm2_metadata_under_test',ROOT/'tools/checkm2_run.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    monkeypatch.setattr(module.importlib.util,'find_spec',lambda name:object())
    monkeypatch.setattr(module.importlib.metadata,'version',lambda name:VERSIONS[name])
    monkeypatch.setattr(module,'MAX_TMPDIR_CHARS',4096)
    monkeypatch.setenv('TMPDIR',str(tmp_path))
    return module


@pytest.mark.parametrize('package',PACKAGES)
@pytest.mark.parametrize('error',[OSError,ValueError,KeyError,ImportError])
def test_known_metadata_lookup_error_is_collected(tool,monkeypatch,package,error):
    def version(name):
        if name==package:raise error('synthetic metadata failure')
        return VERSIONS[name]
    monkeypatch.setattr(tool.importlib.metadata,'version',version)
    problems=tool.problems([],0)
    label='CheckM2' if package=='checkm2' else 'scikit-learn'
    assert any(label+' version metadata unavailable' in p for p in problems)
    assert any(error.__name__ in p for p in problems)


@pytest.mark.parametrize('package',PACKAGES)
def test_real_stdlib_decoder_rejects_damaged_generated_metadata(tool,monkeypatch,tmp_path,package):
    path=tmp_path/(package+'-test.dist-info');path.mkdir()
    (path/'METADATA').write_bytes(b'Name: synthetic\nVersion: \xff\n')
    def version(name):
        return tool.importlib.metadata.PathDistribution(path).version if name==package else VERSIONS[name]
    monkeypatch.setattr(tool.importlib.metadata,'version',version)
    problems=tool.problems([],0)
    assert any('version metadata unavailable' in p and 'UnicodeDecodeError' in p for p in problems)


def test_both_metadata_errors_are_retained(tool,monkeypatch):
    def version(name):raise OSError('synthetic '+name+' failure')
    monkeypatch.setattr(tool.importlib.metadata,'version',version)
    problems=tool.problems([],0)
    assert sum('version metadata unavailable' in p for p in problems)==2
    assert any('CheckM2' in p for p in problems) and any('scikit-learn' in p for p in problems)


@pytest.mark.parametrize('package',PACKAGES)
def test_metadata_refusal_leaves_runtime_untouched(tool,monkeypatch,package,capsys):
    events=[]
    monkeypatch.setattr(tool.multiprocessing,'set_start_method',lambda *a,**k:events.append('fork'))
    def version(name):
        if name==package:raise OSError('synthetic metadata failure')
        return VERSIONS[name]
    monkeypatch.setattr(tool.importlib.metadata,'version',version)
    before=(tool.os.environ.get('TMPDIR'),tempfile.tempdir,sys.argv)
    assert tool.main(['--min-free-gb','0','--','predict'])==2
    assert events==[]
    assert (tool.os.environ.get('TMPDIR'),tempfile.tempdir,sys.argv)==before
    assert 'REFUSED:' in capsys.readouterr().err


@pytest.mark.parametrize('package',PACKAGES)
def test_absent_distribution_stays_a_missing_version_hold(tool,monkeypatch,package):
    def version(name):
        if name==package:raise tool.importlib.metadata.PackageNotFoundError(name)
        return VERSIONS[name]
    monkeypatch.setattr(tool.importlib.metadata,'version',version)
    problems=tool.problems([],0)
    assert problems and not any('metadata unavailable' in p for p in problems)


def test_valid_generated_dist_info_remains_ready(tool,monkeypatch,tmp_path,capsys):
    paths={}
    for name in PACKAGES:
        path=tmp_path/(name+'-test.dist-info');path.mkdir();paths[name]=path
        (path/'METADATA').write_text('Name: '+name+'\nVersion: '+VERSIONS[name]+'\n',encoding='utf-8')
    monkeypatch.setattr(tool.importlib.metadata,'version',lambda name:tool.importlib.metadata.PathDistribution(paths[name]).version)
    assert tool.main(['--preflight-only','--min-free-gb','0'])==0
    assert 'environment ready' in capsys.readouterr().out
