"""blastp_identity_figures by-class: `--strain-labels every-panel` writes the strain names under every class panel, not
only under the bottom one, and makes the canvas taller to fit them; the default stays `bottom`. The numbers table is
the same either way, and RUN_INFO records the choice. Uses the synthetic world of test_451_blastp_identity_figures."""
import importlib.util
import json
from pathlib import Path

_spec = importlib.util.spec_from_file_location("_t451_labels", Path(__file__).with_name("test_451_blastp_identity_figures.py"))
_t451 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_t451)
_run, world = _t451._run, _t451.world  # world is the 451 card's pytest fixture, reused here


def _label_calls(monkeypatch):
    """Record the strain names passed to every Axes.set_xticklabels call."""
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.axes import Axes
    calls, real = [], Axes.set_xticklabels

    def spy(self, labels, *args, **kwargs):
        calls.append(list(labels))
        return real(self, labels, *args, **kwargs)
    monkeypatch.setattr(Axes, "set_xticklabels", spy)
    return calls


def _png_height(png):
    from PIL import Image
    with Image.open(png) as im:
        return im.size[1]


def test_strain_names_under_every_panel_only_when_asked(world, monkeypatch):
    calls = _label_calls(monkeypatch)
    bottom, every = world["tmp"] / "lab_bottom", world["tmp"] / "lab_every"
    assert _run(world, bottom, "--figure", "by-class", "--grid", "column") == 0
    named_bottom = [c for c in calls if "S1" in c and "S2" in c]
    calls.clear()
    assert _run(world, every, "--figure", "by-class", "--grid", "column", "--strain-labels", "every-panel") == 0
    named_every = [c for c in calls if "S1" in c and "S2" in c]
    numbers = (bottom / "BLASTP_IDENTITY_BY_CLASS_numbers.tsv").read_text()
    panels = len({ln.split("\t")[0] for ln in numbers.splitlines()[1:] if ln})
    assert panels >= 2                                   # the synthetic world draws a PKS and an NRPS panel
    assert len(named_bottom) == 1 and len(named_every) == panels
    assert _png_height(every / "BLASTP_IDENTITY_BY_CLASS.png") > _png_height(bottom / "BLASTP_IDENTITY_BY_CLASS.png")
    assert numbers == (every / "BLASTP_IDENTITY_BY_CLASS_numbers.tsv").read_text()
    assert json.loads((bottom / "RUN_INFO.json").read_text())["strain_labels"] == "bottom"
    assert json.loads((every / "RUN_INFO.json").read_text())["strain_labels"] == "every-panel"
