"""A gap-rescue map name with no identity (an antiSMASH core-domain or smCOG name) shows its source and no percent.

Before the gap-map label card, an antiSMASH name row printed "(antiSMASH 0%)", which reads
as a measured 0% identity. A BLASTp name keeps its "(<db> N%)". The footer no longer carries the claim-limit sentence
(figure house rule 3); the receipt keeps the limit.
"""
import importlib.util
import sys
from pathlib import Path

import pytest

pytest.importorskip("matplotlib")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
spec = importlib.util.spec_from_file_location("gap_rescue_locus_map_468_label", ROOT / "tools/gap_rescue_locus_map.py")
glm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(glm)


def test_a_name_with_no_identity_shows_its_source_and_no_percent():
    label = glm._blastp_label({"top10_consensus_name": "Condensation", "db": "antiSMASH", "top10_mean_identity": ""})
    assert label.endswith("(antiSMASH)")
    assert "%" not in label


def test_a_blastp_name_keeps_its_percent():
    label = glm._blastp_label({"top10_consensus_name": "MFS transporter", "db": "nr", "top10_mean_identity": "72.4"})
    assert label.endswith("(nr 72%)")


def test_the_footer_has_no_claim_limit_sentence():
    assert "A name is similarity, not function" not in (ROOT / "tools/gap_rescue_locus_map.py").read_text()
