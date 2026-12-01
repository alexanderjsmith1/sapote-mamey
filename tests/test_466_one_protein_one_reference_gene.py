"""Ruling 696 tests, updated for ruling 837 (tools/gap_rescue_shared_protein.py).

Ruling 837 replaces the 15-point, order and modular tests of ruling 696: when one protein is the best match of several
reference genes, the strongest keeps it and every other row is dropped (SHARED_WEAKER_MATCH). Tests whose ruling 696
expectation was "kept" now expect "dropped". Counts, the gene table and the ribbons still agree.
"""
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import gap_rescue_shared_protein as sp  # noqa: E402
import gap_rescue_gene_table as gt  # noqa: E402

spec = importlib.util.spec_from_file_location("glm_466_one_protein", ROOT / "tools/gap_rescue_locus_map.py")
glm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(glm)


def _row(i, name, pid, ident, modular=False, status="PRESENT_IN_CORE", kind="biosynthetic", product="enzyme"):
    return {"reference_gene": str(i), "name": name, "reference_product": product, "reference_len_aa": "400",
            "reference_gene_kind": kind, "modular_pks": modular, "status": status, "best_identity_pct": ident,
            "best_coverage_pct": "90", "reciprocal_best": True, "best_protein": pid, "best_locus": f"tag_{pid}",
            "best_len_aa": "410", "best_contig": "core", "partner_verdict": ""}


def _apply(rows):
    return {r["name"]: r["status"] for r in sp.apply_one_protein_one_reference_gene(rows)}


def test_tomaymycin_like_out_of_order_weak_match_is_dropped():
    rows = [_row(1, "tomA", "p1", 80), _row(2, "tomD", "p2", 60), _row(3, "tomB", "p3", 70),
            _row(4, "tomC", "p4", 75), _row(5, "tomE", "p5", 66), _row(6, "tomP", "p2", 37)]
    got = _apply(rows)
    assert got["tomD"] == "PRESENT_IN_CORE"
    assert got["tomP"] == sp.SHARED_STATUS
    assert all(v == "PRESENT_IN_CORE" for k, v in got.items() if k != "tomP")
    dropped = [r for r in sp.apply_one_protein_one_reference_gene(rows) if r["name"] == "tomP"][0]
    assert dropped["shared_protein"] == "p2" and dropped["shared_stronger_gene"] == "tomD"


def test_adjacent_duplicate_within_15_points_is_dropped_under_837():
    got = _apply([_row(1, "a", "p1", 60), _row(2, "b", "p1", 50), _row(3, "c", "p2", 70)])
    assert got == {"a": "PRESENT_IN_CORE", "b": sp.SHARED_STATUS, "c": "PRESENT_IN_CORE"}


def test_adjacent_duplicate_more_than_15_points_weaker_is_dropped():
    got = _apply([_row(1, "a", "p1", 60), _row(2, "b", "p1", 44)])
    assert got["b"] == sp.SHARED_STATUS and got["a"] == "PRESENT_IN_CORE"


def test_tie_goes_to_the_earlier_reference_gene():
    got = _apply([_row(1, "a", "p1", 55), _row(2, "b", "p1", 55)])
    assert got == {"a": "PRESENT_IN_CORE", "b": sp.SHARED_STATUS}
    got = _apply([_row(1, "a", "p1", 55), _row(2, "x", "p9", 50), _row(3, "b", "p1", 55)])
    assert got["b"] == sp.SHARED_STATUS and got["a"] == "PRESENT_IN_CORE"


def test_non_adjacent_modular_pks_pair_within_15_points_is_dropped_under_837():
    rows = [_row(1, "pksA", "p1", 60, modular=True), _row(2, "x", "p2", 70), _row(3, "y", "p3", 70),
            _row(4, "pksB", "p1", 52, modular=True)]
    assert _apply(rows)["pksB"] == sp.SHARED_STATUS
    rows[3] = _row(4, "pksB", "p1", 52, product="non-ribosomal peptide synthetase")
    assert _apply(rows)["pksB"] == sp.SHARED_STATUS


def test_non_adjacent_non_modular_pair_within_15_points_is_dropped():
    rows = [_row(1, "a", "p1", 60), _row(2, "x", "p2", 70), _row(3, "y", "p3", 70), _row(4, "b", "p1", 52)]
    assert _apply(rows)["b"] == sp.SHARED_STATUS


def test_modular_pair_more_than_15_points_apart_is_dropped():
    rows = [_row(1, "pksA", "p1", 70, modular=True), _row(2, "x", "p2", 70), _row(3, "y", "p3", 70),
            _row(4, "pksB", "p1", 50, modular=True)]
    assert _apply(rows)["pksB"] == sp.SHARED_STATUS


