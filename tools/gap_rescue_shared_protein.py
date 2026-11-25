"""gap_rescue_shared_protein.py - one isolate protein stands for one reference gene.

Ruling 696: "drop weak out-of-order matches". When the same isolate protein is the best match
(status PRESENT_IN_CORE, same best_protein) for two or more reference genes, the strongest match keeps its row
(highest best_identity_pct; a tie goes to the earlier reference gene). Every other row of that protein is dropped when

  (a) its identity is more than SHARE_MAX_GAP (15) points below the strongest, or
  (b) its reference gene is not adjacent (|index difference| > 1) to the strongest match's reference gene.

Test (b) does not apply when either reference gene is a modular PKS or NRPS gene (modular_pks true, or the gene kind or
product names an NRPS or a type I or modular PKS); test (a) always applies.

A dropped row gets status SHARED_WEAKER_MATCH. It is no longer counted as found and gets no ribbon. Two columns say
what it yielded to: shared_protein (the protein) and shared_stronger_gene (the reference gene it matched less well).
The reference order is the order of the reference_gene numbers (g001, g002, ...), or the row order without them.

The function is idempotent and returns new dicts; the input rows are not changed. The same call runs before
gap_rescue.tsv is written and when the gene table and the locus map read a saved table.
"""
from __future__ import annotations

import re

SHARED_STATUS = "SHARED_WEAKER_MATCH"
SHARE_MAX_GAP = 15.0
SHARED_COLS = ["shared_protein", "shared_stronger_gene"]
# type II and type III PKS genes are single-domain enzymes, not assembly lines: they do not waive the order test
_MODULAR = re.compile(r"\bnrps\b|non-?ribosomal peptide synthet|(?<!type ii )(?<!type iii )\bmodular\b|\btype i (pks|polyketide synthase)\b|\bmodular (pks|polyketide)", re.I)


def _true(v) -> bool:
    return v is True or str(v).strip().lower() in ("true", "1", "yes")


def is_modular(row: dict) -> bool:
    """A modular PKS or NRPS reference gene: the row's modular_pks flag, or its kind or product names one."""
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
    """rows (gap_rescue.tsv rows, strings or typed) -> the same rows, in the same order, with each weaker shared match
    set to SHARED_WEAKER_MATCH and given the SHARED_COLS keys. Other rows are returned as they came (a missing
    SHARED_COLS key reads as blank in the writer)."""
    out = [dict(r) for r in rows]
    def key(i):
        try:
            return (0, int(str(out[i].get("reference_gene")).lstrip("g")), i)
        except ValueError:
            return (1, 0, i)
    rank = {i: n for n, i in enumerate(sorted(range(len(out)), key=key))}
    groups: dict[str, list[int]] = {}
    for i, r in enumerate(out):
        if r.get("status") == "PRESENT_IN_CORE" and r.get("best_protein"):
            groups.setdefault(r["best_protein"], []).append(i)
    for pid, idx in groups.items():
        if len(idx) < 2:
            continue
        top = min(idx, key=lambda i: (-_num(out[i].get("best_identity_pct")), rank[i]))
        for i in idx:
            if i == top:
                continue
            weaker_by = _num(out[top].get("best_identity_pct")) - _num(out[i].get("best_identity_pct"))
            modular = is_modular(out[i]) or is_modular(out[top])
            out_of_order = abs(rank[i] - rank[top]) > 1 and not modular
            if weaker_by > SHARE_MAX_GAP or out_of_order:
                out[i]["status"] = SHARED_STATUS
                out[i]["shared_protein"] = pid
                out[i]["shared_stronger_gene"] = _gene_label(out[top])
    return out


def count_dropped(rows) -> int:
    return sum(1 for r in rows if r.get("status") == SHARED_STATUS)
