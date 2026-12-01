"""Card 467 rid_runner_rescan_and_length_park.

A query staged after RUN start was never seen until the lane restarted, and a restart drops nothing but costs a sweep
of every waiting RID. --rescan-min N re-reads the query folder every N minutes. A protein parked for its length
("run manually") was never sent again, because parked rows are left out of every later queue; a row parked only for
length now returns to the queue when the run's --max-aa admits that length, and its note says how. No network calls."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _t443():
    spec = importlib.util.spec_from_file_location("t443_for_467d", ROOT / "tests/test_443_blastp_crawl_runner.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_length_park_is_lifted_by_a_higher_max_aa(tmp_path, monkeypatch):
    t = _t443()
    long_seq = "M" + "ACDEFGHIKLMNPQRSTVWY" * 60        # 1201 aa, above the default --max-aa 1000
    t.stage(tmp_path, ["big", "ok"], seqs={"big": long_seq})
    mod, clock, ncbi = t.load(tmp_path, monkeypatch)
    mod.cmd_run(t.args(hours=2.0))
    row = {Path(k).name: r for k, r in mod.load_ledger().items()}["AS-1__big.faa"]
    assert row["status"] == "submit_failed_parked" and "rerun the lane with --max-aa above 1201" in row["note"]
    assert ncbi.submits == ["ok"]
    mod2, clock2, ncbi2 = t.load(tmp_path, monkeypatch)
    mod2.cmd_run(t.args(hours=2.0, max_aa=2000))
    assert ncbi2.submits == ["big"] and t.statuses(mod2)["AS-1__big.faa"] == "fetched"


def test_length_park_stays_when_the_limit_is_unchanged(tmp_path, monkeypatch):
    t = _t443()
    t.stage(tmp_path, ["big"], seqs={"big": "M" + "ACDEFGHIKLMNPQRSTVWY" * 60})
    mod, clock, ncbi = t.load(tmp_path, monkeypatch)
    mod.cmd_run(t.args(hours=1.0))
    mod2, clock2, ncbi2 = t.load(tmp_path, monkeypatch)
    mod2.cmd_run(t.args(hours=1.0))
    assert ncbi.submits == [] and ncbi2.submits == []


def test_rescan_queues_a_file_staged_after_run_start(tmp_path, monkeypatch):
    t = _t443()
    t.stage(tmp_path, ["g0"])
    mod, clock, ncbi = t.load(tmp_path, monkeypatch)
    real = mod.all_query_files
    calls = {"n": 0}

    def growing():
        calls["n"] += 1
        if calls["n"] == 2:   # the first rescan: a file staged while the lane runs
            d = tmp_path / "Blastp RESULTS/_QUERIES_T/AS-1/AS-1_p0099"
            d.mkdir(parents=True, exist_ok=True)
            (d / "AS-1__g1.faa").write_text(f">AS-1|BGC1|gene=g1|aa=60\n{t.NORMAL}\n")
        return real()
    monkeypatch.setattr(mod, "all_query_files", growing)
    mod.cmd_run(t.args(hours=3.0, rescan_min=30.0))
    assert ncbi.submits == ["g0", "g1"]
    assert "RESCAN: 1 new query files queued" in (tmp_path / "Blastp RESULTS/_LANE_T/_run.log").read_text()
    assert t.statuses(mod) == {"AS-1__g0.faa": "fetched", "AS-1__g1.faa": "fetched"}


def test_without_rescan_a_new_file_waits_for_the_next_run(tmp_path, monkeypatch):
    t = _t443()
    t.stage(tmp_path, ["g0"])
    mod, clock, ncbi = t.load(tmp_path, monkeypatch)
    real = mod.all_query_files
    calls = {"n": 0}

    def growing():
        calls["n"] += 1
        return real()
    monkeypatch.setattr(mod, "all_query_files", growing)
    mod.cmd_run(t.args(hours=3.0))
    assert ncbi.submits == ["g0"] and calls["n"] == 1
