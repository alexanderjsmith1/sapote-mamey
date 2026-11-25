"""Per-protein BLASTp ledger: the runner appends one row per protein at each state change, and
tools/blastp_protein_ledger.py reduces the ledgers to the latest state per protein. Synthetic files only."""
import csv
import importlib.util
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "tools/blastp_crawl/nr_rid_runner.py"
sys.path.insert(0, str(ROOT / "tools"))
import blastp_protein_ledger as bpl  # noqa: E402

QUERY = ">AS-1|ctg1|region001|NRPS|ctg1_1\nMSTNPKPQR*\n>AS-1|ctg1|region001|NRPS|ctg1_2\nmkvl ae\n"


def runner(tmp_path, monkeypatch, base="_LANE_T"):
    monkeypatch.setenv("SAPOTE_WORKSPACE_ROOT", str(tmp_path))
    monkeypatch.setenv("RID_DATABASE", "nr_cluster_seq")
    monkeypatch.setenv("RID_QUERIES", "_QUERIES_T")
    monkeypatch.setenv("RID_BASE", base)
    spec = importlib.util.spec_from_file_location(f"rid_runner_466_ledger_{base}", RUNNER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def rows(path):
    with open(path, newline="") as fh:
        return list(csv.DictReader(fh))


def test_record_proteins_writes_one_row_per_protein_keyed_by_residues(tmp_path, monkeypatch):
    mod = runner(tmp_path, monkeypatch)
    assert mod.record_proteins(QUERY, "AS-1/p/q.faa", "R1", "sent") == 2
    assert mod.record_proteins(QUERY, "AS-1/p/q.faa", "R1",
                               {"AS-1|ctg1|region001|NRPS|ctg1_1": "fetched_hits"}) == 2
    r = rows(mod.PROTEIN_LEDGER)
    assert [x["state"] for x in r] == ["sent", "sent", "fetched_hits", "failed"]   # a title missing from the dict is failed
    assert r[0]["protein_sha256"] == mod.protein_sha("MSTNPKPQR") == bpl.protein_sha("mstnpkpqr")
    assert r[1]["protein_sha256"] == mod.protein_sha("MKVLAE")
    assert list(r[0]) == mod.PROTEIN_LEDGER_COLS


def test_unknown_state_is_refused(tmp_path, monkeypatch):
    mod = runner(tmp_path, monkeypatch)
    with pytest.raises(ValueError):
        mod.record_proteins(QUERY, "k", "R1", "done")


def test_formula_like_titles_are_neutralised(tmp_path, monkeypatch):
    mod = runner(tmp_path, monkeypatch)
    mod.record_proteins(">=HYPERLINK(1)\nMKV\n", "k", "R1", "sent")
    assert not rows(mod.PROTEIN_LEDGER)[0]["query_title"].startswith("=")


def test_runner_records_every_terminal_state():
    src = RUNNER.read_text()
    calls = re.findall(r"record_proteins\([^\n]*", src)
    assert len(calls) >= 8   # definition use sites: sent, fetched, parked x2, unsure, unbound, held, expired
    for state in ('"sent"', '"failed"', '"fetched_hits"', '"fetched_no_hits"'):
        assert state in src


def test_tool_takes_latest_state_and_counts_never_sent(tmp_path, monkeypatch):
    a = runner(tmp_path, monkeypatch, "_LANE_A")
    a.record_proteins(QUERY, "AS-1/p/q.faa", "R1", "sent")
    b = runner(tmp_path, monkeypatch, "_LANE_B")
    b.record_proteins(QUERY, "AS-1/p/q.faa", "R2", {"AS-1|ctg1|region001|NRPS|ctg1_1": "fetched_no_hits",
                                                    "AS-1|ctg1|region001|NRPS|ctg1_2": "fetched_hits"})
    fa = tmp_path / "genes.faa"
    fa.write_text(QUERY + ">AS-1|ctg2|region002|T1PKS|ctg2_9\nMNEW\n")
    root = tmp_path / "Blastp RESULTS"
    out = tmp_path / "states.tsv"
    assert bpl.main(["--root", str(root), "--proteins", str(fa), "--out", str(out)]) == 0
    got = {r["title"].split("|")[-1]: r["state"] for r in csv.DictReader(open(out), delimiter="\t")}
    assert got == {"ctg1_1": "no_hits", "ctg1_2": "with_hits", "ctg2_9": "never_sent"}


def test_tool_waiting_and_lane_filter(tmp_path, monkeypatch, capsys):
    a = runner(tmp_path, monkeypatch, "_LANE_A")
    a.record_proteins(QUERY, "k", "R1", "sent")
    root = tmp_path / "Blastp RESULTS"
    assert bpl.main(["--root", str(root), "--lanes", "_LANE_A"]) == 0
    assert "waiting=2" in capsys.readouterr().out
    assert bpl.main(["--root", str(root), "--lanes", "_LANE_Z"]) == 0
    assert "total=0" in capsys.readouterr().out


def test_tool_refuses_existing_out_and_bad_state(tmp_path, monkeypatch):
    a = runner(tmp_path, monkeypatch, "_LANE_A")
    a.record_proteins(QUERY, "k", "R1", "sent")
    root = tmp_path / "Blastp RESULTS"
    out = tmp_path / "x.tsv"; out.write_text("keep")
    with pytest.raises(SystemExit):
        bpl.main(["--root", str(root), "--out", str(out)])
    assert out.read_text() == "keep"
    led = root / "_LANE_A" / "_protein_ledger.csv"
    led.write_text(led.read_text() + "abc,t,k,R,bogus,2026-01-01 00:00:00,\n")
    with pytest.raises(SystemExit):
        bpl.main(["--root", str(root)])
