"""A registry row whose status records the owner's rejection is never selected as an outgroup.

The owner's registry keeps rejected rows as a record, for example the Rubrobacter backbone row with
status REJECTED_BY_ALEX_2026-09-28. The lookup, the 16S cache pass and the phylogeny evidence
reader must skip such a row, and a request whose only rows are rejected must fail by name.
"""
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

HEADER = "tree_scope\tingroup_taxon\tfamily\toutgroup_genus\toutgroup_species_strain\tassembly_accession\tstatus\trationale\n"
LOCKED = "genus\tStreptomyces\tStreptomycetaceae\tGordonia\tGordonia bronchialis DSM 43247 (NR_074529.1)\t16S_local_RefSeq\tLOCKED\tsister genus\n"
BACKBONE = "group\tgenus_backbone_actinomycetia\tmulti-order\tRubrobacter\tRubrobacter xylanophilus DSM 9941\tGCF_000014185.1\tREJECTED_BY_ALEX_2026-09-28\tgenome backbone\n"
CONFIRM = "genus\tStreptomyces\tStreptomycetaceae\tGordonia\tGordonia bronchialis DSM 43247 (NR_074529.1)\t16S_local_RefSeq\tCONFIRM\tsister genus\n"
REJECTED_FIRST = "genus\tStreptomyces\tStreptomycetaceae\tKitasatospora\tKitasatospora setae KM-6054\tGCF_000269985.1\tREJECTED_BY_OWNER\tsister genus\n"


def _tool():
    spec = importlib.util.spec_from_file_location("outgroup_registry_466", ROOT / "tools" / "outgroup_registry.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _registry(tmp_path, *rows):
    p = tmp_path / "OUTGROUP_REGISTRY.tsv"
    p.write_text("# owner registry\n" + HEADER + "".join(rows), encoding="utf-8")
    return p


def test_a_taxon_with_only_rejected_rows_fails_by_name(tmp_path):
    og = _tool()
    reg = _registry(tmp_path, LOCKED, BACKBONE)
    with pytest.raises(og.RegistryAuthorityError, match="OUTGROUP_REGISTRY_REJECTED"):
        og.find_row("genus_backbone_actinomycetia", "group", path=str(reg))
    with pytest.raises(og.RegistryAuthorityError, match="OUTGROUP_REGISTRY_REJECTED"):
        og.find_row("genus_backbone_actinomycetia", "genus", path=str(reg))


def test_a_rejected_row_above_an_unlocked_row_is_skipped(tmp_path):
    og = _tool()
    reg = _registry(tmp_path, REJECTED_FIRST, CONFIRM)
    row = og.find_row("Streptomyces", "genus", path=str(reg))
    assert row["outgroup_genus"] == "Gordonia"


def test_unrelated_lookups_are_unchanged(tmp_path):
    og = _tool()
    reg = _registry(tmp_path, LOCKED, BACKBONE)
    assert og.find_row("Streptomyces", "genus", path=str(reg))["outgroup_genus"] == "Gordonia"
    assert og.find_row("Nocardia", "genus", path=str(reg)) is None


def test_is_rejected_reads_the_status_prefix():
    og = _tool()
    assert og.is_rejected({"status": "REJECTED_BY_ALEX_2026-09-28"})
    assert og.is_rejected({"status": " rejected "})
    assert not og.is_rejected({"status": "LOCKED"})
    assert not og.is_rejected({"status": "CONFIRM"})


def test_phylo_evidence_reader_skips_a_rejected_row(tmp_path):
    from mamey import phylo_evidence as pe
    reg = _registry(tmp_path, REJECTED_FIRST, CONFIRM)
    result = pe._outgroup_row(
        reg, "Streptomyces", "genus",
        "Gordonia bronchialis DSM 43247 (NR_074529.1)")
    assert result["row"]["outgroup_genus"] == "Gordonia"
    assert result["row"]["status"] == "CONFIRM"
    assert result["rank_check"] == "ONE_RANK_OUT_REGISTRY_DECLARED"


def test_the_shipped_snapshot_offers_no_rejected_row():
    rows = [l.split("\t") for l in (ROOT / "mamey" / "data" / "outgroup_registry.tsv").read_text(encoding="utf-8").splitlines()
            if l.strip() and not l.startswith("#") and not l.startswith("tree_scope")]
    assert rows
    assert not [r[1] for r in rows if len(r) > 6 and r[6].strip().upper().startswith("REJECTED")]
