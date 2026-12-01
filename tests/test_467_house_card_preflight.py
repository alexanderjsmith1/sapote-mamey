import difflib
import importlib.util
from pathlib import Path
import pytest


@pytest.fixture
def tool(monkeypatch):
    root = Path(__file__).resolve().parents[1]
    monkeypatch.syspath_prepend(str(root / 'tools'))
    spec = importlib.util.spec_from_file_location('house_preflight', root / 'tools/patch_packet_preflight.py')
    mod = importlib.util.module_from_spec(spec)
    import sys
    monkeypatch.setitem(sys.modules, spec.name, mod)
    spec.loader.exec_module(mod)
    return mod


def fixture(tmp_path, addition=False):
    base, card = tmp_path / 'base', tmp_path / 'card'
    (base / 'tools').mkdir(parents=True); (base / 'tests').mkdir()
    (card / 'old/tools').mkdir(parents=True); (card / 'new/tools').mkdir(parents=True)
    (card / 'README.md').write_text('Candidate\n')
    old, new = 'value = 1\n', 'value = 2\n'
    if not addition:
        (base / 'tools/example.py').write_text(old)
        (card / 'old/tools/example.py').write_text(old)
    (card / 'new/tools/example.py').write_text(new)
    (base / 'tests/test_importer.py').write_text('import example\n')
    diff = ''.join(difflib.unified_diff([] if addition else old.splitlines(True), new.splitlines(True),
                   fromfile='/dev/null' if addition else 'a/tools/example.py', tofile='b/tools/example.py'))
    (card / 'card.diff').write_text(diff)
    return base, card


def test_valid_snapshot_patch_and_importer_scope(tool, tmp_path):
    base, card = fixture(tmp_path)
    before = (base / 'tools/example.py').read_bytes()
    result = tool.inspect_house_card(card, base)
    assert result['status'] == 'PASS'
    assert result['importer_test_files'] == ['tests/test_importer.py']
    assert (base / 'tools/example.py').read_bytes() == before


def test_new_file_card(tool, tmp_path):
    base, card = fixture(tmp_path, addition=True)
    assert tool.inspect_house_card(card, base)['status'] == 'PASS'
    assert not (base / 'tools/example.py').exists()


def test_tampered_snapshot_cannot_pass(tool, tmp_path):
    base, card = fixture(tmp_path)
    (card / 'new/tools/example.py').write_text('value = 99\n')
    assert 'PATCH_SNAPSHOT_MISMATCH:tools/example.py' in tool.inspect_house_card(card, base)['findings']


def test_old_snapshot_must_match_actual_base(tool, tmp_path):
    base, card = fixture(tmp_path)
    (base / 'tools/example.py').write_text('value = 100\n')
    assert 'BASE_MISMATCH:tools/example.py' in tool.inspect_house_card(card, base)['findings']


def test_path_escape_never_applied(tool, tmp_path):
    base, card = fixture(tmp_path)
    p = card / 'card.diff'; p.write_text(p.read_text().replace('tools/example.py', '../escape.py'))
    assert tool.inspect_house_card(card, base)['findings'] == ['UNSAFE_DIFF_PATH']


def test_unlisted_snapshot_is_not_shipped_silently(tool, tmp_path):
    base, card = fixture(tmp_path)
    (card / 'new/tools/extra.py').write_text('unlisted\n')
    assert 'NEW_SNAPSHOT_PATHS_MISMATCH' in tool.inspect_house_card(card, base)['findings']


def test_header_like_removed_content_is_a_hunk_line(tool, tmp_path):
    base, card = fixture(tmp_path)
    old, new = '-- source text\n', 'value = 2\n'
    (base / 'tools/example.py').write_text(old)
    (card / 'old/tools/example.py').write_text(old)
    (card / 'card.diff').write_text(''.join(difflib.unified_diff(old.splitlines(True), new.splitlines(True),
        fromfile='a/tools/example.py', tofile='b/tools/example.py')))
    assert tool.inspect_house_card(card, base)['status'] == 'PASS'


def test_house_mode_keeps_packet_size_gate(tool, tmp_path):
    base, card = fixture(tmp_path)
    result = tool.inspect_house_card(card, base, max_file_bytes=5)
    assert result['status'] == 'FAIL'
    assert 'FILE_TOO_LARGE' in result['findings']


def test_house_mode_keeps_cache_payload_gate(tool, tmp_path):
    base, card = fixture(tmp_path)
    (card / '__pycache__').mkdir()
    (card / '__pycache__/bad.pyc').write_bytes(b'compiled cache')
    result = tool.inspect_house_card(card, base)
    assert 'FORBIDDEN_DIRECTORY_CLASS' in result['findings']
