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
import json
import math
from decimal import Decimal, InvalidOperation
import os
import re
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
from mamey.exact_identity import (
    ExactLocusIdentityError, exact_locus_display, exact_locus_from_mapping,
)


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


class _NumericHold(ValueError):
    """An explicit numeric CSV value is invalid or cannot be stored faithfully."""


def _num(value, cast=float):
    if value is None or not str(value).strip():
        return None
    try:
        number = cast(value)
        if ((cast is int and not -(2**63) <= number < 2**63)
                or (cast is float and (not math.isfinite(number)
                    or (number == 0 and Decimal(str(value)) != 0)))):
            raise _NumericHold('non-storable numeric cell')
    except (TypeError, ValueError, OverflowError, InvalidOperation) as exc:
        raise _NumericHold('invalid numeric cell') from exc
    return number


class _MetricRangeHold(ValueError):
    """A supplied metric is outside the independent range of its recorded unit."""


def _numeric_row(row):
    """Blank optional cells stay missing; explicit invalid cells hold the source row."""
    integer_fields = ('aa_length', 'hit_rank', 'align_length')
    real_fields = ('pct_identity', 'query_coverage', 'evalue', 'bitscore', 'pct_positives')
    numbers = {field: _num(row.get(field), int if field in integer_fields else float)
               for field in integer_fields + real_fields}
    bounds = {'aa_length': (0, None), 'hit_rank': (1, 10), 'align_length': (1, None),
              'pct_identity': (0, 100), 'pct_positives': (0, 100),
              'query_coverage': (0, 100), 'evalue': (0, None), 'bitscore': (0, None)}
    for field, (lower, upper) in bounds.items():
        value = numbers[field]
        if value is not None and (value < lower or (upper is not None and value > upper)):
            raise _MetricRangeHold(field)
    return numbers


def _recorded_locus(row, strain):
    """Validate an explicitly richer producer claim; retain the raw-store alias role."""
    fields = ('full_node_or_contig', 'region', 'exact_locus_identity')
    if not any(field in row for field in fields):
        return None
    exact = exact_locus_display(strain, row.get('full_node_or_contig'),
                                row.get('region'), row.get('bgc_id'))
    if (exact_locus_from_mapping(strain, row) != exact
            or row.get('exact_locus_identity') != exact):
        raise ExactLocusIdentityError('recorded exact locus conflicts with its components')
    return exact


def _csv_rows(handle) -> list[dict]:
    """Read unique, unpadded headers and complete rows without choosing a duplicate field."""
    reader = csv.DictReader(handle, strict=True)
    fields = reader.fieldnames or []
    if (not fields or len(fields) != len(set(fields))
            or any(not name.strip() or name != name.strip() for name in fields)):
        raise csv.Error('missing, duplicate, blank or padded CSV header')
    rows = list(reader)
    if any(None in row or any(value is None for value in row.values()) for row in rows):
        raise csv.Error('CSV row width differs from header')
    return rows


def _csv_problem(action, path, error) -> None:
    """One diagnostic route for unreadable or structurally ambiguous source CSVs."""
    emit(f"  ! {action} {path}: {error}", file=sys.stderr)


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


# Runner results carry the query's identity only as well as their query was staged. A lane staged with bare or
# region-numbered deflines wrote "region001" (or the whole defline) as the gene and its panel folder name as the
# bgc_id. The lane ledger beside the results records the exact deflines that were sent (query_roster), so the
# gene, BGC and length are taken from there when the CSV's own values are not usable.
_REGION_GENE = re.compile(r"^region\d+$")
_BGC_ALIAS = re.compile(r"^BGC\d+$")
_PREFIX_BGC = re.compile(r"^[^|\s]+\|(BGC\d+)\|")
class _LedgerIdentityHold(ValueError):
    """Explicit fetched-ledger container metadata contradicts its file key."""


_ledger_cache: dict[Path, dict[str, list[str] | None | type[_LedgerIdentityHold]] | None] = {}


def _runner_lane(path: Path) -> tuple[Path, str] | None:
    """Nearest runner lane and first two result-container components, if available."""
    if not _runner_result(path):
        return None
    parts = path.parts
    for index in range(len(parts) - 3, -1, -1):
        if (parts[index] in RUNNER_RESULTS and parts[index + 1].startswith("_")
                and parts[index + 2] == "results"):
            relative = parts[index + 3:]
            # Discovery is recursive; recovery needs both containers before the filename.
            if len(relative) < 3:
                return None
            return Path(*parts[:index + 2]), f"{relative[0]}/{relative[1]}/"
    return None


