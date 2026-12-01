#!/usr/bin/env python3
"""Read saved gene-table counts for thesis use without rerunning or reclassifying genes.

Each --run needs gap_rescue_receipt.json, gene_table_counts.tsv and gene_table.tsv.
Counts remain the saved renderer partition, including split genes and overlapping partner
set-asides. No counts are added across reference runs. Receipt display identity uses the bundle shared owner without inferring physical linkage.
Contig labels are read ONLY from
Location; these are display labels and do not establish full contig identity.
Use --out <new.json> to retain a source-hash-bound record, or omit it for stdout.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from pathlib import Path

# Use this bundle's shared display contract, including when launched from another cwd.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mamey.exact_identity import ExactLocusIdentityError, exact_locus_display

REQUIRED = ('reference_genes', 'core', 'core_proteins', 'clear', 'ambiguous',
            'not_found', 'other', 'set_aside', 'split')
PARTITION = ('core', 'clear', 'ambiguous', 'not_found', 'other')
FILES = ('gap_rescue_receipt.json', 'gene_table_counts.tsv', 'gene_table.tsv')


def _receipt_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'IDENTITY_HOLD: duplicate receipt field {key!r}')
        result[key] = value
    return result


def _rows(data: bytes, name: str, *, required=()) -> list[dict]:
    import io
    try:
        reader = csv.DictReader(io.StringIO(data.decode('utf-8-sig')), delimiter='\t', strict=True)
        fields = reader.fieldnames or []
        if not fields or len(fields) != len(set(fields)):
            raise ValueError(f'TABLE_HOLD: {name}: missing or duplicate columns')
        if any(not field.strip() or field != field.strip() for field in fields):
            raise ValueError(f'TABLE_HOLD: {name}: blank or padded column name')
        if not set(required).issubset(fields):
            raise ValueError(f'TABLE_HOLD: {name}: required columns are missing')
        rows = list(reader)
    except csv.Error as exc:
        raise ValueError(f'TABLE_HOLD: {name}: invalid TSV quoting: {exc}') from exc
    if any(None in r or any(v is None for v in r.values()) for r in rows):
        raise ValueError(f'TABLE_HOLD: {name}: row width differs from header')
    return rows


def location_labels(location: str) -> tuple[list[str], bool]:
    """Read the gene-table writer's display grammar, never the positional Contig cell."""
    first = location.split(';', 1)[0].strip()
    if first == 'not found' or first.startswith('matched more strongly to '):
        return [], True
    fragments = [first.removeprefix('split across ')]
    for match in re.finditer(r'(?:also a clear )?split across ([^;]+)', location):
        fragments.append(match.group(1))
    labels = set()
    for fragment in fragments:
        for piece in fragment.split(' + '):
            found = re.fullmatch(r'(?:BGC\d+, )?([^\s,;]+)(?: \(core\)|, same contig, outside the region|, other contig|, no antiSMASH region, other contig)?', piece.strip())
            if not found:
                return sorted(labels), False
            labels.add(found.group(1))
    return sorted(labels), True


def read_run(folder: Path) -> dict:
    folder = Path(folder)
    # Hash the same bytes that are parsed, so a later file change cannot alter the binding.
    data = {name: (folder / name).read_bytes() for name in FILES}
    receipt = json.loads(data[FILES[0]], object_pairs_hook=_receipt_object)
    if not isinstance(receipt, dict):
        raise ValueError('IDENTITY_HOLD: receipt must be an object')
    identity = receipt.get('core')
    parts = identity.split(' / ') if isinstance(identity, str) else []
    if (len(parts) != 4 or any(not p.strip() or p != p.strip() or p.lower() in {'unknown', 'none', 'na', 'n/a', '-'} for p in parts)
            or not re.fullmatch(r'region\d+', parts[2]) or not re.fullmatch(r'BGC\d+', parts[3])):
        raise ValueError('IDENTITY_HOLD: a receipt-bound four-part identity is required')
    try:
        checked_identity = exact_locus_display(*parts)
    except ExactLocusIdentityError as exc:
        raise ValueError(f'IDENTITY_HOLD: {exc}') from exc
    if checked_identity != identity:
        raise ValueError('IDENTITY_HOLD: receipt identity requires normalization')
    count_rows = _rows(data[FILES[1]], FILES[1])
    if len(count_rows) != 1:
        raise ValueError('COUNTS_HOLD: exactly one saved count row is required')
    raw = count_rows[0]
    if any(key not in raw for key in REQUIRED):
        raise ValueError('COUNTS_HOLD: required counts are missing')
    counts = {}
    for key, value in raw.items():
        if not re.fullmatch(r'\d+', value or ''):
            raise ValueError(f'COUNTS_HOLD: {key} is not a nonnegative integer')
        counts[key] = int(value)
    n = counts['reference_genes']
    # STATUS_ORDER in the producer treats shared-weaker rows as a separate category.
    if sum(counts[k] for k in PARTITION) + counts.get('shared_weaker', 0) != n:
        raise ValueError('COUNTS_HOLD: saved reference-gene partition does not sum to denominator')
    if any(v > n for v in counts.values()) or counts['core_proteins'] > counts['core']:
        raise ValueError('COUNTS_HOLD: a subset exceeds its denominator')
    if counts.get('core_crossing', 0) > counts['core']:
        raise ValueError('COUNTS_HOLD: crossing subset exceeds its parent')
    table = _rows(data[FILES[2]], FILES[2], required=('Location', 'Reference gene'))
    if len(table) != n:
        raise ValueError('TABLE_HOLD: table length/schema disagrees with saved denominator')
    labels, held = set(), []
    for number, row in enumerate(table, 1):
        found, known = location_labels(row['Location'])
        labels.update(found)
        if not known:
            held.append(number)
    return {'identity': identity, 'reference': receipt.get('reference', ''),
            'reference_name': receipt.get('reference_name', ''), 'counts': counts,
            'count_scope': 'saved renderer partition; partner set_aside is overlapping, not additive',
            'location_contig_labels': sorted(labels),
            'location_contig_label_count': None if held else len(labels),
            'location_hold_rows': held,
            'contig_scope': 'Location display labels only; not a full-contig identity inventory',
            'sources': {name: {'path': str((folder / name).absolute()),
                              'sha256': hashlib.sha256(content).hexdigest()}
                        for name, content in data.items()}}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--run', type=Path, action='append', required=True)
    ap.add_argument('--out', type=Path)
    args = ap.parse_args(argv)
    try:
        if args.out and args.out.resolve().is_relative_to(Path(__file__).resolve().parents[1]):
            raise ValueError('OUTPUT_HOLD: output must lie outside the bundle')
        result = {'schema_version': 1, 'runs': [read_run(p) for p in args.run]}
        text = json.dumps(result, indent=2, ensure_ascii=False) + '\n'
        if args.out:
            # Exclusive creation also protects a source, existing result or symlink target.
            with args.out.open('x', encoding='utf-8') as fh:
                fh.write(text)
        else:
            sys.stdout.write(text)
    except (OSError, ValueError, UnicodeError) as exc:
        sys.stderr.write(f'REFUSED: {exc}\n')
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
