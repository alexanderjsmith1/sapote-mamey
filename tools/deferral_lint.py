#!/usr/bin/env python3
"""deferral_lint.py: flag statements in generated reports that an analysis was not done.

A report, card or brief should not say an analysis "was not run", "was not searched", "remains to be verified" or "is
pending" when that analysis could be done from the inputs at hand. Each such sentence is listed. A sentence passes only
when it carries a deferral class tag in the form `[deferral:CLASS]` in the same paragraph. Allowed classes are
SERVICE_WAIT (an outside service is down), NEEDS_APPROVAL (needs a download, submission or cost the owner approves) and
LAB_LIMIT (needs new experiments or samples). Classes that mean the work can be done now are never allowed to stand:
RUN_NOW, STALE, ONE_LINE, CHECK_DISK and LOOKUP.

Usage:  python tools/deferral_lint.py <file or folder> [...] [--json]
Exit 0 when every flagged sentence carries an allowed tag, 1 for failing sentences, and 2 for input errors.
Reads .md, .txt and .html files.
"""
from __future__ import annotations
import argparse, json, os, sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    from mamey.deferral_check import lint_text  # noqa: E402
finally:
    sys.path.pop(0)


def lint_paths(paths) -> list[dict]:
    out = []
    for p in map(Path, paths):
        if not p.exists():
            raise FileNotFoundError(f"input path does not exist: {p}")
        files = [p] if p.is_file() else sorted(f for f in p.rglob("*") if f.suffix.lower() in {".md", ".txt", ".html"})
        for f in files:
            out.extend(lint_text(f.read_text(encoding="utf-8", errors="replace"), str(f)))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        found = lint_paths(a.paths)
    except OSError as exc:
        ap.error(str(exc))
    bad = [f for f in found if not f["ok"]]
    if a.json:
        sys.stdout.write(json.dumps({"flagged": len(found), "failing": len(bad), "findings": found}, indent=2) + "\n")
    else:
        for f in found:
            sys.stdout.write(f'{"OK  " if f["ok"] else "FAIL"} {f["source"]} para {f["paragraph"]}: {f["reason"]}: {f["sentence"]}' + "\n")
        sys.stdout.write(f"{len(found)} flagged, {len(bad)} failing" + "\n")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
