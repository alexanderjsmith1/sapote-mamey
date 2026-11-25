"""tools/build_slot.py: one heavy job at a time per machine, first-come queue, safe recovery.

Each test uses its own slot folder under tmp_path, so nothing touches a real slot.
"""
from __future__ import annotations

import json
import os
import signal

import pytest
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "build_slot.py"


def _run(slot, *args, timeout=60):
    return subprocess.run([sys.executable, str(TOOL), "--dir", str(slot), *args],
                          capture_output=True, text=True, timeout=timeout)


def _holder(slot, pid, minutes=5.0, started=None, who="other session", what="other build"):
    (slot / "queue").mkdir(parents=True, exist_ok=True)
    rec = {"who": who, "what": what, "expected_minutes": minutes, "pid": pid, "host": socket.gethostname(),
           "started_epoch": started if started is not None else time.time(), "started": "test"}
    (slot / "holder.json").write_text(json.dumps(rec), encoding="utf-8")


def _dead_pid():
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return p.pid


def test_run_holds_the_slot_while_the_command_runs_and_returns_its_exit_code(tmp_path):
    slot = tmp_path / "slot"
    seen = tmp_path / "seen.json"
    code = f"import shutil,sys; shutil.copy({str(slot / 'holder.json')!r}, {str(seen)!r}); sys.exit(7)"
    res = _run(slot, "run", "--who", "chat A", "--what", "T4 rerun", "--minutes", "8", "--", sys.executable, "-c", code)
    assert res.returncode == 7, res.stderr
    rec = json.loads(seen.read_text())
    assert (rec["who"], rec["what"], rec["expected_minutes"]) == ("chat A", "T4 rerun", 8.0)
    assert rec["host"] == socket.gethostname()
    assert not (slot / "holder.json").exists(), "the slot is released after the command"
    assert "BUILD_SLOT_RELEASED" in res.stderr


def test_busy_slot_refuses_at_the_wait_limit_and_names_the_holder(tmp_path):
    slot = tmp_path / "slot"
    _holder(slot, os.getpid(), who="reference builds", what="Mamey series")
    res = _run(slot, "run", "--who", "chat B", "--what", "x", "--minutes", "1", "--max-wait-minutes", "0",
               "--poll-seconds", "0.1", "--", sys.executable, "-c", "pass")
    assert res.returncode == 3
    assert "BUILD_SLOT_WAIT_TIMEOUT" in res.stderr and "reference builds" in res.stderr
    assert json.loads((slot / "holder.json").read_text())["who"] == "reference builds", "holder untouched"
    assert not list((slot / "queue").glob("*.json")), "the refused ticket leaves no trace"


def test_dead_holder_is_replaced_and_reported(tmp_path):
    slot = tmp_path / "slot"
    _holder(slot, _dead_pid(), who="crashed session")
    res = _run(slot, "run", "--who", "chat C", "--what", "x", "--minutes", "1", "--max-wait-minutes", "0",
               "--", sys.executable, "-c", "pass")
    assert res.returncode == 0, res.stderr
    assert "BUILD_SLOT_STALE_HOLDER_REMOVED" in res.stderr and "crashed session" in res.stderr


def test_live_overdue_holder_is_reported_not_taken_over(tmp_path):
    slot = tmp_path / "slot"
    _holder(slot, os.getpid(), minutes=1.0, started=time.time() - 600, who="long build")
    status = _run(slot, "status")
    assert status.returncode == 0
    assert "HOLDER OVERDUE: long build" in status.stdout
    res = _run(slot, "run", "--who", "chat D", "--what", "x", "--minutes", "1", "--max-wait-minutes", "0",
               "--poll-seconds", "0.1", "--", sys.executable, "-c", "pass")
    assert res.returncode == 3
    assert json.loads((slot / "holder.json").read_text())["who"] == "long build"


