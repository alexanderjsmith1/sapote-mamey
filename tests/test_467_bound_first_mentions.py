import pytest
from mamey import bgc_citation_gate as gate

IDENTITY = 'TEST / NODE_7_length_9000_cov_20 / region003 / BGC002'
OTHER = 'OTHER / NODE_9_length_9000_cov_20 / region008 / BGC002'


def test_first_short_mention_cannot_borrow_later_identity():
    findings = gate.check_bound_mentions('BGC002 precedes ' + IDENTITY, [IDENTITY], passage_strain='TEST')
    assert len(findings) == 1
    assert findings[0]['offset'] == 0


def test_short_form_allowed_only_in_declared_one_strain_passage():
    text = IDENTITY + '. BGC002 has another sentence.'
    assert gate.check_bound_mentions(text, [IDENTITY], passage_strain='TEST') == []
    assert len(gate.check_bound_mentions(text, [IDENTITY])) == 1


def test_alias_collision_does_not_merge_strains():
    findings = gate.check_bound_mentions(IDENTITY + '; ' + OTHER + '; BGC002', [IDENTITY, OTHER])
    assert len(findings) == 1
    assert findings[0]['reason'] == 'AMBIGUOUS_ALIAS'


def test_wrong_node_cannot_satisfy_first_mention():
    wrong = IDENTITY.replace('NODE_7_length_9000_cov_20', 'NODE_7')
    assert gate.check_bound_mentions(wrong, [IDENTITY])[0]['reason'] == 'FULL_IDENTITY_MISMATCH'


def test_unknown_and_case_variant_are_not_silently_ignored():
    assert len(gate.check_bound_mentions('bgc002, BGC999', [IDENTITY])) == 2


def test_identity_does_not_borrow_neighbor_span():
    assert len(gate.check_bound_mentions('BGC002 and ' + IDENTITY, [IDENTITY])) == 1


def test_declaration_and_bad_index_refused():
    with pytest.raises(ValueError, match='PASSAGE_HOLD'):
        gate.check_bound_mentions(IDENTITY, [IDENTITY, OTHER], passage_strain='TEST')
    with pytest.raises(ValueError, match='IDENTITY_INDEX_HOLD'):
        gate.check_bound_mentions(IDENTITY, ['BGC002'])


def test_whitespace_and_prefix_boundary():
    assert gate.check_bound_mentions(IDENTITY.replace(' / ', '\n/\t'), [IDENTITY]) == []
    assert gate.check_bound_mentions('WRONG' + IDENTITY, [IDENTITY])


def test_new_passage_does_not_inherit_seen_identity():
    assert gate.check_bound_mentions(IDENTITY, [IDENTITY], passage_strain='TEST') == []
    assert gate.check_bound_mentions('BGC002', [IDENTITY], passage_strain='TEST')


def test_mibig_accessions_are_not_per_strain_aliases():
    assert gate.check_bound_mentions('Reference BGC0000001.', [IDENTITY]) == []


def test_placeholder_identity_is_held():
    with pytest.raises(ValueError, match='IDENTITY_INDEX_HOLD'):
        gate.check_bound_mentions('BGC002', [IDENTITY.replace('NODE_7_length_9000_cov_20', 'unknown')])


def test_wrong_full_identity_after_first_mention_cannot_be_accepted_as_short():
    text = IDENTITY + '; TEST / WRONG_CONTIG / region003 / BGC002'
    result = gate.check_bound_mentions(text, [IDENTITY], passage_strain='TEST')
    assert len(result) == 1 and result[0]['reason'] == 'FULL_IDENTITY_MISMATCH'
