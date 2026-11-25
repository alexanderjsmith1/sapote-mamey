"""Card 466_bioassay_repel_iteration_bound: bioassay label layouts no longer depend on machine speed.

ggrepel stops at max.iter or at max.time, whichever comes first. The bioassay renderers set finite max.time values
(a03 15 s, a04 60 s and 600 s, a07 120 s), so on a slower or busier machine the layout stopped early and differed between
runs (Bee Fig. S20d leader lines; a03 and a07 reached their time limits on the real inputs). Every repelled label layer
now runs to a fixed max.iter with a fixed seed and max.time = Inf. Real-input timings and byte checks are in the card
README; here the source is checked, and two R runs of a crowded synthetic layer are compared byte for byte.
"""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FILES = ["bioassay_a03.R", "bioassay_a04.R", "bioassay_a07.R"]


def _repel_calls(src):
    """Each geom_text_repel(...) call, by bracket matching from its opening parenthesis."""
    calls = []
    for m in re.finditer(r"geom_text_repel\(", src):
        depth, i = 1, m.end()
        while depth:
            depth += {"(": 1, ")": -1}.get(src[i], 0)
            i += 1
        calls.append(src[m.start():i])
    return calls


@pytest.mark.parametrize("name", FILES)
def test_every_repelled_layer_is_iteration_bound(name):
    calls = _repel_calls((ROOT / "tools" / name).read_text())
    assert calls, f"no geom_text_repel call found in {name}"
    for c in calls:
        flat = re.sub(r"\s+", "", c)
        assert "max.time=Inf" in flat, f"{name}: a repel layer still stops on time"
        assert re.search(r"max\.iter=(?:[0-9]|if\()", flat), f"{name}: a repel layer has no fixed max.iter"
        assert "seed=" in flat, f"{name}: a repel layer has no fixed seed"


@pytest.mark.skipif(shutil.which("Rscript") is None, reason="Rscript not available")
def test_two_runs_of_a_crowded_layer_are_byte_identical(tmp_path):
    pytest.importorskip("PIL")
    script = tmp_path / "crowd.R"
    script.write_text(
        "suppressPackageStartupMessages({library(ggplot2); library(ggrepel)})\n"
        "a <- commandArgs(TRUE); set.seed(4); n <- 60\n"
        "d <- data.frame(x=runif(n, 0, 100), y=runif(n, 0, 100), lab=sprintf('SYN-%03d', 1:n))\n"
        "p <- ggplot(d, aes(x, y)) + geom_point() +\n"
        "  geom_text_repel(aes(label=lab), seed=3, max.overlaps=Inf, max.time=Inf, max.iter=2e4, box.padding=.4, force=12)\n"
        "ggsave(a[1], p, width=4, height=4, dpi=150)\n")
    outs = []
    for k in (1, 2):
        out = tmp_path / f"run{k}.png"
        r = subprocess.run(["Rscript", str(script), str(out)], capture_output=True, text=True, timeout=300)
        assert r.returncode == 0, r.stderr
        outs.append(out.read_bytes())
    assert outs[0] == outs[1]
