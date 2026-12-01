"""The intake batch report gives the true median engine wall time."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("_intake_harness_467", ROOT / "tools" / "intake_harness.py")
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)


def _met(walls):
    return [dict(strain=f"AS-T{i}", status="OK", engine_wall_s=w, engine_peak_mb=100.0 + i) for i, w in enumerate(walls)]


def test_even_n_median_is_the_mean_of_the_two_middle_values(tmp_path):
    path = tmp_path / "report.md"
    H._write_report(str(path), "synthetic", [], _met([10.0, 20.0]), None)
    assert "std median 15.0 s" in path.read_text()      # the upper middle value gave 20.0


def test_odd_n_median_is_unchanged(tmp_path):
    path = tmp_path / "report.md"
    H._write_report(str(path), "synthetic", [], _met([10.0, 20.0, 31.5]), None)
    assert "std median 20.0 s" in path.read_text()
