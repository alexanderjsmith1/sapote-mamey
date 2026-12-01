#!/usr/bin/env python3
"""Check a plain-text passage against a JSON list of complete source-bound locus identities.

An optional --passage-strain permits an unambiguous short alias only after its full
identity has appeared. Each invocation is one explicitly selected passage. No text is edited.
This checks supplied identity mappings; it does not establish their scientific correctness.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import sys


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('text', type=Path)
    ap.add_argument('--identities', required=True, type=Path)
    ap.add_argument('--passage-strain')
    args = ap.parse_args(argv)
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from mamey.bgc_citation_gate import check_bound_mentions
        content = args.text.read_bytes()
        index = args.identities.read_bytes()
        identities = json.loads(index)
        if not isinstance(identities, list):
            raise ValueError('IDENTITY_INDEX_HOLD: JSON list required')
        findings = check_bound_mentions(content.decode('utf-8-sig'), identities,
                                        passage_strain=args.passage_strain)
        sys.stdout.write(json.dumps({'findings': findings, 'passage_strain': args.passage_strain,
            'scope': 'selected plain-text passage; supplied identity mappings only',
            'sources': {'text': {'path': str(args.text.absolute()), 'sha256': hashlib.sha256(content).hexdigest()},
                        'identities': {'path': str(args.identities.absolute()), 'sha256': hashlib.sha256(index).hexdigest()}}},
            indent=2) + '\n')
    except (OSError, ValueError, UnicodeError) as exc:
        sys.stderr.write(f'REFUSED: {exc}\n')
        return 2
    return 1 if findings else 0


if __name__ == '__main__':
    raise SystemExit(main())
