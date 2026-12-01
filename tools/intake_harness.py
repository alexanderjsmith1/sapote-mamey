#!/usr/bin/env python3
"""intake_harness.py — multi-strain intake for Sapote-Mamey with performance metrics.

Drives a batch of genome zips through the engine + the class-aware Diagnostic Rescue layer, captures
per-strain wall-time and peak RSS, and appends to a persistent cross-batch registry. Built to grow a
diagnostic-rescue validation set across many small batches.

INPUT TYPES (auto-detected per zip):
  - antiSMASH 8 output (region*.gbk present)  -> staged, run, rescued, metered
  - raw assembly (.fna/.fasta only)           -> recorded NEEDS_ANTISMASH, not run (needs antiSMASH first)

USAGE:
  python tools/intake_harness.py --inputs <dir|zip...> --outdir runs/ \
      --registry out/intake_registry.csv --metrics out/intake_metrics.csv \
      --batch-report out/intake_batchN_report.md [--source "..."] [--mode gold] [--bench]

New batches default to PRIVATE and source metadata "not verified". Reviewed public
inputs require explicit --release PUBLIC and a source description. A release tag
is metadata, not an export/redaction guarantee.

Resume policy: successful completion is skipped only with a matching
intake_completion_receipt.json binding source path/bytes, engine code/options and
package path/bytes. Legacy or mismatched success is RUN_FAILED without replacement;
use a fresh outdir/registry for a reviewed migration. NEEDS_ANTISMASH is retryable
and never a successful-completion receipt. Existing unbound packages are held;
failed attempts without a package remain retryable. Receipts provide integrity binding, not authenticity.

Peak memory uses psutil (sampled subprocess RSS incl. children); falls back to resource.ru_maxrss
(RUSAGE_CHILDREN, converted per platform: bytes on macOS, KiB elsewhere) if absent.
"""
import os as _os, sys as _sys  # v9.7.407: resolve the tools-local emitter from any cwd
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from _console import emit  # noqa: E402
import argparse
import csv
try:  # v9.7.410 CSV formula-cell guard (CLAUDE_v9.7.410_tools_csv_writer_coverage)
    from mamey.csv_safety import SafeDictWriter as _SafeDictWriter, SafeWriter as _SafeWriter
except ImportError:  # bare-script run: bundle root is one level up
    import os as _cs_os, sys as _cs_sys
    _cs_sys.path.insert(0, _cs_os.path.dirname(_cs_os.path.dirname(_cs_os.path.abspath(__file__))))
    from mamey.csv_safety import SafeDictWriter as _SafeDictWriter, SafeWriter as _SafeWriter
import glob
import hashlib
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import time
import tempfile
import math
import warnings


def _read_json(_path, *, encoding="utf-8"):
    """P3b: context-managed JSON read; closes the handle a bare open() leaked."""
    import json as _json
    with open(_path, encoding=encoding) as _fh:
        return _json.load(_fh)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
# P1-4 (v9.7.382): bind THIS harness's own repo root BEFORE any `mamey` import so a hostile
# PYTHONPATH or a different mamey tree on sys.path cannot version-shadow the engine (the exact
# failure mamey_run.py exists to prevent). tools/ first (for _wbio), then the repo root FIRST.
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)
from _wbio import atomic_open

# Hard refusal is a core release-policy guard, independent of figure presentation
# and optional plotting dependencies. Explicit reviewed PUBLIC remains possible.
from mamey.dedup_and_guard import _trips_private_guard as _is_private
import zipfile
from mamey.diagnostic_rescue import CORE_TRIGGERS  # noqa: E402
from mamey.cohort_resolver import is_placeholder_taxonomy  # noqa: E402
from mamey import __version__ as _BUNDLE_ENGINE_VERSION  # noqa: E402

try:
    import psutil
    _HAVE_PSUTIL = True
except Exception:
    import resource
    _HAVE_PSUTIL = False

_SUFFIX = re.compile(r"(_loose|_copy)?(_GC[AF]_[0-9.]+)?(_ASM[0-9A-Za-z]+)?(_genomic)?(_1)?$")
_UNSAFE_ID = re.compile(r"[^A-Za-z0-9._-]+")
BENCH_FIXTURE = os.path.join(ROOT, "examples", "test_data", "smoke_antismash_small.zip")


def clean_name(fname: str) -> str:
    base = re.sub(r"\.zip$", "", os.path.basename(fname))
    base = _SUFFIX.sub("", base)
    base = re.sub(r"_+", "_", base).strip("_")
    return base[:60]


def assembly_tag(fname: str) -> str | None:
    """Pull a stable assembly discriminator (GCA/GCF/ASM accession) from the original filename."""
    m = re.search(r"(GC[AF]_\d+(?:\.\d+)?|ASM\d+[A-Za-z0-9]*)", os.path.basename(fname))
    return m.group(1) if m else None


def _safe_id(name: str) -> str:
    """Normalize a derived label to the engine's safe strain-ID grammar."""
    value = _UNSAFE_ID.sub("_", str(name)).strip("._-")
    if not value or not value[0].isalnum():
        value = "S_" + value
    return value[:60]


def assign_unique_names(zips):
    """clean_name strips assembly boilerplate, so multiple assemblies of one species collapse to the same
    base (e.g. four Melissospora_conviva_ASM#### -> 'Mconviva'), which would overwrite packages and collide
    registry keys. Disambiguate any colliding base with its assembly tag so distinct genomes stay distinct."""
    from collections import Counter
    bases = {zp: clean_name(zp) for zp in zips}
    counts = Counter(bases.values())
    proposed = {}
    for i, (zp, b) in enumerate(bases.items()):
        if counts[b] > 1:
            tag = assembly_tag(zp) or f"v{i+1}"
            proposed[zp] = _safe_id(f"{b}_{tag}")
        else:
            proposed[zp] = _safe_id(b)
    # Sanitization can merge distinct labels. Resolve that collision here, before
    # any output directory or registry key is created.
    out, used = {}, set()
    for zp, base in proposed.items():
        candidate, n = base, 2
        while candidate in used:
            suffix = f"_{n}"
            candidate = base[:60-len(suffix)] + suffix
            n += 1
        used.add(candidate)
        out[zp] = candidate
    return out


