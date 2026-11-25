"""Card blastp_class_key_under_every_panel_labels (v9.7.466).

With --strain-labels every-panel on a two-column by-class page, the canvas grows for the names under every row, but the
genus key stayed fixed at y = -0.01 of the figure, so the saved page had an empty band above the key (Ch4 Fig. S4,
BLASTp facts v6, 12 Nov: about 1.3 in at 6.0 in wide). The key now hangs just under the bottom row's names.
"""
import importlib.util
from pathlib import Path

import pytest

pytest.importorskip("matplotlib")
np = pytest.importorskip("numpy")
PIL = pytest.importorskip("PIL.Image")
_spec = importlib.util.spec_from_file_location("_t451_key", Path(__file__).with_name("test_451_blastp_identity_figures.py"))
_t451 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_t451)
bif = _t451.bif
DPI = 600   # the tool saves at 600 dpi


@pytest.fixture(autouse=True)
def _default_matplotlib_style():
    """These tests measure the saved page. A test earlier in the same process can leave global matplotlib settings
    behind (the house theme sets a cream figure facecolor, which reads as ink here). The tool runs in its own process,
    so measure it under matplotlib's defaults and restore whatever was set before."""
    import matplotlib
    with matplotlib.rc_context():
        matplotlib.rcdefaults()
        yield


def _world(tmp_path):
    """Four genomes with eight core genes each over four classes; with Terpene (empty) omitted, four panels make a 2 x 2 page."""
    root = tmp_path / "ws"
    rules = ["T1PKS: PKS_KS", "NRPS: Condensation", "lanthipeptide-class-i: LanB", "ectoine: EctC"]
    rows, lines = [], ["strain\tgenus\tblock\tgene_context"]
    for n, gen in enumerate(["Streptomyces", "Nocardia", "Amycolatopsis", "Kribbella"], 1):
        s = f"G{n}"
        tags = [(f"c{n}_{j}", f"biosynthetic (rule-based-clusters) {rules[j % len(rules)]}") for j in range(8)]
        _t451._context(root / f"pk/{s}.jsonl", tags)
        for j, (t, _) in enumerate(tags):
            rows.append(dict(strain=s, gene=t, channel="ncbi_nr", hit_rank=1, pct_identity=40.0 + 5 * (j % 6) + n,
                             source_file=f"res/{s}.csv"))
        lines.append(f"{s}\t{gen}\tBee- and wasp-associated isolates\tpk/{s}.jsonl")
    _t451._store(tmp_path / "snap.sqlite", rows)
    (tmp_path / "genomes.tsv").write_text("\n".join(lines) + "\n")
    return ["--genomes", str(tmp_path / "genomes.tsv"), "--store", str(tmp_path / "snap.sqlite"), "--root", str(root),
            "--binding", "locus_tag", "--figure", "by-class", "--print-width", "6.0", "--grid", "auto", "--omit-class", "Terpene"]


def _band_above_key(png):
    """Height (in) of the white band directly above the genus key. The key is the last ink block on the page; ink
    blocks are separated by white runs taller than 0.08 in (the gap between two key rows is smaller)."""
    a = np.asarray(PIL.open(png).convert("L"))
    ink = ~(a > 250).all(axis=1)
    rows = np.flatnonzero(ink)
    gaps = np.diff(rows) - 1                      # white rows between consecutive ink rows
    big = np.flatnonzero(gaps > 0.08 * DPI)
    assert len(big), "no separate key block found"
    return gaps[big[-1]] / DPI


def test_key_hangs_under_the_bottom_names_when_every_panel_is_labelled(tmp_path):
    args = _world(tmp_path)
    assert bif.main(args + ["--strain-labels", "every-panel", "--out", str(tmp_path / "every")]) == 0
    band = _band_above_key(tmp_path / "every" / "BLASTP_IDENTITY_BY_CLASS.png")
    assert band < 0.3, f"{band:.2f} in of white above the key"   # Ch4 Fig. S4 before this card: about 1.3 in


def test_bottom_only_labels_keep_the_key_where_it_was(tmp_path, monkeypatch):
    """The default page (names under the bottom row only) is drawn as before: the genus key is anchored at y = -0.01."""
    import matplotlib.figure
    anchors, legend = [], matplotlib.figure.Figure.legend

    def spy(self, *a, **k):
        anchors.append(k.get("bbox_to_anchor"))
        return legend(self, *a, **k)

    monkeypatch.setattr(matplotlib.figure.Figure, "legend", spy)
    assert bif.main(_world(tmp_path) + ["--out", str(tmp_path / "bottom")]) == 0
    assert anchors and all(a == (0.5, -0.01) for a in anchors)
    anchors.clear()
    assert bif.main(_world(tmp_path / "e") + ["--strain-labels", "every-panel", "--out", str(tmp_path / "every")]) == 0
    assert anchors and all(a[1] > -0.01 for a in anchors)   # every-panel: hung higher, under the bottom row's names
