"""The majority read's fallback median identity is the true median, so an even-n anchor is gated on the right value."""
import csv
import importlib.util
import os
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# The tool finds its exclusions by globbing MAMEY_DATA_ROOT for a sapote-mamey-v*-CODE-* folder; an empty one is enough,
# and the exclusions then come from the test conftest's cohort fixture pack.
_data_root = Path(tempfile.mkdtemp(prefix="majority_read_467_"))
(_data_root / "sapote-mamey-v0.0.0-CODE-test").mkdir()
_prev = os.environ.get("MAMEY_DATA_ROOT")
os.environ["MAMEY_DATA_ROOT"] = str(_data_root)
try:
    _spec = importlib.util.spec_from_file_location("_majority_read_467", ROOT / "deliverable_tools" / "whole_bgc_majority_read.py")
    M = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(M)
finally:
    if _prev is None:
        os.environ.pop("MAMEY_DATA_ROOT", None)
    else:
        os.environ["MAMEY_DATA_ROOT"] = _prev


def _write(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader(); w.writerows(rows)


def _package(tmp_path, pids):
    s = "AS-T1"
    _write(tmp_path / f"{s}_gene_by_gene_all_bgcs.csv",
           [dict(bgc_id="BGC001", locus_tag=f"g{i}", sec_met_domains="", bgc_products="T1PKS") for i in range(4)])
    _write(tmp_path / f"{s}_3_mibig_per_gene.csv",
           [dict(bgc_id="BGC001", query_gene=f"g{i}", mibig_compound="exampleomycin", reference_type="", pct_identity=p)
            for i, p in enumerate(pids)])
    (tmp_path / f"{s}_3_mibig_convergence.csv").write_text("bgc_id,median_pct_identity\n", encoding="utf-8")
    return s


def test_even_n_fallback_uses_the_mean_of_the_two_middle_values(tmp_path, monkeypatch):
    monkeypatch.setattr(M, "_pkg", lambda strain: tmp_path)
    (row,) = M.analyze_strain(_package(tmp_path, [40, 66]))
    assert row["median_pct_identity"] == "53"        # the upper middle value gave 66
    assert "LOW_ID" in row["flags"].split(",")        # 53 < STRONG_ID 55; 66 cleared it
    assert row["verdict"] == "PARTIAL_ANCHOR"          # was STRONG_FAMILY_ANCHOR


def test_odd_n_fallback_is_unchanged(tmp_path, monkeypatch):
    monkeypatch.setattr(M, "_pkg", lambda strain: tmp_path)
    (row,) = M.analyze_strain(_package(tmp_path, [40, 60, 66]))
    assert row["median_pct_identity"] == "60"
