#!/usr/bin/env python3
"""Run CheckM2 1.1.0 with the settings it needs on macOS, after checking the environment.

Usage: python tools/checkm2_run.py [--preflight-only] [--min-free-gb 5] -- <checkm2 arguments>
Example: python tools/checkm2_run.py -- predict -i genomes/ -x fna -o out/ --database_path <uniref100.KO.1.dmnd>
    --threads 4 --tmpdir /tmp/c2

What it checks, and why each one stopped a real run:
- CheckM2 must be importable in this Python (run the tool with the CheckM2 environment's python3).
- scikit-learn must be 1.6.1. CheckM2's scaler.sav was pickled with 1.6.1; a newer scikit-learn warns that
  results may be invalid.
- The temporary folder (--tmpdir, else TMPDIR, else the system default) must have no spaces and at most
  MAX_TMPDIR_CHARS characters. macOS limits AF_UNIX socket paths to 104 characters, and a deep temp path
  fails with "AF_UNIX path too long".
- The temporary folder's disk must have at least --min-free-gb free (default 5).
Any failed check stops the run before CheckM2 starts, with every reason on stderr and exit code 2.

Then it runs CheckM2 unchanged, with the 'fork' multiprocessing start method. On macOS Python defaults to
'spawn', which cannot find CheckM2 1.1.0's name-mangled private worker methods after pickling, so every
run fails with AttributeError. 'fork' is the Linux default that CheckM2 is developed under.
"""
from __future__ import annotations

import argparse
import importlib.metadata
import importlib.util
import multiprocessing
import math
import os
from pathlib import Path
import shutil
import sys
import tempfile

CHECKM2_REQUIRED = "1.1.0"
SKLEARN_REQUIRED = "1.6.1"
# 104-character socket limit minus room for the socket names multiprocessing adds under the folder.
MAX_TMPDIR_CHARS = 60
DEFAULT_MIN_FREE_GB = 5.0


def temp_folder(checkm2_args: list[str]) -> str:
    """Resolve one explicit scratch argument, otherwise TMPDIR or Python's default."""
    explicit = []
    for i, arg in enumerate(checkm2_args):
        if arg == "--tmpdir":
            if i + 1 == len(checkm2_args) or checkm2_args[i + 1].startswith("-"):
                raise ValueError("--tmpdir requires a directory value")
            explicit.append(checkm2_args[i + 1])
        elif arg.startswith("--tmpdir="):
            explicit.append(arg.split("=", 1)[1])
    if len(explicit) > 1:
        raise ValueError("--tmpdir must be supplied at most once")
    if explicit and not explicit[0]:
        raise ValueError("--tmpdir requires a nonempty directory value")
    saved_cache = tempfile.tempdir
    try:
        selected = explicit[0] if explicit else os.environ.get("TMPDIR") or tempfile.gettempdir()
    finally:
        tempfile.tempdir = saved_cache
    return str(Path(selected).resolve())


def _version(package: str) -> str | None:
    try:
        return importlib.metadata.version(package)
    except importlib.metadata.PackageNotFoundError:
        return None


