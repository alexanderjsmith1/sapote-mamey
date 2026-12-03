"""Four figure tools that set Arial (math text included) use Liberation Sans, which has Arial's widths, when Arial is
missing, as on the Linux CI runner. They fall back to DejaVu Sans only when neither is installed."""
import importlib.util
from pathlib import Path

import pytest

pytest.importorskip("matplotlib")
from matplotlib import font_manager  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ["study_workflow_figure", "gecco_cohort_report", "in_vivo_paired_dose", "build_size_profile"]


def _load(name):
    spec = importlib.util.spec_from_file_location(f"{name}_font_468", ROOT / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _only(installed, monkeypatch):
    real = font_manager.findfont

    def findfont(prop, fallback_to_default=True, **kw):
        family = prop.get_family()[0] if hasattr(prop, "get_family") else str(prop)
        if family in ("Arial", "Liberation Sans"):
            if family not in installed:
                raise ValueError(f"{family} not installed")
            return "/fonts/" + family.replace(" ", "") + ".ttf"
        return real(prop, fallback_to_default=fallback_to_default, **kw)
    monkeypatch.setattr(font_manager, "findfont", findfont)


@pytest.mark.parametrize("name", TOOLS)
@pytest.mark.parametrize("installed,expected", [({"Arial", "Liberation Sans"}, "Arial"),
                                                ({"Liberation Sans"}, "Liberation Sans"),
                                                (set(), "DejaVu Sans")])
def test_text_family_falls_back_to_liberation(name, installed, expected, monkeypatch):
    mod = _load(name)
    _only(installed, monkeypatch)
    assert mod._text_family() == expected


@pytest.mark.parametrize("name", TOOLS)
def test_no_font_setting_names_arial_directly(name):
    lines = (ROOT / "tools" / f"{name}.py").read_text().splitlines()
    hard = [l for l in lines if ("rcParams" in l or "mathtext." in l or "font.family" in l) and "Arial" in l]
    assert hard == []
