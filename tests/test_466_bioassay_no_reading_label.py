"""Card 466_bioassay_no_reading_label: a tile is "n.t." only where n.t. is recorded; with nothing on file it is "no reading".

The best-value tables behind the bioassay tile figures hold numeric readings only, and the figures labelled every missing
combination "n.t. (not tested)". Recorded n.t. exists on the owner's strain sheets (Candida and MRSA columns; no species,
no material), which the tile figures never read. With BIOASSAY_MISSING_LABEL=no_reading and BIOASSAY_RECORDED_STATES
(tools/strain_sheet_assay_states.py), a missing cell is "n.t." when the sheet records n.t. for that strain and target group,
and "no reading" (novel-and-active table: an empty light-grey tile keyed "no result on file") when nothing is recorded.
A recorded n.t. in the input table and qualitative + and - keep their labels. Default: unchanged.
"""
import importlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))


@pytest.fixture
def bp(tmp_path, monkeypatch):
    states = tmp_path / "states.tsv"
    states.write_text("strain\ttarget_group\trecorded_state\tsource_sheet\nAS-1\tCandida\tn.t.\tx\nAS-2\tCandida\t-\tx\n"
                      "AS-1\tMRSA\tn.t.\tx\n")
    monkeypatch.setenv("BIOASSAY_RECORDED_STATES", str(states))
    from mamey import bioassay_paper
    mod = importlib.reload(bioassay_paper)
    yield mod
    monkeypatch.delenv("BIOASSAY_RECORDED_STATES")
    importlib.reload(bioassay_paper)


def _miss(strain, target, src="[]"):
    return dict(state="n.t.", source_states=src, strain=strain, target=target)


def test_default_is_unchanged(bp, monkeypatch):
    monkeypatch.delenv("BIOASSAY_MISSING_LABEL", raising=False)
    assert bp.empty_cell_label([_miss("AS-3", "E. coli")]) == "n.t."


def test_recorded_nt_stays_and_nothing_on_file_reads_no_reading(bp, monkeypatch):
    monkeypatch.setenv("BIOASSAY_MISSING_LABEL", "no_reading")
    assert bp.empty_cell_label([_miss("AS-1", "Candida auris")]) == "n.t."               # sheet: n.t. (Candida column)
    assert bp.empty_cell_label([_miss("AS-1", "MRSA")]) == "n.t."
    assert bp.empty_cell_label([_miss("AS-1", "E. coli")]) == "no reading"               # no sheet column for E. coli
    assert bp.empty_cell_label([_miss("AS-3", "Candida albicans")]) == "no reading"      # strain not on any sheet
    assert bp.empty_cell_label([_miss("AS-2", "Candida albicans")]) == "no reading"      # sheet: '-' (no species/material)
    assert bp.empty_cell_label([_miss("AS-1", "MRSA"), _miss("AS-3", "MRSA")]) == "no reading"   # not all recorded n.t.
    assert bp.empty_cell_label([dict(state="n.t.", source_states=json.dumps(["n.t."]), strain="AS-9", target="MRSA")]) == "n.t."
    assert bp.empty_cell_label([dict(state="+", source_states="[]", strain="AS-9", target="MRSA")]) == "+"


def test_novel_and_active_tile_labels(bp, monkeypatch):
    monkeypatch.setenv("BIOASSAY_MISSING_LABEL", "no_reading")
    import novel_and_active_figure as naf
    naf = importlib.reload(naf)
    assert naf.tile_state("n.t.", 50, 80, "x", "AS-1", "C. albicans") == ("n.t.", "n.t.")
    assert naf.tile_state("n.t.", 50, 80, "x", "AS-1", "P. larvae") == ("n.t.", "")
    assert naf.tile_state("n.t.", 50, 80, "x", "AS-2", "MRSA") == ("n.t.", "")
    monkeypatch.delenv("BIOASSAY_MISSING_LABEL")
    naf = importlib.reload(naf)
    assert naf.tile_state("n.t.", 50, 80, "x", "AS-2", "MRSA") == ("n.t.", "n.t.")


def test_sheet_extractor_ships():
    src = (ROOT / "tools" / "strain_sheet_assay_states.py").read_text()
    assert "Candida inhibition" in src and "MRSA Inhibition" in src
