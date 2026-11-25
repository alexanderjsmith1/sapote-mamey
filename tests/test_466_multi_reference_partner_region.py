"""A partner contig is drawn as the region that holds its partner genes, not as its first region."""
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
pytest.importorskip("matplotlib")


def _load():
    sys.path.insert(0, str(ROOT / "tools"))
    spec = importlib.util.spec_from_file_location("mrc_partner", ROOT / "tools" / "multi_reference_comparison.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


FOCAL = "NODE_16_length_153696_cov_70.8"
PART = "NODE_10_length_208893_cov_75.8"


def _genome():
    """A focal region on NODE_16 and a partner contig NODE_10 with three regions, genes every 2 kb."""
    prots = {}
    for c, tag, n in ((FOCAL, "ctg16", 20), (PART, "ctg10", 200)):
        for i in range(1, n + 1):
            prots[f"{tag}_{i}"] = {"tag": f"{tag}_{i}", "contig": c, "start": i * 2000, "end": i * 2000 + 1500}
    regions = [
        {"identity": f"AS-677 / {FOCAL} / region001 / BGC008", "contig": FOCAL, "start": 2000, "end": 41500},
        {"identity": f"AS-677 / {PART} / region001 / BGC001", "contig": PART, "start": 88000, "end": 135500},
        {"identity": f"AS-677 / {PART} / region002 / BGC002", "contig": PART, "start": 200000, "end": 240000},
        {"identity": f"AS-677 / {PART} / region003 / BGC003", "contig": PART, "start": 360000, "end": 390000},
    ]
    return prots, regions


def _rescue(tmp_path, tags):
    d = tmp_path / "BGC008_vs_ref"
    d.mkdir()
    rows = ["reference_gene\tname\tstatus\tpartner_verdict\tbest_locus\tbest_contig"]
    rows += [f"{i}\tg{i}\tMISSING_FOUND_CLEAR\tSUPPORTED\t{t}\t{PART}" for i, t in enumerate(tags, 1)]
    (d / "gap_rescue.tsv").write_text("\n".join(rows) + "\n")
    return d


def _partner(segs):
    (seg,) = [s for s in segs if s[0].startswith("NODE_10")]
    return seg


def test_partner_genes_in_region003_draw_region003(tmp_path):
    # The placed Ch5 Fig. S5.C22b case: partner genes ctg10_187 and ctg10_192 lie in region003 (BGC003).
    mrc = _load()
    prots, regions = _genome()
    head, genes = _partner(mrc.locus(prots, regions, _rescue(tmp_path, ["ctg10_187", "ctg10_192"]), "AS-677", "BGC008"))
    assert head == "NODE_10 · BGC003"
    assert {"ctg10_187", "ctg10_192"} <= set(genes)


def test_partner_genes_outside_every_region_draw_the_genes_not_region001(tmp_path):
    # The other 15 placed cases: the partner genes lie in no antiSMASH region of a contig that has one.
    mrc = _load()
    prots, regions = _genome()
    head, genes = _partner(mrc.locus(prots, regions, _rescue(tmp_path, ["ctg10_150", "ctg10_152"]), "AS-677", "BGC008"))
    assert head == "NODE_10 · no region"
    assert {"ctg10_150", "ctg10_152"} <= set(genes)
    span = [prots[g] for g in genes]
    assert min(p["start"] for p in span) >= 300000 - 3000 and max(p["end"] for p in span) <= 305500 + 3000


def test_partner_genes_in_region001_unchanged(tmp_path):
    mrc = _load()
    prots, regions = _genome()
    head, genes = _partner(mrc.locus(prots, regions, _rescue(tmp_path, ["ctg10_50", "ctg10_55"]), "AS-677", "BGC008"))
    assert head == "NODE_10 · BGC001"
    assert genes[0] == "ctg10_44" and genes[-1] == "ctg10_67"


def test_region_with_most_partner_genes_wins_and_ties_keep_contig_order(tmp_path):
    mrc = _load()
    prots, regions = _genome()
    head, _ = _partner(mrc.locus(prots, regions, _rescue(tmp_path, ["ctg10_50", "ctg10_187", "ctg10_190"]), "AS-677", "BGC008"))
    assert head == "NODE_10 · BGC003"
    tie = tmp_path / "tie"
    tie.mkdir()
    head, _ = _partner(mrc.locus(prots, regions, _rescue(tie, ["ctg10_50", "ctg10_187"]), "AS-677", "BGC008"))
    assert head == "NODE_10 · BGC001"


def test_contig_without_region_unchanged(tmp_path):
    mrc = _load()
    prots, regions = _genome()
    regions = [r for r in regions if r["contig"] != PART]
    head, genes = _partner(mrc.locus(prots, regions, _rescue(tmp_path, ["ctg10_150"]), "AS-677", "BGC008"))
    assert head == "NODE_10 · no region"
    assert "ctg10_150" in genes


def test_every_drawn_partner_segment_holds_its_partner_genes(tmp_path):
    mrc = _load()
    prots, regions = _genome()
    for k, tags in enumerate((["ctg10_187"], ["ctg10_150"], ["ctg10_50"], ["ctg10_100", "ctg10_190"])):
        d = tmp_path / f"r{k}"
        d.mkdir()
        _, genes = _partner(mrc.locus(prots, regions, _rescue(d, tags), "AS-677", "BGC008"))
        assert set(genes) & set(tags), tags
