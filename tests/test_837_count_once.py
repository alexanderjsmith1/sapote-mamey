"""Ruling 837: every isolate protein counts once (tools/gap_rescue_shared_protein.py).

The strongest reference match keeps a shared protein in the core region and elsewhere in the genome. Modular PKS and
NRPS proteins have no exception, and an identity gap or the reference order makes no difference.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import gap_rescue_shared_protein as sp  # noqa: E402


def _row(i, name, pid, ident, status="PRESENT_IN_CORE", modular=False, verdict=""):
    return {"reference_gene": str(i), "name": name, "status": status, "best_identity_pct": ident, "best_protein": pid,
            "modular_pks": modular, "reference_gene_kind": "biosynthetic", "reference_product": "enzyme", "partner_verdict": verdict}


def _apply(rows):
    return {r["name"]: r["status"] for r in sp.apply_one_protein_one_reference_gene(rows)}


def test_tripartilactam_like_modular_pks_counts_once():
    # one 3,620-aa PKS matched by five reference PKS genes: only the strongest counts
    rows = [_row(1, "triA1", "ctg108_13", 80.7, modular=True), _row(3, "triA3", "ctg108_13", 56.9, modular=True),
            _row(4, "triA4", "ctg108_13", 46.3, modular=True), _row(5, "triA5", "ctg108_13", 49.9, modular=True),
            _row(6, "triA6", "ctg108_13", 62.5, modular=True)]
    got = _apply(rows)
    assert got["triA1"] == "PRESENT_IN_CORE" and sum(v == sp.SHARED_STATUS for v in got.values()) == 4


def test_actinomycin_like_paired_reference_copies_elsewhere_count_once():
    # a reference with paired gene copies: two reference genes hit the same off-region protein
    rows = [_row(1, "acmrB", "ctg62_35", 89.0, status="MISSING_FOUND_CLEAR"),
            _row(2, "acmX", "ctg62_35", 88.0, status="MISSING_FOUND_CLEAR"),
            _row(3, "acmQ", "ctg62_37", 82.8, status="MISSING_FOUND_CLEAR")]
    got = _apply(rows)
    assert got == {"acmrB": "MISSING_FOUND_CLEAR", "acmX": sp.SHARED_STATUS, "acmQ": "MISSING_FOUND_CLEAR"}


def test_set_aside_row_on_a_shared_protein_counts_once():
    rows = [_row(1, "acmrA", "ctg62_36", 86.2, status="MISSING_FOUND_CLEAR", verdict="PARALOG_FAMILY"),
            _row(2, "acmW", "ctg62_36", 80.0, status="MISSING_FOUND_CLEAR", verdict="PARALOG_FAMILY")]
    out = sp.apply_one_protein_one_reference_gene(rows)
    assert out[1]["status"] == sp.SHARED_STATUS and out[1]["shared_stronger_gene"] == "acmrA"


def test_large_gap_and_out_of_order_make_no_difference():
    near = _apply([_row(1, "a", "p1", 60), _row(2, "b", "p1", 59.9)])
    far = _apply([_row(1, "a", "p1", 60), _row(2, "x", "p2", 70), _row(9, "b", "p1", 20)])
    assert near["b"] == far["b"] == sp.SHARED_STATUS


def test_idempotent_and_not_found_rows_untouched():
    rows = [_row(1, "a", "p1", 60), _row(2, "b", "p1", 50), _row(3, "c", "", 0, status="MISSING_NOT_FOUND")]
    once = sp.apply_one_protein_one_reference_gene(rows)
    assert sp.apply_one_protein_one_reference_gene(once) == once and once[2]["status"] == "MISSING_NOT_FOUND"
    assert sp.count_dropped(once) == 1
