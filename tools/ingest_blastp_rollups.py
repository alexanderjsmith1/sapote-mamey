#!/usr/bin/env python3
"""ingest_blastp_rollups.py — fold the per-strain DATED rollup CSVs into blastp.sqlite.

The default is a read-only dry run.  ``--execute`` requires an explicit portable
``--source-workspace`` provenance label and performs one atomic named-column insert.
Missing or look-alike databases are typed holds and are never created.

Usage:
  python tools/ingest_blastp_rollups.py
  python tools/ingest_blastp_rollups.py --execute --source-workspace operator-import
"""
from __future__ import annotations

import os as _os, sys as _sys  # v9.7.407: resolve the tools-local emitter from any cwd
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from _console import emit  # noqa: E402

import argparse
import csv
import fnmatch
import glob
import os
from pathlib import Path
import sys
import time
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mamey.blastp_ingest import (
    BlastpStoreSchemaError,
    insert_blastp_hits,
    open_blastp_hits_store,
    validate_blastp_source_workspace,
)
from mamey.workspace_root import workspace_root


PATTERNS = (
    "strain_data/*/blastp_nr_*/*_nr_top10_*.csv",
    "strain_data/*/blastp_clustered_nr_*/*_clustered_nr_top10_*.csv",
    # nr_rid_runner lanes, whatever the lane is called.  The runner owns the file names, so
    # the suffix is the durable channel signal: *_blastp_top10_clustered.csv is ClusteredNR
    # and *_blastp_top10.csv is full nr (RID_DATABASE=nr).  These CSVs carry no channel
    # column.  Matching only one lane family left every other lane's results out of a
    # snapshot.
    "Blastp RESULTS/_*/results/**/*_blastp_top10_clustered.csv",
    "Blastp RESULTS/_*/results/**/*_blastp_top10.csv",
)
RUNNER_RESULTS = ("Blastp RESULTS",)
EXCLUDE_STRAINS = {
    value.strip()
    for value in os.environ.get("SAPOTE_EXCLUDE_STRAINS", "").split(",")
    if value.strip()
}


def _num(value, cast=float):
    try:
        return cast(value)
    except (TypeError, ValueError):
        return None


def _allowed_channels(path: Path) -> set[str]:
    if "_clustered_nr_top10_" in path.name or path.name.endswith("_blastp_top10_clustered.csv"):
        return {"clustered_nr", "ncbi_clustered_nr"}
    return {"nr", "ncbi_nr"}


def _runner_result(path: Path) -> bool:
    """True for a file under Blastp RESULTS/_<lane>/results/, where the runner writes its CSVs."""
    parts = path.parts
    for index, part in enumerate(parts[:-3]):
        if part in RUNNER_RESULTS and parts[index + 1].startswith("_") and parts[index + 2] == "results":
            return True
    return False


def _implied_channel(path: Path) -> tuple[str, str] | None:
    """Return suffix-owned channel metadata for runner CSVs that omit it."""
    if path.name.endswith("_blastp_top10_clustered.csv"):
        return "ncbi_clustered_nr", "nr_cluster_seq"
    if path.name.endswith("_blastp_top10.csv") and _runner_result(path):
        return "ncbi_nr", "nr"
    return None


