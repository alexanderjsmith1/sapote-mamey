"""The two-proof table carries the position detail behind position_verdict: gap, identities, relative assembly.

Report-only: no verdict changes. Public fixture only. No network, no external tools.
"""
import csv
from pathlib import Path

from mamey import nonks_second_proof as N
from mamey.rescue_two_proof import write_4d_csv

FIX = Path(__file__).resolve().parent / "fixtures"
VWPH = FIX / "rggmci_public_VWPH00000000.1_subset.zip"
DETAIL = ("position_gap_genes", "position_relative_identity_a", "position_relative_identity_b",
          "position_relative_assembly")


def _manifest():
    return {"strain_id": "PUB-1", "bgcs": [
        {"bgc_id": "BGC001", "contig": "VWPH01000001.1", "region_number": 3, "antismash_region": "region003",
         "start": 1, "end": 40000, "products": ["NRPS"], "ks_domain_count": 0,
         "source_gbk": "VWPH01000001.1.region003.gbk"},
        {"bgc_id": "BGC002", "contig": "VWPH01000008.1", "region_number": 1, "antismash_region": "region001",
         "start": 1, "end": 30000, "products": ["NRPS"], "ks_domain_count": 0,
         "source_gbk": "VWPH01000008.1.region001.gbk"}],
        "source_scans": {"domain_architecture": {"per_bgc": {"BGC001": {"domain_counts": {"NRPS_A": 2}},
                                                             "BGC002": {"domain_counts": {"NRPS_A": 1}}}}}}


def _row():
    return {"contig_a": "VWPH01000001.1", "contig_b": "VWPH01000008.1", "bgc_a": "BGC001", "bgc_b": "BGC002",
            "verdict": "RGGMCI_ONLY", "rggmci_confidence": "HIGH_RG_GMCI_RESCUE",
            "functional_rescue_class": "COMPLEMENTARY", "rggmci_score": "20", "ks_clade_id": ""}


def test_detail_reaches_the_written_table(tmp_path):
    m = _manifest()
    cards = N.archive_scorecards([_row()], m, VWPH)
    rows = N.apply_policy([_row()], m, cards)
    path = write_4d_csv(rows, tmp_path / "PUB-1_4D_two_proof_rescue.csv", "PUB-1")
    written = list(csv.DictReader(open(path)))[0]
    assert written["position_verdict"] == "CONSISTENT"
    assert written["position_gap_genes"] == str(cards[0]["locus_gap_genes"]) == "-1"
    assert written["position_relative_identity_a"] == str(cards[0]["relative_identity_a"]) != ""
    assert written["position_relative_identity_b"] == str(cards[0]["relative_identity_b"]) != ""
    assert written["position_relative_assembly"] in ("complete", "draft")


def test_detail_does_not_change_any_verdict():
    m = _manifest()
    cards = N.archive_scorecards([_row()], m, VWPH)
    out = N.apply_policy([_row()], m, cards)[0]
    stripped = [{k: v for k, v in c.items() if k not in ("locus_gap_genes", "relative_identity_a",
                                                         "relative_identity_b", "relative_assembly")} for c in cards]
    bare = N.apply_policy([_row()], m, stripped)[0]
    for key in ("verdict", "independent_proof_state", "second_proof_channel", "position_verdict"):
        assert out[key] == bare[key]
    assert all(bare[k] == "" for k in DETAIL)


def test_no_scorecard_leaves_detail_blank(tmp_path):
    m = _manifest()
    rows = N.apply_policy([_row()], m)
    assert all(rows[0][k] == "" for k in DETAIL)
    path = write_4d_csv(rows, tmp_path / "PUB-1_4D_two_proof_rescue.csv", "PUB-1")
    written = list(csv.DictReader(open(path)))[0]
    assert all(written[k] == "" for k in DETAIL) and written["position_verdict"] == "NOT_READ"
