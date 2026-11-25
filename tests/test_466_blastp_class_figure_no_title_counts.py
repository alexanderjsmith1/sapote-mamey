"""blastp_identity_figures by-class panel titles: by default each panel is titled with its class or group name only,
without "(n = ... with a hit; median ...)" (no numbers on the plots); `--title-counts` opts in to the counts, and
`--no-title-counts` is kept as an explicit spelling of the default. The numbers table is the same either way, RUN_INFO.json
records the choice, and every by-class run writes <base>_panels.tsv with the numbers a title would print. Uses the synthetic world of test_451_blastp_identity_figures."""
import json
from pathlib import Path
import importlib.util

_spec = importlib.util.spec_from_file_location("_t451_ntc", Path(__file__).with_name("test_451_blastp_identity_figures.py"))
_t451 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_t451)
_run, world = _t451._run, _t451.world  # world is the 451 card's pytest fixture, reused here


def _titles(monkeypatch):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.axes import Axes
    seen, real = [], Axes.set_title

    def spy(self, label, *args, **kwargs):
        seen.append(label)
        return real(self, label, *args, **kwargs)
    monkeypatch.setattr(Axes, "set_title", spy)
    return seen


def _panel_titles(titles):
    return [t for t in titles if t]


def test_default_titles_have_no_counts(world, monkeypatch):
    titles = _titles(monkeypatch)
    out = world["tmp"] / "default"
    assert _run(world, out, "--figure", "by-class", "--grid", "column") == 0
    panel = _panel_titles(titles)
    assert panel and all(t.endswith(" core genes") for t in panel)
    assert json.loads((out / "RUN_INFO.json").read_text())["title_counts"] is False


def test_title_counts_opt_in(world, monkeypatch):
    titles = _titles(monkeypatch)
    out = world["tmp"] / "with_counts"
    assert _run(world, out, "--figure", "by-class", "--grid", "column", "--title-counts") == 0
    assert any(" core genes (n = " in t and "median" in t for t in _panel_titles(titles))
    assert json.loads((out / "RUN_INFO.json").read_text())["title_counts"] is True


def test_no_title_counts_class_panels(world, monkeypatch):
    titles = _titles(monkeypatch)
    base = world["tmp"] / "base"
    assert _run(world, base, "--figure", "by-class", "--grid", "column", "--title-counts") == 0
    titles.clear()
    out = world["tmp"] / "no_counts"
    assert _run(world, out, "--figure", "by-class", "--grid", "column", "--no-title-counts") == 0
    panel = _panel_titles(titles)
    assert panel and all(t.endswith(" core genes") for t in panel)
    assert not any("n =" in t or "median" in t or "with a hit" in t for t in panel)
    # the numbers stay in the table, byte for byte
    assert (out / "BLASTP_IDENTITY_BY_CLASS_numbers.tsv").read_bytes() == (base / "BLASTP_IDENTITY_BY_CLASS_numbers.tsv").read_bytes()
    assert json.loads((out / "RUN_INFO.json").read_text())["title_counts"] is False


def test_no_title_counts_group_panels(world, monkeypatch):
    titles = _titles(monkeypatch)
    t = world["tmp"] / "groups.tsv"
    t.write_text("strain\tgene\tgroup\nS1\tctg1_1\tAlpha\nS2\tctg2_1\tAlpha\nS1\tctg1_2\tBeta\n")
    out = world["tmp"] / "grp_no_counts"
    assert _run(world, out, "--figure", "by-class", "--grid", "column", "--group-table", str(t),
                "--group-label", "enzyme family", "--no-title-counts") == 0
    panel = _panel_titles(titles)
    assert "Alpha" in panel and "Beta" in panel
    assert not any("n =" in x or "median" in x for x in panel)


def test_panels_table_matches_the_titles(world, monkeypatch):
    import csv
    titles = _titles(monkeypatch)
    out = world["tmp"] / "panels"
    assert _run(world, out, "--figure", "by-class", "--grid", "column", "--title-counts") == 0
    rows = list(csv.DictReader(open(out / "BLASTP_IDENTITY_BY_CLASS_panels.tsv"), delimiter="\t"))
    assert list(rows[0]) == ["bgc_class", "page", "drawn", "core_genes_with_hit", "core_genes", "median"]
    for r in rows:
        if r["drawn"] == "yes" and r["median"]:
            want = f"{r['bgc_class']} core genes (n = {r['core_genes_with_hit']} with a hit; median {r['median']}%)"
            assert want in titles, (want, titles)
    out2 = world["tmp"] / "panels_nc"
    assert _run(world, out2, "--figure", "by-class", "--grid", "column", "--no-title-counts") == 0
    assert (out2 / "BLASTP_IDENTITY_BY_CLASS_panels.tsv").read_bytes() == (out / "BLASTP_IDENTITY_BY_CLASS_panels.tsv").read_bytes()
