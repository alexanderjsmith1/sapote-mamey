"""Missing identity and positives remain separate from measured zeros in each channel."""
import csv
import pytest
from mamey.modeb_subsections import blastp_channel_evidence


def channel(path, rows, store='blastp_nr'):
    folder = path / store; folder.mkdir()
    with (folder / 'BGC001_top10.csv').open('w', newline='') as fh:
        fields = ['gene', 'hit_rank', 'pct_identity', 'pct_positives', 'subject_def', 'subject_organism']
        w = csv.DictWriter(fh, fieldnames=fields); w.writeheader()
        for i, row in enumerate(rows):
            w.writerow(dict(gene=f'g{i}', hit_rank=1, subject_organism='synthetic', **row))


@pytest.mark.parametrize('identity,positives,expected', [
    (80, '', '| nr | 1 | 80% |  |'),
    ('', 90, '| nr | 1 |  | 90% |'),
    ('nan', 'NA', '| nr | 1 |  |  |'),
    ('101', 'inf', '| nr | 1 |  |  |'),
    (None, None, '| nr | 1 |  |  |'),
    ('80%', '90%', '| nr | 1 | 80% | 90% |'),
])
def test_each_recorded_percentage_is_displayed_independently(tmp_path, identity, positives, expected):
    channel(tmp_path, [dict(pct_identity=identity, pct_positives=positives, subject_def='reference')])
    assert expected in blastp_channel_evidence(tmp_path, 'BGC001')


def test_measured_zero_stays_zero(tmp_path):
    channel(tmp_path, [dict(pct_identity=0, pct_positives=0, subject_def='zero reference')])
    assert '| nr | 1 | 0% | 0% |' in blastp_channel_evidence(tmp_path, 'BGC001')


def test_missing_identity_does_not_outrank_measured_zero(tmp_path):
    channel(tmp_path, [dict(pct_identity='', pct_positives=90, subject_def='unmeasured reference'),
                       dict(pct_identity=0, pct_positives=0, subject_def='measured reference')])
    out = blastp_channel_evidence(tmp_path, 'BGC001')
    assert '| nr | 2 | 0% | 0% | measured reference' in out


def test_rank_one_priority_is_preserved(tmp_path):
    folder = tmp_path / 'blastp_nr'; folder.mkdir()
    (folder / 'BGC001_top10.csv').write_text(
        'gene,hit_rank,pct_identity,pct_positives,subject_def\n'
        'g1,1,80,90,rank one\ng1,2,100,100,rank two\n')
    assert '| nr | 1 | 80% | 90% | rank one' in blastp_channel_evidence(tmp_path, 'BGC001')


def test_missing_values_do_not_borrow_another_channels_percentages(tmp_path):
    channel(tmp_path, [dict(pct_identity='', pct_positives='', subject_def='nr reference')])
    channel(tmp_path, [dict(pct_identity=50, pct_positives='', subject_def='Swiss-Prot reference')], 'blastp_swissprot')
    out = blastp_channel_evidence(tmp_path, 'BGC001')
    assert '| nr | 1 |  |  | nr reference' in out
    assert '| Swiss-Prot | 1 | 50% |  | Swiss-Prot reference' in out
