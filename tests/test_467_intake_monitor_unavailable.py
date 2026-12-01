"""Synthetic child processes: optional monitoring cannot change the engine outcome."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace as Obj
import pytest


@pytest.fixture
def tool(monkeypatch):
    root = Path(__file__).resolve().parents[1]
    monkeypatch.syspath_prepend(str(root / 'tools'))
    spec = importlib.util.spec_from_file_location('monitor_unavailable', root / 'tools/intake_harness.py')
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod


class MonitorError(Exception):
    pass


class Vanished(MonitorError):
    pass


def sampler(monkeypatch, tool, *, where=None, error=PermissionError, rss=4_000_000, child_rss=6_000_000):
    def denied():
        raise error('synthetic monitor denial')
    def process(pid):
        if where == 'constructor':
            denied()
        def memory():
            return denied() if where == 'parent_rss' else Obj(rss=rss)
        def child_memory():
            return denied() if where == 'child_rss' else Obj(rss=child_rss)
        def children(recursive=True):
            return denied() if where == 'children' else [Obj(memory_info=child_memory)]
        return Obj(memory_info=memory, children=children)
    monkeypatch.setattr(tool, '_HAVE_PSUTIL', True)
    monkeypatch.setattr(tool, 'psutil', Obj(Process=process, Error=MonitorError, NoSuchProcess=Vanished))


@pytest.mark.parametrize('where', ['constructor', 'parent_rss', 'children', 'child_rss'])
@pytest.mark.parametrize('error', [PermissionError, MonitorError])
def test_monitor_denial_preserves_real_child_exit_and_output(tool, monkeypatch, capsys, where, error):
    sampler(monkeypatch, tool, where=where, error=error)
    cmd = [sys.executable, '-c', 'import time,sys; time.sleep(.08); sys.stdout.write("child completed\\n"); sys.exit(7)']
    rc, wall, peak, text = tool.run_monitored(cmd, timeout=5)
    assert rc == 7 and text == 'child completed\n' and wall >= 0
    assert peak is None
    assert 'memory sampling unavailable' in capsys.readouterr().err


def test_measured_process_tree_peak_is_preserved(tool, monkeypatch):
    sampler(monkeypatch, tool)
    result = tool.run_monitored([sys.executable, '-c', 'import time;time.sleep(.08)'], timeout=5)
    assert result[0] == 0 and result[2] == 10.0


def test_genuine_zero_sample_is_not_missing(tool, monkeypatch):
    sampler(monkeypatch, tool, rss=0, child_rss=0)
    result = tool.run_monitored([sys.executable, '-c', 'import time;time.sleep(.08)'], timeout=5)
    assert result[2] == 0.0


def test_vanished_descendant_does_not_invalidate_parent_sample(tool, monkeypatch):
    sampler(monkeypatch, tool, where='child_rss', error=Vanished)
    result = tool.run_monitored([sys.executable, '-c', 'import time;time.sleep(.08)'], timeout=5)
    assert result[2] == 4.0


def test_finished_before_first_sample_has_no_fabricated_peak(tool, monkeypatch):
    sampler(monkeypatch, tool)
    def launch(cmd, stdout, **kwargs):
        stdout.write(b'finished\n')
        return Obj(pid=42, poll=lambda: 0, wait=lambda timeout=None: 0,
                   returncode=0, encoding='utf-8', errors=None)
    monkeypatch.setattr(tool.subprocess, 'Popen', launch)
    assert tool.run_monitored(['synthetic'])[2:] == (None, 'finished\n')


def test_timeout_still_reaps_child_when_monitor_denied(tool, monkeypatch, tmp_path):
    sampler(monkeypatch, tool, where='children')
    pidfile = tmp_path / 'child.pid'
    cmd = [sys.executable, '-c', 'import os,time,sys;from pathlib import Path;'
           'Path(sys.argv[1]).write_text(str(os.getpid()));print("before timeout",flush=True);time.sleep(60)', str(pidfile)]
    with pytest.raises(subprocess.TimeoutExpired) as caught:
        tool.run_monitored(cmd, timeout=1)
    assert 'before timeout' in caught.value.output
    with pytest.raises(ProcessLookupError):
        os.kill(int(pidfile.read_text()), 0)


@pytest.mark.parametrize('values', [[None, None], [4.0, None], [None, 0.0], ['nan', 5.0]])
def test_report_preserves_missing_peak_and_recorded_denominator(tool, tmp_path, values):
    met = [dict(strain=f'case{i}', status='OK', engine_wall_s=10.0 + 10 * i,
                engine_peak_mb=value) for i, value in enumerate(values)]
    path = tmp_path / 'report.md'
    tool._write_report(str(path), 'synthetic', [], met, None)
    text = path.read_text()
    assert 'std median 15.0 s' in text
    assert 'None' not in text and 'nan' not in text.lower()
    recorded = sum(isinstance(value, (int, float)) for value in values)
    assert f'Peak memory recorded for {recorded} of 2 successful inputs.' in text
    if not recorded:
        assert 'peak memory not recorded' in text
    if 0.0 in values:
        assert 'max 0.0 MB peak' in text


def test_smoke_wall_time_can_be_reported_without_a_peak(tool, tmp_path):
    path = tmp_path / 'report.md'
    tool._write_report(str(path), 'synthetic', [], [], dict(wall_s=1.25, peak_mb=None, rc=0))
    text = path.read_text()
    assert 'smoke 1.25 s / peak not recorded' in text and 'None MB' not in text
