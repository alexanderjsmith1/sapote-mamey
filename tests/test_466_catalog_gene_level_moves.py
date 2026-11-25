"""tools/cohort_enzyme_catalog.py --gene-moves: an owner's ruling on single genes, keyed by strain and locus tag, moves
the gene from any category (biosynthetic or not), after the family overrides. Synthetic packages only."""
import json

import pytest

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import cohort_enzyme_catalog as cec  # noqa: E402
from test_465_cohort_enzyme_catalog import P450, cds, cohort, package as _package, read  # noqa: E402,F401

ROK = "biosynthetic-additional (smcogs) SMCOG1108: ROK family protein (E-value: 1e-40, bitscore: 130, seeds: 1)"
REG = "regulatory (smcogs) SMCOG1057: transcriptional regulator, LuxR (E-value: 1e-30, bitscore: 100, seeds: 1)"


def _align_inventory(root):
    import csv
    for path in root.glob('*/package/*_2_inventory.csv'):
        with path.open(newline='') as f:
            reader = csv.DictReader(f)
            fields, rows = reader.fieldnames, list(reader)
        for i, row in enumerate(rows, 1):
            row['Contig'] = 'c'
            row['antiSMASH_Region'] = f'region{i:03d}'
        with path.open('w', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)


def package(root, *args, **kwargs):
    result = _package(root, *args, **kwargs)
    _align_inventory(root)
    return result


@pytest.fixture(autouse=True)
def _bind_imported_cohort(request):
    if 'cohort' in request.fixturenames:
        root, _, _ = request.getfixturevalue('cohort')
        _align_inventory(root)


def moves(root, body):
    p = root / "moves.tsv"
    p.write_text("strain\tlocus_tag\ttarget_category\tnote\n" + body)
    return p


def test_gene_moves_any_category_and_after_family_override(cohort):
    root, gt, gv = cohort
    ov = root / "ov.tsv"
    ov.write_text("family\taction\ttarget_category\nSMCOG1007: cytochrome P450\tmove_family\tother\n")
    mv = moves(root, "X-1\ta2\ttransport\tfamily-moved gene, moved again by gene\n"
                     "X-1\ta3\tregulatory\tNRPS-core gene\n"
                     "X-2\tb2\tregulatory\tsecond strain\n"
                     "X-2\tnot_a_gene\tother\ttag absent\n")
    before = cec.build(gt, root, root / "o0", gv, category_overrides=ov)
    g0 = {r["locus_tag"]: r for r in read(root / "o0" / "ENZYME_GENES.tsv")}
    info = cec.build(gt, root, root / "o1", gv, category_overrides=ov, gene_moves=mv)
    g = {r["locus_tag"]: r for r in read(root / "o1" / "ENZYME_GENES.tsv")}
    assert g0["a3"]["category"] == "NRPS-core" and g0["b2"]["category"] != "regulatory"
    assert (g["a2"]["category"], g["a2"]["category_before_override"], g["a2"]["override"]) == (
        "transport", "tailoring-oxidoreduction", "move_gene")
    assert (g["a3"]["category"], g["a3"]["category_before_override"], g["a3"]["override"]) == (
        "regulatory", "NRPS-core", "move_gene")
    assert (g["b2"]["category"], g["b2"]["override"]) == ("regulatory", "move_gene")
    assert {t for t in g if g[t]["category"] != g0[t]["category"]} == {"a2", "a3", "b2"}
    for t in ("a1", "a4", "b1"):
        assert g[t] == g0[t]
    assert info["genes_moved_by_override"] == {"move_family": 1, "move_gene": 3}
    assert before["genes_moved_by_override"] == {"move_family": 1}
    assert info["gene_moves_listed"] == 4 and info["gene_moves_not_in_run"] == ["X-2\tnot_a_gene"]
    assert info["inputs"]["gene_moves"]["path"] == str(mv) and len(info["inputs"]["gene_moves"]["sha256"]) == 64
    assert before["inputs"]["gene_moves"] is None and before["gene_moves_listed"] == 0


