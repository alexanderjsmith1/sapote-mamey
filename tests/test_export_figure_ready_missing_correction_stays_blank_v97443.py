"""A strain with no A3 correction exports a blank loss, not its whole raw count.

export_figure_ready.py read a missing A3 corrected count as 0, so fragmentation_loss became the
strain's entire raw BGC count, and a strain with no raw count became 0. Missing stays blank;
an observed 0 stays 0. plot_examples.py (the consumer) skips blank rows instead of crashing.
"""
import csv
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import openpyxl
import pytest

ROOT = Path(__file__).resolve().parents[1]


def _book(path):
    wb = openpyxl.Workbook()
    a2 = wb.active
    a2.title = "A2_Strain_Registry"
    a2.append(["strain", "taxonomy", "ecology_source", "assembly_tier", "contigs", "n50",
               "assembly_bp", "gc_pct", "interior_pct", "bgc_count"])
    a2.append(["REF-1", "Streptomyces sp.", "soil", "GOOD", 10, 250000, 8000000, 72, 90, 10])
    a2.append(["REF-2", "Streptomyces sp.", "soil", "POOR", 400, 12000, 7500000, 71, 40, 7])
    a2.append(["REF-3", "Streptomyces sp.", "soil", "GOOD", 12, 300000, 8100000, 72, 95, None])
    a2.append(["REF-4", "Streptomyces sp.", "soil", "GOOD", 9, 310000, 8200000, 72, 96, 5])
    a3 = wb.create_sheet("A3_Run_Manifest")
    a3.append(["strain", "raw_bgcs", "corrected_bgcs"])
    a3.append(["REF-1", 10, 8])
    a3.append(["REF-4", 5, 0])  # an observed zero
    b1 = wb.create_sheet("B1_BGC_Master")
    b1.append(["strain", "BGC_ID", "contig", "region", "products", "boundary", "length_kb",
               "kcb_top", "kcb_score", "safe_claim"])
    b1.append(["REF-1", "REF-1_001", "c1", 1, "NRPS", "interior", 40, "", "", ""])
    wb.save(path)


