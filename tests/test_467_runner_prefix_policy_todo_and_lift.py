"""Card 467 runner_prefix_policy_todo_and_lift.

With RID_REQUIRE_BGC_PREFIX=1 the RUN-start check refused a lane when any query file lacked the <strain>|<BGC>|
prefix, including files whose results were already fetched, so a lane with old-layout results could never run under
the policy. It now counts only the queries the run will send. A query parked mid-run for a missing prefix stayed
parked even after it was fixed in place; it now returns to the queue, at RUN start or rescan, once its file has the
prefix. Fake clock and transport; no BLAST request is made."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _t443():
    spec = importlib.util.spec_from_file_location("t443_for_467_prefix", ROOT / "tests/test_443_blastp_crawl_runner.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def query(t, root, gene, prefixed):
    p = root / "Blastp RESULTS/_QUERIES_T/AS-1" / f"AS-1_{gene}" / f"AS-1__{gene}.faa"
    p.parent.mkdir(parents=True, exist_ok=True)
    head = f">AS-1|BGC001|gene={gene}|aa=60" if prefixed else f">gene={gene}|aa=60"
    p.write_text(f"{head}\n{t.NORMAL}\n")
    return p


def test_fetched_bare_file_does_not_refuse_the_lane(tmp_path, monkeypatch):
    t = _t443()
    query(t, tmp_path, "g0", prefixed=False)
    monkeypatch.delenv("RID_REQUIRE_BGC_PREFIX", raising=False)
    mod, clock, ncbi = t.load(tmp_path, monkeypatch)
    mod.cmd_run(t.args(hours=1.0))
    assert t.statuses(mod)["AS-1__g0.faa"] == "fetched"
    query(t, tmp_path, "g1", prefixed=True)
    monkeypatch.setenv("RID_REQUIRE_BGC_PREFIX", "1")
    mod2, clock2, ncbi2 = t.load(tmp_path, monkeypatch)
    assert mod2.cmd_run(t.args(hours=1.0)) == 0
    assert ncbi2.submits == ["g1"]


def test_unsent_bare_file_still_refuses_at_start(tmp_path, monkeypatch):
    t = _t443()
    query(t, tmp_path, "g0", prefixed=False)
    monkeypatch.setenv("RID_REQUIRE_BGC_PREFIX", "1")
    mod, clock, ncbi = t.load(tmp_path, monkeypatch)
    assert mod.cmd_run(t.args(hours=1.0)) == 2 and ncbi.submits == []


def _park(mod, path):
    led = mod.load_ledger()
    key = mod.relkey(path)
    led[key] = {"strain": "AS-1", "bgc": path.parent.name, "file": key, "rid": "", "rtoe": 0, "submit_iso": "",
                "status": "submit_failed_parked", "fetch_iso": "", "note": mod.PREFIX_PARK_NOTE}
    mod.save_ledger(led)


def test_prefix_parked_file_fixed_in_place_is_sent_once(tmp_path, monkeypatch):
    t = _t443()
    p = query(t, tmp_path, "g0", prefixed=True)          # fixed in place after it was parked
    monkeypatch.setenv("RID_REQUIRE_BGC_PREFIX", "1")
    mod, clock, ncbi = t.load(tmp_path, monkeypatch)
    _park(mod, p)
    assert mod.cmd_run(t.args(hours=1.0)) == 0
    assert ncbi.submits == ["g0"] and t.statuses(mod)["AS-1__g0.faa"] == "fetched"
    mod2, clock2, ncbi2 = t.load(tmp_path, monkeypatch)
    mod2.cmd_run(t.args(hours=1.0))
    assert ncbi2.submits == []                          # sent once, not again


def test_prefix_parked_file_still_bare_stays_parked(tmp_path, monkeypatch):
    t = _t443()
    p = query(t, tmp_path, "g0", prefixed=False)
    monkeypatch.setenv("RID_REQUIRE_BGC_PREFIX", "1")
    mod, clock, ncbi = t.load(tmp_path, monkeypatch)
    _park(mod, p)
    assert mod.cmd_run(t.args(hours=1.0)) == 0          # nothing to send, nothing to refuse
    assert ncbi.submits == [] and t.statuses(mod)["AS-1__g0.faa"] == "submit_failed_parked"


def test_rescan_lifts_a_prefix_park_fixed_during_the_run(tmp_path, monkeypatch):
    t = _t443()
    p = query(t, tmp_path, "g0", prefixed=False)
    q = query(t, tmp_path, "g1", prefixed=True)
    monkeypatch.delenv("RID_REQUIRE_BGC_PREFIX", raising=False)
    mod, clock, ncbi = t.load(tmp_path, monkeypatch)
    _park(mod, p)
    real = mod.all_query_files
    calls = {"n": 0}

    def fix_then_list():
        calls["n"] += 1
        if calls["n"] == 2:
            query(t, tmp_path, "g0", prefixed=True)     # fixed in place while the lane runs
        return real()
    monkeypatch.setattr(mod, "all_query_files", fix_then_list)
    mod.cmd_run(t.args(hours=3.0, rescan_min=30.0))
    assert sorted(ncbi.submits) == ["g0", "g1"]
