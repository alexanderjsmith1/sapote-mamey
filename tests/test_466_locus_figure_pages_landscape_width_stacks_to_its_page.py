"""9.7.466: maps drawn at --width landscape are stacked to the landscape page height, not to --page-limit.

Fail-before on sealed 9.7.465: the stack height was capped at the landscape page (6.5 in) only after a fallback. With
--width landscape given, two 4 in maps stacked to 8.9 in fit the 9.0 in --page-limit, formed one page group, and
gap_rescue_panel_figure.py refused the 8.9 in page (it never scales). With one group there was no
one-map-per-page retry, so the whole figure was refused. Pass-after: groups never exceed the page height of the width
used, so the two maps go on two pages.
"""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
if "mamey" not in sys.modules:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

T = pytest.importorskip("locus_figure_pages")
pytest.importorskip("PIL")
_spec_465 = importlib.util.spec_from_file_location(
    "landscape_fallback_465", Path(__file__).resolve().parent / "test_465_locus_figure_pages_landscape_fallback.py")
F = importlib.util.module_from_spec(_spec_465)
_spec_465.loader.exec_module(F)


def _compose_too_tall_refuses(run, heights_in):
    """Wrap the fake renderer so the page composer refuses a page taller than --max-page-height, as the real one does."""
    def wrapped(cmd, **kw):
        if "gap_rescue_panel_figure.py" not in cmd[1]:
            return run(cmd, **kw)
        limit = float(cmd[cmd.index("--max-page-height") + 1])
        letters = cmd[cmd.index("--letters") + 1]
        groups = cmd[cmd.index("--pages") + 1].split(",") if "--pages" in cmd else [letters]
        h = dict(zip(letters, heights_in))
        tallest = max(sum(h[x] for x in g) + 0.9 for g in groups)
        return F._P(1 if tallest > limit else 0)
    return wrapped


@pytest.mark.parametrize("width,page_h", [("landscape", "6.5")])
def test_landscape_width_stacks_to_the_landscape_page(tmp_path, monkeypatch, width, page_h):
    spec = F._spec(tmp_path)
    run, _ = F._fake(set(), height_px=1200)             # two 4 in maps: 8.9 in with the key, over a 6.5 in page
    monkeypatch.setattr(T.subprocess, "run", _compose_too_tall_refuses(run, [4.0, 4.0]))
    out = tmp_path / "out"
    rc = T.main(["--spec", str(spec), "--out", str(out), "--prefix", "fig", "--mibig-dir", str(tmp_path), "--width", width])
    assert rc == 0
    pages = json.loads((out / "fig_PAGES.json").read_text())
    assert pages["pages"] == [["a"], ["b"]]
    assert pages["page_command"][pages["page_command"].index("--max-page-height") + 1] == page_h


def test_a_page_limit_above_the_page_height_is_capped(tmp_path, monkeypatch):
    """--page-limit 12 on a 9.4 in page6.5 page: three 3.5 in maps go two to a page (7.9 in), never three (11.4 in)."""
    spec_rows = ["letter\trun\tstrain\tzip"]
    for i, letter in zip(range(3), "abc"):
        r = tmp_path / f"SYN-{i}_BGC00{i}_x"; r.mkdir(); (r / "gap_rescue_receipt.json").write_text("{}")
        z = tmp_path / f"SYN-{i}.zip"; z.write_bytes(b"zip")
        spec_rows.append(f"{letter}\t{r}\tSYN-{i}\t{z}")
    spec = tmp_path / "spec.tsv"; spec.write_text("\n".join(spec_rows) + "\n")
    run, _ = F._fake(set(), height_px=1050)
    monkeypatch.setattr(T.subprocess, "run", _compose_too_tall_refuses(run, [3.5, 3.5, 3.5]))
    out = tmp_path / "out"
    assert T.main(["--spec", str(spec), "--out", str(out), "--prefix", "fig", "--mibig-dir", str(tmp_path), "--page-limit", "12"]) == 0
    assert json.loads((out / "fig_PAGES.json").read_text())["pages"] == [["a", "b"], ["c"]]
