"""blastp_identity_figures by-class with `--group-table`: one panel per group, in table order, instead of the antiSMASH
classes; any region gene can be listed; `--group-label` names the grouping in the titles; long group names wrap.
Refusals: a gene outside its genome's regions, a gene listed twice, a blank group, missing columns, a label without a
table. Uses the synthetic world of test_451_blastp_identity_figures."""
import csv
import importlib.util
import json
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("_t451_groups", Path(__file__).with_name("test_451_blastp_identity_figures.py"))
_t451 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_t451)
_run, world = _t451._run, _t451.world  # world is the 451 card's pytest fixture, reused here

LONG = "Family with a deliberately long name that cannot fit on one line of a single-column panel title"


def _table(w, body, name="groups.tsv"):
    p = w["tmp"] / name
    p.write_text("strain\tgene\tgroup\tnote\n" + body)
    return p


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


def test_panels_follow_the_group_table(world, monkeypatch):
    titles = _titles(monkeypatch)
    # ctg1_3 is a region gene that is not core: a group table may list it
    t = _table(world, f"S1\tctg1_2\t{LONG}\t\nS1\tctg1_1\tAlpha\t\nS2\tctg2_1\tAlpha\t\nS1\tctg1_3\tAlpha\t\nX9\tctg9_1\tAlpha\tgenome not drawn\n")
    out = world["tmp"] / "grp"
    assert _run(world, out, "--figure", "by-class", "--grid", "column", "--group-table", str(t),
                "--group-label", "enzyme family", "--title-counts") == 0   # panel counts are opt-in from .466
    rows = list(csv.DictReader(open(out / "BLASTP_IDENTITY_BY_GROUP_numbers.tsv"), delimiter="\t"))
    assert list(rows[0])[:5] == ["group", "strain", "genus", "genes", "genes_with_hit"]
    assert (out / "BLASTP_IDENTITY_BY_GROUP.png").is_file() and (out / "GENES_WITHOUT_HIT.tsv").is_file()
    assert not (out / "BLASTP_IDENTITY_BY_CLASS.png").exists()
    assert [r["group"] for r in rows if r["strain"] == "S1"] == [LONG, "Alpha"]          # table order, not alphabetical
    a1 = next(r for r in rows if r["group"] == "Alpha" and r["strain"] == "S1")
    assert a1["genes"] == "2"
    info = json.loads((out / "RUN_INFO.json").read_text())["group_table"]
    assert info["genes"] == 4 and info["groups"] == [LONG, "Alpha"] and info["rows_for_genomes_not_drawn"] == 1
    assert len(info["sha256"]) == 64
    panel = [x for x in titles if x.startswith("Family with")]
    assert panel and "\n" in panel[0] and "core genes" not in panel[0]                   # wrapped, no class wording
    alpha = [x for x in titles if x.startswith("Alpha (n = ")]
    assert alpha and " of 3 genes with a hit" in alpha[0]                                  # hits out of listed genes
    assert not any(x.startswith(("PKS", "NRPS", "RiPP", "Terpene")) for x in titles)


def test_default_is_unchanged_without_a_table(world, monkeypatch):
    titles = _titles(monkeypatch)
    out = world["tmp"] / "classes"
    assert _run(world, out, "--figure", "by-class", "--grid", "column", "--title-counts") == 0
    rows = list(csv.DictReader(open(out / "BLASTP_IDENTITY_BY_CLASS_numbers.tsv"), delimiter="\t"))
    assert list(rows[0])[:5] == ["bgc_class", "strain", "genus", "core_genes", "core_genes_with_hit"]
    assert (out / "CORE_GENES_WITHOUT_HIT.tsv").is_file()
    assert json.loads((out / "RUN_INFO.json").read_text())["group_table"] == {}
    assert any(" core genes (n = " in x for x in titles)


@pytest.mark.parametrize("body,msg", [
    ("S1\tctg9_9\tAlpha\t\n", "not a gene in that genome"),
    ("S1\tctg1_1\tAlpha\t\nS1\tctg1_1\tBeta\t\n", "listed twice"),
    ("S1\tctg1_1\t\t\n", "blank group"),
    ("X9\tctg9_1\tAlpha\t\n", "no row names a drawn genome"),
])
def test_group_table_refusals(world, capsys, body, msg):
    t = _table(world, body, "bad.tsv")
    with pytest.raises(SystemExit) as e:
        _run(world, world["tmp"] / "bad", "--figure", "by-class", "--group-table", str(t))
    assert e.value.code == 2 and msg in capsys.readouterr().err


def test_columns_label_and_omit_checks(world, capsys):
    cols = world["tmp"] / "cols.tsv"
    cols.write_text("strain\tlocus_tag\tgroup\nS1\tctg1_1\tAlpha\n")
    for extra, msg in ((["--group-table", str(cols)], "needs columns"),
                       (["--group-label", "family"], "--group-label needs --group-table"),
                       (["--omit-class", "Nope"], "is not a class")):
        with pytest.raises(SystemExit) as e:
            _run(world, world["tmp"] / "x", "--figure", "by-class", *extra)
        assert e.value.code == 2 and msg in capsys.readouterr().err
    t = _table(world, "S1\tctg1_1\tAlpha\t\n", "one.tsv")
    with pytest.raises(SystemExit) as e:
        _run(world, world["tmp"] / "y", "--figure", "by-class", "--group-table", str(t), "--omit-class", "Alpha")
    assert e.value.code == 2 and "at least one group" in capsys.readouterr().err


def _hlines(monkeypatch):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.axes import Axes
    calls, real = [], Axes.hlines

    def spy(self, y, xmin, xmax, *args, **kwargs):
        calls.append((y, xmin, xmax))
        return real(self, y, xmin, xmax, *args, **kwargs)
    monkeypatch.setattr(Axes, "hlines", spy)
    return calls


def test_thin_cell_median_line_only_when_asked(world, monkeypatch):
    calls = _hlines(monkeypatch)
    # S1 has two genes with a value in group Alpha (a cell of two) and S2 one (a cell of one)
    t = _table(world, "S1\tctg1_1\tAlpha\t\nS1\tctg1_2\tAlpha\t\nS2\tctg2_1\tAlpha\t\n", "thin.tsv")
    assert _run(world, world["tmp"] / "off", "--figure", "by-class", "--group-table", str(t)) == 0
    assert calls == []
    assert _run(world, world["tmp"] / "on", "--figure", "by-class", "--group-table", str(t), "--thin-cell-median") == 0
    rows = list(csv.DictReader(open(world["tmp"] / "on" / "BLASTP_IDENTITY_BY_GROUP_numbers.tsv"), delimiter="\t"))
    thin = [r for r in rows if r["genes_with_hit"] in ("1", "2", "3", "4")]
    assert len(thin) == len(calls) and any(r["genes_with_hit"] == "1" for r in thin)   # one line per cell of one to four
    assert all(float(r["median"]) in {round(c[0], 1) for c in calls} for r in thin)
    assert json.loads((world["tmp"] / "on" / "RUN_INFO.json").read_text())["thin_cell_median"] is True
