#!/usr/bin/env python3
"""One build at a time on one machine: a shared slot that heavy jobs queue for.

Several assistant sessions on one laptop each start heavy jobs (Mamey runs, BiG-SCAPE, tree builds).
The house rule is one heavy job at a time. Watching the process list for "nothing running" is a race:
two waiters see a gap and both start, or one waiter never sees a gap between another session's jobs.

This tool gives the machine one slot and a first-come queue:

    python3 tools/build_slot.py run --who "<session or person>" --what "<job>" --minutes 10 -- <command ...>
    python3 tools/build_slot.py status
    python3 tools/build_slot.py acquire --who ... --what ... --minutes 10 --pid <long-lived pid>
    python3 tools/build_slot.py release --pid <same pid>

`run` takes a ticket, waits its turn, records the holder (who, what, pid, host, start, expected minutes),
runs the command, and releases the slot when the command ends, also when it fails. The command's exit
code is returned. `acquire` and `release` are for shell scripts that hold the slot across several
commands; pass the script's own pid (`$$`) so the slot is tied to a process that lives as long as the work.

The slot folder is `--dir`, else `SAPOTE_BUILD_SLOT_DIR`, else `~/.sapote/build_slot`. Every session on
the machine must use the same folder.

Recovery: a holder or ticket whose process has ended on this host is removed, and the removal is
reported. A live holder past its expected minutes is reported as OVERDUE and is never taken over.

Exit codes: the command's own code for `run`; 0 for status, acquire and release; 3 when the wait limit
passes (BUILD_SLOT_WAIT_TIMEOUT); 2 for usage errors and refusals.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import socket
import signal
import subprocess
import sys
import time
from pathlib import Path

HOLDER = "holder.json"
GUARD = "slot.lock"
QUEUE = "queue"


def _out(text: str) -> None:
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


def _err(text: str) -> None:
    sys.stderr.write(text + "\n")
    sys.stderr.flush()


def slot_dir(arg: str | None) -> Path:
    raw = arg or os.environ.get("SAPOTE_BUILD_SLOT_DIR") or str(Path.home() / ".sapote" / "build_slot")
    path = Path(raw).expanduser()
    (path / QUEUE).mkdir(parents=True, exist_ok=True)
    return path


@contextlib.contextmanager
def guard(folder: Path):
    """Exclusive lock around every read-modify-write of the slot files (fcntl, or msvcrt on Windows)."""
    path = folder / GUARD
    with path.open("a+b") as handle:
        try:
            import fcntl
        except ImportError:  # Windows
            import msvcrt
            if path.stat().st_size == 0:
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            return
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _alive(record: dict) -> bool:
    """True unless the record's process is known to have ended on this host."""
    if record.get("host") != socket.gethostname():
        return True  # another machine's process cannot be checked from here
    try:
        os.kill(int(record["pid"]), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except (KeyError, TypeError, ValueError):
        return False
    return True


def _read(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return {"unreadable": str(path.name)}


def _write(path: Path, record: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(record, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _clean(folder: Path) -> list[str]:
    """Drop a dead holder and dead tickets; return one note per removal. Caller holds the guard."""
    notes = []
    holder = _read(folder / HOLDER)
    if holder is not None and ("unreadable" in holder or not _alive(holder)):
        notes.append("BUILD_SLOT_STALE_HOLDER_REMOVED: " + json.dumps(holder, sort_keys=True))
        (folder / HOLDER).unlink(missing_ok=True)
    for ticket in sorted((folder / QUEUE).glob("*.json")):
        record = _read(ticket)
        if record is None:
            continue
        if "unreadable" in record or not _alive(record):
            notes.append("BUILD_SLOT_STALE_TICKET_REMOVED: " + ticket.name)
            ticket.unlink(missing_ok=True)
    return notes


def _record(who: str, what: str, minutes: float, pid: int) -> dict:
    return {"who": who, "what": what, "expected_minutes": minutes, "pid": pid,
            "host": socket.gethostname(), "started_epoch": time.time(),
            "started": time.strftime("%Y-%m-%d %H:%M:%S %Z")}


def take(folder: Path, who: str, what: str, minutes: float, pid: int,
         max_wait_minutes: float | None, poll_seconds: float) -> dict:
    """Queue, then become the holder. Raises TimeoutError when the wait limit passes."""
    ticket = folder / QUEUE / f"{time.time_ns():020d}_{pid}.json"
    mine = _record(who, what, minutes, pid)
    with guard(folder):
        _write(ticket, mine)
    deadline = None if max_wait_minutes is None else time.time() + max_wait_minutes * 60
    announced = False
    try:
        while True:
            with guard(folder):
                for note in _clean(folder):
                    _err(note)
                holder = _read(folder / HOLDER)
                tickets = sorted((folder / QUEUE).glob("*.json"))
                if holder is None and tickets and tickets[0] == ticket:
                    mine["started_epoch"] = time.time()
                    mine["started"] = time.strftime("%Y-%m-%d %H:%M:%S %Z")
                    _write(folder / HOLDER, mine)
                    ticket.unlink(missing_ok=True)
                    return mine
            if deadline is not None and time.time() >= deadline:
                raise TimeoutError(json.dumps(holder, sort_keys=True) if holder else "queue ahead")
            if not announced:
                ahead = [t for t in tickets if t < ticket]
                _err(f"BUILD_SLOT_WAITING: {len(ahead)} ahead; holder: "
                     + (f"{holder.get('who')} / {holder.get('what')}" if holder else "none"))
                announced = True
            time.sleep(poll_seconds)
    finally:
        if ticket.exists():
            with guard(folder):
                ticket.unlink(missing_ok=True)


def give_back(folder: Path, pid: int) -> bool:
    with guard(folder):
        holder = _read(folder / HOLDER)
        if holder and holder.get("pid") == pid and holder.get("host") == socket.gethostname():
            (folder / HOLDER).unlink(missing_ok=True)
            return True
    return False


def status_lines(folder: Path) -> list[str]:
    with guard(folder):
        notes = _clean(folder)
        holder = _read(folder / HOLDER)
        tickets = [_read(t) for t in sorted((folder / QUEUE).glob("*.json"))]
    lines = list(notes)
    if holder:
        elapsed = (time.time() - float(holder.get("started_epoch", time.time()))) / 60
        state = "OVERDUE" if elapsed > float(holder.get("expected_minutes", 0)) else "RUNNING"
        lines.append(f"HOLDER {state}: {holder.get('who')} | {holder.get('what')} | pid {holder.get('pid')} "
                     f"on {holder.get('host')} | started {holder.get('started')} | "
                     f"{elapsed:.1f} of {holder.get('expected_minutes')} expected minutes")
    else:
        lines.append("FREE: no holder")
    for n, t in enumerate(x for x in tickets if x):
        lines.append(f"QUEUE {n + 1}: {t.get('who')} | {t.get('what')} | pid {t.get('pid')} | "
                     f"{t.get('expected_minutes')} expected minutes")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dir", help="slot folder (default: SAPOTE_BUILD_SLOT_DIR or ~/.sapote/build_slot)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("run", "acquire"):
        p = sub.add_parser(name)
        p.add_argument("--who", required=True, help="session or person holding the slot")
        p.add_argument("--what", required=True, help="the job, in a few words")
        p.add_argument("--minutes", type=float, required=True, help="expected run time in minutes")
        p.add_argument("--max-wait-minutes", type=float, default=None,
                       help="give up after this many minutes in the queue (default: wait)")
        p.add_argument("--poll-seconds", type=float, default=15.0)
        if name == "acquire":
            p.add_argument("--pid", type=int, required=True, help="long-lived pid that holds the slot ($$ in a shell)")
        else:
            p.add_argument("command", nargs=argparse.REMAINDER, help="-- then the command to run")
    p = sub.add_parser("release")
    p.add_argument("--pid", type=int, required=True)
    sub.add_parser("status")
    args = parser.parse_args(argv)
    folder = slot_dir(args.dir)

    if args.cmd == "status":
        for line in status_lines(folder):
            _out(line)
        return 0
    if args.cmd == "release":
        if give_back(folder, args.pid):
            _out(f"BUILD_SLOT_RELEASED: pid {args.pid}")
            return 0
        _err(f"BUILD_SLOT_NOT_HELD: pid {args.pid} does not hold the slot on this host")
        return 2
    if args.minutes <= 0:
        _err("BUILD_SLOT_REFUSED: --minutes must be positive")
        return 2
    command = list(getattr(args, "command", []) or [])
    if command[:1] == ["--"]:
        command = command[1:]
    if args.cmd == "run" and not command:
        _err("BUILD_SLOT_REFUSED: give the command after --")
        return 2
    pid = args.pid if args.cmd == "acquire" else os.getpid()
    try:
        held = take(folder, args.who, args.what, args.minutes, pid, args.max_wait_minutes, args.poll_seconds)
    except TimeoutError as exc:
        _err(f"BUILD_SLOT_WAIT_TIMEOUT: still busy after {args.max_wait_minutes} minutes; holder {exc}")
        return 3
    _err(f"BUILD_SLOT_ACQUIRED: {held['who']} | {held['what']} | {held['expected_minutes']} expected minutes")
    if args.cmd == "acquire":
        return 0
    child = None
    pending_signals = []
    previous_handlers = {}

    def forward_signal(signum, frame):
        if child is None:
            pending_signals.append(signum)
        elif child.poll() is None:
            child.send_signal(signum)

    try:
        # Retain the holder while the direct child responds to cancellation.
        # Install before spawning so cancellation during startup is not lost.
        for signum in (signal.SIGINT, signal.SIGTERM):
            previous_handlers[signum] = signal.signal(signum, forward_signal)
        if pending_signals:
            return -pending_signals[-1]
        child = subprocess.Popen(command)
        for signum in pending_signals:
            if child.poll() is None:
                child.send_signal(signum)
        return child.wait()
    except OSError as exc:
        _err(f"BUILD_SLOT_COMMAND_FAILED: {exc}")
        return 2
    finally:
        # An unexpected wrapper exception must not free a running child's slot.
        if child is not None and child.poll() is None:
            child.terminate()
            child.wait()
        for signum, previous in previous_handlers.items():
            signal.signal(signum, previous)
        give_back(folder, pid)
        _err("BUILD_SLOT_RELEASED")


if __name__ == "__main__":
    sys.exit(main())
