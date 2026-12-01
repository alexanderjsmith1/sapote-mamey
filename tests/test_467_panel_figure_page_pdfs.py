"""A panel figure of several pages writes one PDF per page beside its page PNG,
and locus_figure_pages writes a QC manifest that lists the page PNGs only, so tools/figure_render_qc.py checks the pages
(vector text measurable) and not the narrower panels/ intermediates. Synthetic data only."""
import csv
import importlib.util
import json
import sys
from pathlib import Path

import pytest

pytest.importorskip("matplotlib")
from PIL import Image  # noqa: E402

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "tools"))


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


gpf = _load(HERE / "tools" / "gap_rescue_panel_figure.py", "gap_rescue_panel_figure_467p")
lfp = _load(HERE / "tools" / "locus_figure_pages.py", "locus_figure_pages_467p")


def _map(root, name, h_in=3.0):
    d = root / name
    d.mkdir(parents=True)
    Image.new("RGB", (int(6.3 * 300), int(h_in * 300)), "white").save(d / "gap_rescue.png", dpi=(300, 300))
    (d / "gap_rescue_key.json").write_text(json.dumps({"classes": ["tailoring"], "class_unclear": False, "key": False}))
    return d


def test_each_page_of_a_multi_page_figure_gets_its_own_pdf(tmp_path):
    maps = [_map(tmp_path, "A"), _map(tmp_path, "B")]
    info = gpf.compose(maps, tmp_path / "fig" / "F", letters="ab", pages="a,b", width_in=6.5)
    for page in ("a", "b"):
        png, pdf = tmp_path / "fig" / f"F_page_{page}.png", tmp_path / "fig" / f"F_page_{page}.pdf"
        assert png.is_file() and pdf.is_file()
        assert pdf.read_bytes()[:5] == b"%PDF-"
    assert (tmp_path / "fig" / "F.pdf").is_file()                    # the whole figure is still one PDF too
    assert [p["pdf"].endswith(f"F_page_{l}.pdf") for p, l in zip(info["pages"], "ab")] == [True, True]


def test_a_one_page_figure_keeps_its_single_pdf(tmp_path):
    info = gpf.compose([_map(tmp_path, "A")], tmp_path / "fig" / "G", letters="a", width_in=6.5)
    assert (tmp_path / "fig" / "G.png").is_file() and (tmp_path / "fig" / "G.pdf").is_file()
    assert not list((tmp_path / "fig").glob("G_page_*.pdf"))
    assert info["pages"][0]["pdf"].endswith("G.pdf")


def test_an_existing_page_pdf_is_refused(tmp_path):
    maps = [_map(tmp_path, "A"), _map(tmp_path, "B")]
    (tmp_path / "fig").mkdir()
    (tmp_path / "fig" / "F_page_b.pdf").write_text("old")
    with pytest.raises(gpf.PanelFigureError):
        gpf.compose(maps, tmp_path / "fig" / "F", letters="ab", pages="a,b", width_in=6.5)


def test_qc_manifest_lists_the_pages_only(tmp_path):
    out = tmp_path / "out"
    (out / "panels" / "m1").mkdir(parents=True)
    for n in ("P_page_a.png", "P_page_b.png", "P_overview.png", "P_page_a_plot_only.png", "panels/m1/gap_rescue.png"):
        Image.new("RGB", (10, 10), "white").save(out / n)
    name = lfp.write_qc_manifest(out, "P")
    rows = list(csv.DictReader(open(out / name), delimiter="\t"))
    assert name == "P_QC_MANIFEST.tsv"
    assert [r["png"] for r in rows] == ["P_page_a.png", "P_page_b.png"]
    assert all(r["source"] == r["png"] for r in rows)