def ru_maxrss_to_mb(value, platform=None):
    """Convert ``ru_maxrss`` to decimal MB (1e6 bytes), the unit the psutil path reports.

    macOS reports ``ru_maxrss`` in bytes; Linux and the other platforms report KiB.
    """
    platform = sys.platform if platform is None else platform
    as_bytes = float(value) if platform == "darwin" else float(value) * 1024.0
    return as_bytes / 1e6


PEAK_METHOD_NOTE = {
    True: ("psutil: RSS of the engine child and its descendants, sampled while it runs. "
           "Sampling can miss a short peak. An unavailable sample leaves peak memory unrecorded; "
           "it is not a measured zero."),
    False: ("ru_maxrss (psutil not installed): the largest resident size of any finished child "
            "of this harness so far, not of this input alone. A later input can repeat an "
            "earlier, larger value."),
}


def run_monitored(cmd, timeout=None, **kw):
    """Return (returncode, wall_s, peak_mb, combined_output).

    Child output goes directly to an owned temporary file while RSS is sampled;
    a verbose child cannot fill a pipe whose reader is waiting for termination.
    Optional timeout/interrupt cleanup owns the immediate child only. Descendant
    cancellation and persistent per-input log receipts require separate policy.
    """
    if timeout is not None and (not math.isfinite(timeout) or timeout <= 0):
        raise ValueError("timeout must be finite and positive")
    t0 = time.perf_counter()
    deadline = None if timeout is None else t0 + timeout
    peak = None
    monitor_problem = None
    with tempfile.TemporaryFile(mode="w+b") as output:
        p = subprocess.Popen(cmd, stdout=output, stderr=subprocess.STDOUT, text=True, **kw)
        try:
            if _HAVE_PSUTIL:
                try:
                    pp = psutil.Process(p.pid)
                    while p.poll() is None:
                        if deadline is not None and time.perf_counter() >= deadline:
                            raise subprocess.TimeoutExpired(cmd, timeout)
                        try:
                            rss = pp.memory_info().rss
                            for child in pp.children(recursive=True):
                                try:
                                    rss += child.memory_info().rss
                                except psutil.Error as exc:
                                    if isinstance(exc, getattr(psutil, 'NoSuchProcess', ())):
                                        continue  # the child exited between enumeration and sampling
                                    raise
                            peak = rss if peak is None else max(peak, rss)
                        except (psutil.Error, PermissionError) as exc:
                            if not isinstance(exc, getattr(psutil, 'NoSuchProcess', ())):
                                peak = None
                                monitor_problem = type(exc).__name__
                            break
                        time.sleep(0.03)
                except (psutil.Error, PermissionError) as exc:
                    peak = None
                    monitor_problem = type(exc).__name__
            if monitor_problem:
                import sys as _monitor_sys
                _monitor_sys.stderr.write(f'[intake] memory sampling unavailable ({monitor_problem}); '
                                          'peak not recorded; waiting for the engine exit status\n')
            remaining = None if deadline is None else max(0, deadline-time.perf_counter())
            p.wait(timeout=remaining)
        except BaseException as exc:
            if p.poll() is None:
                try:
                    p.terminate()
                except ProcessLookupError:
                    exc.output_monitor_cleanup_races = getattr(exc, "output_monitor_cleanup_races", []) + ["child exited before terminate"]
                    exc.add_note("Output monitor cleanup: child exited before terminate (expected process race)")
                try:
                    p.wait(timeout=1)
                except BaseException:
                    # A second interrupt must also force cleanup before re-raising.
                    if p.poll() is None:
                        try:
                            p.kill()
                        except ProcessLookupError:
                            exc.output_monitor_cleanup_races = getattr(exc, "output_monitor_cleanup_races", []) + ["child exited before kill"]
                            exc.add_note("Output monitor cleanup: child exited before kill (expected process race)")
                    p.wait()
            output.seek(0)
            # Preserve diagnostics on timeout/interrupt without marking success.
            exc.output = output.read().decode(p.encoding, errors="replace").replace("\r\n", "\n").replace("\r", "\n")
            raise
        output.seek(0)
        out = output.read().decode(p.encoding, errors=p.errors or "strict").replace("\r\n", "\n").replace("\r", "\n")
    if _HAVE_PSUTIL:
        peak_mb = None if peak is None else peak / 1e6
    else:
        # Self-contained (tests load this function alone): macOS reports ru_maxrss
        # in bytes, Linux and the others in KiB. Same rule as ru_maxrss_to_mb().
        import resource
        import sys as _platform_sys
        _maxrss = float(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)
        peak_mb = (_maxrss if _platform_sys.platform == "darwin" else _maxrss * 1024.0) / 1e6
    return p.returncode, round(time.perf_counter()-t0, 3), None if peak_mb is None else round(peak_mb, 1), out


def _run_monitored_input(cmd, *, env, timeout=None):
    """Optional staged-input engine-child limit; the benchmark is separate.

    run_monitored owns only its immediate child. A timeout is RUN_FAILED, never
    completion; descendant cancellation and persistent full logs are not promised.
    """
    if timeout is None:
        return run_monitored(cmd, env=env)
    started = time.perf_counter()
    try:
        return run_monitored(cmd, timeout=timeout, env=env)
    except subprocess.TimeoutExpired as exc:
        output = exc.output or ""
        if isinstance(output, bytes):
            output = output.decode("utf-8", errors="replace")
        message = (f"INPUT_TIMEOUT: engine child exceeded {timeout:g}s; "
                   "descendant cancellation is not guaranteed")
        sys.stderr.write(message + "\n")
        # The monitor cannot certify peak memory after an interrupted attempt.
        return -1, round(time.perf_counter() - started, 3), "", str(output) + "\n" + message


