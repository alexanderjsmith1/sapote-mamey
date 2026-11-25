"""Protein-space pages: the lowest-identity tier (iso_low, best match < --label-below) is drawn last, so a point in it is never
hidden under 70-85 % or >= 85 % points (Ch5 Figs. 5.12 and 5.15 hid one each). Only the draw order changes: the other layers
keep their old relative order, and the legend order (lv) is untouched.

Each test runs the draw-order line itself, taken from the R script, in Rscript on a synthetic layer column."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ["tools/protein_pcoa_page.R", "tools/protein_pcoa_render.R"]
RSCRIPT = shutil.which("Rscript")
OLD_ORDER = ["ref", "mibig", "iso_low", "iso_mid", "iso_high", "iso_unknown"]   # the factor levels (lv) both scripts use


def order_expr(rel):
    """The expression inside pts[ ... , ] on the script's draw-order line (the one that also sets the factor levels)."""
    lines = [ln for ln in (ROOT / rel).read_text().splitlines() if "factor(pts$layer, levels = lv)" in ln and "pts <- pts[" in ln]
    assert len(lines) == 1, (rel, len(lines))
    m = re.search(r"pts <- pts\[(.+), \]", lines[0])
    assert m, lines[0]
    return m.group(1)


def drawn(rel, layers):
    """Layers in drawing order after the script's own line runs on a data frame with these layers."""
    lv = [x for x in OLD_ORDER if x in layers]
    r = ("pts <- data.frame(layer = c(%s), stringsAsFactors = FALSE)\n" % ", ".join(f'"{x}"' for x in layers)
         + "lv <- c(%s)\n" % ", ".join(f'"{x}"' for x in lv)
         + "pts$layer <- factor(pts$layer, levels = lv); pts <- pts[%s, , drop = FALSE]\n" % order_expr(rel)
         + 'cat(as.character(pts$layer), sep = "\\n")\n')
    out = subprocess.run([RSCRIPT, "--vanilla", "-e", r], capture_output=True, text=True, check=True).stdout
    return out.split()


MIXED = ["iso_high", "iso_low", "ref", "iso_mid", "mibig", "iso_low", "iso_high", "ref", "iso_mid", "iso_unknown"]


@pytest.mark.skipif(RSCRIPT is None, reason="Rscript not installed")
@pytest.mark.parametrize("rel", SCRIPTS)
def test_low_tier_is_drawn_last(rel):
    got = drawn(rel, MIXED)
    first_low = got.index("iso_low")
    assert all(x == "iso_low" for x in got[first_low:]), got   # nothing is drawn over a < 70 % point


@pytest.mark.skipif(RSCRIPT is None, reason="Rscript not installed")
@pytest.mark.parametrize("rel", SCRIPTS)
def test_other_layers_keep_their_order(rel):
    got = [x for x in drawn(rel, MIXED) if x != "iso_low"]
    want = [x for x in OLD_ORDER if x != "iso_low"]
    assert [x for i, x in enumerate(got) if i == 0 or got[i - 1] != x] == want, got


@pytest.mark.skipif(RSCRIPT is None, reason="Rscript not installed")
@pytest.mark.parametrize("rel", SCRIPTS)
def test_page_without_low_tier_is_unchanged(rel):
    layers = ["iso_high", "ref", "iso_mid", "mibig", "iso_high", "ref"]
    got = drawn(rel, layers)
    assert got == sorted(layers, key=OLD_ORDER.index), got   # the old order exactly: such pages render as before


@pytest.mark.parametrize("rel", SCRIPTS)
def test_legend_order_still_starts_with_low_tier(rel):
    """The draw order moved, not the key: lv still lists iso_low before iso_mid and iso_high."""
    text = (ROOT / rel).read_text()
    m = re.search(r'lv <- (?:intersect\()?c\(([^)]*)\)', text)
    assert m, rel
    lv = re.findall(r'"([a-z_]+)"', m.group(1))
    assert lv.index("iso_low") < lv.index("iso_mid") < lv.index("iso_high"), lv
