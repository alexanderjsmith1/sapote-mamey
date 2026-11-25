"""Card 466 rid_runner_status_gap: status checks from one lane are spaced so the fleet stays near NCBI's rate.

A restarted lane resumed every in-flight RID with no record of its last check, and the poll pass, run every
5 s, checked all due RIDs back to back: about one request per second for the first 15 s of each lane. Five
lanes restarted in turn did that five times. status_gap() spaces one lane's checks by 10 s times the number of
live runners, so the fleet as a whole stays near one check per 10 s. No network calls."""
import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "tools/blastp_crawl/nr_rid_runner.py"


def load(tmp_path, monkeypatch, **env):
    monkeypatch.setenv("SAPOTE_WORKSPACE_ROOT", str(tmp_path))
    monkeypatch.setenv("RID_QUERIES", "_QUERIES_T")
    monkeypatch.setenv("RID_BASE", "_LANE_T")
    monkeypatch.delenv("RID_STATUS_GAP_FLEET", raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    spec = importlib.util.spec_from_file_location("rid_runner_466_gap", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_gap_scales_with_live_runners(tmp_path, monkeypatch):
    mod = load(tmp_path, monkeypatch)
    for n, want in ((1, 10), (5, 50), (10, 100)):
        monkeypatch.setattr(mod, "live_runner_count", lambda n=n: n)
        mod._GAP["t"] = 0.0
        assert mod.status_gap() == want


def test_gap_can_be_set_from_the_environment(tmp_path, monkeypatch):
    mod = load(tmp_path, monkeypatch, RID_STATUS_GAP_FLEET="20")
    monkeypatch.setattr(mod, "live_runner_count", lambda: 3)
    mod._GAP["t"] = 0.0
    assert mod.status_gap() == 60


def test_poll_loop_applies_the_gap_before_the_status_call():
    src = SCRIPT.read_text(encoding="utf-8")
    rtoe = src.index('if not last_poll and age < first_check_after(led[key].get("rtoe")):')
    interval = src.index("if time.time() - last_poll < poll_interval(age, poll_errs.get(rid, 0)): continue")
    gap = src.index("if time.time() - last_status_at < status_gap():")
    stamp = src.index("last_status_at = time.time()")
    status_call = src.index("st = status(rid)")
    assert rtoe < interval < gap < stamp < status_call


def test_restart_sweep_is_spread_out(tmp_path, monkeypatch):
    """Ten resumed RIDs, all due at restart, with 5 runners live: the lane spaces them 50 s apart."""
    mod = load(tmp_path, monkeypatch)
    monkeypatch.setattr(mod, "live_runner_count", lambda: 5)
    mod._GAP["t"] = 0.0
    due, times, last, t = list(range(10)), [], 0.0, 0.0
    while due and t < 3600:
        for rid in list(due):                       # one poll pass, as the runner makes every 5 s
            if t - last < mod.status_gap():
                continue
            last = t; times.append(t); due.remove(rid)
        t += 5
    gaps = [b - a for a, b in zip(times, times[1:])]
    assert len(times) == 10 and min(gaps) >= 50
