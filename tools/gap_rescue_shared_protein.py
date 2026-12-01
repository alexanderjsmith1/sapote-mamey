"""gap_rescue_shared_protein.py - one isolate protein counts once.

Ruling 837 (24 Nov, final form "No, count once"), which replaces the narrower ruling 696 test: when the same
isolate protein is the best match (same best_protein) for two or more reference genes, whether in the core region
(PRESENT_IN_CORE) or elsewhere in the genome (MISSING_FOUND_CLEAR, MISSING_FOUND_AMBIGUOUS), the strongest match keeps
its row (highest best_identity_pct; a tie goes to the earlier reference gene). Every other row of that protein is
dropped. There is no identity-gap test, no order test and no exception for modular PKS or NRPS proteins: no modular span
in the saved runs is resolved, so a shared protein counts once.

A dropped row gets status SHARED_WEAKER_MATCH. It is no longer counted as found and gets no ribbon. Two columns say
what it yielded to: shared_protein (the protein) and shared_stronger_gene (the reference gene it matched less well).
The reference order is the order of the reference_gene numbers (g001, g002, ...), or the row order without them.

The function is idempotent and returns new dicts; the input rows are not changed. The same call runs before
gap_rescue.tsv is written and when the gene table and the locus map read a saved table.
"""
from __future__ import annotations

import re

SHARED_STATUS = "SHARED_WEAKER_MATCH"
SHARED_COLS = ["shared_protein", "shared_stronger_gene"]
FOUND_STATUSES = ("PRESENT_IN_CORE", "MISSING_FOUND_CLEAR", "MISSING_FOUND_AMBIGUOUS")
# Kept for callers that still import them; ruling 837 uses neither.
SHARE_MAX_GAP = None
_MODULAR = re.compile(r"\bnrps\b|non-?ribosomal peptide synthet|(?<!type ii )(?<!type iii )\bmodular\b|\btype i (pks|polyketide synthase)\b|\bmodular (pks|polyketide)", re.I)


def _true(v) -> bool:
    return v is True or str(v).strip().lower() in ("true", "1", "yes")


def is_modular(row: dict) -> bool:
    """A modular PKS or NRPS reference gene. Descriptive only under ruling 837: it no longer changes the count."""
    return (_true(row.get("modular_pks"))
            or bool(_MODULAR.search(f"{row.get('reference_gene_kind') or ''} {row.get('reference_product') or ''}")))


def _num(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _gene_label(row: dict) -> str:
    return row.get("name") or row.get("reference_gene") or ""


def apply_one_protein_one_reference_gene(rows) -> list[dict]:
    """rows (gap_rescue.tsv rows, strings or typed) -> the same rows, in the same order, with every weaker match on a
    shared protein set to SHARED_WEAKER_MATCH and given the SHARED_COLS keys. A row already set to SHARED_WEAKER_MATCH
    stays so (idempotence). Other rows are returned as they came."""
    out = [dict(r) for r in rows]
    def key(i):
        try:
            return (0, int(str(out[i].get("reference_gene")).lstrip("g")), i)
        except ValueError:
            return (1, 0, i)
    rank = {i: n for n, i in enumerate(sorted(range(len(out)), key=key))}
    groups: dict[str, list[int]] = {}
    for i, r in enumerate(out):
        if r.get("status") in FOUND_STATUSES and r.get("best_protein"):
            groups.setdefault(r["best_protein"], []).append(i)
    for pid, idx in groups.items():
        if len(idx) < 2:
            continue
        top = min(idx, key=lambda i: (-_num(out[i].get("best_identity_pct")), rank[i]))
        for i in idx:
            if i != top:
                out[i]["status"] = SHARED_STATUS
                out[i]["shared_protein"] = pid
                out[i]["shared_stronger_gene"] = _gene_label(out[top])
    return out


def count_dropped(rows) -> int:
    return sum(1 for r in rows if r.get("status") == SHARED_STATUS)
