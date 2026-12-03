"""The v8 locus map keeps its claim limits in the receipt, not on the figure.

House rule 3 (docs/FIGURE_HOUSE_RULES.md): no claim-safety wording in titles, legends,
footers or a notes band. The v8 renderer drew CLAIM_CEILING as a footer on every map.
This test renders the generic fixture, collects every text artist the figure holds at
save time, and checks them against mamey.figure_policy.
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest

pytest.importorskip("matplotlib")

from mamey.figure_policy import figure_text_violations  # noqa: E402
from tests.test_locus_map_v8 import _fixture  # noqa: E402


def _render_collecting_text(with_comparator: bool):
    import matplotlib.figure as mfig
    from mamey.locus_map_v8 import render_bgc_v8

    seen: list[str] = []
    original = mfig.Figure.savefig

    def spy(self, *args, **kwargs):
        for artist in self.findobj(lambda a: hasattr(a, "get_text")):
            text = artist.get_text()
            if text:
                seen.append(text)
        return original(self, *args, **kwargs)

    with tempfile.TemporaryDirectory() as tmp:
        pkg = _fixture(Path(tmp), with_comparator=with_comparator)
        mfig.Figure.savefig = spy
        try:
            receipt = render_bgc_v8(pkg, "BGC001", out_dir=Path(tmp) / "out")
        finally:
            mfig.Figure.savefig = original
        saved = json.loads((Path(tmp) / "out" / "BGC001_locus_map_v8_receipt.json").read_text())
    return seen, receipt, saved


@pytest.mark.parametrize("with_comparator", [True, False])
def test_v8_map_draws_no_claim_wording(with_comparator):
    seen, receipt, _saved = _render_collecting_text(with_comparator)
    assert receipt["status"] == "READY"
    assert seen, "no text was collected from the figure"
    assert not figure_text_violations(seen), figure_text_violations(seen)


def test_v8_receipt_still_carries_the_claim_limits():
    from mamey.locus_map_v8 import CLAIM_CEILING

    _seen, _receipt, saved = _render_collecting_text(True)
    assert saved["claim_ceiling"] == CLAIM_CEILING
