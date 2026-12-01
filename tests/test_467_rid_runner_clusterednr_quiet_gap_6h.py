"""Card 467 clusterednr_quiet_gap_6h: by default a ClusteredNR search older than 5 min is checked every 6 h, not every hour.
Measured 25 Nov: 15 lanes, 118 of 126 waiting searches over 6 h old; hourly checks of them were about 120 of 216 requests an hour.
No network calls."""
import importlib.util, time
from pathlib import Path
SCRIPT = Path(__file__).resolve().parents[1] / "tools/blastp_crawl/nr_rid_runner.py"

def load(tmp_path, monkeypatch, db="nr_cluster_seq", **env):
    monkeypatch.setenv("SAPOTE_WORKSPACE_ROOT", str(tmp_path)); monkeypatch.setenv("RID_QUERIES", "_QUERIES_T")
    monkeypatch.setenv("RID_BASE", "_LANE_T"); monkeypatch.setenv("RID_DATABASE", db)
    monkeypatch.delenv("RID_CLNR_QUIET_GAP", raising=False)
    for k, v in env.items(): monkeypatch.setenv(k, v)
    spec = importlib.util.spec_from_file_location("rid_runner_467_gap", SCRIPT)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod

def test_default_gap_is_six_hours(tmp_path, monkeypatch):
    assert load(tmp_path, monkeypatch).CLNR_QUIET_GAP == 21600

def test_slow_search_waits_six_hours(tmp_path, monkeypatch):
    m = load(tmp_path, monkeypatch)
    assert m.clnr_hold(4000, time.time() - 3700)          # checked an hour ago: still waits
    assert not m.clnr_hold(30000, time.time() - 21700)    # six hours since the last check: due

def test_fast_searches_unchanged(tmp_path, monkeypatch):
    m = load(tmp_path, monkeypatch)
    assert m.clnr_hold(149, 0) and not m.clnr_hold(150, 0)   # first check still at 150 s
    assert not m.clnr_hold(200, time.time() - 90)           # inside the first 5 min: normal ladder

def test_environment_still_overrides(tmp_path, monkeypatch):
    assert load(tmp_path, monkeypatch, RID_CLNR_QUIET_GAP="3600").CLNR_QUIET_GAP == 3600

def test_nr_unchanged(tmp_path, monkeypatch):
    m = load(tmp_path, monkeypatch, db="nr")
    assert not m.clnr_hold(4000, time.time() - 3700)

def test_quiet_gap_skipped_after_a_network_error():
    """After a failed status check the error backoff (at most 30 min) decides, not the 6 h quiet gap."""
    src = SCRIPT.read_text(encoding="utf-8")
    assert "if not poll_errs.get(rid) and clnr_hold(age, last_poll):" in src
