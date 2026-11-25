"""Sparse class tables do not prove that absent combinations were measured zero."""
import csv
import importlib.util

import pytest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('plot_examples_under_test', ROOT / 'tools/plot_examples.py')
plot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plot)


def test_missing_pair_is_masked_even_when_other_class_was_reported():
    grid = plot._heatmap_grid([
        {'strain': 'X', 'product_class': 'NRPS', 'n_bgcs': '2'},
        {'strain': 'Y', 'product_class': 'NRPS', 'n_bgcs': '0'},
        {'strain': 'Y', 'product_class': 'RiPP', 'n_bgcs': '3'},
    ], ['X', 'Y'], ['NRPS', 'RiPP'])
    assert grid.mask.tolist() == [[False, False], [True, False]]
    assert int(grid[0, 1]) == 0
    assert int(grid[1, 1]) == 3


def test_duplicate_pairs_are_refused():
    import pytest
    row = {'strain': 'X', 'product_class': 'NRPS', 'n_bgcs': '1'}
    with pytest.raises(ValueError, match='duplicate class/strain'):
        plot._heatmap_grid([row, row], ['X'], ['NRPS'])



@pytest.mark.parametrize("fault", [
    "zero_n50", "nonfinite_n50", "negative_loss", "duplicate_strain", "orphan_class",
    "negative_count", "invalid_prevalence", "duplicate_class", "duplicate_pair", "empty_class_table",
])
def test_plot_holds_invalid_input_before_rendering(tmp_path, monkeypatch, capsys, fault):
    from matplotlib import pyplot

    def reject_plot(*args, **kwargs):
        pytest.fail("renderer started before input preflight completed")
    monkeypatch.setattr(pyplot, "subplots", reject_plot)

    summary = [["SYNTH-A", "GOOD", "25", "0"], ["SYNTH-B", "POOR", "", ""]]
    prevalence = [["example", "1", "COMMON"]]
    counts = [["SYNTH-A", "example", "2"]]
    if fault == "zero_n50":
        summary[0][2] = "0"
    elif fault == "nonfinite_n50":
        summary[0][2] = "inf"
    elif fault == "negative_loss":
        summary[0][3] = "-1"
    elif fault == "duplicate_strain":
        summary[1][0] = "SYNTH-A"
    elif fault == "orphan_class":
        counts[0][0] = "UNREGISTERED"
    elif fault == "negative_count":
        counts[0][-1] = "-1"
    elif fault == "invalid_prevalence":
        prevalence[0][1] = "3"
    elif fault == "duplicate_class":
        prevalence.append(prevalence[0])
    elif fault == "duplicate_pair":
        counts.append(counts[0])
    else:
        counts.clear()

    for name, header, rows in [
        ("strain_summary.csv", ["strain", "assembly_tier", "n50", "fragmentation_loss"], summary),
        ("class_prevalence.csv", ["product_class", "n_strains", "band"], prevalence),
        ("class_by_strain.csv", ["strain", "product_class", "n_bgcs"], counts),
    ]:
        with (tmp_path / name).open("w", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(header)
            writer.writerows(rows)
    destination = tmp_path / "figures"
    assert plot.main([str(tmp_path), "--out-dir", str(destination)]) == 2
    assert "PLOT_INPUT_HOLD" in capsys.readouterr().err
    assert not destination.exists()



def test_preflight_keeps_blank_points_and_sparse_cells_distinct(tmp_path):
    (tmp_path / "strain_summary.csv").write_text(
        "strain,assembly_tier,n50,fragmentation_loss\nSYNTH-A,GOOD,25,0\nSYNTH-B,POOR,,\n"
    )
    (tmp_path / "class_prevalence.csv").write_text(
        "product_class,n_strains,band\nexample,1,COMMON\n"
    )
    (tmp_path / "class_by_strain.csv").write_text(
        "strain,product_class,n_bgcs\nSYNTH-A,example,2\n"
    )
    strains, points, _prevalence, classes, grid, no_rows = plot._load_plot_data(tmp_path)
    assert strains == ["SYNTH-A", "SYNTH-B"]
    assert points == {"GOOD": [(25, 0)]}
    assert classes == ["example"]
    assert grid[0, 0] == 2 and grid.mask.tolist() == [[False, True]]
    assert no_rows == 1
