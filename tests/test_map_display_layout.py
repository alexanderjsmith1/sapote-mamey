"""Rendering order and facing-gap regressions. All coordinates below are synthetic."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from gap_rescue_locus_map import split_gap_layout  # noqa: E402
from multi_reference_comparison import side_by_side_order  # noqa: E402


def test_side_by_side_uses_drawn_reference_direction():
    segments = [("core", ["q1"]), ("partner", ["q2"]), ("unanchored", ["q3"])]
    reference = {"genes": [{"i": 1, "start": 1000, "end": 2000}, {"i": 2, "start": 0, "end": 1000}],
                 "pairs": [("q1", 1, 90, 100), ("q2", 2, 80, 90)]}
    assert side_by_side_order(segments, reference, 1) == [1, 0, 2]
    assert side_by_side_order(segments, reference, -1) == [0, 1, 2]


def split_case():
    tracks = [{"contig": name, "lo": 0, "hi": 5000, "flip": False, "by_strand": True}
              for name in ("A", "middle", "B")]
    proteins = {"p1": {"contig": "A", "start": 0, "end": 520, "strand": -1, "contig_len": 5000},
                "p2": {"contig": "B", "start": 4480, "end": 5000, "strand": -1, "contig_len": 5000}}
    reference = {3: {"name": "testA", "product": "test protein"}}
    return tracks, {3: ("p1", "p2", 70, 80)}, proteins, reference


def test_split_evidence_does_not_mark_nonfacing_tracks_by_default():
    tracks, splits, proteins, ref = split_case()
    tracks.pop(1)
    order, gaps, unmarked = split_gap_layout(tracks, splits, proteins, ref)
    assert [track["contig"] for track in order] == ["A", "B"]
    assert not gaps
    assert len(unmarked) == 1


def test_facing_override_prefers_reordering_to_two_flips():
    tracks, splits, proteins, ref = split_case()
    order, gaps, unmarked = split_gap_layout(tracks, splits, proteins, ref, "testA")
    assert [track["contig"] for track in order] == ["B", "A", "middle"]
    assert not any(track["flip"] for track in order)
    assert gaps == {(0, 1): 3}
    assert not unmarked


def test_override_requires_both_physical_ends_in_view():
    tracks, splits, proteins, ref = split_case()
    tracks[0]["lo"] = 5
    with pytest.raises(ValueError, match="open contig ends"):
        split_gap_layout(tracks, splits, proteins, ref, "testA")
    with pytest.raises(ValueError, match="uniquely named"):
        split_gap_layout(tracks, splits, proteins, ref, "missing")
