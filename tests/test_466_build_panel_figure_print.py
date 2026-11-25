"""tools/build_panel_figure.py: print-ready output (300 dpi default, Arial letters, stamp, native-pixel stack).
Before: grid saved at a fixed 150 dpi with DejaVu letters, no stamp, no way to keep panels at their own pixels."""
import json, subprocess, sys
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "build_panel_figure.py"
Image = pytest.importorskip("PIL.Image")
pytest.importorskip("matplotlib")
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tools"))
import check_figure_provenance as cfp  # noqa: E402


def _panel(path, w_px, h_px, dpi, colour):
    Image.new("RGB", (w_px, h_px), colour).save(path, dpi=(dpi, dpi))


def _run(*args):
    return subprocess.run([sys.executable, "-B", str(TOOL), *args], capture_output=True, text=True)


def test_grid_default_is_300_dpi_and_stamped(tmp_path):
    for n, c in (("a", "red"), ("b", "blue")):
        _panel(tmp_path / f"{n}.png", 600, 400, 300, c)
    out = tmp_path / "grid.png"
    r = _run("--in-dir", str(tmp_path), "--out", str(out), "--panels", "a,b", "--cols", "2")
    assert r.returncode == 0, r.stderr
    with Image.open(out) as im:
        assert round(im.info["dpi"][0]) >= 300
    assert cfp.stamp(out)[0] == "PASS"


def test_stack_keeps_native_pixels_and_records_scale(tmp_path):
    _panel(tmp_path / "a.png", 1950, 600, 300, "red")    # 6.5 in at 300 dpi
    _panel(tmp_path / "b.png", 2160, 900, 300, "blue")   # 7.2 in: shrinks to 6.5 in
    out = tmp_path / "stack.png"
    r = _run("--in-dir", str(tmp_path), "--out", str(out), "--panels", "a,b", "--stack", "--print-width-in", "6.5", "--dpi", "300")
    assert r.returncode == 0, r.stderr
    with Image.open(out) as im:
        assert im.width == 1950 and round(im.info["dpi"][0]) == 300
        assert im.getpixel((975, 60 + 300)) == (255, 0, 0)       # panel A pixels unchanged (below its letter strip)
    rep = json.loads((tmp_path / "stack_compose.json").read_text())
    assert [p["text_scale"] for p in rep["panels"]] == [1.0, round(6.5 / 7.2, 4)]
    assert cfp.stamp(out)[0] == "PASS"


def test_stack_refuses_to_enlarge(tmp_path):
    _panel(tmp_path / "a.png", 1200, 600, 300, "red")    # 4 in: would need enlarging to 6.5 in
    r = _run("--in-dir", str(tmp_path), "--out", str(tmp_path / "s.png"), "--panels", "a", "--stack", "--print-width-in", "6.5")
    assert r.returncode == 2 and "refused" in r.stderr
    assert not (tmp_path / "s.png").exists()


def test_missing_panel_still_fails_loudly(tmp_path):
    r = _run("--in-dir", str(tmp_path), "--out", str(tmp_path / "x.png"), "--panels", "nope")
    assert r.returncode == 1


def test_stack_composites_transparent_panel_on_white(tmp_path):
    panel = Image.new("RGBA", (1950, 600), (0, 0, 0, 0))
    panel.putpixel((100, 100), (255, 0, 0, 255))
    panel.save(tmp_path / "transparent.png", dpi=(300, 300))
    out = tmp_path / "transparent_stack.png"
    result = _run("--in-dir", str(tmp_path), "--out", str(out),
                  "--panels", "transparent", "--stack", "--dpi", "300")
    assert result.returncode == 0, result.stderr
    strip = round(14 * 300 / 72)
    with Image.open(out) as image:
        assert image.getpixel((975, strip + 300)) == (255, 255, 255)
        assert image.getpixel((100, strip + 100)) == (255, 0, 0)
