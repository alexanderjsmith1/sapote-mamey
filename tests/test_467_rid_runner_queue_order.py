"""Card 467 rid_runner_queue_order: natural file order, an interleave option, and a configurable strain-folder pattern.

Query files sorted as text put 10__x.faa before 1__x.faa and 2__x.faa, so a priority order written into file names
was lost. A lane holding many strains finished one strain before starting the next, so for days only one or two
strains gained results. Folders not named like the cohort IDs (a lane of public genomes) were never queued. No network calls."""
import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "tools/blastp_crawl/nr_rid_runner.py"


def load(tmp_path, monkeypatch, **env):
    monkeypatch.setenv("SAPOTE_WORKSPACE_ROOT", str(tmp_path))
    monkeypatch.setenv("RID_QUERIES", "_QUERIES_T")
    monkeypatch.setenv("RID_BASE", "_LANE_T")
    for k in ("RID_ORDER", "RID_STRAIN_DIRS", "RID_PRIORITY"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    spec = importlib.util.spec_from_file_location("rid_runner_467_order", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def stage(tmp_path, layout):
    q = tmp_path / "Blastp RESULTS" / "_QUERIES_T"
    for strain, names in layout.items():
        for n in names:
            f = q / strain / "BGC001" / n
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(f">{strain}|BGC001|gene={n}|aa=60\nMSTNPK\n")


def names(files):
    return [f"{f.parts[-3]}/{f.name}" for f in files]


def test_numbers_sort_as_numbers(tmp_path, monkeypatch):
    stage(tmp_path, {"AS-1": ["10__a.faa", "1__b.faa", "2__c.faa"]})
    mod = load(tmp_path, monkeypatch)
    assert [f.name for f in mod.all_query_files()] == ["1__b.faa", "2__c.faa", "10__a.faa"]


def test_default_finishes_one_strain_first(tmp_path, monkeypatch):
    stage(tmp_path, {"AS-1": ["1.faa", "2.faa", "3.faa"], "AS-2": ["1.faa", "2.faa"]})
    mod = load(tmp_path, monkeypatch)
    assert names(mod.all_query_files()) == ["AS-1/1.faa", "AS-1/2.faa", "AS-1/3.faa", "AS-2/1.faa", "AS-2/2.faa"]


def test_interleave_takes_one_file_from_each_strain_in_turn(tmp_path, monkeypatch):
    stage(tmp_path, {"AS-1": ["1.faa", "2.faa", "3.faa"], "AS-2": ["1.faa", "2.faa"]})
    mod = load(tmp_path, monkeypatch, RID_ORDER="interleave", RID_PRIORITY="AS-2")
    assert names(mod.all_query_files()) == ["AS-2/1.faa", "AS-1/1.faa", "AS-2/2.faa", "AS-1/2.faa", "AS-1/3.faa"]


def test_every_file_queued_once_either_way(tmp_path, monkeypatch):
    stage(tmp_path, {"AS-1": [f"{i}.faa" for i in range(1, 12)], "SID-7": ["1.faa"], "AS-3": ["5.faa", "4.faa"]})
    for order in ("strain", "interleave"):
        files = load(tmp_path, monkeypatch, RID_ORDER=order).all_query_files()
        assert len(files) == len(set(files)) == 14


def test_strain_folder_pattern_is_a_setting(tmp_path, monkeypatch):
    stage(tmp_path, {"AS-1": ["1.faa"], "REF_GENOME1": ["1.faa"]})
    assert names(load(tmp_path, monkeypatch).all_query_files()) == ["AS-1/1.faa"]
    mod = load(tmp_path, monkeypatch, RID_STRAIN_DIRS=r"^(AS-\d|REF_)")
    assert sorted(names(mod.all_query_files())) == ["AS-1/1.faa", "REF_GENOME1/1.faa"]


def test_unknown_order_is_refused(tmp_path, monkeypatch):
    with pytest.raises(SystemExit):
        load(tmp_path, monkeypatch, RID_ORDER="random")
