"""Check metadata compatibility and an actual scratch-write probe before entry."""
import importlib.util
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def tool(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location('checkm2_readiness_under_test', ROOT / 'tools/checkm2_run.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module.importlib.util, 'find_spec', lambda name: object())
    monkeypatch.setattr(module, '_version', lambda name: '1.1.0' if name.lower() == 'checkm2' else '1.6.1')
    monkeypatch.setattr(module, 'MAX_TMPDIR_CHARS', 4096)
    monkeypatch.setenv('TMPDIR', str(tmp_path))
    return module


@pytest.mark.parametrize('version', [None, '1.0.2', '2.0.0'])
def test_unverified_checkm2_version_is_held(tool, monkeypatch, version):
    monkeypatch.setattr(tool, '_version', lambda name: version if name.lower() == 'checkm2' else '1.6.1')
    assert any('CheckM2 version' in reason for reason in tool.problems([], 0))


def test_scratch_open_denial_is_not_ready(tool, monkeypatch):
    def denied(*args, **kwargs):
        raise PermissionError('synthetic scratch denial')
    monkeypatch.setattr(tool.tempfile, 'TemporaryFile', denied)
    assert any('not writable' in reason for reason in tool.problems([], 0))


def test_scratch_write_denial_is_not_ready(tool, monkeypatch):
    class DeniedWrite:
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def write(self, data): raise OSError('synthetic full filesystem')
    monkeypatch.setattr(tool.tempfile, 'TemporaryFile', lambda **kwargs: DeniedWrite())
    assert any('not writable' in reason for reason in tool.problems([], 0))


def test_import_discovery_error_becomes_refusal(tool, monkeypatch):
    def invalid(name):
        raise ValueError('synthetic missing module spec')
    monkeypatch.setattr(tool.importlib.util, 'find_spec', invalid)
    assert any('discovery' in reason for reason in tool.problems([], 0))


def test_ready_probe_writes_and_closes_in_checked_directory(tool, monkeypatch, tmp_path):
    events = []
    class Probe:
        def __enter__(self): events.append('enter'); return self
        def write(self, data): events.append(('write', data)); return len(data)
        def flush(self): events.append('flush')
        def __exit__(self, *args): events.append('close'); return False
    def temporary(**kwargs):
        assert kwargs['dir'] == str(tmp_path.resolve())
        return Probe()
    monkeypatch.setattr(tool.tempfile, 'TemporaryFile', temporary)
    assert tool.problems([], 0) == []
    assert events[0] == 'enter' and events[-2:] == ['flush', 'close']
    assert events[1][0] == 'write' and events[1][1]
