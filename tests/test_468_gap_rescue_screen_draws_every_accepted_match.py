"""The all-regions gap-rescue screen draws every accepted match its gene table counts.

Real case (AS-609 / NODE_243_length_9623_cov_32.589252 / region001 / BGC026 against SF2768, BGC0001574): the gene
table counted 11 reference genes (6 in the core, 5 supported on NODE_172) and the map drew 9 ribbons. Reference genes 5
(ATY72538.1, FcoT-like, 71%) and 12 (ATY72542.1, hydroxylase, 77%) were accepted but are not cluster genes of the
reference, so the map left them grey. The opt-in --draw-all-accepted redraw (card .466) drew all 11. The screen now
draws that way on a fresh run; a single-region run without the option draws as before.
"""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
spec = importlib.util.spec_from_file_location("gap_directed_rescue_468d", ROOT / "tools/gap_directed_rescue.py")
gdr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gdr)


def test_the_screen_asks_analyse_region_to_draw_every_accepted_match():
    src = (ROOT / "tools/gap_rescue_all_regions.py").read_text()
    call = src[src.index("gdr.analyse_region("):]
    call = call[:call.index("\n        gdr.record_inputs")]
    assert "draw_all_accepted=True" in call


def test_analyse_region_takes_the_option_and_defaults_to_off():
    import inspect
    sig = inspect.signature(gdr.analyse_region)
    assert sig.parameters["draw_all_accepted"].default is False


def test_analyse_region_passes_the_option_to_its_one_map_call_only_when_set():
    src = (ROOT / "tools/gap_directed_rescue.py").read_text()
    body = src[src.index("def analyse_region("):]
    body = body[:body.index("\ndef ", 10)]
    assert body.count("draw_locus_map(") == 1
    assert '**({"draw_all_accepted": True} if draw_all_accepted else {})' in body