def _run_failed_reason(log, max_len=160):
    """Best-effort one-line reason for a RUN_FAILED batch row, for the operator's stdout only.

    v9.7.440: RUN_FAILED previously printed only `rc=N` -- the engine's own ERROR line (captured
    in `log` via run_monitored's merged stdout+stderr) was one line away the whole time and never
    surfaced. Does not touch the checkpoint CSV schema (_MET_HDR) or any other row shape; this is
    purely an additional stdout string. Empty string (no suffix printed) if nothing useful is found,
    so a batch with an unrecognized failure shape still prints the same bare "RUN_FAILED (rc=N)" it
    always has -- this only ever ADDS information, never removes or replaces the rc.
    """
    if not log:
        return ""
    for line in reversed(log.splitlines()):
        line = line.strip()
        if line.startswith("ERROR"):
            return " -- " + (line[:max_len] + "..." if len(line) > max_len else line)
    # mamey_run.py refuses before the engine starts, with a multi-line message whose first line
    # names the refusal (`STALE_BYTECODE_REFUSED: ...`) and whose last line is its remediation or
    # "Nothing has been deleted for you." The tail fallback below would report that closing line as
    # the reason, so every input in a refused batch read "-- Nothing has been deleted for you."
    for line in log.splitlines():
        line = line.strip()
        head = line.split(":", 1)[0]
        if head.endswith("_REFUSED") and head.replace("_", "").isalpha() and head.isupper():
            return " -- " + (line[:max_len] + "..." if len(line) > max_len else line)
    tail = [ln.strip() for ln in log.splitlines() if ln.strip()]
    if not tail:
        return ""
    last = tail[-1]
    return " -- " + (last[:max_len] + "..." if len(last) > max_len else last)


def _safe_extract_zip(z, dest):
    """Back-compat shim; canonical guard lives in mamey.ziputil (v9.7.367).

    398: this file already imports unconditionally from `mamey` (no try/except fallback,
    unlike tools/sapote_md_preflight.py's degraded-environment pattern), so there was no reason
    for it to carry its own independent zip-slip guard — the same asymmetric-duplicate shape this
    round's audit has repeatedly found and consolidated elsewhere. mamey/raw_antismash_triage.py
    already delegates to the canonical guard the same way; this file previously did not.
    `mamey.ziputil.safe_extract_all` uses `Path.resolve()` (filesystem-aware, follows symlinks in
    the destination path) rather than this file's prior `os.path.abspath()` (purely lexical) —
    both correctly reject the same `../`-traversal and absolute-path zip-member shapes tested
    below; the canonical version is the one path forward, not two to keep in sync.
    """
    from mamey.ziputil import safe_extract_all
    safe_extract_all(z, dest)


