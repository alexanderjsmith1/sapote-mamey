"""Alias display case must not hide source ambiguity or explicit identity errors."""
import pytest
from mamey import bgc_citation_gate as gate

IDENTITY = 'TEST / NODE_7_length_9000_cov_20 / region003 / BGC002'
LOWER_ALIAS = IDENTITY.replace('BGC002', 'bgc002')


def test_lowercase_index_alias_has_the_same_short_alias_key():
    assert gate.check_bound_mentions(LOWER_ALIAS + '; BGC002.', [LOWER_ALIAS], passage_strain='TEST') == []


@pytest.mark.parametrize('alias', ['bgc002', 'Bgc002'])
def test_full_first_mention_allows_alias_display_case_only(alias):
    text = IDENTITY.replace('BGC002', alias) + '; bgc002.'
    assert gate.check_bound_mentions(text, [IDENTITY], passage_strain='TEST') == []


def test_case_only_duplicate_index_rows_are_one_source_identity():
    assert gate.check_bound_mentions(IDENTITY + '; BGC002.', [IDENTITY, LOWER_ALIAS], passage_strain='TEST') == []


def test_alias_case_cannot_hide_a_different_contig_from_ambiguity():
    other = LOWER_ALIAS.replace('NODE_7_length_9000_cov_20', 'NODE_8_length_8000_cov_20')
    findings = gate.check_bound_mentions(IDENTITY + '; BGC002.', [IDENTITY, other], passage_strain='TEST')
    assert len(findings) == 1 and findings[0]['reason'] == 'AMBIGUOUS_ALIAS'
    assert findings[0]['expected'] == sorted([IDENTITY, other])


@pytest.mark.parametrize('old,new', [('TEST', 'test'), ('NODE_7_length_9000_cov_20', 'node_7_length_9000_cov_20')])
def test_alias_case_support_does_not_fold_strain_or_contig_case(old, new):
    assert gate.check_bound_mentions(IDENTITY.replace(old, new), [IDENTITY])


def test_alias_padding_is_not_normalized_into_a_different_alias():
    findings = gate.check_bound_mentions(IDENTITY + '; BGC2.', [IDENTITY], passage_strain='TEST')
    assert len(findings) == 1 and findings[0]['reason'] == 'UNKNOWN_ALIAS'


@pytest.mark.parametrize('opening', ['(', '[', '"', '**', '_', '`', '( **'])
def test_decorated_wrong_full_identity_cannot_fall_back_to_short_alias(opening):
    wrong = IDENTITY.replace('NODE_7_length_9000_cov_20', 'NODE_8_length_8000_cov_20')
    wrong = wrong.replace('/ BGC002', '/ ' + opening + 'BGC002')
    findings = gate.check_bound_mentions(IDENTITY + '; ' + wrong, [IDENTITY], passage_strain='TEST')
    assert len(findings) == 1 and findings[0]['reason'] == 'FULL_IDENTITY_MISMATCH'


@pytest.mark.parametrize('alias', ['[BGC002]', '_BGC002_'])
def test_decorated_bare_alias_without_location_remains_allowed_after_first_mention(alias):
    assert gate.check_bound_mentions(IDENTITY + '; ' + alias + '.', [IDENTITY], passage_strain='TEST') == []


def test_parentheses_around_complete_identity_do_not_break_binding():
    assert gate.check_bound_mentions('(' + IDENTITY + ')', [IDENTITY]) == []


def test_embedded_filename_token_keeps_existing_non_citation_treatment():
    assert gate.check_bound_mentions('report_BGC002.tsv', [IDENTITY]) == []
