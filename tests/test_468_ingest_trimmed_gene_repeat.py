"""A result stored under its full query name is not stored again when the ingest trims that name.

The rollup ingest trims an incoming gene such as "SYNTH-001|ctg1_1" or "SYNTH-001__ctg1_1" to its locus tag "ctg1_1" before it checks
which (strain, channel, gene, rank, subject) rows the store already holds. Rows stored before that trimming keep
the full name, so the same result read a second time did not match and was stored again. On one real store a
single run added 34,332 such repeats. Stored names are now keyed under the trimmed locus too.
"""
import csv
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_blastp_store_importers import ROLLUP, _make_store, _rollup_csv, _run  # noqa: E402


def _set_gene(path: Path, gene: str) -> None:
    with path.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
        fields = list(rows[0])
    for row in rows:
        row["gene"] = gene
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


@pytest.mark.parametrize("full_name", ["SYNTH-001|ctg1_1", "SYNTH-001__ctg1_1"])
def test_result_stored_under_full_query_name_is_not_added_again(tmp_path, full_name):
    db = _make_store(tmp_path)
    path = _rollup_csv(tmp_path)
    first = _run(ROLLUP, tmp_path, "--execute", "--source-workspace", "first-import")
    assert first.returncode == 0, first.stderr
    with sqlite3.connect(db) as con:   # the row as an older ingest stored it: full query name
        con.execute("UPDATE hits SET gene = ?", (full_name,))
    _set_gene(path, full_name)  # the result file names the query the same way
    again = _run(ROLLUP, tmp_path, "--execute", "--source-workspace", "second-import")
    assert again.returncode == 0, again.stderr
    assert "rows to add: 0" in again.stdout
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT COUNT(*) FROM hits").fetchone()[0] == 1


def test_a_new_rank_of_the_same_query_is_still_added(tmp_path):
    db = _make_store(tmp_path)
    path = _rollup_csv(tmp_path)
    assert _run(ROLLUP, tmp_path, "--execute", "--source-workspace", "first-import").returncode == 0
    with sqlite3.connect(db) as con:
        con.execute("UPDATE hits SET gene = 'SYNTH-001|ctg1_1'")
    with path.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    extra = dict(rows[0], gene="SYNTH-001|ctg1_1", hit_rank="2", subject_acc="SYNTH_ACC_2")
    rows = [dict(rows[0], gene="SYNTH-001|ctg1_1"), extra]
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    again = _run(ROLLUP, tmp_path, "--execute", "--source-workspace", "second-import")
    assert again.returncode == 0, again.stderr
    assert "rows to add: 1" in again.stdout
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT COUNT(*) FROM hits").fetchone()[0] == 2
