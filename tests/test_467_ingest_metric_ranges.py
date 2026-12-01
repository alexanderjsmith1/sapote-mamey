"""Metric units have independent bounds; rounded or gapped metrics are not equated."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('range_helpers', ROOT / 'tests/test_467_ingest_csv_numeric_admission.py')
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
BAD = [('aa_length', '-1'), ('hit_rank', '-1'), ('hit_rank', '0'), ('hit_rank', '11'),
       ('align_length', '-1'), ('align_length', '0'), ('evalue', '-1e-30'), ('bitscore', '-0.1')]
BAD += [(field, value) for field in ('pct_identity', 'pct_positives', 'query_coverage')
        for value in ('-0.01', '100.01')]


@pytest.mark.parametrize('field,value', BAD)
def test_out_of_range_metric_holds_only_its_row(tmp_path, capsys, field, value):
    path = fixture.result(tmp_path, [dict(fixture.NUMERIC, subject_acc='BAD', **{field:value}),
                                     dict(fixture.NUMERIC, subject_acc='GOOD')])
    before = path.read_bytes()
    assert fixture.values(fixture.fixture.run(tmp_path)) == [('GOOD',321,1,300,51.5,93.46,1e-30,150.5,65.25)]
    assert 'left out: out-of-range numeric evidence: 1 rows' in capsys.readouterr().out
    assert path.read_bytes() == before


@pytest.mark.parametrize('field,value,expected', [
    ('aa_length','0',0), ('hit_rank','1',1), ('hit_rank','10',10), ('align_length','1',1),
    ('pct_identity','0',0.0), ('pct_identity','100',100.0),
    ('pct_positives','0',0.0), ('pct_positives','100',100.0),
    ('query_coverage','0',0.0), ('query_coverage','100',100.0),
    ('evalue','0',0.0), ('evalue','2000',2000.0), ('bitscore','0',0.0),
])
def test_boundaries_and_unbounded_nonnegative_score_values(tmp_path, field, value, expected):
    fixture.result(tmp_path,[dict(fixture.NUMERIC,subject_acc='GOOD',**{field:value})])
    stored=fixture.values(fixture.fixture.run(tmp_path))
    assert len(stored)==1
    assert stored[0][fixture.COLS.index(field)+1]==expected


def test_runner_rounding_does_not_create_a_false_cross_percentage_hold(tmp_path):
    fixture.result(tmp_path,[dict(fixture.NUMERIC,subject_acc='GOOD',pct_identity='33.333',pct_positives='33.33')])
    assert len(fixture.values(fixture.fixture.run(tmp_path)))==1


def test_alignment_column_count_is_not_capped_by_query_residue_length(tmp_path):
    fixture.result(tmp_path,[dict(fixture.NUMERIC,subject_acc='GOOD',aa_length='100',align_length='110',query_coverage='100')])
    assert len(fixture.values(fixture.fixture.run(tmp_path)))==1


def test_incomplete_top10_subset_does_not_require_rank_one_or_sort_by_score(tmp_path):
    fixture.result(tmp_path,[dict(fixture.NUMERIC,subject_acc='A',hit_rank='10',bitscore='999'),
                             dict(fixture.NUMERIC,subject_acc='B',hit_rank='2',bitscore='1')])
    stored=fixture.values(fixture.fixture.run(tmp_path))
    assert [(r[0],r[2]) for r in stored]==[('A',10),('B',2)]
