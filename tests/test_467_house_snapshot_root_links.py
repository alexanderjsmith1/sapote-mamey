"""A card cannot outsource its old/new snapshot directories through links."""
import difflib
import importlib.util
from pathlib import Path
import sys

import pytest


@pytest.fixture
def tool(monkeypatch):
    root = Path(__file__).resolve().parents[1]
    monkeypatch.syspath_prepend(str(root / 'tools'))
    spec = importlib.util.spec_from_file_location('snapshot_root_preflight', root / 'tools/patch_packet_preflight.py')
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    return module


def card_fixture(tmp_path, addition=False):
    base, card = tmp_path / 'base', tmp_path / 'card'
    (base / 'tools').mkdir(parents=True)
    (card / 'old/tools').mkdir(parents=True)
    (card / 'new/tools').mkdir(parents=True)
    before, after = 'value = 1\n', 'value = 2\n'
    if not addition:
        (base / 'tools/example.py').write_text(before)
        (card / 'old/tools/example.py').write_text(before)
    (card / 'new/tools/example.py').write_text(after)
    (card / 'README.md').write_text('Synthetic candidate\n')
    (card / 'card.diff').write_text(''.join(difflib.unified_diff(
        [] if addition else before.splitlines(True), after.splitlines(True),
        fromfile='/dev/null' if addition else 'a/tools/example.py', tofile='b/tools/example.py')))
    return base, card


@pytest.mark.parametrize('roots,internal,addition', [
    (['old'], False, False), (['new'], False, False), (['old', 'new'], False, False),
    (['old'], True, False), (['new'], True, False), (['old'], False, True),
])
def test_snapshot_root_links_refuse_before_patch(tool, tmp_path, monkeypatch, roots, internal, addition):
    base, card = card_fixture(tmp_path, addition=addition)
    retained = []
    for name in roots:
        target = (card if internal else tmp_path) / ('retained_' + name)
        (card / name).rename(target)
        (card / name).symlink_to(target, target_is_directory=True)
        retained.extend(target.rglob('*.py'))
    contents = {path: path.read_bytes() for path in retained}
    def no_patch(*args, **kwargs):
        pytest.fail('Linked snapshot root reached patch application')
    monkeypatch.setattr(tool.subprocess, 'run', no_patch)
    result = tool.inspect_house_card(card, base)
    assert result['status'] == 'FAIL'
    assert 'SNAPSHOT_SYMLINK_UNSUPPORTED' in result['findings']
    assert all(path.read_bytes() == content for path, content in contents.items())


def test_regular_snapshot_directories_still_pass(tool, tmp_path):
    base, card = card_fixture(tmp_path)
    assert tool.inspect_house_card(card, base)['status'] == 'PASS'


def test_selected_card_root_alias_keeps_existing_resolution_contract(tool, tmp_path):
    base, card = card_fixture(tmp_path)
    alias = tmp_path / 'selected_card'
    alias.symlink_to(card, target_is_directory=True)
    assert tool.inspect_house_card(alias, base)['status'] == 'PASS'
