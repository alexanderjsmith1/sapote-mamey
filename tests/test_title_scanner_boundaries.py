import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import figure_house_rules as f


def test_allowed_name_is_not_a_prefix_for_arbitrary_words():
    for s in ('pHony', 'antiSMASHed', 'smCOGwheel'):
        assert f.title_starts_lower(s)
    for s in ('pH', 'pH value', 'antiSMASH regions', 'smCOG1002 genes'):
        assert not f.title_starts_lower(s)


def test_set_title_keyword_is_scanned(tmp_path):
    (tmp_path/'tools').mkdir()
    (tmp_path/'tools'/'p.py').write_text("ax.set(title='lower title')\n")
    assert len(f.scan_source(tmp_path, titles=True)) == 1
    assert not f.scan_source(tmp_path)


def test_artist_labels_are_not_titles(tmp_path):
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools/plot.py").write_text(
        "ax.text(0, 0, 'n = 5', label='reference')\n"
        "ax.annotate('n = 5', (0, 0), label='reference')\n"
        "ax.set(label='reference')\n")
    assert not f.scan_source(tmp_path, titles=True)
