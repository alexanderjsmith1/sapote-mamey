"""Card 466_bioassay_a06_n_labels_clear_axis.

The n=<tested> labels under the A06 bars must clear the x-axis (zero) line. With the labels' top edge at y = -2 they sat
about 4 pt below the line in the vector output, and some PNG renders drew them onto the line. At y = -4 the gap is larger.
Measured on the SVG (vector layout): zero-line y against the top of each n= label (baseline minus cap height). Synthetic data.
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

CAP = 0.716   # Arial cap height as a fraction of the font size


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _render(tmp_path, *extra):
    roster = tmp_path / "roster.tsv"
    write(roster, [dict(strain="SYN-1", genus="Streptomyces", group="GroupA"),
                   dict(strain="SYN-2", genus="Streptomyces", group="GroupA"),
                   dict(strain="SYN-3", genus="Nocardia", group="GroupA"),
                   dict(strain="SYN-4", genus="Unassigned", group="GroupA")])
    rows = []
    for strain, values in {"SYN-1": ("90", "10", "85"), "SYN-2": ("20", "95", "0"),
                           "SYN-3": ("81", "5", "3"), "SYN-4": ("50", "50", "50")}.items():
        for organism, value in zip(("Candida albicans", "MRSA", "Foulbrood 818"), values):
            rows.append(dict(strain=strain, organism=organism, material="Crude extract", best_pct=value))
    table = tmp_path / "best.tsv"
    write(table, rows)
    aliases = tmp_path / "aliases.json"
    aliases.write_text("{}")
    lock = tmp_path / "lock.md"
    lock.write_text("quadrant lock\n")
    layouts = tmp_path / "layouts.json"
    layouts.write_text(json.dumps({"synthetic": {
        "focal_group": "GroupA", "a06_subset_group": "GroupA", "split_larvae": False,
        "group_axis_label": "Source group", "unassigned_label": "No 16S sequence", "plain_rows": [],
        "a03_genus_keep": None, "a03_source_shape": False, "a04_source_shape": False,
        "a02_width_in": 5.6, "a03_height_in": 4.6}}))
    out = tmp_path / ("out" + "_".join(extra))
    cli("A06", ROOT / "tools" / "bioassay_a06.R",
        ["--table", str(table), "--table-sha256", _sha(table), "--roster", str(roster), "--aliases", str(aliases),
         "--lock", str(lock), "--lock-sha256", _sha(lock), "--out", str(out), "--layout", "synthetic",
         "--layout-config", str(layouts), *extra])
    return (out / "A06_synthetic_crude.svg").read_text()


def _gaps(svg):
    zero = max(float(m) for m in re.findall(r"points='[\d.]+,([\d.]+) [\d.]+,\1 '", svg))   # lowest horizontal grid line = 0%
    return [float(y) - CAP * float(size) - zero
            for y, size in re.findall(r"<text[^>]*y='([\d.]+)'[^>]*font-size: ([\d.]+)px[^>]*>n=\d+</text>", svg)]


@pytest.mark.skipif(shutil.which("Rscript") is None, reason="Rscript not on PATH")
@pytest.mark.parametrize("extra", [(), ("--bar-labels",)])
def test_n_labels_clear_the_zero_line_by_at_least_6pt(tmp_path, extra):
    gaps = _gaps(_render(tmp_path, *extra))
    assert gaps, "no n= labels found"
    assert min(gaps) >= 6.0, gaps
