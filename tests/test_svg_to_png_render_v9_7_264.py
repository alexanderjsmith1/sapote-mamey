"""v9.7.264 — locus-map SVGs embed in the compiled PDF via a soft SVG->PNG converter
instead of being dropped. The converter is optional (cairosvg/rsvg/inkscape); with none present
the render still succeeds, dropping SVGs as before. These tests exercise the helper directly."""
from pathlib import Path
import pytest
from mamey.compile_report import _svg_to_png

_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24">'
        '<rect width="24" height="24" fill="teal"/></svg>')


def _have_converter():
    import shutil
    if shutil.which("rsvg-convert") or shutil.which("inkscape"):
        return True
    try:
        import cairosvg  # noqa: F401
        return True
    except Exception:
        return False


def test_svg_to_png_converts_when_a_converter_is_present(tmp_path):
    if not _have_converter():
        pytest.skip("no SVG converter installed in this environment")
    src = tmp_path / "locus.svg"; src.write_text(_SVG, encoding="utf-8")
    dst = tmp_path / "locus.svg.png"
    assert _svg_to_png(src, dst) is True
    assert dst.exists() and dst.stat().st_size > 0
    assert dst.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"  # real PNG signature


def test_svg_to_png_returns_false_and_does_not_raise_on_garbage(tmp_path):
    # A soft dependency must never raise into the build — bad input returns False, caller drops the fig.
    src = tmp_path / "bad.svg"; src.write_text("not svg at all", encoding="utf-8")
    dst = tmp_path / "bad.png"
    assert _svg_to_png(src, dst) is False



@pytest.mark.parametrize("kind", ["pdf", "png"])
@pytest.mark.parametrize("backend", ["cairo", "command"])
def test_no_output_does_not_admit_previous_derivative(tmp_path, monkeypatch, kind, backend):
    import sys
    from types import SimpleNamespace
    from mamey import compile_report as report

    src = tmp_path / "source.svg"
    src.write_text(_SVG, encoding="utf-8")
    dst = tmp_path / f"figure.{kind}"
    earlier = b"%PDF-old" if kind == "pdf" else b"\x89PNG\r\n\x1a\nold"
    dst.write_bytes(earlier)
    cairo = SimpleNamespace(svg2pdf=lambda **kwargs: None, svg2png=lambda **kwargs: None)
    monkeypatch.setitem(sys.modules, "cairosvg", cairo if backend == "cairo" else None)
    monkeypatch.setattr("shutil.which", lambda name: name if backend == "command" else None)
    monkeypatch.setattr("subprocess.run", lambda *args, **kwargs: None)
    assert getattr(report, f"_svg_to_{kind}")(src, dst) is False
    assert dst.read_bytes() == earlier


@pytest.mark.parametrize("kind", ["pdf", "png"])
def test_failed_partial_converter_cannot_vouch_for_empty_fallback(tmp_path, monkeypatch, kind):
    import sys
    from types import SimpleNamespace
    from mamey import compile_report as report

    src = tmp_path / "source.svg"
    src.write_text(_SVG, encoding="utf-8")
    dst = tmp_path / f"figure.{kind}"

    def partial(write_to, **kwargs):
        Path(write_to).write_bytes(b"%PDF-partial" if kind == "pdf" else b"\x89PNG\r\n\x1a\npartial")
        raise RuntimeError("fixture conversion failed")

    monkeypatch.setitem(sys.modules, "cairosvg", SimpleNamespace(svg2pdf=partial, svg2png=partial))
    monkeypatch.setattr("shutil.which", lambda name: name)
    monkeypatch.setattr("subprocess.run", lambda *args, **kwargs: None)
    assert getattr(report, f"_svg_to_{kind}")(src, dst) is False
    assert not dst.exists()


@pytest.mark.parametrize("kind", ["pdf", "png"])
def test_converter_with_incomplete_output_preserves_previous_derivative(tmp_path, monkeypatch, kind):
    import sys
    from types import SimpleNamespace
    from mamey import compile_report as report

    src = tmp_path / "source.svg"
    src.write_text(_SVG, encoding="utf-8")
    dst = tmp_path / f"figure.{kind}"
    earlier = b"previous derivative"
    dst.write_bytes(earlier)

    def partial(write_to, **kwargs):
        signature = b"%PDF-" if kind == "pdf" else b"\x89PNG\r\n\x1a\n"
        Path(write_to).write_bytes(signature + b"incomplete payload")

    monkeypatch.setitem(sys.modules, "cairosvg", SimpleNamespace(svg2pdf=partial, svg2png=partial))
    monkeypatch.setattr("shutil.which", lambda _name: None)
    assert getattr(report, f"_svg_to_{kind}")(src, dst) is False
    assert dst.read_bytes() == earlier
