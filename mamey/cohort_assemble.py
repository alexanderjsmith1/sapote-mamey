"""cohort_assemble.py — assemble many sealed packages into ONE cohort table
(strain_summary + bgc_inventory + class_by_strain) without the O(N^2) per-run
master-workbook rewrite (ADD-01 substrate / Figure Factory feed).

Why: the persistent `--master` workbook is rewritten on every strain run
(accumulate-then-rewrite), which is O(N^2) across a growing cohort and couples
figure prep to the engine. The cohort figures only need a tidy substrate: one row
per strain, one row per BGC, and a class-by-strain matrix. This module reads
already-sealed packages (glob a dir) once and emits that substrate directly.

It follows `tools/export_figure_ready.py` conventions: tidy (one observation per
row), snake_case headers, no formulas. But it reads the sealed CSV/JSON package
files (`*_1_intake.json`, `*_2_inventory.csv`) rather than the workbook, so it has
no openpyxl dependency for the CSV path (xlsx emission is optional).

Claim-safety: pure re-projection of sealed capacity-level outputs. No scoring, no
tier movement, no bioactivity/structure claims. Carries each BGC's existing
`safe_claim` string verbatim.

Usage (library):
    from mamey.cohort_assemble import assemble_cohort, write_cohort_csv
    cohort = assemble_cohort("path/to/runs_dir")
    write_cohort_csv(cohort, "COHORT_MASTER.csv")
    # optional xlsx (needs openpyxl):
    write_cohort_xlsx(cohort, "COHORT_MASTER.xlsx")
"""
from __future__ import annotations

import csv
try:
    from .csv_safety import SafeDictWriter as _SafeDictWriter, SafeWriter as _SafeWriter  # v9.7.410 CSV formula-cell guard (CLAUDE_410_csv_writer_coverage)
except ImportError:
    from mamey.csv_safety import SafeDictWriter as _SafeDictWriter, SafeWriter as _SafeWriter
csv.field_size_limit(min(__import__("sys").maxsize, 2**31 - 1))  # v9.7.409 H12: engine-written CSV fields may exceed 128 KB
import glob
import json
import os
import shutil
import tempfile
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from .xlsx_determinism import save_workbook_safely as _save_wb_safely

# ---- strain_summary columns (one row per strain) ----
STRAIN_SUMMARY_COLUMNS = [
    "strain",
    "taxonomy",
    "genus",
    "source",
    "release",
    "engine_version",
    "genome_bp",
    "contigs",
    "n50",
    "gc_pct",
    "bgc_count",
]

# ---- bgc_inventory columns (one row per BGC) ----
BGC_INVENTORY_COLUMNS = [
    "strain",
    "BGC_ID",
    "contig",
    "region",
    "boundary",
    "length_kb",
    "products",
    "n_classes",
    "arch",
    "kcb_top",
    "kcb_score",
    "safe_claim",
]


def _num(x: Any):
    try:
        return float(str(x).strip())
    except (TypeError, ValueError):
        return None


_UNPOPULATED_TAX = ("", "not", "not verified", "none", "—", "unresolved", "unknown")   # as in cohort_synthesis


def _genus_of(tax: Any) -> str:
    """Genus = first whitespace-delimited token of the taxonomy string; a placeholder such as the
    engine's own `not verified` gives no genus, not the genus "not"."""
    s = str(tax).strip() if tax else ""
    if s.lower() in _UNPOPULATED_TAX:
        return ""
    return s.split()[0] if s else ""


def find_packages(runs_dir: str) -> list[str]:
    """Return sorted package dirs (each holding a `*_1_intake.json`) under runs_dir.

    Discovery uses intake JSON filenames. Handles both
    `<runs>/<strain>/package/` (audit_runs) and flat layouts.
    """
    patterns = [
        os.path.join(runs_dir, "*", "package", "*_1_intake.json"),
        os.path.join(runs_dir, "*", "*_1_intake.json"),
        os.path.join(runs_dir, "*_1_intake.json"),
    ]
    seen: set[str] = set()
    dirs: list[str] = []
    for pat in patterns:
        for p in glob.glob(pat):
            d = os.path.realpath(os.path.dirname(p))
            if d not in seen:
                seen.add(d)
                dirs.append(os.path.dirname(p))
    return sorted(dirs)


def _package_prefix(pkg_dir: str) -> str:
    """Strain prefix used on the numbered files in this package (e.g. 'AS-XXX')."""
    hits = glob.glob(os.path.join(pkg_dir, "*_1_intake.json"))
    if not hits:
        return ""
    if len(hits) != 1:
        raise ValueError("multiple intake JSON files in one package")
    return os.path.basename(hits[0]).removesuffix("_1_intake.json")


