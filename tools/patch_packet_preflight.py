#!/usr/bin/env python3
"""Fail closed when a patch packet contains workspace, cache, or evidence bloat."""

from __future__ import annotations

import os as _os, sys as _sys  # v9.7.407: resolve the tools-local emitter from any cwd
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from _console import emit  # noqa: E402

import argparse
import json
import hashlib
import re
import shutil
import subprocess
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath


FORBIDDEN_PARTS = {
    "__pycache__",
    ".pytest_cache",
    "envs",
    "pkgs",
    "site-packages",
    "reassembly",
    "read_mapping",
}
BASELINE_MARKERS = {"SOURCE_CHECKSUMS_SHA256.txt", "TIER_MANIFEST.json"}
FORBIDDEN_SUFFIXES = {".pyc", ".pyo"}
BINARY_DIFF_RE = re.compile(r"^Binary files (.+?) and (.+?) differ$")


@dataclass(frozen=True)
class Finding:
    code: str
    relative_path: str
    apparent_bytes: int
    detail: str


def _normalise_patch_path(raw: str) -> str | None:
    token = raw.split("\t", 1)[0].strip()
    if token == "/dev/null":
        return None
    for prefix in ("a/", "b/", "base/", "patched/", "old/", "new/"):
        if token.startswith(prefix):
            return token[len(prefix) :]
    return token


def _patch_payload_findings(path: Path, relative_path: str) -> list[Finding]:
    """Inspect logical paths named by a diff, not only packet filesystem paths."""
    text = path.read_text(encoding="utf-8", errors="replace")
    logical_paths: set[str] = set()
    binary_markers: set[str] = set()
    remaining = [0, 0]
    malformed_hunk = False
    for line in text.splitlines():
        if any(remaining):
            if line.startswith('\\ No newline at end of file'):
                continue
            if line and line[0] in ' +-':
                remaining[0] -= line[0] in ' -'
                remaining[1] -= line[0] in ' +'
                if min(remaining) < 0:
                    malformed_hunk = True
                    remaining = [0, 0]
                continue  # these are file contents, including header-like spellings
            malformed_hunk = True
            remaining = [0, 0]
        if line.startswith('@@ '):
            match = re.match(r'^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@', line)
            if match:
                remaining = [int(n) if n is not None else 1 for n in match.groups()]
            else:
                malformed_hunk = True
            continue
        if line.startswith(("--- ", "+++ ")):
            logical = _normalise_patch_path(line[4:])
            if logical:
                logical_paths.add(logical)
        match = BINARY_DIFF_RE.match(line)
        if match:
            target = _normalise_patch_path(match.group(2))
            if target:
                logical_paths.add(target)
                binary_markers.add(target)
    findings: list[Finding] = []
    if malformed_hunk or any(remaining):
        findings.append(Finding('MALFORMED_PATCH_HUNK', relative_path, path.stat().st_size,
                                'unified-diff hunk counts or line prefixes are incomplete or invalid'))
    for logical in sorted(logical_paths):
        pure = PurePosixPath(logical)
        if set(pure.parts) & FORBIDDEN_PARTS or pure.suffix.lower() in FORBIDDEN_SUFFIXES:
            findings.append(Finding(
                "FORBIDDEN_PATCH_PAYLOAD_PATH",
                relative_path,
                path.stat().st_size,
                f"diff names forbidden cache/environment payload: {logical}",
            ))
    for logical in sorted(binary_markers):
        findings.append(Finding(
            "UNAPPLICABLE_BINARY_DIFF_MARKER",
            relative_path,
            path.stat().st_size,
            f"plain diff records bytes as changed without carrying an applicable delta: {logical}",
        ))
    return findings


def inspect_packet(root: Path, max_total_bytes: int, max_file_bytes: int) -> dict:
    root = root.resolve()
    if not root.is_dir():
        raise ValueError("packet must be an existing directory")
    findings: list[Finding] = []
    files = sorted(path for path in root.rglob("*") if path.is_file())
    apparent_total = 0
    allocated_total = 0
    for path in files:
        rel = path.relative_to(root)
        stat = path.stat()
        apparent_total += stat.st_size
        allocated_total += getattr(stat, "st_blocks", 0) * 512
        if set(rel.parts) & FORBIDDEN_PARTS:
            findings.append(Finding("FORBIDDEN_DIRECTORY_CLASS", rel.as_posix(), stat.st_size, "environment, cache, or scientific-run output"))
        if stat.st_size > max_file_bytes:
            findings.append(Finding("FILE_TOO_LARGE", rel.as_posix(), stat.st_size, f"limit={max_file_bytes}"))
        if path.suffix.lower() in {".patch", ".diff"}:
            findings.extend(_patch_payload_findings(path, rel.as_posix()))
    if apparent_total > max_total_bytes:
        findings.append(Finding("PACKET_TOO_LARGE", ".", apparent_total, f"limit={max_total_bytes}"))
    if not (root / "PATCH_CARD.md").is_file():
        findings.append(Finding("PATCH_CARD_MISSING", "PATCH_CARD.md", 0, "required owner-facing front door"))
    has_delta = any(path.suffix in {".patch", ".diff"} for path in files)
    has_candidate_files = any("candidate_files" in path.relative_to(root).parts for path in files)
    if not has_delta and not has_candidate_files:
        findings.append(Finding("IMPLEMENTATION_DELTA_MISSING", ".", 0, "requires unified diff or candidate_files tree"))
    marker_parents: dict[Path, set[str]] = {}
    for path in files:
        if path.name in BASELINE_MARKERS:
            marker_parents.setdefault(path.parent, set()).add(path.name)
    for parent, markers in marker_parents.items():
        if markers == BASELINE_MARKERS:
            findings.append(Finding("COPIED_RELEASE_BASELINE", parent.relative_to(root).as_posix(), 0, "release baseline belongs outside patch packet"))
    return {
        "schema_version": "1.0.0",
        "packet_name": root.name,
        "path_disclosure": "RELATIVE_ONLY",
        "file_count": len(files),
        "apparent_bytes": apparent_total,
        "allocated_bytes": allocated_total,
        "max_total_bytes": max_total_bytes,
        "max_file_bytes": max_file_bytes,
        "status": "PASS" if not findings else "FAIL",
        "finding_count": len(findings),
        "findings": [asdict(item) for item in findings],
    }


