"""Bind the wrapper's checked scratch directory to the environment it actually uses."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import types
import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def tool(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location('checkm2_binding_under_test', ROOT / 'tools/checkm2_run.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module.importlib.util, 'find_spec', lambda name: object())
    monkeypatch.setattr(module, '_version', lambda name: '1.1.0' if name.lower() == 'checkm2' else '1.6.1')
    monkeypatch.setattr(module, 'MAX_TMPDIR_CHARS', 4096)
    monkeypatch.setenv('TMPDIR', str(tmp_path))
    monkeypatch.setattr(module.multiprocessing, 'set_start_method', lambda *a, **k: None)
    return module


def test_relative_path_is_checked_at_its_physical_length(tool, tmp_path, monkeypatch):
    (tmp_path / 't').mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(tool, 'MAX_TMPDIR_CHARS', 2)
    assert tool.problems(['predict', '--tmpdir', 't'], 0)


def test_short_alias_cannot_hide_deep_physical_path(tool, tmp_path, monkeypatch):
    deep = tmp_path / ('x' * 80)
    deep.mkdir()
    alias = tmp_path / 's'
    alias.symlink_to(deep, target_is_directory=True)
    monkeypatch.setattr(tool, 'MAX_TMPDIR_CHARS', len(str(alias)) + 1)
    assert tool.problems(['predict', '--tmpdir', str(alias)], 0)


def test_multibyte_path_is_checked_by_encoded_length(tool, tmp_path, monkeypatch):
    path = tmp_path / ('é' * 20)
    path.mkdir()
    monkeypatch.setattr(tool, 'MAX_TMPDIR_CHARS', len(str(path)) + 1)
    assert tool.problems(['predict', '--tmpdir', str(path)], 0)


@pytest.mark.parametrize('floor', [float('nan'), float('inf'), -1.0])
def test_invalid_floor_cannot_disable_resource_check(tool, floor):
    assert any('finite nonnegative' in reason for reason in tool.problems([], floor))


@pytest.mark.parametrize('args', [
    ['predict', '--tmpdir'],
    ['predict', '--tmpdir='],
    ['predict', '--tmpdir', '--threads', '4'],
    ['predict', '--tmpdir', '/one', '--tmpdir=/two'],
])
def test_ambiguous_or_missing_tmpdir_is_refused(tool, args):
    assert any('--tmpdir' in reason for reason in tool.problems(args, 0))


def test_disk_probe_failure_is_a_preflight_refusal(tool, monkeypatch):
    def denied(path):
        raise PermissionError('synthetic denial')
    monkeypatch.setattr(tool.shutil, 'disk_usage', denied)
    assert any('disk' in reason.lower() for reason in tool.problems([], 0))


@pytest.mark.parametrize('raises', [False, True])
def test_checked_folder_is_bound_during_entrypoint_and_restored(tool, tmp_path, monkeypatch, raises):
    selected = tmp_path / 'chosen'
    selected.mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(tempfile, 'tempdir', str(tmp_path / 'stale-cache'))
    before_argv = sys.argv
    seen = {}
    fake = types.ModuleType('checkm2.main')
    def main():
        seen.update(tmpdir=tool.os.environ.get('TMPDIR'), cached=tempfile.gettempdir(), argv=list(sys.argv))
        if raises:
            raise RuntimeError('synthetic engine failure')
        return 0
    fake.main = main
    monkeypatch.setitem(sys.modules, 'checkm2', types.ModuleType('checkm2'))
    monkeypatch.setitem(sys.modules, 'checkm2.main', fake)
    command = ['--min-free-gb', '0', '--', 'predict', '--tmpdir', 'chosen']
    if raises:
        with pytest.raises(RuntimeError, match='synthetic engine failure'):
            tool.main(command)
    else:
        assert tool.main(command) == 0
    assert seen == dict(tmpdir=str(selected.resolve()), cached=str(selected.resolve()),
                        argv=['checkm2', 'predict', '--tmpdir', 'chosen'])
    assert tool.os.environ['TMPDIR'] == str(tmp_path)
    assert tempfile.tempdir == str(tmp_path / 'stale-cache')
    assert sys.argv is before_argv
