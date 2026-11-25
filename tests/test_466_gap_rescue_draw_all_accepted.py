"""tools/gap_rescue_locus_map.py, gap_directed_rescue.py and locus_figure_pages.py: --draw-all-accepted.

Thesis Ch4 Fig. S3b (AS-958 against loseolamycin, MIBiG BGC0002362) drew 2 of the 7 accepted matches on contigs other
than the core. That reference names one gene (losA), so its cluster genes are the antiSMASH-biosynthetic ones, and three
supported, reciprocal-best matches of kind "other" on contigs already on the map got no ribbon. The opt-in flag gives
those matches their ribbons. Which contigs are drawn, the partner checks and the reciprocal-best guard do not change,
and without the flag every map is drawn exactly as before.
"""
import importlib.util
import sys
from argparse import Namespace
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
spec = importlib.util.spec_from_file_location("gap_rescue_locus_map_466d", ROOT / "tools/gap_rescue_locus_map.py")
glm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(glm)

# Accession-named reference (no curated names): cluster genes are the biosynthetic ones.
REF = [{"name": n, "product": p, "kind": k, "s": i, "e": i + 0.9, "strand": 1} for i, (n, p, k) in enumerate(
    [("ABC00001.1", "synthase", "biosynthetic"), ("ABC00002.1", "hypothetical protein", "other"),
     ("ABC00003.1", "oxidoreductase", "biosynthetic-additional"), ("ABC00004.1", "hypothetical protein", "other"),
     ("ABC00005.1", "kinase", "biosynthetic"), ("ABC00006.1", "transposase", "other"),
     ("ABC00007.1", "hypothetical protein", "other"), ("ABC00008.1", "hypothetical protein", "other")])]


def _prot(tag, contig, start):
    return {"tag": tag, "contig": contig, "start": start, "end": start + 900, "strand": 1, "contig_len": 50000}


PROTS = {"c1": _prot("core_1", "core", 1000), "c2": _prot("core_2", "core", 3000),
         "x3": _prot("x_3", "extra", 1000), "x4": _prot("x_4", "extra", 2500), "x6": _prot("x_6", "extra", 4000),
         "s7": _prot("s_7", "single", 1000), "n8": _prot("n_8", "extra", 6000)}


def _row(status, pid, ident, verdict="SUPPORTED", recip=True):
    return {"status": status, "best_protein": pid, "best_identity_pct": ident, "reciprocal_best": recip,
            "partner_verdict": verdict}


ROWS = [_row("PRESENT_IN_CORE", "c1", 70.0, ""),            # 0 biosynthetic, core
        _row("MISSING_FOUND_CLEAR", "c2", 55.0),            # 1 other, core contig: always drawn
        _row("MISSING_FOUND_CLEAR", "x3", 62.0),            # 2 biosynthetic-additional: pulls "extra" in
        _row("MISSING_FOUND_CLEAR", "x4", 61.0),            # 3 other, on "extra": the Fig. S3b case
        {"status": "MISSING_NOT_FOUND"},                    # 4
        _row("MISSING_FOUND_CLEAR", "x6", 80.0),            # 5 transposase on "extra": mobile, never a ribbon
        _row("MISSING_FOUND_CLEAR", "s7", 48.0, "SINGLE_GENE"),  # 6 other, lone find on its own contig
        _row("MISSING_FOUND_CLEAR", "n8", 45.0, recip=False)]    # 7 other, on "extra", not reciprocal best


def _drawn(**kw):
    drawn, _, order, not_drawn, _ = glm.choose(REF, ROWS, [], PROTS, "core", **kw)
    return {pid for _, pid, _ in drawn}, order, not_drawn


def test_default_is_unchanged_other_genes_off_the_core_get_no_ribbon():
    drawn, order, not_drawn = _drawn()
    assert drawn == {"c1", "c2", "x3"}
    assert order == ["core", "extra"]
    assert not_drawn == 2                    # x4 and the transposase x6
    assert (drawn, order, not_drawn) == _drawn(draw_all_accepted=False)


def test_flag_draws_accepted_matches_on_drawn_contigs():
    drawn, order, not_drawn = _drawn(draw_all_accepted=True)
    assert "x4" in drawn                     # the Fig. S3b case
    assert order == ["core", "extra"]        # no contig added or removed
    assert not_drawn == 1                    # only the transposase


def test_flag_keeps_every_guard():
    drawn, order, _ = _drawn(draw_all_accepted=True)
    assert "x6" not in drawn                 # mobile-element gene
    assert "s7" not in drawn and "single" not in order   # SINGLE_GENE contig is still not pulled in
    assert "n8" not in drawn                 # not reciprocal best: never a match off the core


def test_flag_does_not_let_an_unnamed_gene_pull_in_a_contig():
    rows = [_row("PRESENT_IN_CORE", "c1", 70.0, ""), _row("MISSING_FOUND_CLEAR", "x4", 61.0)]
    for flag in (False, True):
        drawn, _, order, _, _ = glm.choose(REF, rows, [], PROTS, "core", draw_all_accepted=flag)
        assert order == ["core"] and {p for _, p, _ in drawn} == {"c1"}


def test_pair_maps_refuse_the_flag(tmp_path):
    with pytest.raises(ValueError, match="GAP_RESCUE_MAP_DRAW_ALL"):
        glm.draw_locus_map(tmp_path / "x.gbk", [], [], {}, [], {"contig": "a"}, "L", "r", tmp_path / "o.png",
                           partner={"contig": "b"}, draw_all_accepted=True)


def test_rescue_cli_takes_the_flag_with_redraw_only():
    import gap_directed_rescue as gdr
    with pytest.raises(SystemExit) as e:
        gdr.main(["--zip", "x.zip", "--label", "X", "--mibig-dir", ".", "--draw-all-accepted"])
    assert "--draw-all-accepted" in str(e.value)


def test_pages_pass_the_flag_only_when_asked():
    import locus_figure_pages as lfp
    a = Namespace(gecco_dir=None, mibig_dir="m", width="page6.5", trim_kb=2.0, own_key=False, mibig_names=None,
                  gene_names=None, mibig_gecco_dir=None, map_height=None, draw_all_accepted=False)
    r = {"strain": "S", "zip": "z", "run": "r"}
    assert "--draw-all-accepted" not in lfp.map_command(r, a, Path("d"))
    a.draw_all_accepted = True
    assert lfp.map_command(r, a, Path("d"))[-1] == "--draw-all-accepted"


def test_title_keeps_every_size_with_its_unit():
    """Ch4 Fig. S3b printed "…24.3" / "kb shown)": only a size before ")" was protected from a line break."""
    import re
    src = (ROOT / "tools/gap_rescue_locus_map.py").read_text()
    line = next(l for l in src.splitlines() if "a size and its unit never split" in l)
    pat, rep = re.search(r're\.sub\(r"(.+?)", "(.+?)", head\)', line).groups()
    rep = rep.replace("\\\\1", "\\1").replace("\\u00a0", " ")
    head = "Loseolamycin A1 cluster (MIBiG BGC0002362, 24.3 kb; 24.3 kb shown)"
    out = re.sub(pat, rep, head)
    assert " kb" not in out and out.count(" kb") == 2
