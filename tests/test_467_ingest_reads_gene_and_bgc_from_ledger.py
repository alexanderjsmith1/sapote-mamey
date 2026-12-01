"""Card 467 ingest_reads_gene_and_bgc_from_ledger.

Runner lanes staged with bare or region-numbered deflines wrote "region001" or a whole defline as the gene, and the
panel folder name as the bgc_id. One ingest stored 3,185 region-keyed rows and a lane label as a strain, and every
snapshot since needed a hand-written correction. The ingest now takes the gene, BGC and length from the deflines the
lane ledger records as sent, trims defline-style genes to their locus tag, leaves out region-numbered rows it cannot
bind to one query, and with --genome-id-regex leaves out strain values that are not genome IDs. Synthetic files only."""
import csv
import importlib.util
import io
import json
from pathlib import Path
import sqlite3

from mamey.blastp_ingest import BLASTP_HITS_SCHEMA

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("rollup_467_ledger", ROOT / "tools/ingest_blastp_rollups.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)
FIELDS = ["strain", "bgc_id", "gene", "aa_length", "hit_rank", "subject_acc", "subject_def"]
LANE = "Blastp RESULTS/_ANY_LANE_CLNR"


def make_store(root):
    db = root / "store.sqlite"
    columns = ",".join(n + " " + k + (" NOT NULL" if r else "") for n, k, r in BLASTP_HITS_SCHEMA)
    with sqlite3.connect(db) as connection:
        connection.execute("CREATE TABLE hits (" + columns + ")")
    return db


def result(root, strain, panel, rows):
    path = root / LANE / "results" / strain / panel / f"{panel}_blastp_top10_clustered.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    text = io.StringIO(newline="")
    w = csv.DictWriter(text, fieldnames=FIELDS); w.writeheader()
    for r in rows:
        w.writerow({**dict(strain=strain, bgc_id=panel, aa_length="", subject_def="hit"), **r})
    path.write_text(text.getvalue(), encoding="utf-8")


def ledger(root, entries):
    path = root / LANE / "_ledger.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["strain", "bgc", "file", "status", "query_roster"]); w.writeheader()
        for strain, panel, heads, status in entries:
            w.writerow(dict(strain=strain, bgc=panel, file=f"{strain}/{panel}/{panel}.faa", status=status,
                            query_roster=json.dumps(heads)))


def stored(db):
    with sqlite3.connect(db) as connection:
        return sorted(connection.execute("SELECT strain, bgc_id, gene, aa_length FROM hits").fetchall())


def run(tmp_path, *extra):
    db = make_store(tmp_path)
    assert tool.main(["--root", str(tmp_path), "--db", str(db), *extra, "--execute", "--source-workspace", "t-import"]) == 0
    tool._ledger_cache.clear()
    return db


def test_region_numbered_gene_takes_locus_bgc_and_length_from_the_ledger(tmp_path):
    result(tmp_path, "COH-1", "COH-1_p0001", [dict(gene="region001", hit_rank=1, subject_acc="A1")])
    ledger(tmp_path, [("COH-1", "COH-1_p0001", ["COH-1|BGC004|gene=ctg9_2|node=NODE_9|aa=321"], "fetched")])
    assert stored(run(tmp_path)) == [("COH-1", "BGC004", "ctg9_2", 321)]


def test_bare_defline_gene_keeps_its_locus_and_gets_no_invented_bgc(tmp_path):
    result(tmp_path, "COH-1", "COH-1_p0002", [dict(gene="region001", hit_rank=1, subject_acc="A1")])
    ledger(tmp_path, [("COH-1", "COH-1_p0002", ["ctg37_8"], "fetched")])
    assert stored(run(tmp_path)) == [("COH-1", "COH-1_p0002", "ctg37_8", None)]


def test_region_rows_of_a_pooled_panel_are_left_out_not_folded(tmp_path, capsys):
    result(tmp_path, "COH-1", "COH-1_pool", [dict(gene="region001", hit_rank=1, subject_acc="A1"),
                                             dict(gene="region001", hit_rank=1, subject_acc="A2")])
    ledger(tmp_path, [("COH-1", "COH-1_pool", ["COH-1|BGC001|gene=g1", "COH-1|BGC002|gene=g2"], "fetched")])
    assert stored(run(tmp_path)) == []
    assert "left out: region-numbered gene with no single recorded query: 2 rows" in capsys.readouterr().out


def test_defline_style_gene_is_trimmed_to_its_locus(tmp_path):
    result(tmp_path, "COH-2", "BGC001", [dict(gene="COH-2__BGC001__ctg110_11 aa=431 why=gap", hit_rank=1, subject_acc="A1",
                                              bgc_id="BGC001", aa_length=431)])
    assert stored(run(tmp_path)) == [("COH-2", "BGC001", "ctg110_11", 431)]


def test_genome_id_regex_leaves_out_lane_labels(tmp_path, capsys):
    result(tmp_path, "COH-3", "BGC002", [dict(gene="ctg1_1", hit_rank=1, subject_acc="A1", bgc_id="BGC002")])
    result(tmp_path, "COH-3_loose", "BGC002", [dict(gene="ctg1_1", hit_rank=1, subject_acc="A1", bgc_id="BGC002")])
    db = run(tmp_path, "--genome-id-regex", r"COH-\d+")
    assert [r[0] for r in stored(db)] == ["COH-3"]
    assert "left out: strain is not a genome ID: 1 rows" in capsys.readouterr().out


def test_good_rows_are_stored_as_written(tmp_path):
    result(tmp_path, "COH-4", "BGC007", [dict(gene="ctg5_3", hit_rank=1, subject_acc="A1", bgc_id="BGC007", aa_length=88)])
    assert stored(run(tmp_path)) == [("COH-4", "BGC007", "ctg5_3", 88)]