def _file_binding(path):
    resolved = os.path.realpath(path)
    digest = hashlib.sha256()
    with open(resolved, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return {"path": resolved, "sha256": digest.hexdigest()}


def _walk_error(error):
    """An incomplete inventory cannot certify source or output integrity."""
    raise error


def _tree_binding(path):
    """Bind every package file; symlinks are an explicit unbound-output hold."""
    if os.path.islink(path) or not os.path.isdir(path):
        raise ValueError(f"missing or symlinked output directory: {path}")
    files = []
    for base, dirs, names in os.walk(path, onerror=_walk_error):
        for name in dirs + names:
            if os.path.islink(os.path.join(base, name)):
                raise ValueError(f"symlinked output cannot be bound: {os.path.join(base, name)}")
        for name in sorted(names):
            fp = os.path.join(base, name)
            files.append({"file": os.path.relpath(fp, path), "sha256": _file_binding(fp)["sha256"]})
    return {"path": os.path.realpath(path), "files": sorted(files, key=lambda item: item["file"])}


def _engine_binding():
    """Bundle-local engine files/resources and launcher/harness code, excluding bytecode."""
    files = []
    for base, dirs, names in os.walk(os.path.join(ROOT, "mamey"), onerror=_walk_error):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        if any(os.path.islink(os.path.join(base, d)) for d in dirs):
            raise ValueError("symlinked engine directory cannot be bound")
        for name in sorted(names):
            if name.endswith((".pyc", ".pyo")):
                continue
            fp = os.path.join(base, name)
            files.append((os.path.relpath(fp, ROOT), _file_binding(fp)["sha256"]))
    for fp in (os.path.join(ROOT, "mamey_run.py"), __file__,
               os.path.join(HERE, "_wbio.py"), os.path.join(HERE, "_console.py")):
        files.append((os.path.relpath(fp, ROOT), _file_binding(fp)["sha256"]))
    digest = hashlib.sha256(json.dumps(sorted(files), separators=(",", ":")).encode()).hexdigest()
    return {"root": os.path.realpath(ROOT), "version": _BUNDLE_ENGINE_VERSION,
            "code_sha256": digest, "python": os.path.realpath(sys.executable), "python_version": sys.version}


def _run_binding(zp, name, args, engine):
    options = {"mode": args.mode, "source": args.source, "release": args.release,
               "taxonomy_map": _file_binding(args.taxonomy_map) if args.taxonomy_map else None,
               "brief": "none", "json_evidence": "bounded"}
    if getattr(args, "per_input_timeout", None) is not None:
        options["per_input_timeout_seconds"] = args.per_input_timeout
    return {"input": _file_binding(zp), "strain": name, "engine": engine,
            "options": options, "outdir": os.path.realpath(args.outdir)}


def _completion_path(outdir, name):
    return os.path.join(outdir, name, "intake_completion_receipt.json")


def _resume_verified(path, binding, package):
    try:
        receipt = _read_json(path)
        return (isinstance(receipt, dict) and receipt.get("schema") == 1
                and receipt.get("status") == "OK" and receipt.get("run") == binding
                and receipt.get("output") == _tree_binding(package))
    except (OSError, ValueError, TypeError):
        return False


class AmbiguousRegionDirectories(ValueError):
    """More than one region parent needs an explicit upstream selection."""


def detect_and_stage(zip_path, stage_root, name):
    """Return (kind, input_zip_or_none, clusterblast_dir_or_none, organism)."""
    # Each attempt gets its own fresh folder. An earlier attempt's stage, or anything
    # else under stage_root, is never removed or overwritten; it stays for inspection.
    import tempfile
    os.makedirs(stage_root, exist_ok=True)
    attempt = tempfile.mkdtemp(prefix=name + ".attempt-", dir=stage_root)
    d = os.path.join(attempt, "extract")
    os.mkdir(d)
    with zipfile.ZipFile(zip_path) as z:
        _safe_extract_zip(z, d)
    shutil.rmtree(os.path.join(d, "__MACOSX"), ignore_errors=True)
    region_gbks = sorted(glob.glob(os.path.join(d, "**", "*region*.gbk"), recursive=True))
    if not region_gbks:
        return "NEEDS_ANTISMASH", None, None, None
    parents = sorted({os.path.dirname(fp) for fp in region_gbks})
    if len(parents) != 1:
        raise AmbiguousRegionDirectories("AMBIGUOUS_REGION_DIRECTORIES: "
                                         + ", ".join(os.path.relpath(fp, d) for fp in parents))
    gdir = parents[0]
    organism = None
    try:
        with open(region_gbks[0], encoding="utf-8", errors="replace") as organism_fh:
            for line in organism_fh:
                if "ORGANISM" in line:
                    organism = line.split("ORGANISM", 1)[1].strip()
                    break
    except OSError as exc:
        warnings.warn(
            f"intake_harness: could not read ORGANISM from staged region file; "
            f"preserving unknown taxonomy ({exc})",
            RuntimeWarning,
        )
    if organism and is_placeholder_taxonomy(organism):
        organism = None
    input_zip = os.path.join(attempt, name + ".input.zip")
    with zipfile.ZipFile(input_zip, "x", zipfile.ZIP_DEFLATED) as z:
        for root, _, files in os.walk(gdir):
            for fn in files:
                if "__MACOSX" in root or fn.startswith("._"):
                    continue
                fp = os.path.join(root, fn)
                z.write(fp, os.path.relpath(fp, gdir))
    cb = os.path.join(gdir, "clusterblast")
    if not os.path.isdir(cb):
        hits = glob.glob(os.path.join(gdir, "**", "*_c1.txt"), recursive=True)
        cb = os.path.dirname(hits[0]) if hits else None
    return "ANTISMASH", input_zip, cb, organism


def parse_run_summary(log):
    def grab(key, cast):
        m = re.search(rf'"{key}":\s*"?([0-9A-Za-z_.]+)"?', log)
        return cast(m.group(1)) if m else None
    return {
        "raw_bgcs": grab("raw_bgcs", int),
        "corrected_bgcs": grab("corrected_bgcs", float),
        "assembly_tier": grab("assembly_tier", str),
    }


def rescue_summary(pkg, strain):
    p = os.path.join(pkg, f"{strain}_4B_Diagnostic_Rescue_Leads.json")
    if not os.path.exists(p):
        return {"rescue_leads": 0, "rescue_HIGH": 0, "rescue_MODERATE": 0, "IDC_split_HIGH": 0}
    leads = _read_json(p)["leads"]
    hi = [l for l in leads if l["rescue_tier"] == "DIAGNOSTIC_RESCUE_HIGH_CONFIDENCE"]
    return {
        "rescue_leads": len(leads),
        "rescue_HIGH": len(hi),
        "rescue_MODERATE": sum(1 for l in leads if l["rescue_tier"] == "DIAGNOSTIC_RESCUE_MODERATE"),
        "IDC_split_HIGH": sum(1 for l in hi if "T43-IDC" in (l.get("core_triggers") or "")),
    }


# RG-GMCI reference-guided completion records its tier in the package. Anything but FULL means the completion did
# not run: the pairs are still scored, but the completion columns are empty. The tier is in a column nobody reads
# during a batch, so the run summary names it and the fix.
_COMPLETION_FIX = {
    "NO_MIBIG_PROTEINS": "no MIBiG protein database: set RGGMCI_MIBIG_DB to the database folder that holds "
                         "mibig_proteins.faa (the folder, not the .dmnd file)",
    "NO_ALIGNER": "no aligner: put DIAMOND on PATH or set RGGMCI_DIAMOND (BLAST+ blastp and makeblastdb on PATH also work)",
    "NO_WHOLE_GENOME_GENBANK": "the input holds region files only, so the genome cannot be searched outside its regions: "
                               "use the full antiSMASH result",
    "OFF": "completion was switched off for this run",
}


def completion_tier(pkg, strain):
    """The RG-GMCI reference-guided completion tier recorded in the package, or None when there is none to read."""
    p = os.path.join(pkg, f"{strain}_4A_RGGMCI_canonical.json")
    if not os.path.exists(p):
        return None
    try:
        tier = (_read_json(p).get("reference_completion") or {}).get("completion_tier")
    except (OSError, ValueError, AttributeError):
        return None
    return tier if isinstance(tier, str) and tier else None


def cores_present(pkg):
    man = _read_json(os.path.join(pkg, "manifest.json"))
    cctt = man.get("source_scans", {}).get("cctt", {}).get("per_bgc", {})
    found = {t for hits in cctt.values() for t in CORE_TRIGGERS if any(t in str(h) for h in (hits or []))}
    return ";".join(sorted(t.split("-")[1].split("_")[0] for t in found))


def append_rows(path, rows, header_order=None):
    if not rows:
        return
    existing = []
    if os.path.exists(path):
        existing = list(csv.DictReader(open(path)))
    all_rows = existing + rows
    # v9.7.116: deterministic column order. `list({set comprehension})` gave non-deterministic order
    # (set iteration), so two runs could rewrite the checkpoint CSV with different column orders —
    # the silent column-misalignment failure mode. sorted() pins it.
    cols = header_order or sorted({k for r in all_rows for k in r})
    # v9.7.116: atomic read-rewrite. This is a checkpoint CSV (read existing, append, rewrite the
    # whole file); a killed write would lose the ENTIRE accumulated checkpoint, not just new rows.
    with atomic_open(path, newline="") as f:
        w = _SafeDictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(all_rows)


def load_taxonomy_map(path):
    """Load and validate a --taxonomy-map JSON file. Returns {} for path=None.

    Fails closed (SystemExit) on anything other than a flat JSON object of
    string -> string pairs, so a malformed map can't silently pass through
    and produce confusing per-strain taxonomy at run time.
    """
    if not path:
        return {}
    with open(path) as fh:
        taxonomy_map = json.load(fh)
    if not isinstance(taxonomy_map, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in taxonomy_map.items()):
        raise SystemExit(f"--taxonomy-map must be a JSON object of {{strain: taxonomy}} "
                          f"string pairs; got {path}")
    # A value that is empty or a bare rank placeholder ("sp.", "spp.", ".") passes the shape
    # check above but is exactly what the engine's is_placeholder_taxonomy guard rejects at run
    # time -- and because "sp." is truthy it also slips past the `org or "not verified"` fallback.
    # Fail closed here, naming the offending entries, instead of a downstream unexplained rc=1.
    # Delegate the placeholder decision to the engine (one source of truth); "not verified" is
    # accepted as the engine's own explicit-uncertainty token.
    from mamey.cohort_resolver import is_placeholder_taxonomy
    bad = {k: v for k, v in taxonomy_map.items() if not v.strip() or is_placeholder_taxonomy(v)}
    if bad:
        raise SystemExit(f"--taxonomy-map values must be real taxonomy or the explicit token "
                         f"'not verified'; these are empty or bare placeholders the engine "
                         f"rejects (TAXONOMY_PLACEHOLDER): {bad}. Map: {path}")
    return taxonomy_map


def _emit_shared_1(name, exc) -> None:
    """Same line emitted at 2 call sites in this file; one emission site."""
    emit(f'  - {name:40} RUN_FAILED ({exc})')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inputs", nargs="+", required=True, help="dir of zips and/or individual zips")
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--per-input-timeout", type=float, default=None, metavar="SECONDS",
                    help="Optional finite positive engine-child wall limit for staged intake; "
                         "default has no limit. Does not cap the benchmark or guarantee descendant "
                         "cancellation; unavailable with captured-policy intake.")
    ap.add_argument("--registry", required=True)
    ap.add_argument("--metrics", required=True)
    ap.add_argument("--batch-report", default=None)
    ap.add_argument("--batch-label", default="batch")
    ap.add_argument("--source", default="not verified")
    ap.add_argument("--taxonomy-map", default=None,
                     help="Optional path to a JSON file of {strain_name: taxonomy_string} "
                          "overrides. When a strain name (as assigned by assign_unique_names) "
                          "matches a key, that taxonomy is used for both --taxonomy and the "
                          "registry 'organism' column instead of the GBK-derived value (which "
                          "for many draft/SPAdes assemblies is a placeholder like '.' or empty, "
                          "since the assembly's own GBK ORGANISM line was never populated). "
                          "Genus/host known only from institutional record — not the GBK — is "
                          "exactly the case this is for. Unmapped strains fall back to the prior "
                          "auto-derived behavior unchanged.")
    ap.add_argument("--release", default="PRIVATE", choices=["PUBLIC", "PRIVATE"],
                    help="release tag (default PRIVATE); use PUBLIC only for reviewed public inputs")
    ap.add_argument("--mode", default="gold",
                    choices=["standard", "gold"],
                    help="Engine mode passed through to mamey run. gold is the default/only analysis "
                         "mode; 'standard' is a deprecated alias (v9.7.92+). smoke was removed at v9.7.161.")
    ap.add_argument("--bench", action="store_true", dest="bench",
                    help="run the bundled fixture in gold mode for a machine-normalization datapoint")
    ap.add_argument("--resume", action="store_true",
                    help="skip only receipt-bound unchanged successful completions; retry NEEDS_ANTISMASH; "
                         "changed release/source/code holds existing packages without relabelling")
    ap.add_argument("--capture-policy", help="Opt-in direct-archive captured batch policy JSON")
    ap.add_argument("--capture-batch-policy", choices=["all-or-nothing"])
    ap.add_argument("--capture-threads", type=int)
    ap.add_argument("--capture-master", help="Optional cumulative master committed with the captured batch")
    a = ap.parse_args()
    if a.per_input_timeout is not None:
        if not math.isfinite(a.per_input_timeout) or a.per_input_timeout <= 0:
            ap.error("--per-input-timeout must be finite and positive")
        if a.capture_policy:
            ap.error("--per-input-timeout applies to staged intake; captured-policy intake "
                     "requires its separately captured execution policy")
    captured_error = None
    if a.capture_policy:
        from mamey.captured_harness import run as captured_intake
        from mamey.intake_session import CapturedIntakeHold
        import marshal
        try:
            engine = _engine_binding()
            engine["executed_harness_code_sha256"] = hashlib.sha256(marshal.dumps(__loader__.get_code(__loader__.name))).hexdigest()
            return captured_intake(a, engine=engine, taxonomy_map=load_taxonomy_map(a.taxonomy_map),
                taxonomy_binding=_file_binding(a.taxonomy_map) if a.taxonomy_map else None)
        except (OSError, ValueError) as exc:
            captured_error = "CAPTURED_HARNESS_HOLD: " + str(exc)
    elif a.capture_batch_policy or a.capture_threads or a.capture_master:
        captured_error = "CAPTURED_HARNESS_POLICY_REQUIRED"
    if captured_error is not None:
        emit(captured_error)
        return 2

    input_paths = []
    for item in a.inputs:
        if os.path.isdir(item):
            input_paths.extend(path for path in sorted(glob.glob(os.path.join(item, "*.zip")))
                               if os.path.isfile(path))
        elif item.endswith(".zip"):
            input_paths.append(item)

    paths_by_source = {}
    for path in input_paths:
        paths_by_source.setdefault(os.path.realpath(path), path)
    zips = list(paths_by_source.values())

    if not zips:
        ap.error("NO_BATCH_ZIPS: --inputs matched no ZIP files; choose a ZIP or a folder containing ZIPs")

    os.makedirs(a.outdir, exist_ok=True)
    stage_root = os.path.join(a.outdir, "_stage")
    os.makedirs(stage_root, exist_ok=True)
    # v9.7.441: launch the engine through the bundle-pinned mamey_run.py (below), never `-m mamey`,
    # because `-m` puts the child's cwd on sys.path AHEAD of PYTHONPATH -- a stray workspace-root
    # mamey/ then version-shadows the bundle (it sealed 35 packages as engine 1.9.154). Suppress new
    # bytecode writes; mamey_run.py separately checks for a stale engine-version import.
    env = dict(os.environ, PYTHONPATH=ROOT, PYTHONDONTWRITEBYTECODE="1")

    taxonomy_map = load_taxonomy_map(a.taxonomy_map)

    smoke = None
    if getattr(a, 'bench', False) and os.path.exists(BENCH_FIXTURE):
        rc, wall, mem, _ = run_monitored(
            [sys.executable, os.path.join(ROOT, "mamey_run.py"), "run", "--input-zip", BENCH_FIXTURE, "--strain", "MX_BENCH", "--release", "PRIVATE",
             "--taxonomy", "Streptomyces sp.", "--source", "bench", "--mode", "gold",
             "--brief", "none", "--outdir", os.path.join(a.outdir, "_bench")], env=env)
        smoke = {"wall_s": wall, "peak_mb": mem, "rc": rc}

    _REG_HDR = ["strain", "organism", "release", "assembly_tier", "raw_bgcs", "diagnostic_cores_present",
                "rescue_leads", "rescue_HIGH", "rescue_MODERATE", "IDC_split_HIGH"]
    _MET_HDR = ["strain", "batch", "status", "engine_wall_s", "engine_peak_mb", "rescue_wall_s", "n_regions"]

    prior = {}
    if os.path.exists(a.registry):
        with open(a.registry, newline="") as stream:
            for row in csv.DictReader(stream):
                prior.setdefault(row["strain"], []).append(row)
    engine_binding = _engine_binding()

    def _checkpoint(reg_row, met_row):
        # append immediately so a timeout never loses completed strains
        append_rows(a.registry, [reg_row], _REG_HDR)
        append_rows(a.metrics, [met_row], _MET_HDR)

    reg_rows, met_rows = [], []
    incomplete = []  # (strain, tier) when reference-guided completion did not run
    emit(f"[intake] {len(zips)} input(s) | mem-monitor={'psutil' if _HAVE_PSUTIL else 'ru_maxrss'}"
          f"{' | resume' if a.resume else ''}")
    name_for = assign_unique_names(zips)
    for zp in zips:
        name = name_for[zp]
        if a.release == "PUBLIC" and _is_private(name):
            raise SystemExit(f"Refusing PUBLIC intake for private-looking strain {name}; rerun with --release PRIVATE")
        pkg = os.path.join(a.outdir, name, "package")
        receipt_path = _completion_path(a.outdir, name)
        try:
            binding = _run_binding(zp, name, a, engine_binding)
            prior_success = any(row.get("assembly_tier") != "NEEDS_ANTISMASH"
                                for row in prior.get(name, []))
            completed_or_unbound = (prior_success or os.path.lexists(receipt_path)
                                   or os.path.lexists(pkg))
            if completed_or_unbound:
                if a.resume and _resume_verified(receipt_path, binding, pkg):
                    emit(f"  - {name:40} SKIP (verified completion receipt)")
                    continue
                raise ValueError("RESUME_BINDING_HOLD: existing success/package is unbound, "
                                 "changed, or requires --resume; use a fresh reviewed outdir/registry")
            kind, izip, cb, org = detect_and_stage(zp, stage_root, name)
        except (OSError, ValueError, zipfile.BadZipFile) as exc:
            _emit_shared_1(name, exc)
            met_rows.append({"strain": name, "batch": a.batch_label, "status": "RUN_FAILED",
                             "engine_wall_s": "", "engine_peak_mb": "", "rescue_wall_s": "", "n_regions": ""})
            append_rows(a.metrics, [met_rows[-1]], _MET_HDR)
            continue
        if name in taxonomy_map:
            org = taxonomy_map[name]
        if kind == "NEEDS_ANTISMASH":
            emit(f"  - {name:40} NEEDS_ANTISMASH (raw assembly; run antiSMASH 8 first)")
            reg_rows.append({"strain": name, "organism": org or "?", "release": a.release,
                             "assembly_tier": "NEEDS_ANTISMASH", "raw_bgcs": "", "diagnostic_cores_present": "",
                             "rescue_leads": "", "rescue_HIGH": "", "rescue_MODERATE": "", "IDC_split_HIGH": ""})
            met_rows.append({"strain": name, "batch": a.batch_label, "status": "NEEDS_ANTISMASH",
                             "engine_wall_s": "", "engine_peak_mb": "", "rescue_wall_s": "", "n_regions": ""})
            _checkpoint(reg_rows[-1], met_rows[-1])
            continue

        rc, wall, mem, log = _run_monitored_input(
            [sys.executable, os.path.join(ROOT, "mamey_run.py"), "run", "--input-zip", izip, "--strain", name,
             "--taxonomy", org or "not verified", "--source", a.source, "--mode", a.mode,
             # v9.7.431: --release was PARSED and used for the private-name guard and the registry
             # TSV row, but never FORWARDED here -- so the engine fell back to its own strain-ID
             # derivation (dedup_and_guard.derive_release) and the package could disagree with the
             # registry row written from the same variable. Unrecognized-shape reference strains
             # derive PRIVATE, so an operator's explicit --release PUBLIC was silently dropped.
             # The engine still refuses an unsafe PUBLIC override (resolve_release's private guard
             # is not operator-bypassable), so forwarding cannot widen exposure.
             "--release", a.release,
             "--json-evidence", "bounded", "--brief", "none", "--outdir", a.outdir],
            env=env, timeout=a.per_input_timeout)
        pkg = os.path.join(a.outdir, name, "package")
        if rc != 0 or not os.path.isdir(pkg):
            emit(f"  - {name:40} RUN_FAILED (rc={rc}){_run_failed_reason(log)}")
            met_rows.append({"strain": name, "batch": a.batch_label, "status": "RUN_FAILED",
                             "engine_wall_s": wall, "engine_peak_mb": mem, "rescue_wall_s": "", "n_regions": ""})
            append_rows(a.metrics, [met_rows[-1]], _MET_HDR)
            continue

        # v9.7.441: the child was launched with the bundle root on PYTHONPATH, but `-m mamey`
        # still puts the child's OWN cwd ahead of PYTHONPATH on sys.path -- a stray mamey/ there
        # silently seals this package under a different engine (observed: 35 packages sealed at
        # 1.9.154 against a 1.9.169 bundle, with rc=0 and no warning). Read the version the child
        # actually used back out of its own sealed manifest and refuse on any mismatch, rather
        # than trusting rc==0 to mean "used this bundle's engine". (.441)
        try:
            _package_manifest = _read_json(os.path.join(pkg, "manifest_short.json"))
            _sealed_version = _package_manifest.get("mamey_version") if isinstance(_package_manifest, dict) else None
        except (OSError, ValueError) as _mv_exc:
            _sealed_version = None
            emit(f"  - {name:40} WARN: could not read manifest_short.json to verify engine "
                 f"version ({type(_mv_exc).__name__})")
        if not isinstance(_sealed_version, str) or not _sealed_version.strip() or _sealed_version != _BUNDLE_ENGINE_VERSION:
            _version_failure = ("ENGINE_VERSION_UNVERIFIED" if not isinstance(_sealed_version, str)
                                or not _sealed_version.strip() else "ENGINE_MISMATCH")
            emit(f"  - {name:40} RUN_FAILED ({_version_failure}: package engine evidence "
                 f"is {_sealed_version!r}; this bundle requires {_BUNDLE_ENGINE_VERSION!r})")
            met_rows.append({"strain": name, "batch": a.batch_label, "status": "RUN_FAILED",
                             "engine_wall_s": wall, "engine_peak_mb": mem, "rescue_wall_s": "", "n_regions": ""})
            append_rows(a.metrics, [met_rows[-1]], _MET_HDR)
            continue

        # The engine now emits the 4B Diagnostic Rescue files itself (concordance-gated) during the run,
        # so no separate rescue subprocess is needed — read its summary straight from the package.
        rwall = ""
        summ = parse_run_summary(log)
        resc = rescue_summary(pkg, name)
        reg_rows.append({"strain": name, "organism": org or "?", "release": a.release,
                         "assembly_tier": summ["assembly_tier"], "raw_bgcs": summ["raw_bgcs"],
                         "diagnostic_cores_present": cores_present(pkg), **resc})
        met_rows.append({"strain": name, "batch": a.batch_label, "status": "OK",
                         "engine_wall_s": wall, "engine_peak_mb": mem, "rescue_wall_s": rwall,
                         "n_regions": summ["raw_bgcs"]})
        try:
            completion = {"schema": 1, "status": "OK", "run": binding, "output": _tree_binding(pkg)}
            # Catch inputs/options/code changed during the run before banking success.
            if _run_binding(zp, name, a, _engine_binding()) != binding:
                raise ValueError("COMPLETION_BINDING_CHANGED: source/options/engine changed during run")
        except (OSError, ValueError) as exc:
            _emit_shared_1(name, exc)
            reg_rows.pop()
            met_rows[-1]["status"] = "RUN_FAILED"
            append_rows(a.metrics, [met_rows[-1]], _MET_HDR)
            continue
        _checkpoint(reg_rows[-1], met_rows[-1])
        try:
            with atomic_open(receipt_path, "w") as stream:
                json.dump(completion, stream, indent=2, sort_keys=True)
                stream.write("\n")
        except (OSError, ValueError) as exc:
            emit(f"  - {name:40} RUN_FAILED (COMPLETION_RECEIPT_HOLD: {exc})")
            met_rows[-1]["status"] = "RUN_FAILED"
            append_rows(a.metrics, [met_rows[-1]], _MET_HDR)
            continue
        # One emission site: the completion line, when there is one, prints under the OK line.
        tier = completion_tier(pkg, name)
        lines = [f"  - {name:40} {summ['assembly_tier']:13} raw={summ['raw_bgcs']:>3} "
                 f"HIGH={resc['rescue_HIGH']} IDC={resc['IDC_split_HIGH']} | {wall}s {mem}MB"]
        if tier and tier != "FULL":
            lines.append(f"    completion {tier}: {_COMPLETION_FIX.get(tier, 'reference-guided completion did not run')}")
            incomplete.append((name, tier))
        emit(*lines, sep="\n")

    if a.batch_report:
        _write_report(a.batch_report, a.batch_label, reg_rows, met_rows, smoke)
    status, summary = _batch_exit_status(met_rows)
    closing = [f"[intake] registry -> {a.registry} | metrics -> {a.metrics}", summary]
    if incomplete:
        closing.insert(0, f"[intake] reference-guided completion not FULL for {len(incomplete)} input(s): "
                       + ", ".join(f"{n} ({t})" for n, t in incomplete)
                       + ". Their RG-GMCI pairs are scored; the completion columns are empty.")
    emit(*closing, sep="\n")
    return status


