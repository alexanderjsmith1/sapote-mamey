"""Card 466_chitin_counts_clear_median: a count label is never crossed by its reference median line.

The K01 panel writes each isolate's count to the right of its point. When the genus median fell just right of the point,
the median line ran through the digit (Moss Fig. S17: AS-609 GH19 "0", AA10 "2", CBM5/12 "0"; Attine Fig. S15: seven
counts). Now such a count starts just past the line, at the same offset as from the point; every other count stays put.
Synthetic census tables only.
"""
import csv
import importlib.util
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("chitin_k01_466", ROOT / "tools/chitin_isolate_vs_references.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

COLS = ["genus", "role", "strain_id", "Glyco_hydro_18", "Glyco_hydro_19", "LPMO_10", "CBM_5_12", "cds_searched"]


def put(path, header, rows):
    with path.open("w", newline="") as fh:
        w = csv.writer(fh, delimiter="\t")
        w.writerow(header)
        w.writerows(rows)
    return path


def _panel(md, v=0.0, xmax=10):
    fig = plt.figure(figsize=(2, 1), dpi=100)
    ax = fig.add_axes([0.1, 0.1, 0.8, 0.8])
    off = 0.06 * (xmax + 1) + 0.25
    t = ax.text(v + off, 0, f"{int(v)}", va="center", ha="left", fontsize=8)
    ax.plot([md, md], [-1, 1])
    ax.set_xlim(-0.8, xmax + 0.26 * (xmax + 1) + 0.8)
    ax.set_ylim(1, -1)
    return fig, ax, t, off


def _crossed(ax, t, md):
    bb = t.get_window_extent(ax.figure.canvas.get_renderer())
    mx = ax.transData.transform((md, 0))[0]
    return bb.x0 - 1 < mx < bb.x1 + 1


def test_struck_count_moves_past_the_median():
    fig, ax, t, off = _panel(md=1.0)
    assert _crossed(ax, t, 1.0)                      # the old placement is struck
    m.clear_median(ax, [(t, 1.0, off)])
    assert t.get_position()[0] == 1.0 + off and not _crossed(ax, t, 1.0)
    plt.close(fig)


def test_clear_count_does_not_move():
    for md in (5.0, -0.5):                            # median well right of the label, or left of the point
        fig, ax, t, off = _panel(md=md)
        x = t.get_position()[0]
        m.clear_median(ax, [(t, md, off)])
        assert t.get_position()[0] == x
        plt.close(fig)


def test_no_median_crosses_a_count_in_a_rendered_figure(tmp_path, monkeypatch):
    # Every reference median sits half a count right of its isolate's count, inside the old label span: before this
    # card all ten counts were crossed (checked when the test was written).
    iso = put(tmp_path / "iso.tsv", COLS, [
        ["Streptomyces", "isolate", "AS-971", 0, 0, 0, 0, 7000],
        ["Kribbella", "isolate", "AS-973", 1, 1, 1, 1, 7200]])
    refs = [["Streptomyces", "reference", f"REF_S{i}", i % 2, i % 2, i % 2, i % 2, 6000] for i in range(8)]
    refs += [["Kribbella", "reference", f"REF_K{i}", 1 + i % 2, 1 + i % 2, 1 + i % 2, 1 + i % 2, 6800] for i in range(8)]
    ref = put(tmp_path / "ref.tsv", COLS, refs)
    gen = put(tmp_path / "genomes.tsv", ["strain", "genus", "row_note"],
              [["AS-971", "Streptomyces", ""], ["AS-973", "Kribbella", ""]])
    seen = []
    real = m.clear_median

    def spy(ax, counts):
        real(ax, counts)
        seen.extend(_crossed(ax, t, md) for t, md, _ in counts)

    monkeypatch.setattr(m, "clear_median", spy)
    assert m.main(["--genomes", str(gen), "--isolates", str(iso), "--references", str(ref),
                   "--out", str(tmp_path / "out"), "--print-width", "6.5"]) == 0
    assert len(seen) == 2 * 5 and not any(seen)      # every count of every panel checked; none crossed
