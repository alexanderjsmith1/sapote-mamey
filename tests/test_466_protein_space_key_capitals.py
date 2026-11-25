"""Ruling 693: key labels on protein-space pages start with a capital letter.

Checks the fixed key strings in the three protein-space renderers. User-supplied text
(a --panel-label or --reference-label) is drawn as given and is not checked here.
"""
import ast
import pathlib
import types

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _ppr():
    import importlib.util
    spec = importlib.util.spec_from_file_location("ppr_caps", ROOT / "tools" / "protein_pcoa_render.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _args(**kw):
    base = dict(panel_label=None, reference_label=None, label_below=70.0, mid_below=85.0)
    base.update(kw)
    return types.SimpleNamespace(**base)


@pytest.mark.parametrize("n_ref", [None, 12])
def test_page_legend_defaults_start_upper(n_ref):
    leg = _ppr().page_legend(_args(), {}, n_ref, has_mibig=True)
    for key, text in leg.items():
        assert text[:1].isupper(), (key, text)
    assert leg["ref"].startswith("Reference genomes")


def test_page_legend_keeps_user_text():
    leg = _ppr().page_legend(_args(panel_label=["q=panel isolates"], reference_label="ref text"), {}, 3)
    assert leg["ref"] == "ref text"
    assert leg["iso_low"].startswith("panel isolates, best")


def _literal_labels(path, needles):
    tree = ast.parse((ROOT / "tools" / path).read_text())
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            out.append(node.value)
        elif isinstance(node, ast.JoinedStr):
            out.append("".join(v.value for v in node.values if isinstance(v, ast.Constant)))
    # key labels are short one-line strings; docstrings and comments are not drawn
    return [s for s in out if "\n" not in s and len(s) < 90 and any(n in s.lower() for n in needles)]


@pytest.mark.parametrize("path,needles", [
    ("protein_pcoa_compare.py", ["genomes (cluster centroids)", "closest match", "no identity value"]),
    ("strain_slides_pcoa.py", ["genomes (cluster centroids)", "other isolates", "this bgc:", "public reference genomes", "public genomes", "below 70%", "no match"]),
    ("protein_pcoa_render.py", ["genomes (cluster centroids)", "genomes, n = "]),
])
def test_fixed_key_strings_start_upper(path, needles):
    found = _literal_labels(path, needles)
    assert found, path
    keys = [s for s in found if "e.g." not in s]  # argparse help text is not drawn
    bad = [s for s in keys if s[:1].islower()]
    assert not bad, bad
