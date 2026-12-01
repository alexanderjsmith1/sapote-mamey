"""tools/checkm2_run.py: CheckM2 runs only in an environment that works, with the fork start method."""
from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def tool():
    spec = importlib.util.spec_from_file_location("checkm2_run_under_test", ROOT / "tools" / "checkm2_run.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def ready(tool, monkeypatch, tmp_path):
    """A working environment: CheckM2 importable, scikit-learn 1.6.1, a short temp folder with room."""
    short = tmp_path / "t"
    short.mkdir()
    monkeypatch.setattr(tool.importlib.util, "find_spec", lambda name: object())
    monkeypatch.setattr(tool, "_version", lambda name: '1.1.0' if name.lower() == 'checkm2' else '1.6.1')
    monkeypatch.setattr(tool, "MAX_TMPDIR_CHARS", len(str(short)) + 1)
    monkeypatch.setenv("TMPDIR", str(short))
    return short


def test_ready_environment_passes_preflight(tool, ready, capsys):
    assert tool.problems([], 0) == []
    assert tool.main(["--preflight-only", "--min-free-gb", "0"]) == 0
    assert "ready" in capsys.readouterr().out


def test_each_bad_setting_is_refused_with_its_reason(tool, ready, monkeypatch, capsys):
    monkeypatch.setattr(tool.importlib.util, "find_spec", lambda name: None)
    monkeypatch.setattr(tool, "_version", lambda name: "1.9.1")
    spaced = ready / "a b"
    spaced.mkdir()
    code = tool.main(["--min-free-gb", "0", "--", "predict", "--tmpdir", str(spaced)])
    err = capsys.readouterr().err
    assert code == 2
    assert "not importable" in err
    assert "scikit-learn is 1.9.1" in err
    assert "has a space" in err
    assert "characters, over" in err


def test_tmpdir_argument_wins_over_env_and_disk_floor_applies(tool, ready, monkeypatch):
    assert tool.temp_folder(["predict", "--tmpdir", "/x/y"]) == "/x/y"
    assert tool.temp_folder(["predict", "--tmpdir=/x/z"]) == "/x/z"
    assert tool.temp_folder(["predict"]) == str(ready)
    floor = tool.problems([], 10 ** 9)
    assert len(floor) == 1 and "GB floor" in floor[0]


def test_runs_checkm2_unchanged_with_fork(tool, ready, monkeypatch):
    seen = {}
    fake = types.ModuleType("checkm2.main")
    monkeypatch.setattr(fake, "main", lambda: seen.setdefault("argv", list(sys.argv)) and 0, raising=False)
    monkeypatch.setitem(sys.modules, "checkm2", types.ModuleType("checkm2"))
    monkeypatch.setitem(sys.modules, "checkm2.main", fake)
    monkeypatch.setattr(sys, "argv", list(sys.argv))
    monkeypatch.setattr(tool.multiprocessing, "set_start_method",
                        lambda method, force=False: seen.setdefault("method", (method, force)))
    assert tool.main(["--min-free-gb", "0", "--", "predict", "-i", "in", "-o", "out"]) == 0
    assert seen["method"] == ("fork", True)
    assert seen["argv"] == ["checkm2", "predict", "-i", "in", "-o", "out"]


def test_no_checkm2_arguments_is_refused(tool, ready):
    assert tool.main(["--min-free-gb", "0"]) == 2