def _batch_exit_status(met_rows):
    """0 when every input this pass attempted finished; 1 when any RUN_FAILED.

    Before v9.7.443 main() returned None, so a batch in which every input failed exited 0 and was
    indistinguishable, to a shell or a scheduler, from one in which every input succeeded. The
    per-input lines were printed, but nothing that checks an exit status could see them.
    NEEDS_ANTISMASH is a triage state, not a failure: those inputs are recorded in the registry and
    need an antiSMASH run first. Verified SKIP (--resume) rows are not in met_rows at all.
    Engine/staging failures do not bank new success registry rows. A publication
    failure after the success CSV checkpoints leaves an unbound registry row;
    resume deliberately holds it rather than assuming completion. Failed attempts
    without a package may retry; existing unbound packages require a fresh reviewed
    output directory/registry.

    Returns (exit status, summary text). Pure, so the caller prints once and it is testable.
    """
    failed = [m["strain"] for m in met_rows if m.get("status") == "RUN_FAILED"]
    triage = sum(1 for m in met_rows if m.get("status") == "NEEDS_ANTISMASH")
    ok = sum(1 for m in met_rows if m.get("status") == "OK")
    summary = (f"[intake] attempted {len(met_rows)}: OK {ok}, RUN_FAILED {len(failed)}, "
               f"NEEDS_ANTISMASH {triage}")
    if not failed:
        return 0, summary
    return 1, (summary + f"\n[intake] BATCH_INCOMPLETE: {len(failed)} of {len(met_rows)} attempted "
               f"input(s) failed; re-run with --resume where no package remains; "
               f"binding holds require a fresh reviewed outdir/registry: {', '.join(failed)}")


