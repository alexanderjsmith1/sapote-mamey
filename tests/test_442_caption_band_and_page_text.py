"""The caption band is part of the image, so the page-wording rule applies to it too.

Adopted from the 2026-09-22 Bioassay Figure Studio tool and used across the 2026-09-24 figure sets:
each publication figure carries its caption and methods in a croppable band plus a CAPTION.md
sidecar. v9.7.442 brings the tool into the bundle and holds the band to the same rule as the plot.
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import caption_band  # noqa: E402


CAPTION = """# Crude extracts — Candida sp. inhibition by host group

Each point is one bee/wasp isolate's crude extract: the higher of C. albicans and C. auris
inhibition at 48 h, best of the 96-well and 384-well platforms at 120 ug/mL.

Host groups as deposited: Honeybees, Bumblebees, Other bees, Wasps.
"""


def test_flatten_keeps_words_and_drops_markup():
    lines = caption_band.flatten_md("# Title\n\n**bold** and `code` and [link](http://x)\n- item\n")
    assert lines == ["Title", "bold and code and link", "item"]


def test_a_clean_caption_passes_the_band_gate():
    assert caption_band.band_lines(CAPTION)[0].startswith("Crude extracts")


@pytest.mark.parametrize("bad", ["Judgment deferred.", "Similarity is not identity.",
                                 "query strain (AS)", "Class-level hypotheses only."])
def test_banned_wording_on_the_band_is_refused(bad):
    with pytest.raises(caption_band.CaptionBandRefusal, match="CAPTION_BAND_REFUSED"):
        caption_band.band_lines(CAPTION + "\n" + bad + "\n")


def test_band_is_drawn_and_sidecar_is_verbatim(tmp_path):
    pil = pytest.importorskip("PIL.Image")
    plot = tmp_path / "FIG_1_plot_only.png"
    pil.new("RGB", (1200, 800), (255, 255, 255)).save(plot)
    caption = tmp_path / "cap.md"
    caption.write_text(CAPTION, encoding="utf-8")
    out = caption_band.add_band(plot, caption, tmp_path / "out")
    assert out.name == "FIG_1_with_caption.png"
    width, height = pil.open(out).size
    assert width == 1200 and height > 800, "the band is added below the plot, not over it"
    assert (tmp_path / "out" / "FIG_1_with_caption.pdf").is_file()
    assert (tmp_path / "out" / "FIG_1_CAPTION.md").read_text(encoding="utf-8") == CAPTION


def test_a_refused_band_writes_nothing(tmp_path):
    pil = pytest.importorskip("PIL.Image")
    plot = tmp_path / "FIG_2.png"
    pil.new("RGB", (600, 400)).save(plot)
    caption = tmp_path / "cap.md"
    caption.write_text(CAPTION + "\nJudgment deferred.\n", encoding="utf-8")
    assert caption_band.main([str(plot), str(caption), "--outdir", str(tmp_path / "out")]) == 2
    assert not (tmp_path / "out" / "FIG_2_with_caption.png").exists()


def test_caption_band_checks_wrapped_phrase_and_accepts_a_wrapped_noun():
    with pytest.raises(caption_band.CaptionBandRefusal, match="CAPTION_BAND_REFUSED"):
        caption_band.band_lines("One result.\n\nJudgment\n**deferred**.")
    assert caption_band.band_lines("Class-level\ncomposition across isolates.")


def test_standalone_caption_guard_checks_all_paths(tmp_path):
    import subprocess

    valid = tmp_path / "valid.md"
    valid.write_text("Class-level composition across isolates.\n", encoding="utf-8")
    refused = tmp_path / "refused.md"
    refused.write_text("Judgment\n**deferred**.\n", encoding="utf-8")
    unreadable = tmp_path / "unreadable.md"
    unreadable.write_bytes(b"\xff")
    script = ROOT / "tools" / "caption_guard.py"
    command = [sys.executable, str(script)]
    passed = subprocess.run([*command, str(valid)], capture_output=True, text=True)
    assert passed.returncode == 0 and "checked 1 caption" in passed.stdout
    held = subprocess.run([*command, str(valid), str(refused), str(unreadable)],
                          capture_output=True, text=True)
    assert held.returncode == 2
    assert "CAPTION_GOVERNANCE_PROSE" in held.stderr and str(refused) in held.stderr
    assert "CAPTION_UNREADABLE" in held.stderr and str(unreadable) in held.stderr


@pytest.mark.parametrize("shared_caption_path", [False, True])
def test_band_and_sidecar_use_same_checked_caption_bytes(tmp_path, monkeypatch, shared_caption_path):
    image = pytest.importorskip("PIL.Image")
    from mamey import figure_stamp

    plot = tmp_path / "case_plot_only.png"
    image.new("RGB", (900, 350), "#adc6cd").save(plot)
    out = tmp_path / "out"
    out.mkdir()
    sidecar = out / "case_CAPTION.md"
    caption = sidecar if shared_caption_path else tmp_path / "caption.md"
    checked = b"# Example\r\n\r\nTwo observations.\r\n"
    later = b"# A later edit\n\nJudgment deferred.\n"
    caption.write_bytes(checked)
    png = out / "case_with_caption.png"
    if shared_caption_path:
        png.write_bytes(b"prior output sentinel")

    def save_fixture(canvas, destination, *args, **kwargs):
        Path(destination).write_bytes(b"synthetic output")
        caption.write_bytes(later)

    monkeypatch.setattr(image.Image, "save", save_fixture)
    monkeypatch.setattr(figure_stamp, "stamp_file", lambda *args: None)
    if shared_caption_path:
        with pytest.raises(caption_band.CaptionBandRefusal, match="CAPTION_CHANGED_DURING_RENDER"):
            caption_band.add_band(plot, caption, out)
        assert png.read_bytes() == b"prior output sentinel"
        assert not (out / "case_with_caption.pdf").exists()
    else:
        assert caption_band.add_band(plot, caption, out) == png
        assert sidecar.read_bytes() == checked
    assert caption.read_bytes() == later


def test_failed_caption_pdf_publication_preserves_previous_outputs(tmp_path, monkeypatch):
    image = pytest.importorskip("PIL.Image")
    plot = tmp_path / "case_plot_only.png"
    image.new("RGB", (900, 350), "#adc6cd").save(plot)
    out = tmp_path / "out"
    out.mkdir()
    png, pdf, sidecar = (
        out / "case_with_caption.png", out / "case_with_caption.pdf", out / "case_CAPTION.md",
    )
    for path in (png, pdf, sidecar):
        path.write_bytes(path.name.encode())
    caption = tmp_path / "caption.md"
    caption.write_bytes(b"# A new caption\n")
    replace = Path.replace

    def fail_pdf_publication(source, destination):
        if source.name == pdf.name and destination == pdf:
            raise OSError("synthetic PDF publish failure")
        return replace(source, destination)

    monkeypatch.setattr(Path, "replace", fail_pdf_publication)
    with pytest.raises(OSError, match="synthetic PDF publish failure"):
        caption_band.add_band(plot, caption, out)
    assert {path: path.read_bytes() for path in out.iterdir()} == {
        path: path.name.encode() for path in (png, pdf, sidecar)
    }
