"""Locus map v8 draws no empty evidence panel when a locus has no MIBiG comparator.

A reference-dark locus used to get a two-panel page whose lower half held only the line
"No package-bound MIBiG comparator rows for this locus." The map now stands alone, and the
comparator line above it says the comparator is unavailable.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib.figure import Figure
from matplotlib.text import Text

from tests.test_locus_map_v8 import _fixture


def _all_legends(fig):
    """Figure-level and axis-level legends."""
    found = list(fig.legends)
    found += [ax.get_legend() for ax in fig.axes if ax.get_legend() is not None]
    return found


def _render(with_comparator: bool, gene_count: int = 47):
    from mamey.locus_map_v8 import render_bgc_v8

    seen: dict = {}
    original = Figure.savefig

    def recording_savefig(self, *args, **kwargs):
        if "axes" not in seen:
            seen["axes"] = len(self.axes)
            seen["height_in"] = self.get_figheight()
            seen["texts"] = [t.get_text() for t in self.findobj(Text) if t.get_text()]
            self.canvas.draw()
            renderer = self.canvas.get_renderer()
            legend_texts = {id(t) for legend in _all_legends(self) for t in legend.get_texts()}
            # Title, subtitle, comparator line and axis ticks: the parts this card places.
            # Legend placement is a separate card.
            seen["boxes"] = [
                t.get_window_extent(renderer)
                for t in self.findobj(Text)
                if t.get_text() and t.get_visible() and not t.get_text().startswith("ctg")
                and id(t) not in legend_texts
            ]
        return original(self, *args, **kwargs)

    Figure.savefig = recording_savefig
    try:
        with tempfile.TemporaryDirectory() as tmp:
            pkg = _fixture(Path(tmp), with_comparator=with_comparator, gene_count=gene_count)
            receipt = render_bgc_v8(pkg, "BGC001", out_dir=Path(tmp) / "rendered")
    finally:
        Figure.savefig = original
    return seen, receipt


def test_no_comparator_map_has_one_panel_and_no_empty_evidence_text():
    seen, receipt = _render(with_comparator=False)
    assert receipt["status"] == "READY"
    assert receipt["selected_genes_displayed_in_evidence_panel"] == 0
    assert receipt["exact_labels_displayed"] == 47
    assert seen["axes"] == 1
    assert not any("Comparator per-gene evidence" in text for text in seen["texts"])
    assert any(text.startswith("Comparator: not available") for text in seen["texts"])


def test_no_comparator_page_is_shorter_than_the_two_panel_page():
    alone, _ = _render(with_comparator=False)
    paired, _ = _render(with_comparator=True)
    assert paired["axes"] == 2
    assert alone["height_in"] < paired["height_in"] * 0.6


def test_no_comparator_title_and_comparator_line_do_not_overlap():
    for gene_count in (1, 7, 47, 200):
        seen, _ = _render(with_comparator=False, gene_count=gene_count)
        boxes = seen["boxes"]
        clashes = [
            (i, j) for i, left in enumerate(boxes) for j, right in enumerate(boxes)
            if i < j and left.overlaps(right)
        ]
        assert not clashes, (gene_count, clashes)


def test_no_comparator_legend_clears_tick_labels():
    from mamey.locus_map_v8 import render_bgc_v8

    for gene_count in (1, 7, 47, 200):
        seen: dict = {}
        original = Figure.savefig

        def recording_savefig(self, *args, **kwargs):
            if "legend" not in seen:
                self.canvas.draw()
                renderer = self.canvas.get_renderer()
                seen["legend"] = [legend.get_window_extent(renderer) for legend in _all_legends(self)]
                seen["ticks"] = [label.get_window_extent(renderer)
                                 for ax in self.axes for label in ax.get_xticklabels()
                                 if label.get_text()]
                seen["fig_h_px"] = self.bbox.height
            return original(self, *args, **kwargs)

        Figure.savefig = recording_savefig
        try:
            with tempfile.TemporaryDirectory() as tmp:
                pkg = _fixture(Path(tmp), with_comparator=False, gene_count=gene_count)
                render_bgc_v8(pkg, "BGC001", out_dir=Path(tmp) / "rendered")
        finally:
            Figure.savefig = original
        assert seen["legend"] and seen["ticks"]
        assert not [t for t in seen["ticks"] for lg in seen["legend"] if t.overlaps(lg)], gene_count
        assert min(lg.y0 for lg in seen["legend"]) >= 0, gene_count