def _panel_deflines(path: Path) -> list[str] | None:
    """Deflines the lane ledger records as sent and fetched for this result's panel folder."""
    found = _runner_lane(path)
    if found is None:
        return []
    lane, prefix = found
    if lane not in _ledger_cache:
        by_panel: dict[str, list[str] | None | type[_LedgerIdentityHold]] = defaultdict(list)
        ledger = lane / "_ledger.csv"
        if ledger.is_file():
            try:
                with ledger.open(newline="", encoding="utf-8-sig") as handle:
                    ledger_rows = _csv_rows(handle)
            except (OSError, csv.Error, UnicodeDecodeError) as exc:
                _csv_problem("hold lane ledger", ledger, exc)
                _ledger_cache[lane] = None
                return None
            for row in ledger_rows:
                if (row.get("status") or "") != "fetched":
                    continue
                key = row.get("file") or ""
                parts = key.split("/")
                panel = "/".join(parts[:2]) + "/"
                # These are container fields written from the file key, not pooled query aliases.
                if len(parts) >= 2 and any(row.get(field) and row[field] != value
                        for field, value in (("strain", parts[0]), ("bgc", parts[1]))):
                    by_panel[panel] = _LedgerIdentityHold
                    continue
                try:
                    heads = json.loads(row.get("query_roster") or "[]")
                except ValueError:
                    if by_panel[panel] is not _LedgerIdentityHold:
                        by_panel[panel] = None
                    continue
                if not isinstance(heads, list) or any(not isinstance(h, str) for h in heads):
                    if by_panel[panel] is not _LedgerIdentityHold:
                        by_panel[panel] = None
                    continue
                if isinstance(by_panel[panel], list):
                    by_panel[panel].extend(heads)
        _ledger_cache[lane] = by_panel
    panels = _ledger_cache[lane]
    if panels is None:
        return None
    heads = panels.get(prefix, [])
    if heads is _LedgerIdentityHold:
        raise _LedgerIdentityHold("ledger container fields contradict the recorded file key")
    return list(heads) if heads is not None else None


def _stored_gene_key(gene: str) -> str:
    """The gene a stored row would carry if it were ingested now: the same trimming as incoming rows."""
    if re.search(r"(?:^|\|)gene=", gene):
        return _locus_of(gene) or gene
    if " " in gene or "__" in gene or "|" in gene:
        return gene.split()[0].split("__")[-1].split("|")[-1]
    return gene


def _locus_of(defline: str) -> str:
    tags = re.findall(r"(?:^|\|)gene=([^|\s]*)", defline)
    if tags:
        return tags[0] if len(tags) == 1 and tags[0] else ""
    words = defline.split()
    return words[0].split("|")[-1] if words else ""


class _QueryLengthHold(ValueError):
    """An explicit saved query length is malformed, contradictory or not storable."""


