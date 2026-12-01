"""The Mode B neighbourhood-conservation table reports the true median % identity per reference."""
import csv

from mamey.modeb_template_emitter import _body_25_neighbourhood


def _facts(tmp_path, pids):
    with open(tmp_path / "AS-T1_4A2_ClusterBlast_per_gene.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["bgc_id", "reference", "reference_source", "query_gene", "pct_identity"])
        w.writeheader()
        for i, p in enumerate(pids):
            w.writerow(dict(bgc_id="BGC001", reference="NZ_EXAMPLE.1", reference_source="clusterblast",
                            query_gene=f"g{i}", pct_identity=p))
    return {"contig": "NODE_1", "bgc_id": "BGC001", "_triage_rows": [], "_pkg": str(tmp_path),
            "gene_rows": [{} for _ in range(5)]}


def test_even_n_median_is_the_mean_of_the_two_middle_values(tmp_path):
    out = _body_25_neighbourhood(_facts(tmp_path, [60, 80]))
    assert "| 2 of 5 | 70 |" in out    # the upper middle value gave 80


def test_odd_n_median_is_unchanged(tmp_path):
    out = _body_25_neighbourhood(_facts(tmp_path, [60, 70, 90]))
    assert "| 3 of 5 | 70 |" in out
