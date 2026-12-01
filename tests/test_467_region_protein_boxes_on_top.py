"""The boxes are drawn after (over) the reference points."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("b03", ROOT / "tools/region_protein_by_genus.py")
b03 = importlib.util.module_from_spec(spec); spec.loader.exec_module(b03)
R = b03.R_CODE


def test_boxes_drawn_after_reference_points_in_role_path():
    refs = R.index('geom_point(data=refs[refs$mark=="Public",]')
    boxes = R.index("box_layers +")
    iso = R.index("geom_point(data=iso,shape=23")
    assert refs < boxes < iso   # over the references, under the isolate diamonds


def test_boxes_drawn_after_points_in_plain_path():
    assert 'geom_point(size=1,colour="#9AA3AE") + box_layers' in R


def test_box_is_open_with_ink_lines():
    rect = [l for l in R.splitlines() if "geom_rect(data=b" in l]
    assert len(rect) == 1 and "fill=NA" in rect[0] and "colour=PUB_INK" in rect[0]
