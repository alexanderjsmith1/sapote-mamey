"""Card 466_placement_display_type_mark_superscript: 16S placement trees draw the type mark as a superscript T.

Owner ruling, 13 Nov 08:26: a superscript T for type strains everywhere, in place of the bracketed tag. The sister card
466_max4_type_mark_superscript does this for genome trees (render_max4_tree.R). This card does it for placement trees:
tools/placement_display.py gains --type-mark {bracket,superscript,unicode} and passes it to tools/ggtree_rect_heatmap.R
as GG_TYPE_MARK. The label data keep the '(T)' token in every mode (written only from record.is_type), so which tips
carry a T is unchanged. The default, bracket, draws as before. Synthetic data only; the drawing tests skip without R.
"""
import csv
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TOOL = ROOT / "tools" / "placement_display.py"
RENDERER = ROOT / "tools" / "ggtree_rect_heatmap.R"
SUP_T = "ᵀ"


def test_option_is_offered_and_wired():
    help_text = subprocess.run([sys.executable, str(TOOL), "--help"], capture_output=True, text=True).stdout
    assert "--type-mark" in help_text and "superscript" in help_text and "unicode" in help_text
    assert "GG_TYPE_MARK=args.type_mark" in TOOL.read_text()
    src = RENDERER.read_text()
    assert 'Sys.getenv("GG_TYPE_MARK", "bracket")' in src and "GG_TYPE_MARK_UNKNOWN" in src


def test_caption_key_names_the_drawn_mark():
    from tools import placement_display as display
    rows = [{"role": "reference", "label": "Example alpha DSM 1 (T)"}, {"role": "query", "label": "AS-1"}]
    assert display.type_key(rows) == "; (T), type strain"
    assert display.type_key(rows, "bracket") == "; (T), type strain"
    assert display.type_key(rows, "superscript") == f"; {SUP_T}, type strain"
    assert display.type_key(rows, "unicode") == f"; {SUP_T}, type strain"
    assert display.type_key([{"role": "reference", "label": "Example beta X2"}], "superscript") == ""
    with pytest.raises(ValueError):
        display.type_key(rows, "stars")


def _r_ok():
    rs = shutil.which("Rscript")
    return bool(rs) and subprocess.run([rs, "-e", "q(status=as.integer(!requireNamespace('ggtree',quietly=TRUE)))"],
                                       capture_output=True).returncode == 0


def _label_exprs(labels, mark):
    """Run the renderer's own label block (TYPE_MARK BEGIN .. the .italicize helper) on synthetic labels."""
    src = RENDERER.read_text()
    block = src[src.index("# .466 GG_TYPE_MARK (TYPE_MARK BEGIN)"):src.index("# TYPE_MARK END")]
    ital = re.search(r"  \.q <- function.*?\n  \.italicize <- function\(s, bold = FALSE\) \{.*?\n  \}\n", src, re.S).group(0)
    code = ("md <- data.frame(disp = c(%s), stringsAsFactors = FALSE)\n" % ",".join(
        '"%s"' % l.replace('"', '\\"') for l in labels)) + block + ital + (
        "out <- vapply(md$disp, .italicize, '', USE.NAMES = FALSE)\n"
        "invisible(lapply(out, function(x) parse(text = x)))\n"
        "writeLines(out)\n")
    env = dict(os.environ, GG_TYPE_MARK=mark, GG_ITALIC="1")
    res = subprocess.run([shutil.which("Rscript"), "-e", code], capture_output=True, text=True, env=env)
    assert res.returncode == 0, res.stderr
    return res.stdout.splitlines()


LABELS = ["Example alpha DSM 1 (T) (NR_999970.1)",   # strain, mark, accession
          "Example beta (T) (NR_999971.1)",          # no strain designation: mark right after the italic species
          "Example gamma JCM 3 (T)",                 # mark at the end
          "Example delta X4 (NR_999973.1)",          # no mark
          "Example eps E5 (T) (also F6 (T))"]        # merged representative, two marks


@pytest.mark.skipif(not _r_ok(), reason="needs R with ggtree")
def test_superscript_labels_parse_and_carry_no_bracket():
    out = _label_exprs(LABELS, "superscript")
    assert len(out) == 5
    assert all("(T)" not in e for e in out)
    assert [e.count('^displaystyle("T")') for e in out] == [1, 1, 1, 0, 2]
    assert out[1].startswith('italic("Example beta")^displaystyle("T")')   # no "*" before the T: bound to the species
    assert out[3] == 'italic("Example delta")*" X4 (NR_999973.1)"'          # an unmarked label is drawn as before


@pytest.mark.skipif(not _r_ok(), reason="needs R with ggtree")
def test_unicode_and_default_modes():
    uni = _label_exprs(LABELS, "unicode")
    assert all("(T)" not in e for e in uni) and sum(e.count(SUP_T) for e in uni) == 5
    assert "DSM 1" + SUP_T + " (NR_999970.1)" in uni[0]
    default = _label_exprs(LABELS, "bracket")
    assert sum(e.count("(T)") for e in default) == 5 and SUP_T not in "".join(default)


@pytest.mark.skipif(not _r_ok(), reason="needs R with ggtree")
def test_unknown_mark_is_refused():
    src = RENDERER.read_text()
    block = src[src.index("# .466 GG_TYPE_MARK (TYPE_MARK BEGIN)"):src.index("# TYPE_MARK END")]
    env = dict(os.environ, GG_TYPE_MARK="stars", GG_ITALIC="1")
    res = subprocess.run([shutil.which("Rscript"), "-e", 'md <- data.frame(disp="a b")\n' + block],
                         capture_output=True, text=True, env=env)
    assert res.returncode != 0 and "GG_TYPE_MARK_UNKNOWN" in res.stderr


@pytest.mark.skipif(not _r_ok(), reason="needs R with ggtree")
def test_end_to_end_superscript_keeps_token_in_data_and_draws_t(tmp_path, monkeypatch):
    pytest.importorskip("Bio.Phylo")
    from tests.test_452_rect02_shipping import toy_run
    from tools import placement_display as display
    from tools import _placement_report_metadata as meta_mod
    run, _ = toy_run(tmp_path, monkeypatch)
    real = meta_mod.reviewed_type_map

    def one_type_tip(paths, tip_labels, **kw):   # stands in for a reviewed role table: one exact tip is a type reference
        res = real(paths, tip_labels, **kw)
        res["roles"]["Example_alpha_NR_999970.1"] = {"role": "type_reference"}
        return res
    monkeypatch.setattr(meta_mod, "reviewed_type_map", one_type_tip)
    out = tmp_path / "display"
    monkeypatch.setenv("GG_SVG", "1")
    args = [str(run), "--name", "toy", "--group", "Example", "--host-table", str(run / "hosts.tsv"),
            "--ref-source-db", str(run / "refs.sqlite"), "--label-style", "short", "--keep-all-references",
            "--type-mark", "superscript", "--out", str(out)]
    assert display.main(args) == 0
    meta = list(csv.DictReader((out / "toy_display_meta.tsv").open(), delimiter="\t"))
    assert sum("(T)" in r["label"] for r in meta) == 1   # the data keep the token: one type tip
    svg = "".join(p.read_text() for p in out.glob("toy_rect02*.svg"))
    assert svg and "(T)" not in svg and re.search(r">T</text>", svg)
    assert f"{SUP_T}, type strain" in (out / "CAPTION.md").read_text()
