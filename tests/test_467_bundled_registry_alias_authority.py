"""A resource alias must not promote bundled reference rows to external authority."""
import hashlib
import importlib.util
from pathlib import Path

import pytest
from mamey import outgroup_registry_path as registry


@pytest.fixture
def linked_snapshot(tmp_path, monkeypatch):
    resources = tmp_path / 'resources'
    resources.mkdir()
    target = resources / 'snapshot.tsv'
    target.write_bytes(b'fabricated reference-only fixture\n')
    shipped = tmp_path / 'bundle' / 'data' / 'outgroup_registry.tsv'
    shipped.parent.mkdir(parents=True)
    shipped.symlink_to(target)
    monkeypatch.setattr(registry, 'shipped_registry_path', lambda: shipped)
    return shipped, target


@pytest.mark.parametrize('selection', ['shipped_link', 'physical_target', 'directory_alias', 'explicit_environment'])
def test_linked_bundled_snapshot_retains_reference_only_authority(linked_snapshot, tmp_path, monkeypatch, selection):
    shipped, target = linked_snapshot
    selected = shipped
    if selection == 'physical_target':
        selected = target
    elif selection == 'directory_alias':
        alias = tmp_path / 'resource_alias'
        alias.symlink_to(target.parent, target_is_directory=True)
        selected = alias / target.name
    elif selection == 'explicit_environment':
        monkeypatch.setenv('OUTGROUP_REGISTRY', str(shipped))
        selected = None
    result = registry.registry_binding(selected)
    assert result['authority'] == 'BUNDLED_REFERENCE_ONLY'
    assert result['scientific_acceptance'] == 'NOT_ASSERTED'
    assert result['sha256'] == hashlib.sha256(target.read_bytes()).hexdigest()


def test_regular_bundled_snapshot_remains_reference_only(tmp_path, monkeypatch):
    snapshot = tmp_path / 'regular.tsv'
    snapshot.write_bytes(b'fixture\n')
    monkeypatch.setattr(registry, 'shipped_registry_path', lambda: snapshot)
    assert registry.registry_binding(snapshot)['authority'] == 'BUNDLED_REFERENCE_ONLY'


def test_separate_selected_copy_retains_existing_provenance_contract(linked_snapshot, tmp_path):
    _, target = linked_snapshot
    external = tmp_path / 'selected.tsv'
    external.write_bytes(target.read_bytes())
    result = registry.registry_binding(external)
    assert result['authority'] == 'EXTERNAL_SELECTED'
    assert result['scientific_acceptance'] == 'NOT_ASSERTED'


def test_consumer_refuses_bundled_alias_before_loading_rows(linked_snapshot, monkeypatch):
    shipped, _ = linked_snapshot
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location('_registry_alias_consumer', root / 'tools/outgroup_registry.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    def no_rows(*args, **kwargs):
        pytest.fail('Bundled reference rows reached selection before authority refusal')
    monkeypatch.setattr(module, 'load_registry', no_rows)
    with pytest.raises(registry.RegistryAuthorityError, match='OUTGROUP_AUTHORITY_UNBOUND'):
        module.find_row('Fabricated', path=shipped)
