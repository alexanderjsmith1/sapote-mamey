"""Tool-file and output-root fixtures only; no copying or execution of scientific inputs."""
from pathlib import Path
import pytest
from mamey.path_safety import OutputInsideBundle, assert_output_outside_bundle, running_bundle_root


def make_bundle(root):
    (root / 'tools').mkdir(parents=True)
    (root / 'mamey').mkdir()
    (root / 'BUILD_STAMP.txt').write_text('synthetic bundle marker\n')
    (root / 'pyproject.toml').write_text('[project]\nname="synthetic"\n')
    return root


@pytest.fixture
def views(tmp_path):
    source = make_bundle(tmp_path / 'source')
    tool = source / 'tools/probe.py'; tool.write_text('# synthetic source\n')
    overlay = make_bundle(tmp_path / 'overlay')
    linked = overlay / 'tools/probe.py'; linked.symlink_to(tool)
    return source, overlay, linked


def test_complete_overlay_is_protected_before_any_write(views):
    source, overlay, tool = views
    output = overlay / 'results'
    with pytest.raises(OutputInsideBundle):
        assert_output_outside_bundle(output, tool)
    assert not output.exists()


def test_source_bundle_remains_protected(views):
    source, overlay, tool = views
    with pytest.raises(OutputInsideBundle):
        assert_output_outside_bundle(source / 'results', tool)


def test_public_root_lookup_keeps_physical_source_contract(views):
    source, overlay, tool = views
    assert running_bundle_root(tool) == source


def test_symlinked_overlay_alias_does_not_bypass_guard(views, tmp_path):
    source, overlay, tool = views
    alias = tmp_path / 'alias'; alias.symlink_to(overlay, target_is_directory=True)
    with pytest.raises(OutputInsideBundle):
        assert_output_outside_bundle(alias / 'results', alias / 'tools/probe.py')


def test_unrelated_current_directory_and_marker_do_not_block_output(views, tmp_path, monkeypatch):
    source, overlay, tool = views
    workspace = tmp_path / 'workspace'; workspace.mkdir()
    (workspace / 'BUILD_STAMP.txt').write_text('stray marker\n')
    monkeypatch.chdir(workspace)
    target = workspace / 'results'
    assert assert_output_outside_bundle(target, tool) == target
    assert not target.exists()


def test_unrelated_complete_bundle_at_cwd_does_not_become_the_tool_root(views, tmp_path, monkeypatch):
    source, overlay, tool = views
    unrelated = make_bundle(tmp_path / 'unrelated')
    monkeypatch.chdir(unrelated)
    assert assert_output_outside_bundle(unrelated / 'results', tool) == unrelated / 'results'


def test_tool_link_in_workspace_with_only_stray_marker_is_not_an_overlay(views, tmp_path):
    source, overlay, tool = views
    workspace = tmp_path / 'workspace'; workspace.mkdir()
    (workspace / 'BUILD_STAMP.txt').write_text('stray marker\n')
    link = workspace / 'probe.py'; link.symlink_to(source / 'tools/probe.py')
    target = workspace / 'results'
    assert assert_output_outside_bundle(target, link) == target


def test_original_marker_only_bundle_still_protects_itself(tmp_path):
    root = tmp_path / 'legacy'; root.mkdir()
    (root / 'BUILD_STAMP.txt').write_text('legacy\n')
    tool = root / 'probe.py'; tool.write_text('# synthetic source\n')
    with pytest.raises(OutputInsideBundle):
        assert_output_outside_bundle(root / 'results', tool)


def test_parent_traversal_in_invocation_does_not_evade_overlay(views):
    source, overlay, tool = views
    invocation = overlay / 'tools/../tools/probe.py'
    with pytest.raises(OutputInsideBundle):
        assert_output_outside_bundle(overlay / 'results', invocation)