def _length_of(defline: str):
    tokens = re.findall(r"(?:^|[|\s])(?:aa|len)=([^|\s]*)", defline)
    if not tokens:
        return None
    if any(not re.fullmatch(r"\d+", token) for token in tokens):
        raise _QueryLengthHold("query length token is not a nonnegative integer")
    try:
        values = {int(token) for token in tokens}
    except ValueError as exc:
        raise _QueryLengthHold("query length integer cannot be read") from exc
    if len(values) != 1 or any(value > 2 ** 63 - 1 for value in values):
        raise _QueryLengthHold("query lengths conflict or exceed the store integer range")
    return values.pop()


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
        "--genome-id-regex",
        help="Store only strains whose ID fully matches this regular expression; anything else in the strain "
        "column (a lane label, for instance) is left out and counted.",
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
    # Cache only within this command; another invocation may read revised ledgers.
    _ledger_cache.clear()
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
        have = defaultdict(set)
        for stored in cursor.execute(
                "SELECT strain, channel, gene, hit_rank, COALESCE(subject_acc, ''), "
                "bgc_id, aa_length FROM hits"):
            have[stored[:5]].add(stored[5:])
            # A row stored before incoming genes were trimmed keeps its full query name
            # ("<strain>|<locus>"); key it under the trimmed locus too, so the same result
            # read again is recognised instead of stored a second time.
            trimmed = _stored_gene_key(stored[2] or "")
            if trimmed != stored[2]:
                have[(stored[0], stored[1], trimmed, stored[3], stored[4])].add(stored[5:])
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
        batch: list[tuple[object, ...] | None] = []
        pending_identity = {}
        pending_index = {}
        ambiguous_keys = set()
        previously_seen_files = 0
        unreadable = 0
        fixes: defaultdict[str, int] = defaultdict(int)
        genome_id = re.compile(args.genome_id_regex) if args.genome_id_regex else None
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
                with path.open(newline="", encoding="utf-8-sig") as handle:
                    rows = _csv_rows(handle)
            except (OSError, csv.Error, UnicodeDecodeError) as exc:
                _csv_problem("skip", rel, exc)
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
                if genome_id is not None and not genome_id.fullmatch(strain):
                    fixes["left out: strain is not a genome ID"] += 1
                    continue
                channel = (row.get("channel") or "").strip()
                if not channel and implied:
                    channel = implied[0]
                gene = (row.get("gene") or "").strip()
                bgc_id = (row.get("bgc_id") or "").strip()
                try:
                    recorded_locus = _recorded_locus(row, strain)
                except ExactLocusIdentityError:
                    fixes["left out: invalid recorded exact locus"] += 1
                    continue
                try:
                    numbers = _numeric_row(row)
                except _MetricRangeHold:
                    fixes["left out: out-of-range numeric evidence"] += 1
                    continue
                except _NumericHold:
                    fixes["left out: invalid numeric evidence"] += 1
                    continue
                aa_length = numbers["aa_length"]
                row_header = gene
                try:
                    heads = _panel_deflines(path)
                except _LedgerIdentityHold:
                    fixes["left out: conflicting lane ledger identity"] += 1
                    continue
                if heads is None:
                    fixes["left out: malformed lane query roster"] += 1
                    continue
                if _REGION_GENE.match(gene):
                    if len(heads) != 1:
                        fixes["left out: region-numbered gene with no single recorded query"] += 1
                        continue
                    gene = _locus_of(heads[0])
                    if not gene:
                        fixes["left out: malformed query gene tag"] += 1
                        continue
                    fixes["gene read from the lane ledger's query"] += 1
                elif re.search(r"(?:^|\|)gene=", gene):
                    gene = _locus_of(gene)
                    if not gene:
                        fixes["left out: malformed query gene tag"] += 1
                        continue
                    fixes["gene read from its tagged query header"] += 1
                elif " " in gene or "__" in gene or "|" in gene:
                    gene = gene.split()[0].split("__")[-1].split("|")[-1]
                    fixes["gene trimmed to its locus tag"] += 1
                if any(not _locus_of(h) and gene in re.findall(r"(?:^|\|)gene=([^|\s]*)", h)
                       for h in heads):
                    fixes["left out: malformed query gene tag"] += 1
                    continue
                evidence = [h for h in heads if _locus_of(h) == gene]
                if _PREFIX_BGC.match(row_header):
                    evidence.append(row_header)
                identities = [h.split("|", 2)[:2] for h in evidence if _PREFIX_BGC.match(h)]
                bgcs = {b for _, b in identities}
                try:
                    lengths = {n for h in evidence if (n := _length_of(h)) is not None}
                except _QueryLengthHold:
                    fixes["left out: malformed or conflicting query length"] += 1
                    continue
                if (any(s != strain for s, _ in identities) or len(bgcs) > 1
                        or (bgcs and (_BGC_ALIAS.match(bgc_id) or recorded_locus is not None)
                            and bgc_id not in bgcs)
                        or len(lengths) > 1
                        or (aa_length is not None and lengths and aa_length not in lengths)):
                    fixes["left out: conflicting recorded query identity"] += 1
                    continue
                if not _BGC_ALIAS.match(bgc_id) and recorded_locus is None:
                    for head in heads:
                        m = _PREFIX_BGC.match(head)
                        if m and _locus_of(head) == gene:
                            bgc_id = m.group(1)
                            fixes["BGC read from the lane ledger's query"] += 1
                            break
                if aa_length is None:
                    for head in heads:
                        if _locus_of(head) == gene and _length_of(head) is not None:
                            aa_length = _length_of(head)
                            break
                if channel not in allowed:
                    raise SystemExit(
                        "BLASTP_ROLLUP_CHANNEL_HOLD: "
                        f"{rel}:{row_number} channel={channel!r}; expected one of {sorted(allowed)!r}"
                    )
                if not strain or not gene:
                    continue
                hit_rank = numbers["hit_rank"]
                subject_acc = (row.get("subject_acc") or "").strip()
                key = (strain, channel, gene, hit_rank, subject_acc)
                if key in have:
                    if len(have[key]) != 1 or (bgc_id, aa_length) not in have[key]:
                        fixes["left out: differing stored query identity"] += 1
                    continue
                identity = (bgc_id, aa_length, recorded_locus)
                if key in ambiguous_keys:
                    fixes["left out: ambiguous incoming query identity"] += 1
                    continue
                if key in newkeys:
                    if pending_identity[key] != identity:
                        batch[pending_index[key]] = None
                        added[strain] -= 1
                        ambiguous_keys.add(key)
                        fixes["left out: ambiguous incoming query identity"] += 2
                    continue
                pending_identity[key] = identity
                pending_index[key] = len(batch)
                newkeys.add(key)
                added[strain] += 1
                batch.append(
                    (
                        source_workspace,
                        strain,
                        bgc_id,
                        gene,
                        aa_length,
                        row.get("role") or "",
                        row.get("domains") or "",
                        hit_rank,
                        subject_acc,
                        row.get("subject_organism") or "",
                        row.get("subject_def") or "",
                        (row.get("subject_db") or (implied[1] if implied else "")),
                        numbers["pct_identity"],
                        numbers["align_length"],
                        numbers["query_coverage"],
                        numbers["evalue"],
                        numbers["bitscore"],
                        numbers["pct_positives"],
                        channel,
                        rel,
                        mtime,
                        0,
                    )
                )

        batch = [row for row in batch if row is not None]
        added = {strain: count for strain, count in added.items() if count}
        emit(f'rollup files found: {len(files)}  (previously seen sources rescanned: {previously_seen_files})  | unreadable: {unreadable}', f'NEW (strain,channel,gene,hit_rank,subject_acc) rows to add: {len(batch)}  across {len(added)} strains', *(f'{label}: {count} rows' for label, count in sorted(fixes.items())), *([f'left out by --strain-glob: {sum(out_of_scope.values())} rows across {len(out_of_scope)} strains'] if out_of_scope else []), sep="\n")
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
