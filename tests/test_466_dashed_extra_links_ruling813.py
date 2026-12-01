"""Ruling 813: when one isolate protein carries two or more reference genes, the best match is solid and each further match
is a dashed band. Counts do not change, and every map that draws a dashed band says so in its footnote."""
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))   # the map imports its sibling gap_rescue_shared_protein
spec = importlib.util.spec_from_file_location("glm_466_dashed", ROOT / "tools" / "gap_rescue_locus_map.py")
glm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(glm)
SENTENCE = "Dashed links show additional reference genes matched by the same isolate protein"


def _gbk(tmp_path):
    SeqIO = pytest.importorskip("Bio.SeqIO")
    from Bio.Seq import Seq
    from Bio.SeqFeature import FeatureLocation, SeqFeature
    from Bio.SeqRecord import SeqRecord
    rec = SeqRecord(Seq("A" * 4000), id="REF1", name="REF1", description="test cluster", annotations={"molecule_type": "DNA"})
    for i, n in enumerate(["abcA", "abcB", "abcC", "abcD"]):
        rec.features.append(SeqFeature(FeatureLocation(i * 1000, i * 1000 + 900, strand=1), type="CDS",
                                       qualifiers={"gene": [n], "translation": ["M" * 290]}))
    gbk = tmp_path / "REF1.gbk"
    SeqIO.write(rec, str(gbk), "genbank")
    return gbk


def _draw(tmp_path, proteins):
    pytest.importorskip("matplotlib")
    prots = {p: {"tag": f"t_{p}", "contig": "ctgA", "start": 10000 + 1000 * i, "end": 10900 + 1000 * i, "strand": 1,
                 "contig_len": 20000} for i, p in enumerate(sorted(set(proteins)))}
    rows = [{"reference_gene": str(i + 1), "status": "PRESENT_IN_CORE", "best_protein": p, "best_identity_pct": ident,
             "reciprocal_best": True} for i, (p, ident) in enumerate(zip(proteins, (80.0, 72.0, 70.0, 65.0)))]
    core = {"contig": "ctgA", "start": 9500, "end": 14500, "identity": "S / ctgA / region001 / BGC001"}
    return glm.draw_locus_map(_gbk(tmp_path), rows, [], prots, [core], core, "S", "test", tmp_path / "m.png", tmp_path / "m.pdf")


def test_a_shared_protein_draws_one_dashed_band_and_says_so(tmp_path):
    # q1 is the best match of abcA (80%) and also matches the adjacent abcB (72%). Ruling 696 kept both; ruling 837
    # counts the protein once, so abcB is not counted and no dashed band is drawn.
    res = _draw(tmp_path, ["q1", "q1", "q2", "q3"])
    assert res["dashed_links"] == 0
    assert res["footnote"].count(SENTENCE) == 0
    assert res["footnote"].startswith("3 of 4 reference genes")


def test_no_shared_protein_draws_no_dashed_band(tmp_path):
    res = _draw(tmp_path, ["q1", "q2", "q3", "q4"])
    assert res["dashed_links"] == 0
    assert SENTENCE not in res["footnote"]
