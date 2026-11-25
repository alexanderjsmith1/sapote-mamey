"""Card 466 rid_runner_rtoe_first_check: no status check before NCBI's own finish estimate (RTOE).

NCBI returns RTOE with each RID. The runner recorded it in the ledger but checked every new RID every 60 s
from submission, so an nr search NCBI estimated at six hours drew about 20 status checks in its first hour.
first_check_after() turns RTOE into the wait before the first check; the poll loop skips a RID that has never
been checked until that wait has passed. Later checks keep poll_interval. No network calls."""
import ast
import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "tools/blastp_crawl/nr_rid_runner.py"


def load(tmp_path, monkeypatch):
    monkeypatch.setenv("SAPOTE_WORKSPACE_ROOT", str(tmp_path))
    monkeypatch.setenv("RID_QUERIES", "_QUERIES_T")
    monkeypatch.setenv("RID_BASE", "_LANE_T")
    spec = importlib.util.spec_from_file_location("rid_runner_466_rtoe", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_first_check_waits_for_rtoe_with_floor_and_cap(tmp_path, monkeypatch):
    mod = load(tmp_path, monkeypatch)
    assert mod.first_check_after(23209) == 23209          # a six-hour nr estimate is respected
    assert mod.first_check_after("1800") == 1800          # ledger values are strings
    assert mod.first_check_after(30) == 60                # short ClusteredNR estimates keep the 60 s floor
    assert mod.first_check_after(0) == 60 and mod.first_check_after("") == 60 and mod.first_check_after(None) == 60
    assert mod.first_check_after("not a number") == 60    # unreadable RTOE: earlier behaviour
    assert mod.first_check_after(10 ** 9) == 8 * 3600     # a wrong estimate cannot strand a search


def test_poll_interval_is_unchanged(tmp_path, monkeypatch):
    mod = load(tmp_path, monkeypatch)
    assert [mod.poll_interval(a) for a in (30, 900, 7200)] == [60, 300, 900]


def test_poll_loop_gates_the_first_check_before_any_status_call():
    """In the poll loop, the RTOE gate comes before the poll_interval gate and before status(rid)."""
    src = SCRIPT.read_text(encoding="utf-8")
    gate = src.index('if not last_poll and age < first_check_after(led[key].get("rtoe")):')
    interval = src.index("if time.time() - last_poll < poll_interval(age, poll_errs.get(rid, 0)): continue")
    status_call = src.index("st = status(rid)")
    assert gate < interval < status_call
    tree = ast.parse(src)
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "first_check_after"]
    assert len(calls) == 1


def test_requests_per_search_drop_for_a_long_estimate(tmp_path, monkeypatch):
    """Simulate one RID with RTOE 6 h over its first 7 h: checks before vs after the card."""
    mod = load(tmp_path, monkeypatch)

    def checks(rtoe, gate):
        n, last, t = 0, 0.0, 0.0
        while t < 7 * 3600:
            if not (gate and not last and t < mod.first_check_after(rtoe)) and t - last >= mod.poll_interval(t):
                n += 1; last = t
            t += 10
        return n
    before, after = checks(21600, False), checks(21600, True)
    assert before >= 30 and after <= 5, (before, after)
