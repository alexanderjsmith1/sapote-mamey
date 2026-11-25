"""Card 466_bioassay_a01_bar_counts_off.

The owner, 12 Nov 2026: no numbers on the plots. A01 printed each row's count (or strong/tested) at the end of its bar.
BIOASSAY_A01_BAR_COUNTS=off leaves that text out; plot_data.tsv is unchanged. Without the variable nothing changes.
Synthetic data (the A06 test's inputs).
"""
import hashlib
import importlib.util
import re
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from mamey.bioassay_paper import cli  # noqa: E402

_spec = importlib.util.spec_from_file_location("_t452_a06", Path(__file__).with_name("test_452_bioassay_a06_n_below_bars.py"))
_t = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(_t)


def _render(tmp_path, name):
    table, roster, aliases, lock, layouts = _t._inputs(tmp_path)
    out = tmp_path / name
    cli("A01", ROOT / "tools" / "bioassay_a01.R",
        ["--table", str(table), "--table-sha256", _t._sha(table), "--roster", str(roster), "--aliases", str(aliases),
         "--lock", str(lock), "--lock-sha256", _t._sha(lock), "--out", str(out), "--layout", "synthetic",
         "--layout-config", str(layouts)])
    svg = next(out.glob("*.svg")).read_text()
    return re.findall(r">([^<>]+)</text>", svg), (out / "plot_data.tsv").read_text()


@pytest.mark.skipif(shutil.which("Rscript") is None, reason="Rscript not on PATH")
def test_bar_counts_off_removes_the_bar_end_numbers_only(tmp_path, monkeypatch):
    monkeypatch.delenv("BIOASSAY_A01_BAR_COUNTS", raising=False)
    on_text, on_plot = _render(tmp_path, "on")
    monkeypatch.setenv("BIOASSAY_A01_BAR_COUNTS", "off")
    off_text, off_plot = _render(tmp_path, "off")
    assert on_plot == off_plot                         # same data
    lone = lambda texts: sorted(t for t in texts if re.fullmatch(r"\d+", t.strip()))
    assert lone(on_text) and len(lone(off_text)) < len(lone(on_text))   # the bar-end counts are gone
