"""Locus map v8: wrapped evidence text must not run into the next gene's row.

Each comparator gene gets a row: tag, identity/coverage, then its domain evidence, wrapped.
Rows had one fixed height, so a two- or three-line evidence block ran into the row below.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib.figure import Figure
from matplotlib.text import Text

from tests.test_locus_map_v8 import _fixture, _write

LONG_DOMAINS = ";".join(
    ["Condensation_LCL", "AMP-binding", "PP-binding", "Thioesterase", "ketoacyl-synt",
     "Acyl_transf_1", "KR", "PS-DH", "ACP_syn_III_C", "Methyltransf_11"]
)


def _evidence_boxes(gene_count: int, comparator_genes: int, long_evidence: bool):
    from mamey.locus_map_v8 import render_bgc_v8

    seen: dict = {}
    original = Figure.savefig

    def recording_savefig(self, *args, **kwargs):
        if "boxes" not in seen:
            self.canvas.draw()
            renderer = self.canvas.get_renderer()
            evidence_ax = self.axes[-1]
            seen["boxes"] = [
                (t.get_text()[:30], t.get_window_extent(renderer))
                for t in evidence_ax.texts if t.get_text()
            ]
            seen["axes"] = len(self.axes)
            seen["axis_box"] = evidence_ax.get_window_extent(renderer)
        return original(self, *args, **kwargs)

    Figure.savefig = recording_savefig
    try:
        with tempfile.TemporaryDirectory() as tmp:
            pkg = _fixture(Path(tmp), gene_count=gene_count)
            mibig = ["bgc_id,query_gene,subject_gene,mibig_accession,mibig_compound,"
                     "pct_identity,pct_coverage,blast_score,evalue,reference_rank"]
            for index in range(1, comparator_genes + 1):
                mibig.append(f"BGC001,ctg1_{index},REF_{index},BGC0000001,reference alpha,"
                             f"{50 + index % 40},{90},{100 + index},1e-20,1")
            _write(pkg / "STRAIN-TEST_3_mibig_per_gene.csv", "\n".join(mibig) + "\n")
            if long_evidence:
                rows = ["bgc_id,locus_tag,domain_name"]
                rows += [f"BGC001,ctg1_{i},{d}" for i in range(1, comparator_genes + 1)
                         for d in LONG_DOMAINS.split(";")]
                _write(pkg / "STRAIN-TEST_3_antismash_hmm.csv", "\n".join(rows) + "\n")
            receipt = render_bgc_v8(pkg, "BGC001", out_dir=Path(tmp) / "rendered")
    finally:
        Figure.savefig = original
    return seen, receipt


def _clashes(boxes):
    return [(a, b) for i, (a, box_a) in enumerate(boxes) for b, box_b in boxes[i + 1:]
            if box_a.overlaps(box_b)]


def test_evidence_rows_do_not_overlap_on_the_bundle_fixture():
    seen, receipt = _evidence_boxes(47, 25, long_evidence=False)
    assert seen["axes"] == 2 and receipt["status"] == "READY"
    assert not _clashes(seen["boxes"]), _clashes(seen["boxes"])[:3]


def test_evidence_rows_do_not_overlap_with_long_wrapped_evidence():
    for comparator_genes in (3, 10, 11, 25, 40):
        seen, receipt = _evidence_boxes(47, comparator_genes, long_evidence=True)
        assert receipt["status"] == "READY"
        assert not _clashes(seen["boxes"]), (comparator_genes, _clashes(seen["boxes"])[:3])
        lowest = min(box.y0 for _text, box in seen["boxes"])
        assert lowest >= seen["axis_box"].y0 - 1.0, (comparator_genes, lowest)