def _arguments(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--execute", action="store_true", help="Commit admitted rows atomically.")
    parser.add_argument("--root", help="Logical source root; defaults to the workspace-root contract.")
    parser.add_argument("--db", help="Existing BLASTP SQLite store; defaults below --root.")
    parser.add_argument(
        "--strain-glob",
        action="append",
        default=None,
        help="Store only strains matching this fnmatch pattern (repeatable, for example "
        "'<prefix>-*'). Without it every strain in the files is stored, so a store kept to "
        "one cohort should pass its pattern.",
    )
    parser.add_argument(
        "--source-workspace",
        help="Portable provenance label; mandatory with --execute (for example operator-import).",
    )
    args = parser.parse_args(argv)
    if args.execute and not str(args.source_workspace or "").strip():
        parser.error("--source-workspace is required with --execute")
    return args


def main(argv=None) -> int:
    args = _arguments(argv)
    root = Path(args.root).expanduser().resolve() if args.root else workspace_root().resolve()
    database = (
        Path(args.db).expanduser().resolve()
        if args.db
        else root / "BLASTp Database" / "blastp.sqlite"
    )
    source_workspace = "DRY_RUN_UNBOUND_SOURCE"
    if args.source_workspace:
        try:
            source_workspace = validate_blastp_source_workspace(args.source_workspace)
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc

    try:
        connection = open_blastp_hits_store(database, writable=args.execute)
    except (FileNotFoundError, BlastpStoreSchemaError) as exc:
        raise SystemExit(str(exc)) from exc

    try:
        cursor = connection.cursor()
        have = set(cursor.execute(
            "SELECT strain, channel, gene, hit_rank, COALESCE(subject_acc, '') FROM hits"
        ))
        ingested_source_files = {
            str(row[0]) for row in cursor.execute("SELECT DISTINCT source_file FROM hits")
        }
        files: list[Path] = []
        for pattern in PATTERNS:
            files.extend(Path(path) for path in glob.glob(str(root / pattern), recursive=True))
        files = sorted(set(files))

        added: defaultdict[str, int] = defaultdict(int)
        out_of_scope: defaultdict[str, int] = defaultdict(int)
        newkeys: set[tuple[str, str, str, int | None, str]] = set()
        batch: list[tuple[object, ...]] = []
        previously_seen_files = 0
        unreadable = 0
        for path in files:
            rel = os.path.relpath(path, root)
            if rel in ingested_source_files:
                # A recorded source path proves at least one row was stored, not that every
                # hit rank was imported or that a runner has finished adding rows to the file.
                previously_seen_files += 1
            mtime = time.strftime(
                "%Y-%m-%d %H:%M:%S", time.localtime(path.stat().st_mtime)
            )
            try:
                with path.open(newline="", encoding="utf-8") as handle:
                    rows = list(csv.DictReader(handle))
            except (OSError, csv.Error, UnicodeDecodeError) as exc:
                emit(f"  ! skip {rel}: {exc}", file=sys.stderr)
                unreadable += 1
                continue
            allowed = _allowed_channels(path)
            implied = _implied_channel(path)
            for row_number, row in enumerate(rows, start=2):
                strain = (row.get("strain") or "").strip()
                if strain in EXCLUDE_STRAINS:
                    continue
                if args.strain_glob and not any(fnmatch.fnmatchcase(strain, g) for g in args.strain_glob):
                    out_of_scope[strain] += 1
                    continue
                channel = (row.get("channel") or "").strip()
                if not channel and implied:
                    channel = implied[0]
                gene = (row.get("gene") or "").strip()
                if channel not in allowed:
                    raise SystemExit(
                        "BLASTP_ROLLUP_CHANNEL_HOLD: "
                        f"{rel}:{row_number} channel={channel!r}; expected one of {sorted(allowed)!r}"
                    )
                if not strain or not gene:
                    continue
                hit_rank = _num(row.get("hit_rank"), int)
                subject_acc = (row.get("subject_acc") or "").strip()
                key = (strain, channel, gene, hit_rank, subject_acc)
                if key in have or key in newkeys:
                    continue
                newkeys.add(key)
                added[strain] += 1
                batch.append(
                    (
                        source_workspace,
                        strain,
                        (row.get("bgc_id") or "").strip(),
                        gene,
                        _num(row.get("aa_length"), int),
                        row.get("role") or "",
                        row.get("domains") or "",
                        hit_rank,
                        subject_acc,
                        row.get("subject_organism") or "",
                        row.get("subject_def") or "",
                        (row.get("subject_db") or (implied[1] if implied else "")),
                        _num(row.get("pct_identity")),
                        _num(row.get("align_length"), int),
                        _num(row.get("query_coverage")),
                        _num(row.get("evalue")),
                        _num(row.get("bitscore")),
                        _num(row.get("pct_positives")),
                        channel,
                        rel,
                        mtime,
                        0,
                    )
                )

        emit(f'rollup files found: {len(files)}  (previously seen sources rescanned: {previously_seen_files})  | unreadable: {unreadable}', f'NEW (strain,channel,gene,hit_rank,subject_acc) rows to add: {len(batch)}  across {len(added)} strains', *([f'left out by --strain-glob: {sum(out_of_scope.values())} rows across {len(out_of_scope)} strains'] if out_of_scope else []), sep="\n")
        for strain in sorted(added):
            emit(f"   {strain}: +{added[strain]}")
        if args.execute:
            inserted = insert_blastp_hits(connection, batch)
            emit(f"\nEXECUTED: inserted {inserted} rows.")
        else:
            emit("\nDRY-RUN — read-only store opened; nothing written.")
        return 0
    finally:
        connection.close()


if __name__ == "__main__":
    raise SystemExit(main())