def test_found_rows_anywhere_count_once_and_idempotent_and_input_untouched():
    rows = [_row(1, "a", "p1", 60), _row(2, "x", "p2", 70), _row(3, "y", "p3", 70),
            _row(4, "b", "p1", 30, status="MISSING_FOUND_CLEAR"), _row(5, "z", "p5", 40, status="MISSING_NOT_FOUND")]
    before = [dict(r) for r in rows]
    once = sp.apply_one_protein_one_reference_gene(rows)
    assert rows == before and once[3]["status"] == sp.SHARED_STATUS and once[4]["status"] == "MISSING_NOT_FOUND"
    rows[3]["status"] = "PRESENT_IN_CORE"
    once = sp.apply_one_protein_one_reference_gene(rows)
    twice = sp.apply_one_protein_one_reference_gene(once)
    assert once == twice and sp.count_dropped(once) == 1


def test_counts_table_and_ribbons_agree(monkeypatch):
    monkeypatch.setattr(gt, "reference_annotations", lambda gbk: {})
    rows = [_row(1, "tomA", "p1", 80), _row(2, "tomD", "p2", 60), _row(3, "tomB", "p3", 70),
            _row(4, "tomC", "p4", 75), _row(5, "tomE", "p5", 66), _row(6, "tomP", "p2", 37),
            {"reference_gene": "7", "name": "tomZ", "status": "MISSING_NOT_FOUND", "reference_len_aa": "100"}]
    applied = sp.apply_one_protein_one_reference_gene(rows)
    counts = glm.count_summary(applied)
    assert counts["core"] == 5 and counts["core_proteins"] == 5
    assert counts["shared_weaker"] == 1 and counts["other"] == 0 and counts["not_found"] == 1
    assert "matched more strongly to another reference gene" in glm.count_sentence(counts)
    ref = [{"name": r["name"], "product": "enzyme", "kind": "biosynthetic", "s": i, "e": i + .9, "strand": 1}
           for i, r in enumerate(rows)]
    prots = {f"p{n}": {"tag": f"tag_p{n}", "contig": "core", "start": 1000 * n, "end": 1000 * n + 900,
                       "strand": 1, "contig_len": 50000} for n in range(1, 6)}
    drawn = glm.choose(ref, applied, [], prots, "core")[0]
    assert len(drawn) == counts["core"] == 5 and 5 not in {k for k, _, _ in drawn}   # no ribbon for tomP
    table = gt.table_rows(rows, [], "AS-701 / NODE_1 / region001 / BGC001", {}, {})   # raw rows: the table applies it
    by = {t["Reference gene"]: t for t in table}
    assert by["tomP"]["Location"].startswith("matched more strongly to tomD")
    assert by["tomD"]["Location"].endswith("(core)")
    # the written counts file follows the same rule on raw rows
    import csv, tempfile
    with tempfile.TemporaryDirectory() as d:
        res = gt.write_gene_table(Path(d), rows, [], "AS-701 / NODE_1 / region001 / BGC001", "AS-701",
                                  "tomaymycin.gbk", {}, "tomaymycin", None, None, render=False)
        assert res["counts"]["core"] == 5 and res["counts"]["shared_weaker"] == 1
        written = list(csv.DictReader(open(Path(d) / "gene_table_counts.tsv"), delimiter="\t"))[0]
        assert written["core"] == "5"


def test_no_shared_rows_leaves_counts_keys_unchanged():
    rows = [_row(1, "a", "p1", 60), _row(2, "b", "p2", 70)]
    counts = glm.count_summary(sp.apply_one_protein_one_reference_gene(rows))
    assert "shared_weaker" not in counts and counts["core"] == 2


def test_redraw_recomputes_receipt_counts_and_leaves_the_table(tmp_path, monkeypatch):
    import csv, json
    import gap_directed_rescue as gdr
    rows = [_row(1, "tomA", "p1", 80), _row(2, "tomD", "p2", 60), _row(3, "tomB", "p3", 70),
            _row(4, "tomC", "p4", 75), _row(5, "tomE", "p5", 66), _row(6, "tomP", "p2", 37)]
    run = tmp_path / "run"
    run.mkdir()
    cols = list(rows[0])
    with open(run / "gap_rescue.tsv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, delimiter="\t")
        w.writeheader(); w.writerows(rows)
    table = (run / "gap_rescue.tsv").read_bytes()
    (run / "gap_rescue_split_genes.tsv").write_text("reference_gene\tname\n")
    core = "S / NODE_1 / region001 / BGC001"
    (run / "gap_rescue_receipt.json").write_text(json.dumps(
        {"core": core, "reference": "r.gbk", "present_in_core": 6, "missing_found_clear": 0,
         "missing_found_ambiguous": 0, "missing_not_found": 0}))
    monkeypatch.setattr(gdr, "resolve_reference", lambda *a, **k: tmp_path / "r.gbk")
    monkeypatch.setattr(gdr, "draw_locus_map", lambda *a, **k: {})
    gdr.redraw(run, {}, [{"identity": core, "contig": "NODE_1"}], "S", tmp_path)
    rc = json.loads((run / "gap_rescue_receipt.json").read_text())
    assert rc["present_in_core"] == 5 and rc["shared_weaker_match"] == 1
    assert (run / "gap_rescue.tsv").read_bytes() == table            # the saved table is not rewritten
    gdr.redraw(run, {}, [{"identity": core, "contig": "NODE_1"}], "S", tmp_path)   # again: same receipt
    assert json.loads((run / "gap_rescue_receipt.json").read_text()) == rc
