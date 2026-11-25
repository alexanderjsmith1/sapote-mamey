"""Gene-move TSV structure must not silently select duplicate column values."""
import sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import cohort_enzyme_catalog as catalog


@pytest.mark.parametrize("case", ["duplicate_target", "duplicate_strain", "short_row", "long_row"])
def test_malformed_move_table_is_refused(tmp_path, case):
    first, second = catalog.CAT_ORDER[:2]
    bodies = {
        "duplicate_target": f"strain\tlocus_tag\ttarget_category\ttarget_category\nSYNTH_A\tgene1\t{first}\t{second}\n",
        "duplicate_strain": f"strain\tstrain\tlocus_tag\ttarget_category\nSYNTH_A\tSYNTH_B\tgene1\t{first}\n",
        "short_row": "strain\tlocus_tag\ttarget_category\nSYNTH_A\tgene1\n",
        "long_row": f"strain\tlocus_tag\ttarget_category\nSYNTH_A\tgene1\t{first}\textra\n",
    }
    table = tmp_path / "moves.tsv"
    table.write_text(bodies[case])
    with pytest.raises(catalog.CatalogError, match="duplicate column|malformed row"):
        catalog.read_gene_moves(table)


def test_valid_move_table_accepts_extra_columns_and_optional_blank_identity(tmp_path):
    table = tmp_path / "moves.tsv"
    table.write_text("strain\tlocus_tag\ttarget_category\tnote\n"
                     f"SYNTH_A\tgene1\t{catalog.CAT_ORDER[0]}\towner supplied note\n")
    assert catalog.read_gene_moves(table) == {
        ("SYNTH_A", "gene1"): {"target": catalog.CAT_ORDER[0], "gene_identity": ""}}
