"""Card 466_max4_type_mark_superscript: tools/render_max4_tree.R draws the type mark as a superscript T after the strain.

Owner ruling, 13 Nov: a superscript T everywhere (the taxonomy convention), replacing the bracketed "[Type]" tag on tree
tips; Cameron Currie had read "[Type]" as a software note. MAX4_TYPE_MARK=superscript changes the drawing only. The label
data keep the "[Type]" token, which max4_tree_figure.py checks against NCBI fromtype, so which tips carry a T is
unchanged. The T is drawn at the label size, so the 8 pt floor holds. Default (unset or 'bracket'): drawn as before.
Synthetic data only; the drawing tests skip without R.
"""
import csv
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TOOL = ROOT / "tools" / "max4_tree_figure.py"
RENDERER = ROOT / "tools" / "render_max4_tree.R"
TREE = "(((Q1:0.05,R1:0.06):0.02,(R2:0.04,R3:0.05):0.03):0.1,(R4:0.07,R5:0.08):0.1);\n"
LABELS = {"Q1": ("QUERY", "Synthetica sp. Q1"),
          "R1": ("REFERENCE", "Synthetica alpha DSM 1 [Type] [GCF_000000001.1]"),
          "R2": ("REFERENCE", "Synthetica beta X2 [GCF_000000002.1]"),
          "R3": ("REFERENCE", "Synthetica gamma JCM 3 [Type] [GCF_000000003.1]"),
          "R4": ("REFERENCE", "Synthetica delta NRRL B-4 [Type]"),
          "R5": ("REFERENCE", "Synthetica epsilon E5 [GCF_000000005.1]")}


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


M4 = _load(TOOL, "max4_tree_figure_typemark_uut")


def _r_has(*pkgs):
    rs = shutil.which("Rscript")
    if not rs:
        return False
    code = "q(status=as.integer(!all(vapply(c(%s),requireNamespace,TRUE,quietly=TRUE))))" % ",".join(f"'{p}'" for p in pkgs)
    return subprocess.run([rs, "-e", code], capture_output=True).returncode == 0


def test_option_is_listed_and_documented():
    assert "'MAX4_TYPE_MARK'" in RENDERER.read_text() and "TYPE_MARK" in M4.OPTIONS
    rules = (ROOT / "docs" / "FIGURE_HOUSE_RULES.md").read_text()
    assert "superscript T after the strain designation" in rules and "assembly from type material" in rules


def _render(tmp_path, stem, *extra, labels=None):
    tree = tmp_path / "t.treefile"
    tree.write_text(TREE)
    meta = tmp_path / "meta.tsv"
    with meta.open("w", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(["tip", "role", "label_concise", "source_display", "geography_display"])
        for t, (role, lab) in (labels or LABELS).items():
            w.writerow([t, role, lab, "soil", "Chile"])
    rc = M4.main(["render", "--tree", str(tree), "--metadata", str(meta), "--out", str(tmp_path / stem),
                  "--set", "WIDTH=7.5", "--set", "DPI=150", "--set", "MIN_BRANCH=1.0", *extra])
    receipt = json.loads((tmp_path / f"{stem}_receipt.json").read_text())
    assert rc == 0, receipt
    return tmp_path / f"{stem}.pdf"


# The 8 pt floor with the same slack as tools/_min_text_check.check(): some PDF writers report an 8 pt run as 7.999.
FLOOR = 8.0 - 0.05


def _marks(sizes):
    """Count drawn type marks: a capital T standing alone as a word. PDF writers differ in how they split text into
    runs (the T can share a run with the strain before it or the accession after it), so count tokens, not runs."""
    import re
    return len(re.findall(r"(?<![A-Za-z])T(?![A-Za-z])", " ".join(t for _, t in sizes)))


def _sizes(pdf):
    from tools import _min_text_check as mtc
    return mtc.text_sizes(pdf)


@pytest.mark.skipif(not _r_has("ape", "ggtree", "ggplot2", "patchwork", "phangorn"), reason="R tree packages not installed")
def test_default_keeps_the_bracket_and_superscript_draws_a_full_size_t(tmp_path):
    plain = " ".join(t for _, t in _sizes(_render(tmp_path, "bracket")))
    assert "[Type]" in plain
    sup = _sizes(_render(tmp_path, "superscript", "--set", "TYPE_MARK=superscript"))
    text = " ".join(t for _, t in sup)
    assert "[Type]" not in text and "Type" not in text
    assert _marks(sup) >= 3                                         # one T for each of the three [Type] labels
    assert min(s for s, _ in sup) >= FLOOR                          # the T is not shrunk below the floor


@pytest.mark.skipif(not _r_has("ape", "ggtree", "ggplot2", "patchwork", "phangorn"), reason="R tree packages not installed")
def test_unicode_mode_draws_the_t_glyph_inside_the_line(tmp_path):
    sizes = _sizes(_render(tmp_path, "unicode", "--set", "TYPE_MARK=unicode"))
    text = " ".join(t for _, t in sizes)
    assert "[Type]" not in text and text.count("\u1d40") == 3
    assert min(s for s, _ in sizes) >= FLOOR


# A type tip with no strain designation: [Type] opens the text after the italic name (Ch2 SI Fig. S7,
# "Peterkaempfera podocarpi [Type] (GCF_042466665.1)"), with or without an accession after it.
NO_STRAIN = dict(LABELS)
NO_STRAIN["R1"] = ("REFERENCE", "Synthetica alpha [Type] (GCF_000000001.1)")
NO_STRAIN["R4"] = ("REFERENCE", "Synthetica delta [Type]")


@pytest.mark.skipif(not _r_has("ape", "ggtree", "ggplot2", "patchwork", "phangorn"), reason="R tree packages not installed")
@pytest.mark.parametrize("mode", ["unicode", "superscript"])
def test_type_tip_without_a_strain_designation(tmp_path, mode):
    sizes = _sizes(_render(tmp_path, f"nostrain_{mode}", "--set", f"TYPE_MARK={mode}", labels=NO_STRAIN))
    text = " ".join(t for _, t in sizes)
    assert "[Type]" not in text and "Type" not in text
    marks = text.count("ᵀ") if mode == "unicode" else _marks(sizes)
    assert marks >= 3                                                # R1 and R4 (no strain) and R3 (strain)
    assert "GCF_000000001.1" in text                                 # the accession after the mark is kept
    assert min(s for s, _ in sizes) >= FLOOR


def test_unknown_value_is_refused(tmp_path):
    if not _r_has("ape", "ggtree", "ggplot2", "patchwork", "phangorn"):
        pytest.skip("R tree packages not installed")
    with pytest.raises(Exception):
        _render(tmp_path, "bad", "--set", "TYPE_MARK=italic")
