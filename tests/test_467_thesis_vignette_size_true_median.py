"""The thesis vignette's class median BGC size is the true median."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("_vignettes_467", ROOT / "tools" / "build_thesis_vignettes.py")
V = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(V)


def _bgcs(sizes):
    return [dict(sid="AS-T1", bgc_id=f"BGC{i:03d}", products="", length_kb=kb) for i, kb in enumerate(sizes)]


def test_even_n_class_median_is_the_mean_of_the_two_middle_values():
    sc = V.size_context("AS-T1", "BGC000", _bgcs([10, 20, 30, 40]))
    assert sc["median"] == 25            # the upper middle value gave 30


def test_odd_n_class_median_is_unchanged():
    sc = V.size_context("AS-T1", "BGC000", _bgcs([10, 20, 30]))
    assert sc["median"] == 20
