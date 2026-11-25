from pathlib import Path
import re


def test_source_comments_do_not_reintroduce_working_lane_labels():
    root = Path(__file__).resolve().parents[1]
    lane_label = re.compile(r"\b(?:AM" + r"BER|EGG" + r"PLANT)-\d", re.I)
    for name in ("cli.py", "models.py", "source_provenance.py"):
        assert not lane_label.search((root / "mamey" / name).read_text())
