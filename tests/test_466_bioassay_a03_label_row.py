"""Card 466_bioassay_a03_label_row: the A03 labels near the 0% MRSA row sit in a fixed row of slots.

Bee Fig. S20d, 12 Nov: about 45 labels repelled into one band touched in the PNG, and the PNG and SVG laid them out
differently (ggrepel runs once per saved file). The row now reuses the a04_label_column method of bioassay_a04.R:
evenly spaced slots, one per label, with leader lines that do not cross. Synthetic data only.
"""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "tools" / "bioassay_a03.R").read_text()


def test_low_row_is_not_repelled():
    assert 'y<12, strain, "")' not in SRC          # the old repelled bottom layer is gone
    assert SRC.count("geom_text_repel") - SRC.count("if(label_uncrowded) ggrepel::geom_text_repel") == 1       # only the upper labels are still repelled
    assert "a04_label_column" in SRC


def test_leader_lines_drawn_under_points():
    assert SRC.index("geom_segment(data=lrow") < SRC.index("geom_point(aes(shape=group)")


def _row_block():
    m = re.search(r"\nlrow <- NULL\n.*?\n}\n(?=p <- ggplot)", SRC, re.S)
    assert m, "label-row block not found"
    return m.group(0)


@pytest.mark.skipif(shutil.which("Rscript") is None, reason="Rscript not available")
def test_slots_are_even_and_leader_lines_do_not_cross(tmp_path):
    script = tmp_path / "row.R"
    script.write_text(
        "set.seed(4)\n"
        "n <- 45; d <- data.frame(x=c(rep(0,4), sort(runif(n-4, 2, 95))), y=c(rep(0,4), runif(n-4, 0, 11.9)),\n"
        "  strain=sprintf('SYN-%02d', 1:n), genus='GenusA')\n"
        "d <- rbind(d, data.frame(x=50, y=60, strain='SYN-UP', genus='GenusA'), data.frame(x=30, y=3, strain='SYN-U', genus='Unassigned'))\n"
        "label_genus <- TRUE\n"
        + _row_block() +
        "stopifnot(nrow(lrow) == n, !('SYN-UP' %in% lrow$strain), !('SYN-U' %in% lrow$strain))\n"
        "stopifnot(all(abs(diff(diff(lrow$lx))) < 1e-9))\n"
        "k <- 0; for (i in 1:(n-1)) for (j in (i+1):n) {\n"
        "  side <- function(ax, ay, bx, by, cx, cy) sign((cy - ay) * (bx - ax) - (by - ay) * (cx - ax))\n"
        "  p <- c(lrow$x[i], lrow$y[i], lrow$lx[i]); q <- c(lrow$x[j], lrow$y[j], lrow$lx[j])\n"
        "  if (side(p[1],p[2],p[3],-12,q[1],q[2]) * side(p[1],p[2],p[3],-12,q[3],-12) < 0 &&\n"
        "      side(q[1],q[2],q[3],-12,p[1],p[2]) * side(q[1],q[2],q[3],-12,p[3],-12) < 0) k <- k + 1 }\n"
        "stopifnot(k == 0); cat('ok\\n')\n")
    r = subprocess.run(["Rscript", str(script)], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0 and "ok" in r.stdout, r.stderr
