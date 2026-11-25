"""Ruling 693: locus-map class keys and grey product names start with a capital.

Gene symbols keep their published case. The class keys stay lower case as data (CLASS_FILL, CLASS_ORDER,
function_class values); only the drawn text changes.
"""
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import gap_rescue_locus_map as glm  # noqa: E402


def test_class_keys_stay_lower_case_as_data():
    assert all(c == c.lower() for c in glm.CLASS_ORDER)
    assert set(glm.CLASS_ORDER) == set(glm.CLASS_FILL)


def test_every_drawn_class_label_starts_upper():
    for c in glm.CLASS_ORDER:
        lab = glm.class_label(c)
        assert lab[:1].isupper() and lab[1:] == c[1:], lab
    assert glm.CLASS_UNCLEAR_LABEL == "Class unclear"


@pytest.mark.parametrize("raw,drawn", [
    ("hypothetical protein", "Hypothetical protein"),
    ("oxidoreductase", "Oxidoreductase"),
    ("guanylate kinase", "Guanylate kinase"),
    ("unnamed protein", "Unnamed protein"),
    ("acyl-CoA dehydrogenase", "Acyl-CoA dehydrogenase"),
    ("aromatase/cyclase", "Aromatase/cyclase"),
    ("lomo14", "lomo14"),
    ("vanR", "vanR"),
    ("sxnO2", "sxnO2"),
    ("orf", "orf"),
    ("4'-phosphopantetheinyl transferase", "4'-phosphopantetheinyl transferase"),
    ("MbtH-like protein", "MbtH-like protein"),
])
def test_product_case(raw, drawn):
    assert glm.product_case(raw) == drawn


def test_blastp_label_starts_upper_for_products():
    row = {"top10_consensus_name": "hypothetical protein", "top10_mean_identity": "51.0", "db": "nr"}
    assert glm._blastp_label(row) == "Hypothetical protein (nr 51%)"
    assert glm._blastp_label({}).startswith("Unnamed protein")


def test_shared_key_figure_uses_the_same_labels():
    src = (ROOT / "tools" / "gap_rescue_panel_figure.py").read_text()
    assert "label=glm.class_label(c)" in src and "label=glm.CLASS_UNCLEAR_LABEL" in src
    assert 'label="class unclear"' not in src
