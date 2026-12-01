"""Card 467 blastp_stage_bgc_queries: query files carry the <strain>|<BGC>| defline prefix the runner files results by.

Queries staged with running-number folders and bare deflines were filed under the folder name, so result rows
carried names like a panel number as bgc_id. tools/blastp_crawl/stage_bgc_queries.py writes
<out>/<strain>/<BGC>/<BGC>_<node>_<locus>.faa with ">strain|BGC|gene=|node=|region=|aa=", the BGC alias taken from
mamey.parsers; the runner warns at RUN start about queries without the prefix and refuses them when
RID_REQUIRE_BGC_PREFIX=1. No network calls."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools/blastp_crawl/stage_bgc_queries.py"
FIXTURE = ROOT / "tests/fixtures/micromonospora_humida_JAFEUC01.zip"


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_bgc_alias_and_region_come_from_the_engine():
    tool = _load(TOOL, "stage_bgc_467a")
    rows, missing = tool.plan(FIXTURE, "AS-1")
    assert not missing and rows
    by_bgc = {}
    for bgc, contig, region, locus, tr in rows:
        by_bgc.setdefault(bgc, set()).add(region)
        assert contig == "JAFEUC010000001.1" and tr
    # the alias is the engine's admission order, not the region number
    assert by_bgc == {"BGC001": {"region002"}, "BGC002": {"region006"}}


def test_written_query_is_filed_by_its_bgc(tmp_path):
    tool = _load(TOOL, "stage_bgc_467b")
    runner = _load(ROOT / "tools/blastp_crawl/nr_rid_runner.py", "rid_runner_467_stage")
    out = tmp_path / "queue"
    assert tool.main(["--zip", str(FIXTURE), "--strain", "AS-1", "--out", str(out), "--gene-kind", "biosynthetic", "--write"]) == 0
    files = sorted(out.rglob("*.faa"))
    assert files and (out / "STAGED_AS-1.tsv").exists()
    for f in files:
        rel = f.relative_to(out).parts
        head = f.read_text().splitlines()[0][1:]
        assert rel[0] == "AS-1" and rel[1].startswith("BGC") and rel[2].startswith(rel[1] + "_JAFEUC010000001.1_")
        assert runner.strain_bgc_of(head, "x", "y") == ("AS-1", rel[1])
        assert runner.gene_of(head) in rel[2] and "|aa=" in head and "|region=region" in head
        assert runner.bgc_prefixed(f)
    # refuses to overwrite
    assert tool.main(["--zip", str(FIXTURE), "--strain", "AS-1", "--out", str(out), "--gene-kind", "biosynthetic", "--write"]) == 2


def test_unknown_locus_is_reported_not_guessed(tmp_path):
    tool = _load(TOOL, "stage_bgc_467c")
    rows, missing = tool.plan(FIXTURE, "AS-1", loci_rows=[["ctg1_48"], ["no_such_locus", "BGC009", "NODE_9"]])
    assert [r[3] for r in rows] == ["ctg1_48"] and missing == ["no_such_locus"]


def _runner_with_fakes(tmp_path, monkeypatch, genes_bare):
    t443 = _load(ROOT / "tests/test_443_blastp_crawl_runner.py", "t443_for_467")
    q = tmp_path / "Blastp RESULTS" / "_QUERIES_T" / "AS-1"
    for i, (g, bare) in enumerate(genes_bare):
        d = q / f"AS-1_p{i:04d}"; d.mkdir(parents=True, exist_ok=True)
        head = f">gene={g}|aa=60" if bare else f">AS-1|BGC001|gene={g}|aa=60"
        (d / f"AS-1__{g}.faa").write_text(f"{head}\n{t443.NORMAL}\n")
    mod, clock, ncbi = t443.load(tmp_path, monkeypatch)
    return mod, ncbi, t443


def test_runner_warns_about_queries_without_the_prefix(tmp_path, monkeypatch):
    monkeypatch.delenv("RID_REQUIRE_BGC_PREFIX", raising=False)
    mod, ncbi, t443 = _runner_with_fakes(tmp_path, monkeypatch, [("g0", True), ("g1", False)])
    mod.cmd_run(t443.args(hours=1.0))
    log = (tmp_path / "Blastp RESULTS/_LANE_T/_run.log").read_text()
    assert "1 of 2 query files to submit have no '<strain>|<BGC>|' defline prefix" in log
    assert sorted(ncbi.submits) == ["g0", "g1"]          # a warning, not a refusal


def test_runner_refuses_them_when_asked(tmp_path, monkeypatch):
    monkeypatch.setenv("RID_REQUIRE_BGC_PREFIX", "1")
    mod, ncbi, t443 = _runner_with_fakes(tmp_path, monkeypatch, [("g0", True)])
    assert mod.cmd_run(t443.args(hours=1.0)) == 2 and ncbi.submits == []


def test_runner_is_silent_when_every_query_has_the_prefix(tmp_path, monkeypatch):
    monkeypatch.delenv("RID_REQUIRE_BGC_PREFIX", raising=False)
    mod, ncbi, t443 = _runner_with_fakes(tmp_path, monkeypatch, [("g0", False)])
    mod.cmd_run(t443.args(hours=1.0))
    assert "defline prefix" not in (tmp_path / "Blastp RESULTS/_LANE_T/_run.log").read_text()
