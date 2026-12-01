"""DIAMOND work files go where the caller says, a nearly full disk is refused up front, and a query that reached the
target cap is reported instead of silently losing hits. Synthetic sequences only; the live searches skip without a
diamond executable on PATH."""
import os
import shutil
from pathlib import Path

import pytest

from mamey import diamond_align as da

SEQ = "MKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQAPILSRVGDGTQDNLSGAEKAVQVKVKALPDAQFEVVHSLAKWKRQTLGQHDFSAGEGLYTHMKALRPDEDRLSPLHSVYVDQWDWERVMGDGERQFSTLKSTVEAIWAGIKATEAAVSEEFGLAPFLPDQIHFVHSQELLSRYPDLDAKGRERAIAKDLGAVFLVGIGGKLSDGHRHDVRAPDYDDWUAQSKPEVA"


def _fasta(path, records):
    path.write_text("".join(f">{name}\n{seq}\n" for name, seq in records))
    return str(path)


def test_capped_queries_counts_distinct_targets_against_the_cap():
    hits = [{"qseqid": "q1", "sseqid": s} for s in ("a", "b", "b")] + [{"qseqid": "q2", "sseqid": "a"}]
    assert da.capped_queries(hits, 2) == ["q1"]
    assert da.capped_queries(hits, 3) == []
    assert da.capped_queries(hits, None) == [] and da.capped_queries(hits, 0) == []


def test_work_folder_is_made_inside_the_given_tmpdir(tmp_path):
    work = da._work_dir("mamey_diamond_", str(tmp_path / "scratch"))
    try:
        assert Path(work).parent == tmp_path / "scratch"
    finally:
        shutil.rmtree(work)


def test_env_variable_sets_the_work_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("MAMEY_DIAMOND_TMPDIR", str(tmp_path / "envscratch"))
    work = da._work_dir("mamey_diamond_", None)
    try:
        assert Path(work).parent == tmp_path / "envscratch"
    finally:
        shutil.rmtree(work)


def test_a_disk_under_the_floor_is_refused_before_any_search(tmp_path, monkeypatch):
    monkeypatch.setattr(da, "MIN_FREE_GB", 10 ** 9)
    with pytest.raises(OSError, match="GB free"):
        da._work_dir("mamey_diamond_", str(tmp_path))
    assert list(tmp_path.iterdir()) == []                      # the refused work folder is removed
    q = _fasta(tmp_path / "q.faa", [("q1", SEQ)])
    r = _fasta(tmp_path / "r.faa", [("r1", SEQ)])
    out = da.align_fasta(q, r, tmpdir=str(tmp_path / "w"))
    if out["reason"].startswith(("no diamond", "DIAMOND", "diamond")) and "GB free" not in out["reason"]:
        pytest.skip(out["reason"])
    assert out["ok"] is False and "GB free" in out["reason"]


@pytest.mark.skipif(not shutil.which("diamond"), reason="no diamond executable on PATH")
def test_live_cli_search_uses_tmpdir_and_reports_the_capped_query(tmp_path, monkeypatch):
    monkeypatch.setattr(da, "diamond_available", lambda: (True, "test"))
    q = _fasta(tmp_path / "q.faa", [("q1", SEQ)])
    r = _fasta(tmp_path / "r.faa", [(f"r{i}", SEQ) for i in range(4)])
    scratch = tmp_path / "scratch"
    out = da._align_fasta_cli(q, r, 1, 0.0, 0.0, None, 2, str(scratch))
    assert out["ok"], out["reason"]
    argv = out["provenance"]["alignment_argv"]
    assert argv[argv.index("--tmpdir") + 1].startswith(str(scratch))
    assert out["capped_queries"] == ["q1"]                     # four identical targets, cap of 2
    assert list(scratch.iterdir()) == []                       # the work folder is cleaned up
    uncapped = da._align_fasta_cli(q, r, 1, 0.0, 0.0, None, 0, str(scratch))
    assert uncapped["ok"] and uncapped["capped_queries"] == []
