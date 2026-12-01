"""Payload policy distinguishes real diff headers from literal hunk content."""
import difflib
import importlib.util
from pathlib import Path
import sys

import pytest


@pytest.fixture
def tool(monkeypatch):
    root = Path(__file__).resolve().parents[1]
    monkeypatch.syspath_prepend(str(root / 'tools'))
    spec = importlib.util.spec_from_file_location('payload_hunk_preflight', root / 'tools/patch_packet_preflight.py')
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    return module


def packet(tmp_path, text):
    root = tmp_path / 'packet'
    root.mkdir()
    (root / 'PATCH_CARD.md').write_text('Generated fixture\n')
    (root / 'change.diff').write_text(text)
    return root


@pytest.mark.parametrize('before,after', [
    ('-- a/envs/example.txt\n', 'ordinary text\n'),
    ('ordinary text\n', '++ b/pkgs/example.txt\n'),
    ('-- a/docs/example.pyc\n', '++ b/docs/example.pyo\n'),
])
@pytest.mark.parametrize('shape', ['legacy', 'house'])
def test_literal_header_spelling_in_text_is_not_a_payload_path(tool, tmp_path, before, after, shape):
    text = ''.join(difflib.unified_diff(before.splitlines(True), after.splitlines(True),
                   fromfile='a/docs/example.txt', tofile='b/docs/example.txt'))
    root = packet(tmp_path, text)
    if shape == 'legacy':
        result = tool.inspect_packet(root, 100000, 50000)
    else:
        (root / 'README.md').write_text('House fixture\n')
        (root / 'change.diff').rename(root / 'card.diff')
        base = tmp_path / 'base'
        for folder, data in [(base, before), (root / 'old', before), (root / 'new', after)]:
            path = folder / 'docs/example.txt'
            path.parent.mkdir(parents=True)
            path.write_text(data)
        result = tool.inspect_house_card(root, base)
    assert result['status'] == 'PASS'


def test_context_lines_keep_their_content_role(tool, tmp_path):
    before = '-- a/envs/example.txt\nold\n'
    after = '-- a/envs/example.txt\nnew\n'
    text = ''.join(difflib.unified_diff(before.splitlines(True), after.splitlines(True), fromfile='a/docs/x.txt', tofile='b/docs/x.txt'))
    assert tool.inspect_packet(packet(tmp_path, text), 100000, 50000)['status'] == 'PASS'


def test_real_forbidden_header_after_a_complete_hunk_is_still_blocked(tool, tmp_path):
    text = ('--- a/docs/x.txt\n+++ b/docs/x.txt\n@@ -1 +1 @@\n-old\n+new\n'
            '--- /dev/null\n+++ b/envs/payload.txt\n@@ -0,0 +1 @@\n+fixture\n')
    result = tool.inspect_packet(packet(tmp_path, text), 100000, 50000)
    assert 'FORBIDDEN_PATCH_PAYLOAD_PATH' in {f['code'] for f in result['findings']}


@pytest.mark.parametrize('body', [
    '@@ -1 +1 @@\n-old\n',
    '@@ -1 +0,0 @@\n+unexpected\n',
    '@@ not-a-hunk\n',
    '@@ -1 +1 @@\nmissing-line-prefix\n',
])
def test_unreadable_hunk_boundaries_cannot_pass_the_payload_gate(tool, tmp_path, body):
    result = tool.inspect_packet(packet(tmp_path, '--- a/docs/x.txt\n+++ b/docs/x.txt\n' + body), 100000, 50000)
    assert result['status'] == 'FAIL'
    assert 'MALFORMED_PATCH_HUNK' in {f['code'] for f in result['findings']}


def test_no_newline_markers_do_not_consume_hunk_counts(tool, tmp_path):
    text = '--- a/docs/x.txt\n+++ b/docs/x.txt\n@@ -1 +1 @@\n-old\n\\ No newline at end of file\n+new\n\\ No newline at end of file\n'
    assert tool.inspect_packet(packet(tmp_path, text), 100000, 50000)['status'] == 'PASS'


def test_binary_marker_policy_is_unchanged(tool, tmp_path):
    result = tool.inspect_packet(packet(tmp_path, 'Binary files a/assets/x.bin and b/assets/x.bin differ\n'), 100000, 50000)
    assert 'UNAPPLICABLE_BINARY_DIFF_MARKER' in {f['code'] for f in result['findings']}


def test_real_cache_headers_still_block_without_requiring_hunks(tool, tmp_path):
    result = tool.inspect_packet(packet(tmp_path, '--- a/__pycache__/x.pyc\n+++ b/__pycache__/x.pyc\n'), 100000, 50000)
    assert 'FORBIDDEN_PATCH_PAYLOAD_PATH' in {f['code'] for f in result['findings']}