def test_a_non_biosynthetic_gene_moves_where_a_family_override_would_not(tmp_path):
    root = tmp_path / "ws"
    root.mkdir()
    g = package(root, "Z-1", {"BGC001": [cds("r1", ROK, []), cds("r2", REG, [])]})
    (root / "g.tsv").write_text(f"strain\tgene_context\nZ-1\t{g}\n")
    ov = root / "ov.tsv"
    ov.write_text("family\taction\ttarget_category\nSMCOG1057: transcriptional regulator, LuxR\tmove_family\tother\n")
    info0 = cec.build(root / "g.tsv", root, root / "o0", category_overrides=ov, read_top_hits=False)
    g0 = {r["locus_tag"]: r for r in read(root / "o0" / "ENZYME_GENES.tsv")}
    assert g0["r2"]["category"] == "regulatory" and g0["r2"]["override"] == ""  # family override skips non-biosynthetic
    assert info0["genes_moved_by_override"] == {}
    mv = moves(root, "Z-1\tr2\tother\tregulatory gene ruled other\n")
    info = cec.build(root / "g.tsv", root, root / "o1", category_overrides=ov, read_top_hits=False, gene_moves=mv)
    g1 = {r["locus_tag"]: r for r in read(root / "o1" / "ENZYME_GENES.tsv")}
    assert (g1["r2"]["category"], g1["r2"]["category_before_override"], g1["r2"]["override"]) == (
        "other", "regulatory", "move_gene")
    assert g1["r1"] == g0["r1"] and info["genes_moved_by_override"] == {"move_gene": 1}


def test_a_cds_in_two_regions_moves_in_both(tmp_path):
    root = tmp_path / "ws"
    root.mkdir()
    shared = cds("s1", P450, ["p450"])
    g = package(root, "Y-1", {"BGC001": [cds("y1"), shared], "BGC002": [shared, cds("y2")]})
    (root / "g.tsv").write_text(f"strain\tgene_context\nY-1\t{g}\n")
    mv = moves(root, "Y-1\ts1\tother\t\n")
    info = cec.build(root / "g.tsv", root, root / "out", read_top_hits=False, gene_moves=mv)
    rows = [r for r in read(root / "out" / "ENZYME_GENES.tsv") if r["locus_tag"] == "s1"]
    assert len(rows) == 2 and {r["category"] for r in rows} == {"other"}
    assert {r["override"] for r in rows} == {"move_gene"}
    assert info["genes_moved_by_override"] == {"move_gene": 2} and info["gene_moves_not_in_run"] == []


def test_an_excluded_gene_is_reported_not_in_run(cohort):
    root, gt, gv = cohort
    ex = root / "ex.tsv"
    ex.write_text("strain\tcontig\nX-2\tc\n")
    info = cec.build(gt, root, root / "o", gv, exclude_contigs=ex, gene_moves=moves(root, "X-2\tb1\tother\t\n"))
    assert info["gene_moves_not_in_run"] == ["X-2\tb1"] and "move_gene" not in info["genes_moved_by_override"]


def test_gene_moves_refusals(cohort, capsys):
    root, gt, gv = cohort
    for body, msg in (("X-1\ta1\tnowhere\t\n", "target_category"),
                      ("X-1\ta1\tother\t\nX-1\t a1 \tregulatory\t\n", "listed twice"),
                      ("\ta1\tother\t\n", "blank strain")):
        with pytest.raises(cec.CatalogError, match=msg):
            cec.read_gene_moves(moves(root, body))
    bad = root / "cols.tsv"
    bad.write_text("strain\tgene\ttarget_category\nX-1\ta1\tother\n")
    with pytest.raises(cec.CatalogError, match="needs columns"):
        cec.read_gene_moves(bad)
    with pytest.raises(cec.CatalogError, match="not found"):
        cec.read_gene_moves(root / "missing.tsv")
    with pytest.raises(SystemExit) as e:
        cec.main(["--genomes", str(gt), "--root", str(root), "--out", str(root / "o"), "--gene-moves", str(bad)])
    assert e.value.code == 2 and "REFUSED" in capsys.readouterr().err
    assert not (root / "o" / "ENZYME_GENES.tsv").exists()
    assert cec.main(["--genomes", str(gt), "--root", str(root), "--out", str(root / "o2"), "--gene-values", str(gv),
                     "--gene-moves", str(moves(root, "X-1\ta4\tregulatory\t\n"))]) == 0
    info = json.loads((root / "o2" / "RUN_INFO.json").read_text())
    assert info["genes_moved_by_override"] == {"move_gene": 1}
