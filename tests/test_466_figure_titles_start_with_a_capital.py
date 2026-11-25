"""House rule 13: titles, panel titles, axis titles and legend titles start with a capital letter. figure_house_rules
scan-titles lists literal titles in renderer code that start lower case (WARN TITLE_LOWER_CASE); names written lower
case by convention, and titles that start with a non-letter, pass. The rule row is on the house-rules page."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import figure_house_rules as fhr  # noqa: E402


def _scan(tmp_path, py="", r=""):
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "plot.py").write_text(py)
    if r:
        (tmp_path / "fig.R").write_text(r)
    hits = fhr.scan_source(tmp_path, titles=True)
    assert all(h["rule"] == "TITLE_LOWER_CASE" for h in hits)
    assert not [h for h in fhr.scan_source(tmp_path) if h["rule"] == "TITLE_LOWER_CASE"]   # scan-source is unchanged
    return hits


def test_lower_case_titles_are_listed(tmp_path):
    hits = _scan(tmp_path, py=(
        "ax.set_title('genes by class')\n"                 # flagged
        "fig.suptitle(f'mean identity of {n} genes')\n"    # f-string lead, flagged
        "ax.set_xlabel('Isolate')\n"                       # fine
        "ax.set_ylabel(ylabel='top-10 identity (%)')\n"    # keyword, flagged
        "ax.legend(title='genus')\n"                       # legend title, flagged
        "ax.text(0, 0, 'n = 5')\n"                         # not a title
        "ax.set_title('smCOG families')\n"                 # allowed lower-case name
        "ax.set_title('$\\\\it{Streptomyces}$ isolates')\n"  # italic name, not a letter
        "ax.set_title(name)\n"                             # not a literal: by hand
    ), r='p + ggtitle("isolates by host") + labs(x = "Host group", y = "count")\ndf <- data.frame(x = "a")\n')
    where = sorted(h["where"].split(":")[-1] for h in hits if h["where"].endswith((".py:1", ".py:2", ".py:4", ".py:5")))
    assert where == ["1", "2", "4", "5"]
    assert all(h["level"] == "WARN" for h in hits)
    r_hits = [h["detail"] for h in hits if h["where"].startswith("fig.R")]
    assert any("isolates by host" in d for d in r_hits) and any("'count'" in d for d in r_hits)
    assert not any("Host group" in d for d in r_hits)
    assert len(hits) == 6


def test_title_starts_lower_rule():
    assert fhr.title_starts_lower("genes") and fhr.title_starts_lower("  genes")
    for ok in ("Genes", "smCOG1002 genes", "antiSMASH regions", "dDDH to type strains", "pH", "nr and ClusteredNR", "16S identity",
               "*Nocardia* isolates", "$\\it{S.}$ sp.", ""):
        assert not fhr.title_starts_lower(ok), ok


def test_host_group_axis_label_and_rule_row():
    assert fhr.HOST_GROUP_AXIS_LABEL == "Host group (as deposited)"
    page = (ROOT / "docs" / "FIGURE_HOUSE_RULES.md").read_text()
    row = next(line for line in page.splitlines() if line.startswith("| 13 |"))
    assert "start with a capital letter" in row and "TITLE_LOWER_CASE" in row and "scan-titles" in row
    assert '"Host group (as deposited)"' in page and "host group (as deposited)" not in page


def test_cli_scan_titles_exits_zero_and_lists(tmp_path, capsys):
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "plot.py").write_text("ax.set_title('lower')\n")
    assert fhr.main(["scan-titles", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "TITLE_LOWER_CASE" in out and "0 error(s), 1 warning(s)" in out
    assert fhr.main(["scan-source", str(tmp_path)]) == 0
    assert "TITLE_LOWER_CASE" not in capsys.readouterr().out