def test_waiters_run_in_the_order_they_queued(tmp_path):
    slot = tmp_path / "slot"
    log = tmp_path / "order.txt"

    def start(name, hold):
        code = f"import time; open({str(log)!r},'a').write({name!r}+'\\n'); time.sleep({hold})"
        return subprocess.Popen([sys.executable, str(TOOL), "--dir", str(slot), "run", "--who", name, "--what", "w",
                                 "--minutes", "1", "--poll-seconds", "0.1", "--", sys.executable, "-c", code],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    a = start("A", 6)  # long enough for B and C to join while A holds the slot
    deadline = time.time() + 20
    while not (slot / "holder.json").exists():
        if time.time() > deadline or a.poll() is not None:
            a.kill()
            raise AssertionError("A never held the slot: " + (a.communicate()[1] or ""))
        time.sleep(0.05)
    def queued(n):
        # Order is the order of joining the queue, so start the next waiter only after this one has joined.
        deadline = time.time() + 20
        while len(list((slot / "queue").glob("*.json"))) < n:
            assert time.time() < deadline, f"queue never reached {n}"
            time.sleep(0.05)

    b = start("B", 0.2)
    queued(1)
    c = start("C", 0.2)
    queued(2)
    status = _run(slot, "status").stdout
    assert "HOLDER RUNNING: A" in status and "QUEUE 1: B" in status and "QUEUE 2: C" in status
    for p in (a, b, c):
        assert p.wait(timeout=60) == 0
    assert log.read_text().split() == ["A", "B", "C"]
    assert not (slot / "holder.json").exists()


def test_acquire_and_release_for_shell_scripts(tmp_path):
    slot = tmp_path / "slot"
    keeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        res = _run(slot, "acquire", "--who", "script", "--what", "two steps", "--minutes", "3", "--pid", str(keeper.pid))
        assert res.returncode == 0, res.stderr
        assert json.loads((slot / "holder.json").read_text())["pid"] == keeper.pid
        other = _run(slot, "release", "--pid", str(os.getpid()))
        assert other.returncode == 2 and "BUILD_SLOT_NOT_HELD" in other.stderr
        ok = _run(slot, "release", "--pid", str(keeper.pid))
        assert ok.returncode == 0 and not (slot / "holder.json").exists()
    finally:
        keeper.kill()
        keeper.wait()


def test_refusals_for_bad_input(tmp_path):
    slot = tmp_path / "slot"
    assert _run(slot, "run", "--who", "x", "--what", "y", "--minutes", "0", "--", "true").returncode == 2
    no_cmd = _run(slot, "run", "--who", "x", "--what", "y", "--minutes", "1")
    assert no_cmd.returncode == 2 and "give the command after --" in no_cmd.stderr


def test_slot_folder_comes_from_the_environment_when_not_given(tmp_path):
    slot = tmp_path / "from_env"
    env = dict(os.environ, SAPOTE_BUILD_SLOT_DIR=str(slot))
    res = subprocess.run([sys.executable, str(TOOL), "status"], capture_output=True, text=True, env=env, timeout=30)
    assert res.returncode == 0 and "FREE: no holder" in res.stdout
    assert (slot / "queue").is_dir()


@pytest.mark.skipif(os.name != "posix", reason="POSIX signal cancellation contract")
@pytest.mark.parametrize("cancel_signal", [signal.SIGTERM, signal.SIGINT])
def test_cancellation_keeps_slot_until_child_exits(tmp_path, cancel_signal):
    slot = tmp_path / "slot"
    ready, cancelled, finish = [tmp_path / name for name in ("ready", "cancelled", "finish")]
    code = (
        "import os,signal,time; from pathlib import Path; "
        f"signal.signal(signal.SIGTERM, lambda *a: Path({str(cancelled)!r}).write_text('seen')); "
        f"signal.signal(signal.SIGINT, lambda *a: Path({str(cancelled)!r}).write_text('seen')); "
        f"Path({str(ready)!r}).write_text(str(os.getpid())); "
        f"exec(\"while not Path({str(finish)!r}).exists(): time.sleep(.02)\")"
    )
    wrapper = subprocess.Popen(
        [sys.executable, str(TOOL), "--dir", str(slot), "run", "--who", "synthetic",
         "--what", "cancellation", "--minutes", "1", "--", sys.executable, "-c", code],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    child = None

    def await_file(path):
        deadline = time.monotonic() + 5
        while not path.exists():
            assert time.monotonic() < deadline, f"missing signal marker: {path.name}"
            time.sleep(.02)

    try:
        await_file(ready)
        child = int(ready.read_text())
        wrapper.send_signal(cancel_signal)
        await_file(cancelled)
        assert wrapper.poll() is None, "wrapper exited while its child was still running"
        other = _run(slot, "run", "--who", "second", "--what", "probe", "--minutes", "1",
                     "--max-wait-minutes", "0", "--", sys.executable, "-c", "pass")
        assert other.returncode == 3, other.stderr
        finish.write_text("finish")
        assert wrapper.wait(timeout=5) == 0
        assert not (slot / "holder.json").exists()
    finally:
        finish.write_text("finish")
        if child is not None:
            try:
                os.kill(child, signal.SIGTERM)
            except ProcessLookupError:
                pass
        try:
            wrapper.wait(timeout=5)
        except subprocess.TimeoutExpired:
            wrapper.kill()
            wrapper.wait()
