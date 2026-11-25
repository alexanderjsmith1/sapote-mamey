import importlib.util
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import pytest

spec = importlib.util.spec_from_file_location('figure_overlap_guard', Path(__file__).resolve().parents[1] / 'tools/blastp_identity_figures.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def test_clear_labels_pass():
    fig, ax = plt.subplots(2, 1)
    ax[0].set_xticks([0], ['short'])
    m._check_class_label_overlap(fig, list(ax))
    plt.close(fig)


def test_label_entering_other_panel_is_rejected():
    fig, ax = plt.subplots(2, 1, gridspec_kw={'hspace': .1})
    ax[0].set_xticks([.5], ['very long strain name ' * 15], rotation=90)
    with pytest.raises(ValueError, match='overlap'):
        m._check_class_label_overlap(fig, list(ax))
    plt.close(fig)