def _write_report(path, label, reg, met, smoke):
    from mamey.missing_values import optional_float
    ok = [m for m in met if m["status"] == "OK"]
    walls = [m["engine_wall_s"] for m in ok]
    mems = [m['engine_peak_mb'] for m in ok
            if (value := optional_float(m.get('engine_peak_mb'))) is not None and value >= 0]
    with atomic_open(path, "w") as f:  # v9.7.116: atomic

        try:
            from mamey import __version__ as _ev
        except Exception:
            _ev = "?"
        f.write(f"# Intake — {label}\n\nMamey v{_ev}\n\n")
        f.write("## Performance\n\n")
        f.write("Peak memory (MB = 10^6 bytes) method: " + PEAK_METHOD_NOTE[_HAVE_PSUTIL] + "\n\n")
        f.write("| Reference (user) | This run |\n|---|---|\n")
        # AUDIT_371: smoke's rc was captured but never checked here, so a failed
        # subprocess (e.g. --mode smoke, retired at v9.7.161 -> argparse rejects it near-
        # instantly, rc=2) rendered as an implausibly fast "successful" benchmark number
        # instead of a visible failure. Surface rc != 0 explicitly; numbers are only shown
        # for a genuine rc == 0 run. Does not change what --smoke-bench actually runs (that
        # --mode smoke is retired is a separate, tool-owner design question).
        if smoke and smoke.get("rc", 0) == 0:
            smoke_peak = optional_float(smoke.get('peak_mb'))
            peak_text = f"{smoke['peak_mb']} MB" if smoke_peak is not None and smoke_peak >= 0 else 'peak not recorded'
            f.write(f"| smoke 2.887 s | smoke {smoke['wall_s']} s / {peak_text} |\n")
        elif smoke:
            f.write(f"| smoke 2.887 s | FAILED (rc={smoke.get('rc')}) — not a valid benchmark "
                    f"datapoint |\n")
        else:
            f.write("| smoke 2.887 s | (not benchmarked this batch) |\n")
        peak_summary = f'max {max(mems, key=float)} MB peak' if mems else 'peak memory not recorded'
        f.write("| pilot 44 s, 502 MB peak | "
                + (f"std median {round(statistics.median(walls), 3)} s, {peak_summary} |\n" if ok else "— |\n"))
        if ok and len(mems) != len(ok):
            f.write(f'\nPeak memory recorded for {len(mems)} of {len(ok)} successful inputs.\n')
        f.write("\n| Strain | status | engine wall (s) | peak (MB) | rescue (s) | regions |\n|---|---|---|---|---|---|\n")
        for m in met:
            recorded_peak = optional_float(m.get('engine_peak_mb'))
            peak_cell = m.get('engine_peak_mb', '') if recorded_peak is not None and recorded_peak >= 0 else ''
            f.write(f"| {m['strain']} | {m['status']} | {m.get('engine_wall_s','')} | "
                    f"{peak_cell} | {m.get('rescue_wall_s','')} | {m.get('n_regions','')} |\n")
        f.write("\n## Registry rows added\n\n| Strain | Organism | Assembly | raw | cores | HIGH | IDC-split |\n")
        f.write("|---|---|---|---|---|---|---|\n")
        for r in reg:
            f.write(f"| {r['strain']} | *{r['organism']}* | {r['assembly_tier']} | {r['raw_bgcs']} | "
                    f"{r['diagnostic_cores_present']} | {r.get('rescue_HIGH','')} | {r.get('IDC_split_HIGH','')} |\n")
        f.write("\n_Claim ceiling on every rescue lead: clusterblast-scaffolded reconstruction hypothesis, "
                "not a contig join or product-identity claim._\n")


if __name__ == "__main__":
    raise SystemExit(main())