def _engine_version(pkg_dir: str) -> str:
    mpath = os.path.join(pkg_dir, "manifest.json")
    if os.path.isfile(mpath):
        try:
            with open(mpath, encoding="utf-8") as fh:
                m = json.load(fh)
            if isinstance(m, dict):
                return str(m.get("workflow_version") or m.get("engine_version") or "").strip()
        except (OSError, ValueError):
            return ""
    return ""


def _saved_intake_count(raw: Any) -> Decimal | None:
    text = "" if raw is None else str(raw).strip()
    if not text:
        return None
    try:
        count = Decimal(text)
    except InvalidOperation:
        raise ValueError("intake bgc_count must be a nonnegative whole number") from None
    if not count.is_finite() or count < 0 or count != count.to_integral_value():
        raise ValueError("intake bgc_count must be a nonnegative whole number")
    return count


def read_package(pkg_dir: str) -> dict | None:
    """Read one sealed package into {strain_summary, bgc_rows, class_counts}.

    Returns None if the package has no intake JSON. Incomplete inputs raise ValueError.
    """
    prefix = _package_prefix(pkg_dir)
    if not prefix:
        return None
    intake_path = os.path.join(pkg_dir, f"{prefix}_1_intake.json")
    inv_path = os.path.join(pkg_dir, f"{prefix}_2_inventory.csv")
    try:
        with open(intake_path, encoding="utf-8") as fh:
            intake = json.load(fh, parse_float=Decimal)
    except (OSError, ValueError, InvalidOperation) as exc:
        raise ValueError(f"cannot read {os.path.basename(intake_path)} ({type(exc).__name__})") from exc
    if not isinstance(intake, dict) or not isinstance(intake.get("assembly") or {}, dict):
        raise ValueError("invalid intake JSON structure")

    strain = str(intake.get("strain_id") or intake.get("display_name") or prefix).strip()
    asm = {key: float(value) if isinstance(value, Decimal) else value
           for key, value in (intake.get("assembly") or {}).items()}
    expected_count = _saved_intake_count(intake.get("bgc_count"))
    engine = _engine_version(pkg_dir)

    strain_summary = {
        "strain": strain,
        "taxonomy": intake.get("taxonomy") or "",
        "genus": _genus_of(intake.get("taxonomy")),
        "source": intake.get("source") or "",
        "release": intake.get("release") or "",
        "engine_version": engine,
        "genome_bp": asm.get("genome_bp"),
        "contigs": asm.get("contigs"),
        "n50": asm.get("n50"),
        "gc_pct": asm.get("gc_pct"),
        "bgc_count": None,
    }

    bgc_rows: list[dict] = []
    class_counts: Counter = Counter()
    try:
        with open(inv_path, newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh, strict=True)
            fields = set(reader.fieldnames or ())
            if not {"BGC_ID", "Contig", "Products"} <= fields or not fields & {"Region", "antiSMASH_Region"}:
                raise ValueError("inventory is missing expected columns")
            for r in reader:
                if None in r or None in r.values():
                    raise ValueError(f"incomplete inventory row at line {reader.line_num}")
                products = (r.get("Products") or "").strip()
                classes = dict.fromkeys(c.strip() for c in products.split(";") if c.strip())
                for c in classes:
                    class_counts[c] += 1
                bgc_rows.append(
                    {
                        "strain": strain,
                        "BGC_ID": (r.get("BGC_ID") or "").strip(),
                        "contig": (r.get("Contig") or "").strip(),
                        "region": ((r.get("antiSMASH_Region") or "").strip()
                                   or (r.get("Region") or "").strip()),
                        "boundary": (r.get("Boundary") or "").strip(),
                        "length_kb": _num(r.get("Length_kb")),
                        "products": products,
                        "n_classes": len(classes),
                        "arch": (r.get("Arch") or "").strip(),
                        "kcb_top": (r.get("KCB_top") or "").strip(),
                        "kcb_score": _num(r.get("KCB_score")),
                        "safe_claim": (r.get("safe_claim") or "").strip(),
                    }
                )
    except (OSError, UnicodeError, csv.Error) as exc:
        raise ValueError(f"cannot read {os.path.basename(inv_path)} ({type(exc).__name__})") from exc

    if expected_count is not None:
        if expected_count != len(bgc_rows):
            raise ValueError(f"intake reports {expected_count} BGCs but inventory has {len(bgc_rows)} rows")
        strain_summary["bgc_count"] = len(bgc_rows)

    return {
        "strain_summary": strain_summary,
        "bgc_rows": bgc_rows,
        "class_counts": dict(class_counts),
    }


