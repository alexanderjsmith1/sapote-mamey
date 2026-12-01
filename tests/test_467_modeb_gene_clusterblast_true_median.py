"""The Mode B gene-based ClusterBlast table reports the true median %id per reference."""
import csv

from mamey.modeb_subsections import gene_clusterblast


def _pkg(tmp_path, pids):
    with open(tmp_path / "AS-T1_4A2_ClusterBlast_per_gene.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["bgc_id", "reference", "reference_source", "query_gene", "pct_identity"])
        w.writeheader()
        for i, p in enumerate(pids):
            w.writerow(dict(bgc_id="BGC001", reference="NZ_EXAMPLE.1 / c1", reference_source="clusterblast",
                            query_gene=f"g{i}", pct_identity=p))
    return tmp_path


def test_even_n_median_is_the_mean_of_the_two_middle_values(tmp_path):
    out = gene_clusterblast(_pkg(tmp_path, [60, 80]), "BGC001")
    assert "| 2 | 70% |" in out        # the upper middle value gave 80%


def test_odd_n_median_is_unchanged(tmp_path):
    out = gene_clusterblast(_pkg(tmp_path, [60, 70, 90]), "BGC001")
    assert "| 3 | 70% |" in out
