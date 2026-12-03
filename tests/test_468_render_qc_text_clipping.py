"""figure_render_qc.py reports text that runs off the page, read from the figure's SVG.

The defect: a scatter-plot key on one line ran past the right edge and printed "No 16S genus on reco"; the
QC passed it with 0 errors and 0 warnings, because layout was not judged at all. svglite writes a
textLength on every text run, so the run's end can be placed exactly. Synthetic files only.
"""
import importlib.util
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod


qc = load("render_qc_clipping_subject", "tools/figure_render_qc.py")

HEAD = ("<?xml version='1.0' encoding='UTF-8' ?>\n<svg xmlns='http://www.w3.org/2000/svg' "
        "width='468.00pt' height='417.60pt' viewBox='0 0 468.00 417.60'>\n<g class='svglite'>\n")
TAIL = "</g>\n</svg>\n"


def text(x, y, length, word, anchor=None, transform=None):
    attrs = f"x='{x}' y='{y}' " if transform is None else f"transform='{transform}' "
    if anchor:
        attrs += f"text-anchor='{anchor}' "
    return (f"<text {attrs}style='font-size: 8.00px; font-family: \"Arial\";' "
            f"textLength='{length}px' lengthAdjust='spacingAndGlyphs'>{word}</text>\n")


def svg(tmp_path, *runs, name="fig.svg"):
    path = tmp_path / name
    path.write_text(HEAD + "".join(runs) + TAIL)
    return path


def levels(flags):
    return [lv for lv, _ in flags]


def test_key_run_past_the_right_edge_is_an_error(tmp_path):
    # the shape of the real defect: 'record' starts at 453.63 and is 22.70 long on a 468-wide page
    p = svg(tmp_path, text(402.01, 369.32, 14.25, "16S"), text(453.63, 369.32, 22.70, "record"))
    flags = qc.check_text_clipping(p)
    [(lv, msg)] = [f for f in flags if f[0] == "error"]
    assert "'record'" in msg and "right edge" in msg and "8.3 past" in msg


def test_text_inside_the_page_passes(tmp_path):
    p = svg(tmp_path, text(10, 20, 40, "Isolates"), text(430, 400, 30, "record"))
    flags = qc.check_text_clipping(p)
    assert "error" not in levels(flags)
    assert any(lv == "info" and "2 measured text runs inside the page" in m for lv, m in flags)


def test_middle_anchor_is_centred_on_x(tmp_path):
    inside = svg(tmp_path, text(450, 50, 30, "ok", anchor="middle"), name="in.svg")    # ends at 465
    outside = svg(tmp_path, text(460, 50, 30, "cut", anchor="middle"), name="out.svg")  # ends at 475
    assert "error" not in levels(qc.check_text_clipping(inside))
    assert "error" in levels(qc.check_text_clipping(outside))


def test_end_anchor_runs_leftwards(tmp_path):
    left = svg(tmp_path, text(10, 50, 30, "cut", anchor="end"))  # starts at -20
    [(lv, msg)] = [f for f in qc.check_text_clipping(left) if f[0] == "error"]
    assert "left edge" in msg


def test_rotated_axis_title_running_off_the_top(tmp_path):
    # rotate(-90) runs the text upwards from its anchor: 60 long from y=40 reaches y=-20
    p = svg(tmp_path, text(None, None, 60, "Isolates", transform="translate(24.50,40.00) rotate(-90)"))
    [(lv, msg)] = [f for f in qc.check_text_clipping(p) if f[0] == "error"]
    assert "top edge" in msg


def test_rotated_axis_title_inside_passes(tmp_path):
    p = svg(tmp_path, text(None, None, 60, "Isolates", transform="translate(24.50,226.98) rotate(-90)"))
    assert "error" not in levels(qc.check_text_clipping(p))


def test_text_without_a_length_is_reported_not_checked(tmp_path):
    p = tmp_path / "plain.svg"
    p.write_text(HEAD + "<text x='600' y='20'>unmeasured</text>\n" + TAIL)
    flags = qc.check_text_clipping(p)
    assert levels(flags) == ["info"] and "not checked" in flags[0][1]


def test_no_svg_is_reported_not_checked(tmp_path):
    assert [(lv, "not checked" in m) for lv, m in qc.check_text_clipping(None)] == [("info", True)]


def test_run_reports_the_clipped_key_as_an_error(tmp_path):
    folder = tmp_path / "fig"
    folder.mkdir()
    Image.new("RGB", (1950, 1740), "#336699").save(folder / "key.png", dpi=(300, 300))
    (folder / "key_CAPTION.md").write_text("Synthetic control figure. Two observations.\n")
    (folder / "key.svg").write_text(HEAD + text(453.63, 369.32, 22.70, "record") + TAIL)
    result = qc.run([folder], tmp_path / "qa", ocr_mode="off")
    msgs = [m for lv, m in result[0][1] if lv == "error"]
    assert any("text runs off the page" in m for m in msgs)
