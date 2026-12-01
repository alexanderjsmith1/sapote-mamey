import importlib.util
from pathlib import Path
import pytest


@pytest.fixture
def tool():
    path = Path(__file__).resolve().parents[1] / 'tools/caption_guard.py'
    spec = importlib.util.spec_from_file_location('caption_style', path)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod


def test_long_legend_and_configurable_threshold(tool):
    text = ' '.join(['measurement'] * 251)
    assert tool.lint_caption_style(text)[0]['code'] == 'CAPTION_LONG'
    assert tool.lint_caption_style(text, max_words=300) == []


def test_lists_and_mid_sentence_wraps_are_advisory(tool):
    text = 'Identity was measured against\nthe reference proteins.\n\n- First panel\n- Second panel'
    codes = [r['code'] for r in tool.lint_caption_style(text)]
    assert codes.count('CAPTION_TYPED_LIST') == 2
    assert codes.count('CAPTION_MID_SENTENCE_WRAP') == 1


def test_repeated_panel_counts_and_threshold(tool):
    text = '(a) isolates, n = 10; (b) isolates, n = 20; (c) isolates, n = 30.'
    assert tool.lint_caption_style(text)[0]['code'] == 'CAPTION_REPEATED_PANEL_COUNTS'
    assert tool.lint_caption_style(text, panel_count_limit=3) == []


def test_sentence_boundaries_and_paragraphs_not_flagged(tool):
    assert tool.lint_caption_style('A sentence.\nanother sentence.\n\nA separate paragraph.') == []


def test_cli_is_opt_in_and_advisory(tool, tmp_path, capsys):
    path = tmp_path / 'caption.md'; path.write_text('- First panel\n- Second panel')
    assert tool.main([str(path)]) == 0
    assert 'CAPTION_STYLE_ADVISORY' not in capsys.readouterr().err
    assert tool.main([str(path), '--lint-style']) == 0
    assert 'CAPTION_STYLE_ADVISORY' in capsys.readouterr().err


def test_threshold_validation(tool):
    with pytest.raises(ValueError):
        tool.lint_caption_style('caption', max_words=0)
