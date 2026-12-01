"""Card 466_bioassay_a04_genus_labels: A04 (Candida vs MRSA) takes --point-labels genus, as A03 does.

Every isolate with a 16S genus is labelled. Labels of points near the 0% MRSA row sit in a row of slots below the axis
and labels of points near the 0% Candida column in a column of slots left of it, each slot packed as close to its own
point as the spacing allows, with leader lines that do not cross. Synthetic data only.
"""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "tools" / "bioassay_a04.R").read_text()
PAPER = (ROOT / "mamey" / "bioassay_paper.py").read_text()


def test_genus_mode_is_selected_by_the_cli_option():
    assert 'identical(cfg$point_labels, "genus")' in SRC
    assert "genus = ifelse(d$genus!=\"Unassigned\" & d$x>=12 & d$y>=12" in SRC   # only interior points are repelled
    assert "nonzero, none, genus or uncrowded" in SRC


def test_edge_labels_are_not_repelled_and_leaders_go_under_the_points():
    assert "pack1d(grow$x" in SRC and "pack1d(gcol$y" in SRC
    assert 'inherits(l$geom, "GeomPoint")' in SRC and "append(p$layers, segs, after = ip - 1)" in SRC


def test_genus_mode_repel_is_iteration_bound():
    m = re.search(r'\{if \(lab_mode == "genus"\)\s*\n\s*#[^\n]*\n\s*geom_text_repel\((.*?)\)\n', SRC, re.S)
    assert m, "genus-mode repel layer not found"
    assert "max.time=Inf" in m.group(1) and "max.iter=5e4" in m.group(1)   # iteration-bound (card 466_bioassay_repel_iteration_bound)


def test_caption_names_the_genus_labels():
    assert "'genus': ' Labelled points: every isolate with a 16S genus." in PAPER
    assert "a.point_labels if a.point_labels in ('genus', 'uncrowded') else profile.get('a04_point_labels')" in PAPER


def _slot_block():
    m = re.search(r"\npack1d <- function.*?\n}\n(?=grow <- gcol <- NULL)", SRC, re.S)
    assert m, "pack1d/uncross block not found"
    return m.group(0)


@pytest.mark.skipif(shutil.which("Rscript") is None, reason="Rscript not available")
def test_slots_keep_spacing_bounds_and_uncrossed_leaders(tmp_path):
    script = tmp_path / "slots.R"
    script.write_text(
        _slot_block() +
        "s <- 3; lo <- -25; hi <- 115\n"
        "t <- sort(c(rep(0, 12), 1, 2, 30, 31, 31.5, 60, 90, 99, 99, 100))\n"
        "p <- pack1d(t, s, lo, hi)\n"
        "stopifnot(length(p) == length(t), all(diff(p) >= s - 1e-9), min(p) >= lo - 1e-9, max(p) <= hi + 1e-9)\n"
        "stopifnot(abs(mean(p[t == 0]) - 0) < 5)            # the pile at 0 is centred near its points\n"
        "stopifnot(abs(p[t == 60] - 60) < 1e-9)              # a lone label stays on its point\n"
        "q <- pack1d(sort(runif(200, 0, 100)), 3, 0, 100)    # too many for the span: even spacing\n"
        "stopifnot(abs(diff(range(q)) - 100) < 1e-9)\n"
        "set.seed(4); n <- 40; px <- sort(runif(n, 0, 100)); py <- runif(n, 0, 11.9)\n"
        "sx <- pack1d(px, 2.5, -25, 115); sy <- rep(-12, n)\n"
        "o <- uncross(px, py, sx, sy); px <- px[o]; py <- py[o]\n"
        "side <- function(ax, ay, bx, by, cx, cy) sign((cy - ay) * (bx - ax) - (by - ay) * (cx - ax))\n"
        "k <- 0; for (i in 1:(n-1)) for (j in (i+1):n) {\n"
        "  if (side(px[i],py[i],sx[i],sy[i],px[j],py[j]) * side(px[i],py[i],sx[i],sy[i],sx[j],sy[j]) < 0 &&\n"
        "      side(px[j],py[j],sx[j],sy[j],px[i],py[i]) * side(px[j],py[j],sx[j],sy[j],sx[i],sy[i]) < 0) k <- k + 1 }\n"
        "stopifnot(k == 0); cat('ok\\n')\n")
    r = subprocess.run(["Rscript", str(script)], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0 and "ok" in r.stdout, r.stderr