def assemble_cohort(runs_dir: str) -> dict:
    """Assemble a runs-dir of sealed packages into one cohort structure.

    Returns:
      {
        "strain_summary": [ {..}, .. ],       # one row per strain
        "bgc_inventory": [ {..}, .. ],        # one row per BGC
        "class_by_strain": {                  # {strain: {class: count}}
            "AS-XXX": {"NRPS": 3, ...}, ...
        },
        "classes": [ sorted unique class names ],
        "meta": {n_strains, n_bgcs, engine_versions, mixed_engine, input_holds},
      }
    """
    pkg_dirs = find_packages(runs_dir)
    strain_summary: list[dict] = []
    bgc_inventory: list[dict] = []
    class_by_strain: dict[str, dict[str, int]] = {}
    all_classes: set[str] = set()
    engine_versions: set[str] = set()

    input_holds = [] if pkg_dirs else [f"{runs_dir}: no package intake JSON files found"]
    strain_dirs = {}
    for pkg_dir in pkg_dirs:
        try:
            pkg = read_package(pkg_dir)
            if pkg is None:
                raise ValueError("intake JSON no longer present")
        except ValueError as exc:
            input_holds.append(f"{pkg_dir}: {exc}")
            continue
        ss = pkg["strain_summary"]
        strain = ss["strain"]
        if strain in strain_dirs:
            input_holds.append(f"strain {strain!r} occurs in both {strain_dirs[strain]} and {pkg_dir}")
        else:
            strain_dirs[strain] = pkg_dir
        strain_summary.append(ss)
        if ss["engine_version"]:
            engine_versions.add(ss["engine_version"])
        bgc_inventory.extend(pkg["bgc_rows"])
        # AUDIT_374: MERGE (not overwrite) per-package class counts into the strain's
        # entry. Two package dirs for the same strain key under one runs_dir (a re-run left in
        # place -- the project's own strain-folder-freshen convention explicitly retires old runs
        # to older_data/ rather than always deleting them, so this coexistence is expected) used
        # to silently DROP the earlier package's class counts entirely: this dict assignment
        # replaced rather than accumulated, so class_by_strain (the wide matrix CSV / cohort
        # heatmap feed) under-reported classes that bgc_inventory (unioned, not overwritten) still
        # listed correctly for the very same strain -- an internal inconsistency between two
        # tables of the same cohort output.
        strain_classes = class_by_strain.setdefault(ss["strain"], {})
        for _cls, _n in pkg["class_counts"].items():
            strain_classes[_cls] = strain_classes.get(_cls, 0) + _n
        all_classes.update(pkg["class_counts"].keys())

    strain_summary.sort(key=lambda r: str(r["strain"]))
    bgc_inventory.sort(key=lambda r: (str(r["strain"]), str(r["BGC_ID"])))

    return {
        "strain_summary": strain_summary,
        "bgc_inventory": bgc_inventory,
        "class_by_strain": class_by_strain,
        "classes": sorted(all_classes),
        "meta": {
            "n_strains": len(strain_summary),
            "n_bgcs": len(bgc_inventory),
            "engine_versions": sorted(engine_versions),
            "mixed_engine": len(engine_versions) > 1,
            "input_holds": input_holds,
        },
    }


def _class_matrix_rows(cohort: dict) -> tuple[list[str], list[dict]]:
    """Build the class_by_strain wide matrix: header + one row per strain."""
    classes = cohort["classes"]
    header = ["strain"] + classes
    rows = []
    for ss in cohort["strain_summary"]:
        strain = ss["strain"]
        counts = cohort["class_by_strain"].get(strain, {})
        row = {"strain": strain}
        for c in classes:
            row[c] = counts.get(c, 0)
        rows.append(row)
    return header, rows


def _require_exportable_cohort(cohort: dict) -> None:
    holds = cohort.get("meta", {}).get("input_holds", [])
    if holds:
        raise ValueError("COHORT_INPUT_HOLD: " + "; ".join(holds))


