"""W02 study workflow graph: on a machine without Arial, text is set and measured in Liberation Sans (same widths)."""
import importlib.util
from pathlib import Path

import pytest

pytest.importorskip("matplotlib")
from matplotlib import font_manager  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("study_workflow_graph_468", ROOT / "tools" / "study_workflow_graph.py")
swg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(swg)


def _only(installed, monkeypatch):
    real = font_manager.findfont

    def findfont(prop, fallback_to_default=True, **kw):
        family = prop.get_family()[0] if hasattr(prop, "get_family") else str(prop)
        if family in ("Arial", "Liberation Sans") and family not in installed:
            raise ValueError(f"{family} not installed")
        if family in installed:
            return "/fonts/" + family.replace(" ", "") + ".ttf"
        return real(prop, fallback_to_default=fallback_to_default, **kw)
    monkeypatch.setattr(font_manager, "findfont", findfont)


def test_arial_first_when_installed(monkeypatch):
    _only({"Arial", "Liberation Sans"}, monkeypatch)
    assert swg.text_family() == "Arial"


def test_liberation_sans_when_arial_is_missing(monkeypatch):
    _only({"Liberation Sans"}, monkeypatch)
    assert swg.text_family() == "Liberation Sans"


def test_dejavu_only_when_neither_is_installed(monkeypatch):
    _only(set(), monkeypatch)
    assert swg.text_family() == "DejaVu Sans"