def _house_patch_path(raw: str) -> str | None:
    """The house apply command uses -p1: remove exactly one relative component."""
    token = raw.split('\t', 1)[0].strip()
    if token == '/dev/null':
        return None
    pure = PurePosixPath(token)
    if pure.is_absolute() or '..' in pure.parts or '\\' in token:
        return token  # retain unsafe spelling for the caller's refusal
    _, separator, relative = token.partition('/')
    return relative if separator else ''


def inspect_house_card(root: Path, base: Path, *, max_total_bytes: int = 25 * 1024 * 1024,
                       max_file_bytes: int = 10 * 1024 * 1024) -> dict:
    """Verify house-card diff, old/new snapshots, base identity and importer-test scope.

    Only touched file bytes are copied to a disposable directory. No bundle code or tests
    are executed. PASS covers mechanical coherence, never adoption or release readiness.
    """
    root, base = root.resolve(), base.resolve()
    diff = root / 'card.diff'
    findings, touched, old_paths, new_paths = [], [], set(), set()
    result = {'schema_version': '1.0.0', 'status': 'FAIL', 'scope': 'mechanical house-card coherence only',
              'findings': findings, 'files': touched, 'importer_test_files': []}
    # The house shape changes the front-door filename, not the existing no-bloat rules.
    packet = inspect_packet(root, max_total_bytes, max_file_bytes)
    payload_findings = [f for f in packet['findings'] if f['code'] != 'PATCH_CARD_MISSING']
    if payload_findings:
        result['packet_findings'] = payload_findings
        findings.extend(sorted({f['code'] for f in payload_findings}))
        return result
    if not (root / 'README.md').is_file() or not diff.is_file():
        findings.append('README_OR_DIFF_MISSING')
        return result
    raw = diff.read_bytes()
    result['diff_sha256'] = hashlib.sha256(raw).hexdigest()
    lines = raw.decode('utf-8').splitlines()
    if not lines or any(line.startswith(('Binary files ', 'GIT binary patch', 'rename from ', 'rename to ')) for line in lines):
        findings.append('EMPTY_OR_UNSUPPORTED_DIFF')
        return result
    pairs = []
    remaining = [0, 0]
    for index, line in enumerate(lines):
        if any(remaining):
            if line.startswith('\\ No newline at end of file'):
                continue
            if not line or line[0] not in ' +-':
                findings.append('MALFORMED_DIFF_HUNK')
                return result
            remaining[0] -= line[0] in ' -'
            remaining[1] -= line[0] in ' +'
            if min(remaining) < 0:
                findings.append('MALFORMED_DIFF_HUNK')
                return result
            continue
        if line.startswith('@@ '):
            match = re.match(r'^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@', line)
            if not match:
                findings.append('MALFORMED_DIFF_HUNK')
                return result
            remaining = [int(n) if n is not None else 1 for n in match.groups()]
            continue
        if line.startswith('--- '):
            if index + 1 >= len(lines) or not lines[index+1].startswith('+++ '):
                findings.append('MALFORMED_DIFF_HEADER')
                return result
            pair = [_house_patch_path(line[4:]), _house_patch_path(lines[index+1][4:])]
            for rel in pair:
                if rel is not None and (not rel or PurePosixPath(rel).is_absolute()
                                        or '..' in PurePosixPath(rel).parts or '\\' in rel):
                    findings.append('UNSAFE_DIFF_PATH')
                    return result
            old, new = pair
            if not new or old not in (None, new) or new in new_paths:
                findings.append('DELETION_RENAME_OR_DUPLICATE_PATH_UNSUPPORTED')
                return result
            pairs.append((old, new)); new_paths.add(new)
            if old:
                old_paths.add(old)
    if any(remaining):
        findings.append('TRUNCATED_DIFF_HUNK')
        return result
    if not pairs:
        findings.append('NO_DIFF_HEADERS')
        return result
    for name, expected in [('old', old_paths), ('new', new_paths)]:
        folder = root / name
        if folder.is_symlink():
            findings.append('SNAPSHOT_SYMLINK_UNSUPPORTED')
            continue
        actual = {p.relative_to(folder).as_posix() for p in folder.rglob('*') if p.is_file()}
        if actual != expected:
            findings.append(f'{name.upper()}_SNAPSHOT_PATHS_MISMATCH')
        if any(p.is_symlink() for p in folder.rglob('*')):
            findings.append('SNAPSHOT_SYMLINK_UNSUPPORTED')
    if findings:
        return result
    for old, new in pairs:
        old_content = (root / 'old' / old).read_bytes() if old else None
        source = base / new
        if (old is None and source.exists()) or (old is not None and
                (not source.is_file() or source.read_bytes() != old_content)):
            findings.append(f'BASE_MISMATCH:{new}')
        touched.append({'path': new, 'old_sha256': hashlib.sha256(old_content).hexdigest() if old_content is not None else None,
                        'new_sha256': hashlib.sha256((root / 'new' / new).read_bytes()).hexdigest()})
    if findings:
        return result
    binary = shutil.which('patch')
    if not binary:
        findings.append('PATCH_BINARY_UNAVAILABLE')
        return result
    with tempfile.TemporaryDirectory(prefix='house_card_') as tmp:
        tree = Path(tmp)
        for old, new in pairs:
            target = tree / new
            target.parent.mkdir(parents=True, exist_ok=True)
            if old:
                target.write_bytes((root / 'old' / old).read_bytes())
        try:
            proc = subprocess.run([binary, '-p1', '--batch', '--forward', '--fuzz=0', '-V', 'none'],
                                  input=raw, cwd=tree, capture_output=True, timeout=60)
        except (OSError, subprocess.SubprocessError) as exc:
            findings.append(f'APPLY_UNCHECKED:{type(exc).__name__}')
            return result
        result['patch_exit_code'] = proc.returncode
        if proc.returncode:
            findings.append('STRICT_APPLY_FAILED')
        else:
            actual_outputs = {path.relative_to(tree).as_posix() for path in tree.rglob('*') if path.is_file()}
            if actual_outputs != new_paths:
                findings.append('PATCH_OUTPUT_PATHS_MISMATCH')
            for _, new in pairs:
                target = tree / new
                if not target.is_file() or target.read_bytes() != (root / 'new' / new).read_bytes():
                    findings.append(f'PATCH_SNAPSHOT_MISMATCH:{new}')
    modules = {Path(rel).stem for rel in new_paths if rel.endswith('.py') and not rel.startswith('tests/')}
    selected = {rel for rel in new_paths if rel.startswith('tests/test_') and rel.endswith('.py')}
    for test in (base / 'tests').rglob('test_*.py'):
        if any(module in test.read_text(encoding='utf-8') for module in modules):
            selected.add(test.relative_to(base).as_posix())
    result['importer_test_files'] = sorted(selected)
    result['status'] = 'FAIL' if findings else 'PASS'
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("packet", type=Path)
    parser.add_argument("--max-total-mb", type=float, default=25.0)
    parser.add_argument("--max-file-mb", type=float, default=10.0)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--summary-only", action="store_true")
    parser.add_argument('--house-card', action='store_true', help='check README/card.diff/old/new format instead')
    parser.add_argument('--base', type=Path, help='read-only base tree for --house-card')
    args = parser.parse_args(argv)
    if args.house_card:
        if args.base is None:
            parser.error('--house-card requires --base')
        try:
            result = inspect_house_card(args.packet, args.base,
                max_total_bytes=int(args.max_total_mb * 1024 * 1024),
                max_file_bytes=int(args.max_file_mb * 1024 * 1024))
        except (OSError, ValueError, UnicodeError) as exc:
            sys_message = f'REFUSED: {exc}\n'
            _sys.stderr.write(sys_message)
            return 3
        text = json.dumps(result, indent=2, sort_keys=True) + '\n'
        if args.out:
            with args.out.open('x', encoding='utf-8') as fh:
                fh.write(text)
        else:
            _sys.stdout.write(text)
        return 0 if result['status'] == 'PASS' else 3
    try:
        result = inspect_packet(args.packet, int(args.max_total_mb * 1024 * 1024), int(args.max_file_mb * 1024 * 1024))
    except ValueError as exc:
        parser.error(str(exc))
    if args.summary_only:
        codes = sorted({row["code"] for row in result["findings"]})
        text = f"{result['packet_name']}: {result['status']} apparent={result['apparent_bytes']} allocated={result['allocated_bytes']} findings={','.join(codes) or 'NONE'}\n"
    else:
        text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    else:
        emit(text, end="")
    return 0 if result["status"] == "PASS" else 3


if __name__ == "__main__":
    raise SystemExit(main())