def _preflight(checkm2_args: list[str], min_free_gb: float) -> tuple[list[str], str | None]:
    """Collect checks and retain the exact physical scratch directory they used."""
    found = []
    valid_floor = math.isfinite(min_free_gb) and min_free_gb >= 0
    if not valid_floor:
        found.append("--min-free-gb must be a finite nonnegative number")
    try:
        checkm2_spec = importlib.util.find_spec("checkm2")
    except (ImportError, ValueError, OSError) as exc:
        found.append(f"CheckM2 module discovery failed: {exc}")
    else:
        if checkm2_spec is None:
            found.append("CheckM2 is not importable in this Python; run this tool with the CheckM2 environment's python3")
    try:
        version = _version("checkm2")
    except (ImportError, OSError, ValueError, KeyError) as exc:
        found.append(f"CheckM2 version metadata unavailable ({type(exc).__name__}): {exc}")
    else:
        if version != CHECKM2_REQUIRED:
            found.append(f"CheckM2 version is {version or 'unrecorded'}; this wrapper requires {CHECKM2_REQUIRED}")
    try:
        sklearn = _version("scikit-learn")
    except (ImportError, OSError, ValueError, KeyError) as exc:
        found.append(f"scikit-learn version metadata unavailable ({type(exc).__name__}): {exc}")
    else:
        if sklearn != SKLEARN_REQUIRED:
            found.append(f"scikit-learn is {sklearn or 'missing'}; CheckM2's model files need {SKLEARN_REQUIRED}")
    try:
        tmp = temp_folder(checkm2_args)
    except (OSError, ValueError, RuntimeError) as exc:
        found.append(f"temporary folder cannot be resolved: {exc}")
        return found, None
    if " " in tmp:
        found.append(f"temporary folder has a space: {tmp!r}")
    if len(tmp) > MAX_TMPDIR_CHARS:
        found.append(f"temporary folder is {len(tmp)} characters, over {MAX_TMPDIR_CHARS} "
                     f"(macOS socket paths stop at 104): {tmp!r}")
    elif len(os.fsencode(tmp)) > MAX_TMPDIR_CHARS:
        found.append(f"temporary folder encoded path is {len(os.fsencode(tmp))} bytes, "
                     f"over {MAX_TMPDIR_CHARS}: {tmp!r}")
    if not os.path.isdir(tmp):
        found.append(f"temporary folder does not exist: {tmp!r}")
    else:
        try:
            free_gb = shutil.disk_usage(tmp).free / 1e9
        except OSError as exc:
            found.append(f"temporary folder disk check unavailable: {exc}")
        else:
            if valid_floor and free_gb < min_free_gb:
                found.append(f"{free_gb:.1f} GB free on the temporary folder's disk, under the {min_free_gb:g} GB floor")
            elif valid_floor:
                try:
                    with tempfile.TemporaryFile(dir=tmp, prefix=".checkm2-preflight-") as handle:
                        handle.write(b"x")
                        handle.flush()
                except OSError as exc:
                    found.append(f"temporary folder is not writable: {exc}")
    return found, tmp


def problems(checkm2_args: list[str], min_free_gb: float) -> list[str]:
    """Return refusal reasons without changing the runtime environment."""
    return _preflight(checkm2_args, min_free_gb)[0]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--preflight-only", action="store_true", help="check the environment and stop")
    ap.add_argument("--min-free-gb", type=float, default=DEFAULT_MIN_FREE_GB)
    ap.add_argument("checkm2_args", nargs=argparse.REMAINDER, help="arguments for checkm2, after --")
    args = ap.parse_args(argv)
    rest = args.checkm2_args[1:] if args.checkm2_args[:1] == ["--"] else args.checkm2_args
    found, tmp = _preflight(rest, args.min_free_gb)
    if found:
        for reason in found:
            sys.stderr.write(f"REFUSED: {reason}\n")
        return 2
    if args.preflight_only:
        sys.stdout.write("CheckM2 environment ready\n")
        return 0
    if not rest:
        sys.stderr.write("REFUSED: no checkm2 arguments given after --\n")
        return 2
    saved_tmp = os.environ.get("TMPDIR")
    saved_cache, saved_argv = tempfile.tempdir, sys.argv
    try:
        os.environ["TMPDIR"] = tmp
        tempfile.tempdir = tmp
        multiprocessing.set_start_method("fork", force=True)
        from checkm2.main import main as checkm2_main
        sys.argv = ["checkm2", *rest]
        result = checkm2_main()
        return int(result or 0)
    finally:
        if saved_tmp is None:
            os.environ.pop("TMPDIR", None)
        else:
            os.environ["TMPDIR"] = saved_tmp
        tempfile.tempdir, sys.argv = saved_cache, saved_argv


if __name__ == "__main__":
    raise SystemExit(main())
