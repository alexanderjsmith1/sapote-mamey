"""Synthetic strain-sheet identities must not be truncated or chosen ambiguously."""
import sys
from pathlib import Path
import pytest
import openpyxl
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import strain_sheet_assay_states as tool


def sheet(tmp_path, identifier):
    workbook = openpyxl.Workbook()
    workbook.active.append(["Strain Number", "Candida inhibition", "MRSA Inhibition"])
    workbook.active.append([identifier, "n.t.", "−"])
    source = tmp_path / "source.xlsx"
    workbook.save(source)
    workbook.close()
    return source


@pytest.mark.parametrize("identifier", ["SAS-12", "AS-12x"])
def test_embedded_or_truncated_code_is_not_emitted(tmp_path, identifier):
    source = sheet(tmp_path, identifier)
    out = tmp_path / "states.tsv"
    assert tool.main([str(out), str(source)]) == 0
    assert len(out.read_text().splitlines()) == 1


def test_multiple_distinct_codes_are_refused(tmp_path):
    source = sheet(tmp_path, "AS-12 / AS-13")
    out = tmp_path / "states.tsv"
    with pytest.raises(SystemExit, match="ambiguous"):
        tool.main([str(out), str(source)])
    assert not out.exists()


@pytest.mark.parametrize("identifier", ["AS-12", "AS 12", "AS12 (note)"])
def test_one_complete_code_retains_recorded_states(tmp_path, identifier):
    source = sheet(tmp_path, identifier)
    out = tmp_path / "states.tsv"
    assert tool.main([str(out), str(source)]) == 0
    rows = out.read_text().splitlines()
    assert rows[1].startswith("AS-12\tCandida\tn.t.\t")
    assert rows[2].startswith("AS-12\tMRSA\t-\t")
