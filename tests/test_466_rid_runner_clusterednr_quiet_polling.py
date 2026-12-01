"""Card 466 clusterednr_quiet_polling: a ClusteredNR lane checks first at 150 s and slow searches once an hour. No network calls."""
import importlib.util, time
from pathlib import Path
SCRIPT = Path(__file__).resolve().parents[1] / "tools/blastp_crawl/nr_rid_runner.py"

def load(tmp_path, monkeypatch, db):
    monkeypatch.setenv("SAPOTE_WORKSPACE_ROOT", str(tmp_path)); monkeypatch.setenv("RID_QUERIES", "_QUERIES_T")
    monkeypatch.setenv("RID_BASE", "_LANE_T"); monkeypatch.setenv("RID_DATABASE", db)
    spec = importlib.util.spec_from_file_location("rid_runner_466_clnr", SCRIPT)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod

def test_clusterednr_first_check_waits(tmp_path, monkeypatch):
    m = load(tmp_path, monkeypatch, "nr_cluster_seq")
    assert m.clnr_hold(60, 0) and m.clnr_hold(149, 0) and not m.clnr_hold(150, 0)

def test_clusterednr_slow_search_checked_hourly(tmp_path, monkeypatch):
    monkeypatch.setenv("RID_CLNR_QUIET_GAP", "3600")   # the gap is a setting; card 467 changed its default to 6 h
    m = load(tmp_path, monkeypatch, "nr_cluster_seq")
    assert not m.clnr_hold(200, time.time() - 90)        # inside the first 5 min: normal ladder
    assert m.clnr_hold(900, time.time() - 600)           # older than 5 min, checked 10 min ago: wait
    assert not m.clnr_hold(900, time.time() - 3700)      # an hour since the last check: due

def test_nr_database_is_unchanged(tmp_path, monkeypatch):
    m = load(tmp_path, monkeypatch, "nr")
    assert not m.clnr_hold(10, 0) and not m.clnr_hold(900, time.time() - 10)

def test_gate_sits_before_the_status_call():
    src = SCRIPT.read_text(encoding="utf-8")
    assert src.index("and clnr_hold(age, last_poll):") < src.index("last_status_at = time.time()") < src.index("st = status(rid)")

def test_requests_per_protein_drop(tmp_path, monkeypatch):
    """A search stuck 1 h costs 4 checks in its first hour instead of about 20; one ready at 130 s costs 1."""
    monkeypatch.setenv("RID_CLNR_QUIET_GAP", "3600")
    m = load(tmp_path, monkeypatch, "nr_cluster_seq")
    def checks(ready_at, horizon):
        t, last, n = 0.0, 0.0, 0
        while t < horizon:
            if t >= ready_at and last: pass
            due = not (m.clnr_hold(t, last_ts(last, t)) or (last and t - last < m.poll_interval(t)) or (not last and t < m.first_check_after(30)))
            if due: n += 1; last = t
            if last and t >= ready_at: break
            t += 5
        return n
    def last_ts(last, t): return (time.time() - (t - last)) if last else 0
    assert checks(130, 3600) == 1
    assert checks(10 ** 9, 3600) <= 5
