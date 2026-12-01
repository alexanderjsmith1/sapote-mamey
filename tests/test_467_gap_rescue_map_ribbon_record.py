"""The locus map returns, and the run and redraw write, one record per
ribbon it draws (reference gene, isolate protein, identity, solid or dashed band), so a figure can report its ribbons
without re-running the renderer. Drawing and counts are unchanged."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
spec = importlib.util.spec_from_file_location("glm_467_ribbons", ROOT / "tools" / "gap_rescue_locus_map.py")
glm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(glm)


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


def test_record_lists_every_ribbon_drawn(tmp_path):
    res = _draw(tmp_path, ["q1", "q2", "q3", "q4"])
    rec = res["ribbons"]
    assert [r["protein"] for r in rec] == ["t_q1", "t_q2", "t_q3", "t_q4"]
    assert [r["reference_gene"] for r in rec] == ["AbcA", "AbcB", "AbcC", "AbcD"]
    assert all(r["band"] == "solid" for r in rec)
    assert glm.ribbon_summary(rec) == {"ribbons": 4, "solid": 4, "dashed": 0, "proteins_with_ribbon": 4}


def test_record_band_agrees_with_the_drawn_dashed_count(tmp_path):
    # q1 carries abcA (80%) and the adjacent abcB (72%): the drawing makes abcB a dashed band (ruling 813)
    res = _draw(tmp_path, ["q1", "q1", "q2", "q3"])
    s = glm.ribbon_summary(res["ribbons"])
    if res["dashed_links"]:          # the shared-protein rule in force kept the second match: one dashed band
        assert s["dashed"] == res["dashed_links"] == 1
        assert [r["band"] for r in res["ribbons"] if r["protein"] == "t_q1"] == ["solid", "dashed"]
    else:                            # a rule that drops the weaker match (ruling 837): nothing dashed, one ribbon fewer
        assert s["dashed"] == 0 and s["ribbons"] == 3
    assert s["proteins_with_ribbon"] == 3


def test_ribbon_record_matches_the_drawing_loop_best_of_rule():
    ref = [{"name": "abcA", "product": ""}, {"name": "abcB", "product": ""}]
    prots = {"p": {"tag": "t_p", "contig": "c"}}
    rec = glm.ribbon_record([(0, "p", 55.0), (1, "p", 61.0)], ref, prots)
    assert [r["band"] for r in rec] == ["dashed", "solid"]   # the higher identity keeps the solid band, wherever it is listed


def test_write_ribbon_record_file(tmp_path):
    spec2 = importlib.util.spec_from_file_location("gdr_467_ribbons", ROOT / "tools" / "gap_directed_rescue.py")
    gdr = importlib.util.module_from_spec(spec2)
    spec2.loader.exec_module(gdr)
    drawn = {"ribbons": [{"reference_gene": "AbcA", "reference_index": 0, "protein": "t_q1", "contig": "ctgA",
                          "identity_pct": 80.0, "band": "solid"}]}
    gdr.write_ribbon_record(tmp_path, drawn, {"core": "S / ctgA / region001 / BGC001", "reference": "REF1.gbk",
                                              "shared_weaker_match": 2})
    rec = json.loads((tmp_path / "map_ribbons.json").read_text())
    assert rec["counts"] == {"ribbons": 1, "solid": 1, "dashed": 0, "proteins_with_ribbon": 1, "shared_weaker_match": 2}
    assert rec["core"].endswith("BGC001") and rec["ribbons"][0]["protein"] == "t_q1"

