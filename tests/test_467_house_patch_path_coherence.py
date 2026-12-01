"""House snapshot paths must describe exactly the patch -p1 result."""
import difflib
import importlib.util
from pathlib import Path

import pytest


@pytest.fixture
def tool(monkeypatch):
    import sys
    root = Path(__file__).resolve().parents[1]
    monkeypatch.syspath_prepend(str(root / 'tools'))
    spec = importlib.util.spec_from_file_location('patch_path_coherence', root / 'tools/patch_packet_preflight.py')
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    return module


def packet(tmp_path, logical='tools/example.py', before='value = 1\n', after='value = 2\n', prefixes=('a', 'b')):
    base, card = tmp_path / 'base', tmp_path / 'card'
    for folder, data in [(base, before), (card / 'old', before), (card / 'new', after)]:
        path = folder / logical
        path.parent.mkdir(parents=True)
        path.write_text(data)
    (card / 'README.md').write_text('Synthetic coherence fixture\n')
    (card / 'card.diff').write_text(''.join(difflib.unified_diff(
        before.splitlines(True), after.splitlines(True),
        fromfile=prefixes[0] + '/' + logical, tofile=prefixes[1] + '/' + logical)))
    return base, card


@pytest.mark.parametrize('header', ['tools/example.py', 'other/tools/example.py'])
def test_headers_cannot_create_an_unlisted_file_while_snapshots_stay_unchanged(tool, tmp_path, header):
    base, card = packet(tmp_path, logical=header, after='value = 1\n')
    (card / 'card.diff').write_text(f'--- {header}\n+++ {header}\n@@ -0,0 +1 @@\n+unlisted = 99\n')
    result = tool.inspect_house_card(card, base)
    assert result['status'] == 'FAIL'
    assert (base / header).read_text() == 'value = 1\n'


def test_header_with_no_strip_component_refuses_before_patch(tool, tmp_path, monkeypatch):
    base, card = packet(tmp_path, logical='example.py')
    path = card / 'card.diff'
    path.write_text(path.read_text().replace('a/example.py', 'example.py').replace('b/example.py', 'example.py'))
    def no_patch(*args, **kwargs):
        pytest.fail('A header with no strip component reached patch')
    monkeypatch.setattr(tool.subprocess, 'run', no_patch)
    assert tool.inspect_house_card(card, base)['status'] == 'FAIL'


@pytest.mark.parametrize('prefixes', [('a', 'b'), ('base', 'patched'), ('old', 'new'), ('before', 'after')])
def test_relative_prefixes_follow_actual_single_component_stripping(tool, tmp_path, prefixes):
    base, card = packet(tmp_path, prefixes=prefixes)
    assert tool.inspect_house_card(card, base)['status'] == 'PASS'


def test_tab_separated_header_timestamps_remain_supported(tool, tmp_path):
    base, card = packet(tmp_path)
    path = card / 'card.diff'
    path.write_text(path.read_text().replace('a/tools/example.py\n', 'a/tools/example.py\t2026-01-01 00:00:00\n')
                    .replace('b/tools/example.py\n', 'b/tools/example.py\t2026-01-02 00:00:00\n'))
    assert tool.inspect_house_card(card, base)['status'] == 'PASS'


def test_successful_patch_cannot_leave_an_unlisted_output(tool, tmp_path, monkeypatch):
    base, card = packet(tmp_path)
    native = tool.subprocess.run
    def extra_output(command, *args, **kwargs):
        result = native(command, *args, **kwargs)
        if result.returncode == 0:
            (Path(kwargs['cwd']) / 'unexpected.txt').write_text('generated fixture side effect\n')
        return result
    monkeypatch.setattr(tool.subprocess, 'run', extra_output)
    result = tool.inspect_house_card(card, base)
    assert result['status'] == 'FAIL'
    assert 'PATCH_OUTPUT_PATHS_MISMATCH' in result['findings']
