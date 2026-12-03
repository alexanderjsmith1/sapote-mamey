"""The v8 locus-map legend must not overlap the title, locus line or comparator line.

The legend was placed at a fixed figure height (y=0.955) while the locus title is placed
relative to the map axis. On real maps the legend row ran into the locus title. This test
measures the drawn boxes at save time and requires the legend to stay clear of every
header text, for maps with and without a comparator and for short and long loci.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

pytest.importorskip("matplotlib")

from tests.test_locus_map_v8 import _fixture  # noqa: E402


def _overlaps(a, b) -> bool:
    return not (a.x1 <= b.x0 or b.x1 <= a.x0 or a.y1 <= b.y0 or b.y1 <= a.y0)


def _collisions(with_comparator: bool, gene_count: int) -> list[str]:
    import matplotlib.figure as mfig
    from mamey.locus_map_v8 import render_bgc_v8

    hits: list[str] = []
    original = mfig.Figure.savefig

    def spy(self, *args, **kwargs):
        renderer = self.canvas.get_renderer()
        legends = list(self.legends)
        for ax in self.axes:
            if ax.get_legend() is not None:
                legends.append(ax.get_legend())
        assert legends, "the map has no legend"
        header = []
        if self._suptitle is not None:
            header.append(self._suptitle)
        for ax in self.axes:
            header.extend(t for t in (ax.title, ax._left_title, ax._right_title) if t.get_text())
            header.extend(t for t in ax.texts if t.get_text())
        for legend in legends:
            box = legend.get_window_extent(renderer)
            for text in header:
                if _overlaps(box, text.get_window_extent(renderer)):
                    hits.append(text.get_text())
        return original(self, *args, **kwargs)

    with tempfile.TemporaryDirectory() as tmp:
        pkg = _fixture(Path(tmp), with_comparator=with_comparator, gene_count=gene_count)
        mfig.Figure.savefig = spy
        try:
            render_bgc_v8(pkg, "BGC001", out_dir=Path(tmp) / "out")
        finally:
            mfig.Figure.savefig = original
    return hits


# The fixture's comparator rows name genes 1-25, so comparator cases need at least 25 genes.
@pytest.mark.parametrize("with_comparator,gene_count",
                         [(True, 30), (True, 47), (True, 120), (False, 6), (False, 47), (False, 120)])
def test_legend_is_clear_of_header_text(with_comparator, gene_count):
    hits = _collisions(with_comparator, gene_count)
    assert not hits, f"legend overlaps: {sorted(set(hits))}"
