"""An 'uncrowded' label mode for the A03 and A04 scatters."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_cli_accepts_uncrowded():
    src = (ROOT / "mamey/bioassay_paper.py").read_text()
    assert "choices=('default','genus','uncrowded')" in src


def test_both_renderers_have_the_mode():
    assert 'identical(cfg$point_labels,"uncrowded")' in (ROOT / "tools/bioassay_a03.R").read_text()
    a04 = (ROOT / "tools/bioassay_a04.R").read_text()
    assert "uncrowded = ifelse(uncrowded(" in a04 and "none, genus or uncrowded" in a04


def test_paper_set_allows_a04_uncrowded():
    assert "('default','genus','uncrowded')" in (ROOT / "tools/bioassay_paper_set.py").read_text()


@pytest.mark.skipif(shutil.which("Rscript") is None, reason="Rscript not available")
def test_uncrowded_rule_on_a_known_layout():
    # three points 1 unit apart (each has two neighbours within 6%: crowded) and one alone at the far corner
    theme = ROOT / "tools/bioassay_paper_theme.R"
    code = (f'src <- readLines("{theme}"); i <- grep("^uncrowded <- function", src); '
            'eval(parse(text = src[i:(i + 3)])); '
            'cat(uncrowded(c(10, 11, 12, 90), c(10, 10, 10, 90)))')
    out = subprocess.run(["Rscript", "-e", code], capture_output=True, text=True, check=True).stdout.split()
    assert out == ["FALSE", "FALSE", "FALSE", "TRUE"]
