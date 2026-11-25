"""Card 466_bioassay_a02_tile_labels_nt_only.

The owner, 12 Nov 2026: no numbers on the plots. In the A02 heatmap each tested tile printed "strong/tested"; with
BIOASSAY_A02_TILE_LABELS=nt_only the tested tiles are blank (colour gives the share, the counts stay in plot_data.tsv)
and untested tiles keep "n.t.". Without the variable the figure is unchanged. Synthetic data.
"""
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from mamey.bioassay_paper import cli, write  # noqa: E402


def _inputs(tmp_path):
    roster = tmp_path / "roster.tsv"
    write(roster, [dict(strain="SYN-1", genus="Streptomyces", group="GroupA"),
                   dict(strain="SYN-2", genus="Nocardia", group="GroupB")])
    rows = [dict(strain="SYN-1", organism="Candida albicans", material="Crude extract", best_pct="90"),
            dict(strain="SYN-1", organism="MRSA", material="Crude extract", best_pct="10"),
            dict(strain="SYN-2", organism="Candida albicans", material="Crude extract", best_pct="20")]   # SYN-2 MRSA untested
    table = tmp_path / "best.tsv"; write(table, rows)
    aliases = tmp_path / "aliases.json"; aliases.write_text("{}")
    lock = tmp_path / "lock.md"; lock.write_text("quadrant lock\n")
    layouts = tmp_path / "layouts.json"
    layouts.write_text(json.dumps({"synthetic": {
        "focal_group": "GroupA", "a06_subset_group": "GroupA", "split_larvae": False,
        "group_axis_label": "Source group", "unassigned_label": "No 16S sequence", "plain_rows": [],
        "a03_genus_keep": None, "a03_source_shape": False, "a04_source_shape": False,
        "a02_width_in": 5.6, "a03_height_in": 4.6}}))
    return table, roster, aliases, lock, layouts


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _svg_text(tmp_path, name):
    table, roster, aliases, lock, layouts = _inputs(tmp_path)
    out = tmp_path / name
    cli("A02", ROOT / "tools" / "bioassay_a02.R",
        ["--table", str(table), "--table-sha256", _sha(table), "--roster", str(roster), "--aliases", str(aliases),
         "--lock", str(lock), "--lock-sha256", _sha(lock), "--out", str(out), "--layout", "synthetic",
         "--layout-config", str(layouts)])
    svg = next(out.glob("*.svg")).read_text()
    return " ".join(re.findall(r">([^<>]+)</text>", svg))


@pytest.mark.skipif(shutil.which("Rscript") is None, reason="Rscript not on PATH")
def test_default_keeps_the_fractions(tmp_path, monkeypatch):
    monkeypatch.delenv("BIOASSAY_A02_TILE_LABELS", raising=False)
    text = _svg_text(tmp_path, "default")
    assert "1/1" in text and "n.t." in text


@pytest.mark.skipif(shutil.which("Rscript") is None, reason="Rscript not on PATH")
def test_nt_only_drops_fractions_and_keeps_nt(tmp_path, monkeypatch):
    monkeypatch.setenv("BIOASSAY_A02_TILE_LABELS", "nt_only")
    text = _svg_text(tmp_path, "nt_only")
    assert "n.t." in text
    assert not re.search(r"\b\d+/\d+\b", text), text
    plot = (tmp_path / "nt_only" / "plot_data.tsv").read_text()
    assert "1/1" in plot   # the counts stay in the numbers table
