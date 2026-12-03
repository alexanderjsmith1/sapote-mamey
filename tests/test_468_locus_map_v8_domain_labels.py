"""Locus map v8 prints each gene's first core domain under its locus tag.

A map labelled only by locus tags (ctg1_1, ctg1_2, ...) does not say what any gene is.
Ruling (1 Dec): use the first core domain, the first token of the gene's antiSMASH
sec_met_domains, cut to 18 characters. Genes with no domain call get no second label.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib.figure import Figure
from matplotlib.text import Text

from tests.test_locus_map_v8 import _fixture, _write

LONG = "Lanthipeptide_LanB_RRE_extra_long_name"


def _render(gene_count: int, with_comparator: bool, every_gene_has_domain: bool = False):
    from mamey.locus_map_v8 import render_bgc_v8

    seen: dict = {}
    original = Figure.savefig

    def recording_savefig(self, *args, **kwargs):
        if "texts" not in seen:
            self.canvas.draw()
            renderer = self.canvas.get_renderer()
            map_ax = self.axes[0]
            seen["texts"] = [(t.get_text(), t.get_window_extent(renderer))
                             for t in self.findobj(Text) if t.get_text() and t.get_visible()]
            # Tags and domain labels are both texts of the map axis.
            seen["rail"] = [(t.get_text(), t.get_window_extent(renderer))
                            for t in map_ax.texts if t.get_text()]
            seen["ticks"] = [t.get_window_extent(renderer)
                             for t in map_ax.get_xticklabels() if t.get_text()]
            seen["axis"] = map_ax.get_window_extent(renderer)
            seen["page"] = self.bbox
        return original(self, *args, **kwargs)

    Figure.savefig = recording_savefig
    try:
        with tempfile.TemporaryDirectory() as tmp:
            pkg = _fixture(Path(tmp), with_comparator=with_comparator, gene_count=gene_count)
            if every_gene_has_domain:
                rows = ["bgc_id,locus_tag,cds_start,cds_end,strand,sec_met_domains,aa_length,gene_function_inference"]
                for index in range(1, gene_count + 1):
                    start = 1000 + (index - 1) * 900
                    rows.append(f"BGC001,ctg1_{index},{start},{start + 700},+,"
                                f"{LONG}; AMP-binding,233,context protein")
                _write(pkg / "STRAIN-TEST_gene_by_gene_all_bgcs.csv", "\n".join(rows) + "\n")
            receipt = render_bgc_v8(pkg, "BGC001", out_dir=Path(tmp) / "rendered")
    finally:
        Figure.savefig = original
    return seen, receipt


def _overlaps(boxes):
    return [(a, b) for i, (a, x) in enumerate(boxes) for b, y in boxes[i + 1:] if x.overlaps(y)]


def test_first_core_domain_is_printed_under_its_tag():
    seen, receipt = _render(47, with_comparator=False)
    texts = [t for t, _ in seen["texts"]]
    # The fixture gives genes 4, 5 and 6 the domains "Condensation_LCL;AMP-binding".
    assert texts.count("Condensation_LCL") == 3
    assert "AMP-binding" not in texts
    assert receipt["domain_labels_displayed"] == 3
    assert receipt["exact_labels_displayed"] == 47


def test_long_domain_names_are_cut_to_18_characters():
    seen, receipt = _render(30, with_comparator=True, every_gene_has_domain=True)
    labels = [t for t, _ in seen["texts"] if t.startswith("Lanthipeptide")]
    assert labels and all(len(t) <= 18 for t in labels)
    assert all(t.endswith("…") for t in labels)
    assert receipt["domain_labels_displayed"] == 30


def test_tags_domain_labels_and_ticks_do_not_overlap():
    for gene_count, with_comparator in ((7, False), (47, True), (47, False), (120, False), (200, False)):
        seen, receipt = _render(gene_count, with_comparator, every_gene_has_domain=True)
        rail = [(t, box) for t, box in seen["rail"]
                if t.startswith("ctg1_") or t.startswith("Lanthipeptide")]
        assert len(rail) == 2 * gene_count, (gene_count, len(rail))
        clashes = _overlaps(rail)
        assert not clashes, (gene_count, clashes[:3])
        assert not [b for _t, b in rail for tick in seen["ticks"] if b.overlaps(tick)], gene_count
        assert min(b.y0 for _t, b in rail) >= seen["axis"].y0 - 1.0, gene_count
        assert receipt["status"] == "READY"
