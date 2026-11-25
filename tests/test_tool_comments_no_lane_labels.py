from pathlib import Path
import re


def test_reviewed_tool_text_does_not_reintroduce_lane_labels():
    root = Path(__file__).resolve().parents[1] / "tools"
    names = ("bigscape_prep.py", "gate_registry.tsv", "parked_card_audit.py",
             "phylo_autopilot.py", "phylo_place.py", "repo_health.py")
    lane = re.compile(r"(?:AM" + r"BER|EGG" + r"PLANT)")
    for name in names:
        assert not lane.search((root / name).read_text())
