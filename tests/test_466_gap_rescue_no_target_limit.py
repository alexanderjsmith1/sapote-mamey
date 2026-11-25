"""Gap rescue searches every reference protein against the whole genome with no DIAMOND target limit (ruling 672).

With DIAMOND's default of 25 targets, a reference protein with more than 25 genome homologs lost its core copy and
its split pieces (13 Nov sample: 6 of 9 loci changed calls). The tool now passes --max-target-seqs 0; other callers of
align_fasta keep DIAMOND's default, and the receipt provenance records the limit explicitly."""
import importlib.util
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from mamey import diamond_align as da  # noqa: E402


def _capture_binding(monkeypatch):
    seen = {}
    fake = types.ModuleType("diamond4py.libdiamond")

    def main(*args):
        seen["argv"] = list(args)
        out = args[args.index("--out") + 1]
        Path(out).write_text("")
        return 0
    fake.main = main
    pkg = types.ModuleType("diamond4py")
    pkg.Diamond = object
    monkeypatch.setitem(sys.modules, "diamond4py", pkg)
    monkeypatch.setitem(sys.modules, "diamond4py.libdiamond", fake)
    monkeypatch.setattr(da, "diamond_available", lambda: (True, "ok"))
    monkeypatch.setattr(da, "build_db", lambda ref, db, threads=1: {"ok": True, "db_path": db})
    return seen


def _fastas(tmp_path):
    q, r = tmp_path / "q.faa", tmp_path / "r.faa"
    q.write_text(">q\nMKT\n"); r.write_text(">r\nMKT\n")
    return str(q), str(r)


def test_explicit_limit_reaches_diamond_and_provenance(monkeypatch, tmp_path):
    seen = _capture_binding(monkeypatch)
    q, r = _fastas(tmp_path)
    res = da.align_fasta(q, r, threads=1, max_target_seqs=0)
    assert res["ok"]
    argv = seen["argv"]
    assert "--max-target-seqs" in argv and argv[argv.index("--max-target-seqs") + 1] == "0"
    assert res["provenance"]["backend_defaults"]["max_target_seqs"].startswith("EXPLICIT 0")


def test_other_callers_keep_diamond_default(monkeypatch, tmp_path):
    seen = _capture_binding(monkeypatch)
    q, r = _fastas(tmp_path)
    res = da.align_fasta(q, r, threads=1)
    assert "--max-target-seqs" not in seen["argv"]
    assert res["provenance"]["backend_defaults"]["max_target_seqs"] == "NOT_EXPLICITLY_SET"


def test_gap_rescue_asks_for_no_limit(monkeypatch):
    spec = importlib.util.spec_from_file_location("gdr", ROOT / "tools" / "gap_directed_rescue.py")
    gdr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gdr)
    assert gdr.GAP_RESCUE_MAX_TARGET_SEQS == 0
    called = {}

    def fake_align(q, r, threads=1, sensitivity=None, max_target_seqs=None, **kw):
        called["max_target_seqs"] = max_target_seqs
        return {"ok": True, "hits": [], "provenance": {}}
    monkeypatch.setattr(da, "align_fasta", fake_align)
    gdr.run_diamond([{"id": "g001", "aa": "MKT"}], {"p1": {"aa": "MKT"}}, threads=1)
    assert called["max_target_seqs"] == 0