def write_cohort_csv(cohort: dict, out_path: str) -> dict:
    """Write the primary COHORT_MASTER.csv (bgc_inventory) + two sibling CSVs.

    Sibling files are written next to out_path:
      - <base>_strain_summary.csv
      - <base>_class_by_strain.csv
    Returns {main, strain_summary, class_by_strain} of written paths.
    """
    _require_exportable_cohort(cohort)
    out_path = os.path.abspath(out_path)
    out_dir = os.path.dirname(out_path)
    os.makedirs(out_dir, exist_ok=True)
    base, _ext = os.path.splitext(out_path)
    paths = {
        "main": out_path,
        "strain_summary": f"{base}_strain_summary.csv",
        "class_by_strain": f"{base}_class_by_strain.csv",
    }
    class_header, class_rows = _class_matrix_rows(cohort)
    tables = (
        ("main", BGC_INVENTORY_COLUMNS, cohort["bgc_inventory"]),
        ("strain_summary", STRAIN_SUMMARY_COLUMNS, cohort["strain_summary"]),
        ("class_by_strain", class_header, class_rows),
    )
    stage = Path(tempfile.mkdtemp(prefix=".cohort-csv-", dir=out_dir))
    previous = {}
    attempted = []
    keep_stage = False
    try:
        for name, columns, rows in tables:
            with (stage / name).open("w", newline="", encoding="utf-8") as fh:
                writer = _SafeDictWriter(fh, fieldnames=columns, extrasaction="ignore")
                writer.writeheader()
                for row in rows:
                    writer.writerow(row)

        # Keep references to the old files until every replacement succeeds.
        for name, destination in paths.items():
            backup = stage / f"{name}.previous"
            if os.path.islink(destination):
                backup.symlink_to(os.readlink(destination))
            else:
                try:
                    os.link(destination, backup)
                except FileNotFoundError:
                    continue
            previous[name] = backup

        for name, destination in paths.items():
            staged_file = stage / name
            identity = staged_file.stat()
            attempted.append((name, identity))
            os.replace(staged_file, destination)
    except (OSError, KeyboardInterrupt) as error:
        keep_stage = True
        rollback_failed = False
        for name, identity in reversed(attempted):
            destination = paths[name]
            try:
                if (stage / name).exists():
                    continue  # The replacement never moved the staged file.
                if not os.path.samestat(identity, os.lstat(destination)):
                    raise OSError("the destination changed after publication")
                if name in previous:
                    os.replace(previous[name], destination)
                else:
                    os.unlink(destination)
            except (OSError, KeyboardInterrupt) as rollback_error:
                rollback_failed = True
                error.add_note(f"Could not restore {destination}: {rollback_error}")
        keep_stage = rollback_failed
        if keep_stage:
            error.add_note(f"Cohort CSV recovery files retained in {stage}")
        raise
    finally:
        if not keep_stage:
            shutil.rmtree(stage)
    return paths


def write_cohort_xlsx(cohort: dict, out_path: str) -> str:
    """Write a 3-sheet COHORT_MASTER.xlsx (strain_summary / bgc_inventory /
    class_by_strain). Requires openpyxl; raises ImportError if unavailable."""
    try:
        import openpyxl  # noqa: F401
        from openpyxl import Workbook
    except ImportError as exc:  # pragma: no cover - environment dependent
        raise ImportError("write_cohort_xlsx requires openpyxl") from exc

    _require_exportable_cohort(cohort)
    out_path = os.path.abspath(out_path)
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    wb = Workbook()

    ws1 = wb.active
    ws1.title = "strain_summary"
    ws1.append(STRAIN_SUMMARY_COLUMNS)
    for r in cohort["strain_summary"]:
        ws1.append([r.get(c) for c in STRAIN_SUMMARY_COLUMNS])

    ws2 = wb.create_sheet("bgc_inventory")
    ws2.append(BGC_INVENTORY_COLUMNS)
    for r in cohort["bgc_inventory"]:
        ws2.append([r.get(c) for c in BGC_INVENTORY_COLUMNS])

    ws3 = wb.create_sheet("class_by_strain")
    header, rows = _class_matrix_rows(cohort)
    ws3.append(header)
    for r in rows:
        ws3.append([r.get(c) for c in header])

    # AUDIT_374: atomic xlsx write, matching the established tmp-sibling + os.replace
    # pattern used for every other workbook writer in this codebase (workbook.py, master_workbook.py).
    _tmp = out_path + ".tmp"
    _save_wb_safely(wb, _tmp)
    os.replace(_tmp, out_path)
    return out_path


def run(runs_dir: str, out_path: str = "COHORT_MASTER.csv", xlsx: bool = False) -> dict:
    """Assemble and write cohort outputs when there are no input holds. Returns metadata."""
    cohort = assemble_cohort(runs_dir)
    meta = dict(cohort["meta"])
    if meta["input_holds"]:
        return {**meta, "paths": {}}
    paths = write_cohort_csv(cohort, out_path)
    if xlsx:
        base, _ = os.path.splitext(os.path.abspath(out_path))
        paths["xlsx"] = write_cohort_xlsx(cohort, base + ".xlsx")
    meta["paths"] = paths
    return meta