def _export(tmp_path):
    book = tmp_path / "master.xlsx"
    _book(book)
    out = tmp_path / "figure_ready"
    spec = importlib.util.spec_from_file_location("export_figure_ready_v97443", ROOT / "tools" / "export_figure_ready.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.main(str(book), str(out))
    with open(out / "strain_summary.csv", newline="", encoding="utf-8") as fh:
        return out, {r["strain"]: r for r in csv.DictReader(fh)}


def test_missing_correction_is_blank_not_a_fabricated_loss(tmp_path):
    _, rows = _export(tmp_path)
    assert rows["REF-1"]["corrected_bgcs"] in ("8", "8.0") and float(rows["REF-1"]["fragmentation_loss"]) == 2
    assert rows["REF-2"]["corrected_bgcs"] == "" and rows["REF-2"]["fragmentation_loss"] == ""
    assert rows["REF-3"]["raw_bgcs"] == "" and rows["REF-3"]["fragmentation_loss"] == ""
    assert float(rows["REF-4"]["corrected_bgcs"]) == 0 and float(rows["REF-4"]["fragmentation_loss"]) == 5


def test_plot_examples_skips_blank_loss(tmp_path):
    out, _ = _export(tmp_path)
    env = dict(os.environ, MPLBACKEND="Agg")
    proc = subprocess.run([sys.executable, str(ROOT / "tools" / "plot_examples.py"), str(out)],
                          capture_output=True, text=True, env=env, cwd=str(ROOT))
    assert proc.returncode == 0, proc.stderr[-600:]
    assert (out / "fig1_fragmentation_gradient.png").stat().st_size > 0



@pytest.mark.parametrize("bad", ["unrecorded", -1, 1.5, "NaN", "Inf", True])
def test_invalid_diagnostic_count_holds_before_export_writes(tmp_path, bad):
    book = tmp_path / "master.xlsx"
    _book(book)
    workbook = openpyxl.load_workbook(book)
    sheet = workbook.create_sheet("TIGRFAM_Check")
    sheet.append(["strain", "TIGR01454"])
    sheet.append(["REF-1", bad])
    workbook.save(book)
    before = book.read_bytes()
    out = tmp_path / "figure-ready"

    result = subprocess.run([sys.executable, str(ROOT / "tools" / "export_figure_ready.py"),
                             str(book), str(out)], capture_output=True, text=True)

    assert result.returncode != 0 and "FIGURE_EXPORT_INVALID_DIAGNOSTIC_COUNT" in result.stderr
    assert "REF-1" in result.stderr and "TIGR01454" in result.stderr
    assert not out.exists()
    assert book.read_bytes() == before


def test_diagnostic_blank_skips_and_explicit_zero_is_exported(tmp_path):
    book = tmp_path / "master.xlsx"
    _book(book)
    workbook = openpyxl.load_workbook(book)
    sheet = workbook.create_sheet("TIGRFAM_Check")
    sheet.append(["strain", "TIGR01454", "TIGR03604", "TIGR03828"])
    sheet.append(["REF-1", 0, "2.0", " "])
    workbook.save(book)
    out = tmp_path / "figure-ready"

    result = subprocess.run([sys.executable, str(ROOT / "tools" / "export_figure_ready.py"),
                             str(book), str(out)], capture_output=True, text=True)

    assert result.returncode == 0, result.stderr
    with (out / "diagnostics_long.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert [(r["tigrfam_acc"], r["present"], r["n_hits"]) for r in rows] == [
        ("TIGR01454", "0", "0"), ("TIGR03604", "1", "2"),
    ]



@pytest.mark.parametrize("case, expected", [
    ("duplicate_strain", "A2_Strain_Registry"),
    ("padded_strain", "padded"),
    ("orphan_locus", "outside the registry"),
    ("duplicate_alias", "BGC alias"),
    ("duplicate_region", "contig/region"),
    ("missing_identity", "missing locus identity"),
])
def test_registry_or_locus_errors_hold_before_export(tmp_path, case, expected):
    book = tmp_path / "master.xlsx"
    _book(book)
    wb = openpyxl.load_workbook(book)
    registry = wb["A2_Strain_Registry"]
    inventory = wb["B1_BGC_Master"]
    if case == "duplicate_strain":
        registry.append(["REF-1"])
    elif case == "padded_strain":
        registry.append(["REF-1 "])
    elif case == "orphan_locus":
        inventory.append(["FOREIGN", "BGC001", "synthetic_contig", "region001", "example"])
    elif case == "duplicate_alias":
        inventory.append(["REF-1", "REF-1_001", "another_contig", "region002", "example"])
    elif case == "duplicate_region":
        inventory.append(["REF-1", "REF-1_002", "c1", "region001", "example"])
    else:
        inventory.append(["REF-2", "REF-2_001", None, "region001", "example"])
    wb.save(book)
    before = book.read_bytes()
    out = tmp_path / "figure-ready"
    result = subprocess.run([sys.executable, str(ROOT / "tools" / "export_figure_ready.py"),
                             str(book), str(out)], capture_output=True, text=True)
    assert result.returncode != 0 and "FIGURE_EXPORT_ROSTER_HOLD" in result.stderr
    assert expected in result.stderr
    assert not out.exists() and book.read_bytes() == before


def test_class_prevalence_uses_registry_and_counts_each_locus_once(tmp_path):
    book = tmp_path / "master.xlsx"
    _book(book)
    wb = openpyxl.load_workbook(book)
    inventory = wb["B1_BGC_Master"]
    inventory["E2"] = "example; example "
    inventory.append(["REF-2", "REF-1_001", "c1", "region001", "example; example"])
    wb.save(book)
    out = tmp_path / "figure-ready"
    result = subprocess.run([sys.executable, str(ROOT / "tools" / "export_figure_ready.py"),
                             str(book), str(out)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    with (out / "class_prevalence.csv").open(newline="") as stream:
        row, = csv.DictReader(stream)
    assert (row["n_strains"], row["pct_strains"], row["n_bgcs"]) == ("2", "50.0", "2")



@pytest.mark.parametrize("fault, expected", [
    ("version", "workflow version disagrees"),
    ("raw_conflict", "raw count disagrees"),
    ("fractional_raw", "raw_bgcs"),
    ("invalid_raw_fallback", "bgc_count"),
    ("negative_corrected", "corrected_bgcs"),
    ("nonfinite_corrected", "corrected_bgcs"),
    ("too_large", "corrected count exceeds raw count"),
])
def test_inconsistent_current_run_counts_hold_before_writes(tmp_path, fault, expected):
    book = tmp_path / "master.xlsx"
    _book(book)
    wb = openpyxl.load_workbook(book)
    a2 = wb["A2_Strain_Registry"]
    a3 = wb["A3_Run_Manifest"]
    a2["K1"], a2["K2"] = "workflow_version", "Mamey v1.9.181"
    a3["D1"], a3["D2"] = "version", "Mamey v1.9.181"
    if fault == "version":
        a3["D2"] = "Mamey v1.9.180"
    elif fault == "raw_conflict":
        a3["B2"] = 9
    elif fault == "fractional_raw":
        a3["B2"] = 10.5
    elif fault == "invalid_raw_fallback":
        a2["J3"] = "unknown text"
    elif fault == "negative_corrected":
        a3["C2"] = -1.5
    elif fault == "nonfinite_corrected":
        a3["C2"] = "Inf"
    else:
        a3["C2"] = 11
    wb.save(book)
    before = book.read_bytes()
    out = tmp_path / "figure-ready"
    result = subprocess.run([sys.executable, str(ROOT / "tools" / "export_figure_ready.py"),
                             str(book), str(out)], capture_output=True, text=True)
    assert result.returncode != 0 and "FIGURE_EXPORT_RUN_COUNT_HOLD" in result.stderr
    assert expected in result.stderr
    assert not out.exists() and book.read_bytes() == before


def test_last_append_supplies_current_corrected_count_and_keeps_history(tmp_path):
    book = tmp_path / "master.xlsx"
    _book(book)
    wb = openpyxl.load_workbook(book)
    a3 = wb["A3_Run_Manifest"]
    a3.append(["REF-1", 10, 8.75])
    wb.save(book)
    before = book.read_bytes()
    out = tmp_path / "figure-ready"
    result = subprocess.run([sys.executable, str(ROOT / "tools" / "export_figure_ready.py"),
                             str(book), str(out)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    with (out / "strain_summary.csv").open(newline="") as stream:
        row = next(row for row in csv.DictReader(stream) if row["strain"] == "REF-1")
    assert float(row["corrected_bgcs"]) == 8.75 and float(row["fragmentation_loss"]) == 1.25
    assert book.read_bytes() == before
