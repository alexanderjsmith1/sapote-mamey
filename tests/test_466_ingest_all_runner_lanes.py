"""Card 466 ingest_all_runner_lanes: the rollup ingest reads every nr_rid_runner lane, not one lane family.

The runner writes <lane>/results/<strain>/<panel>/<panel>_blastp_top10_clustered.csv (ClusteredNR) or
..._blastp_top10.csv (full nr) whatever the lane is called. The ingest used to glob only _STRAINGAP_SINGLE_* lanes,
so a snapshot built from it silently left out every other lane. --strain-glob keeps a cohort store to its strains.
Synthetic CSVs only; never runs BLAST."""
import csv
import importlib.util
import io
from pathlib import Path
import sqlite3

from mamey.blastp_ingest import BLASTP_HITS_SCHEMA

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("rollup_all_lanes_466", ROOT / "tools/ingest_blastp_rollups.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)
FIELDS = ["strain", "gene", "bgc_id", "hit_rank", "subject_acc", "subject_def"]
CLNR = "Blastp RESULTS/_ANY_LANE_CLNR/results/{s}/{s}_p0001/{s}_p0001_blastp_top10_clustered.csv"
NR = "Blastp RESULTS/_OTHER_LANE_NR/results/{s}/{s}_p0001/{s}_p0001_blastp_top10.csv"


def make_store(root):
    db = root / "software.sqlite"
    columns = ",".join(n + " " + k + (" NOT NULL" if r else "") for n, k, r in BLASTP_HITS_SCHEMA)
    with sqlite3.connect(db) as connection:
        connection.execute("CREATE TABLE hits (" + columns + ")")
    return db


def write(root, pattern, strain, gene="geneA"):
    path = root / pattern.format(s=strain)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = io.StringIO(newline="")
    w = csv.DictWriter(text, fieldnames=FIELDS); w.writeheader()
    w.writerow(dict(strain=strain, gene=gene, bgc_id=f"{strain}_p0001", hit_rank=1, subject_acc="ACC1", subject_def="hit"))
    path.write_text(text.getvalue(), encoding="utf-8")


def rows(db):
    with sqlite3.connect(db) as connection:
        return sorted(connection.execute("SELECT strain, channel, subject_db FROM hits").fetchall())


def test_any_runner_lane_is_read_with_its_suffix_channel(tmp_path):
    db = make_store(tmp_path)
    write(tmp_path, CLNR, "COH-1"); write(tmp_path, NR, "COH-2")
    assert tool.main(["--root", str(tmp_path), "--db", str(db), "--execute", "--source-workspace", "software-import"]) == 0
    assert rows(db) == [("COH-1", "ncbi_clustered_nr", "nr_cluster_seq"), ("COH-2", "ncbi_nr", "nr")]


def test_strain_glob_keeps_the_store_to_its_cohort(tmp_path, capsys):
    db = make_store(tmp_path)
    write(tmp_path, CLNR, "COH-1"); write(tmp_path, CLNR, "OTHER7")
    assert tool.main(["--root", str(tmp_path), "--db", str(db), "--strain-glob", "COH-*",
                      "--execute", "--source-workspace", "software-import"]) == 0
    assert rows(db) == [("COH-1", "ncbi_clustered_nr", "nr_cluster_seq")]
    assert "left out by --strain-glob: 1 rows across 1 strains" in capsys.readouterr().out


def test_runner_result_needs_the_lane_results_folder():
    assert tool._runner_result(Path("Blastp RESULTS/_L/results/S/p/p_blastp_top10.csv"))
    assert not tool._runner_result(Path("Blastp RESULTS/L/results/S/p/p_blastp_top10.csv"))
    assert not tool._runner_result(Path("Blastp RESULTS/_L/staging/S/p/p_blastp_top10.csv"))
