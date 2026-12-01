#!/usr/bin/env python3
"""Stage single-protein BLASTp query files in the layout nr_rid_runner.py files results by.

The runner reads the defline prefix ``<strain>|<BGC>|`` (``strain_bgc_of``) and files every result under
``results/<strain>/<BGC>/<BGC>_blastp_top10*.csv``, merging gene by gene. A query without that prefix is filed
under its panel folder name instead, and its result rows carry the folder name as ``bgc_id``. This tool writes

    <out>/<strain>/<BGC>/<BGC>_<node>_<locus>.faa
    >strain|BGC|gene=<locus>|node=<full contig>|region=<regionNNN>|aa=<length>

one protein per file. The BGC alias, contig and region come from ``mamey.parsers.parse_bgcs_from_zip`` on the
antiSMASH ZIP, so they match the strain's Mamey package. ``<node>`` is the leading ``NODE_<n>`` of the contig
name when it has one, else the whole contig name.

Which genes: every CDS in the ZIP's regions by default; ``--gene-kind biosynthetic`` keeps antiSMASH core genes;
``--loci FILE`` keeps the listed locus tags. A ``--loci`` line may add a BGC alias and a contig
(``locus<TAB>BGC<TAB>contig``) for a gene outside every region, for example one a gap-rescue run placed with a
cluster; its protein is read from the ZIP's whole-genome records and its defline carries no region.

Optional ``--capture-source`` uses the bundle archive owner with explicit byte/member/expansion limits,
then writes a producer-only provenance receipt. It does not certify source completeness or linkage.

Writes nothing unless ``--write``; refuses an existing query file; writes ``STAGED_<strain>.tsv`` beside the
strain folder. ``--out`` must be outside the bundle.

    python tools/blastp_crawl/stage_bgc_queries.py --zip <antiSMASH.zip> --strain <ID> --out <queue> [--write]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

try:
    from mamey.archive_snapshot import ArchiveSnapshot, ArchiveSnapshotPolicy, validate_captured
    from mamey.csv_safety import SafeWriter
    from mamey.parsers import parse_bgcs_from_zip, read_genbank_records
    from mamey.path_safety import assert_output_outside_bundle
except ImportError:  # run as a bare script: the bundle root is two levels above this file
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from mamey.archive_snapshot import ArchiveSnapshot, ArchiveSnapshotPolicy, validate_captured
    from mamey.csv_safety import SafeWriter
    from mamey.parsers import parse_bgcs_from_zip, read_genbank_records
    from mamey.path_safety import assert_output_outside_bundle

_NODE = re.compile(r"^(NODE_\d+)")
_SAFE = re.compile(r"[^A-Za-z0-9._-]")


def _q(feature, key):
    value = feature.qualifiers.get(key, [""])
    if key in {'locus_tag', 'translation'}:
        # Compare proteins with the same space handling already used below.
        # Distinct identity/protein values have no authoritative first entry.
        compared = [v.replace(" ", "") if key == 'translation' else v for v in value]
        if len(set(compared)) > 1:
            raise ValueError(f'IDENTITY_HOLD: conflicting {key} qualifiers in one CDS')
    return value[0] if value else ""


def short_node(contig: str) -> str:
    m = _NODE.match(contig)
    return m.group(1) if m else _SAFE.sub("_", contig)


def region_genes(zip_path):
    """locus -> (bgc_id, contig, regionNNN, translation, gene_kind) for every CDS inside a region."""
    alias = {}
    for b in parse_bgcs_from_zip(zip_path):
        key = Path(b.source_gbk).name
        if key in alias:
            raise ValueError(f'IDENTITY_HOLD: region filename is not unique: {key}')
        alias[key] = b
    genes = {}
    for name, rec in read_genbank_records(zip_path, region_only=True):
        b = alias.get(Path(name).name)
        if b is None:
            continue
        region = f"region{int(b.region_number):03d}"
        for f in rec.features:
            if f.type != "CDS":
                continue
            locus, tr = _q(f, "locus_tag"), _q(f, "translation").replace(" ", "")
            if locus and tr:
                observed = (b.bgc_id, b.contig, region, tr, _q(f, 'gene_kind'))
                if locus in genes and genes[locus] != observed:
                    raise ValueError(f'IDENTITY_HOLD: conflicting region records for locus {locus}')
                genes[locus] = observed
    return genes


def genome_translations(zip_path):
    """locus -> (actual full contig, translation), refusing conflicting locus records."""
    out = {}
    for _name, rec in read_genbank_records(zip_path, exclude_regions=True):
        for f in rec.features:
            if f.type == "CDS":
                locus, tr = _q(f, "locus_tag"), _q(f, "translation").replace(" ", "")
                if locus and tr:
                    observed = (rec.id, tr)
                    if locus in out and out[locus] != observed:
                        raise ValueError(f'IDENTITY_HOLD: conflicting whole-genome records for locus {locus}')
                    out[locus] = observed
    return out


def plan(zip_path, strain, loci_rows=None, gene_kind=None):
    """Rows (bgc, contig, region, locus, translation). Loci asked for but found nowhere are returned separately."""
    genes = region_genes(zip_path)
    rows, missing = [], []
    if loci_rows is None:
        for locus in sorted(genes):
            bgc, contig, region, tr, kind = genes[locus]
            if gene_kind and kind != gene_kind:
                continue
            rows.append((bgc, contig, region, locus, tr))
        return rows, missing
    whole = None
    for parts in loci_rows:
        if len(parts) not in (1, 3) or any(not p.strip() for p in parts):
            raise ValueError('IDENTITY_HOLD: loci rows need a locus, or locus + BGC alias + full contig')
        locus = parts[0]
        if locus in genes:
            bgc, contig, region, tr, _kind = genes[locus]
            if len(parts) == 3 and (parts[1], parts[2]) != (bgc, contig):
                raise ValueError(f'IDENTITY_HOLD: supplied assignment conflicts with region record for {locus}')
            rows.append((bgc, contig, region, locus, tr))
            continue
        if len(parts) >= 3:
            whole = genome_translations(zip_path) if whole is None else whole
            if locus in whole:
                if not re.fullmatch(r'BGC\d+', parts[1]) or parts[1] not in {g[0] for g in genes.values()}:
                    raise ValueError(f'IDENTITY_HOLD: outside-region assignment needs a known BGC alias: {locus}')
                actual_contig, translation = whole[locus]
                if parts[2] != actual_contig:
                    raise ValueError(f'IDENTITY_HOLD: supplied contig disagrees with whole-genome record for {locus}')
                rows.append((parts[1], actual_contig, "", locus, translation))
                continue
        missing.append(locus)
    return rows, missing


def query_path(out: Path, strain: str, bgc: str, contig: str, locus: str) -> Path:
    if strain in ('.', '..') or not re.fullmatch(r'[A-Za-z0-9._-]+', strain):
        raise ValueError('IDENTITY_HOLD: invalid strain path component')
    if not re.fullmatch(r'BGC\d+', bgc):
        raise ValueError('IDENTITY_HOLD: invalid BGC path component')
    if any(not token or re.search(r'[\s|>]', token) for token in (contig, locus)):
        raise ValueError('IDENTITY_HOLD: invalid contig or locus header component')
    return out / strain / bgc / f"{bgc}_{short_node(contig)}_{_SAFE.sub('_', locus)}.faa"


def defline(strain, bgc, contig, region, locus, length):
    head = f">{strain}|{bgc}|gene={locus}|node={contig}"
    return head + (f"|region={region}" if region else "") + f"|aa={length}"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--zip", required=True, help="antiSMASH result ZIP of the strain (the zip of record)")
    ap.add_argument("--strain", required=True, help="strain ID written into every defline")
    ap.add_argument("--out", required=True, help="queue root (RID_QUERIES folder); outside the bundle")
    ap.add_argument("--loci", help="file of locus tags, one per line; optional BGC and contig columns (tab)")
    ap.add_argument("--gene-kind", help="keep only CDS of this antiSMASH gene_kind, e.g. biosynthetic")
    ap.add_argument("--write", action="store_true", help="write the files (default: report only)")
    ap.add_argument("--capture-source", action="store_true", help="Opt-in immutable ZIP capture and producer provenance receipt; requires explicit limits")
    ap.add_argument("--max-archive-bytes", type=int)
    ap.add_argument("--max-members", type=int)
    ap.add_argument("--max-total-uncompressed-bytes", type=int)
    ap.add_argument("--expected-sha256", help="Optional caller-asserted expected ZIP digest; never inferred")
    a = ap.parse_args(argv)
    if a.strain in ('.', '..') or not re.fullmatch(r"[A-Za-z0-9._-]+", a.strain):
        sys.stderr.write(f"REFUSED: strain ID {a.strain!r} must be letters, digits, '.', '_' or '-'\n")
        return 2
    out = Path(a.out)
    loci_rows, loci_binding, capture_binding = None, None, None
    receipt_path = out / f"STAGED_{a.strain}.provenance.json"
    try:
        limits = (a.max_archive_bytes, a.max_members, a.max_total_uncompressed_bytes)
        if not a.capture_source and (any(v is not None for v in limits) or a.expected_sha256 is not None):
            raise ValueError('PROVENANCE_HOLD: capture options require --capture-source')
        source = a.zip
        if a.capture_source:
            policy = ArchiveSnapshotPolicy(*limits)
            source = ArchiveSnapshot.capture(a.zip, policy=policy, expected_sha256=a.expected_sha256)
            capture_binding = validate_captured(source, policy=policy, expected_sha256=a.expected_sha256)
            if a.write and (receipt_path.exists() or receipt_path.is_symlink()):
                raise ValueError('PROVENANCE_HOLD: receipt already exists')
        if a.loci:
            loci_bytes = Path(a.loci).read_bytes()
            loci_rows = [line.rstrip("\n").split("\t") for line in loci_bytes.decode('utf-8').splitlines()
                         if line.strip() and not line.startswith("#")]
            loci_binding = {'path': str(Path(a.loci).absolute()), 'sha256': hashlib.sha256(loci_bytes).hexdigest(),
                            'bytes': len(loci_bytes), 'role': 'CALLER_SUPPLIED_SELECTION_OR_ASSIGNMENT'}
        rows, missing = plan(source, a.strain, loci_rows, a.gene_kind)
        targets = [query_path(out, a.strain, bgc, contig, locus) for bgc, contig, _r, locus, _t in rows]
        if any(not t.resolve().is_relative_to(out.resolve()) for t in targets):
            raise ValueError('OUTPUT_HOLD: query target escapes the selected queue root')
    except (OSError, ValueError) as exc:
        sys.stderr.write(f'REFUSED: {exc}\n')
        return 2
    if len(set(targets)) != len(targets):
        sys.stderr.write("REFUSED: two loci map to one query file name\n")
        return 2
    existing = [t for t in targets if t.exists() or t.is_symlink()]
    sys.stdout.write(f"{a.strain}: {len(rows)} queries in {len({r[0] for r in rows})} BGCs; "
                     f"{len(missing)} loci not found; {len(existing)} query files already present\n")
    for locus in missing[:20]:
        sys.stdout.write(f"  not found: {locus}\n")
    if not a.write:
        sys.stdout.write("DRY RUN: nothing written; add --write\n")
        return 0
    if existing:
        sys.stderr.write(f"REFUSED: {len(existing)} query files already exist, e.g. {existing[0]}\n")
        return 2
    assert_output_outside_bundle(out, __file__, kind="query queue")
    out.mkdir(parents=True, exist_ok=True)
    manifest = out / f"STAGED_{a.strain}.tsv"
    if manifest.exists() or manifest.is_symlink():
        sys.stderr.write(f"REFUSED: {manifest} already exists\n")
        return 2
    query_bindings = []
    with manifest.open("x", newline="") as fh:
        w = SafeWriter(fh, delimiter="\t")
        w.writerow(["strain", "bgc_id", "contig", "region", "locus_tag", "aa", "query_file"])
        for (bgc, contig, region, locus, tr), path in zip(rows, targets):
            path.parent.mkdir(parents=True, exist_ok=True)
            query_text = defline(a.strain, bgc, contig, region, locus, len(tr)) + "\n" + tr + "\n"
            if a.capture_source:
                payload = query_text.encode('utf-8')
                with path.open("xb") as qf:
                    qf.write(payload)
                query_bindings.append({'path': str(path.relative_to(out)), 'sha256': hashlib.sha256(payload).hexdigest(),
                    'bytes': len(payload), 'strain': a.strain, 'bgc_id': bgc, 'contig': contig, 'region': region,
                    'locus_tag': locus, 'aa': len(tr),
                    'membership_evidence': 'REGION_RECORD' if region else 'CALLER_ASSIGNED_OUTSIDE_REGION'})
            else:
                with path.open("x") as qf:
                    qf.write(query_text)
            w.writerow([a.strain, bgc, contig, region, locus, len(tr), str(path.relative_to(out))])
    if a.capture_source:
        manifest_bytes = manifest.read_bytes()
        receipt = {'schema': 'sapote.blastp-staging-provenance.v1', 'state': 'PRODUCER_RECEIPT_ONLY',
            'source': {'path': str(Path(a.zip).absolute()), 'sha256': source.input_sha256,
                       'expected_sha256': a.expected_sha256,
                       'version_binding': 'CALLER_EXPECTED_HASH_MATCH' if a.expected_sha256 else 'CONSUMED_BYTES_ONLY'},
            'capture': capture_binding, 'loci': loci_binding, 'gene_kind': a.gene_kind, 'missing_loci': missing,
            'manifest': {'path': manifest.name, 'sha256': hashlib.sha256(manifest_bytes).hexdigest(), 'bytes': len(manifest_bytes)},
            'queries': query_bindings, 'source_completeness': 'NOT_ESTABLISHED',
            'physical_linkage': 'NOT_ESTABLISHED', 'scientific_acceptance': 'NOT_ESTABLISHED',
            'consumer_validation': 'NOT_IMPLEMENTED_BY_THIS_RECEIPT'}
        with receipt_path.open("x", encoding='utf-8') as handle:
            json.dump(receipt, handle, indent=2)
            handle.write("\n")
    sys.stdout.write(f"wrote {len(rows)} query files and {manifest}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
