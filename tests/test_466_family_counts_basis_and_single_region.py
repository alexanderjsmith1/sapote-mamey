"""v9.7.466: bigscape_public_family_counts.py states its counting basis and counts single-region no-public families.
--basis all keeps parked-product families (the attine count basis); the default sets them aside (the moss Fig. 5 basis).
Reuses the synthetic BiG-SCAPE folder of test_452 (AS-971, AS-972)."""
import json, importlib.util
from pathlib import Path
spec = importlib.util.spec_from_file_location("t452", Path(__file__).with_name("test_452_bigscape_public_family_counts.py"))
t452 = importlib.util.module_from_spec(spec); spec.loader.exec_module(t452)


def _go(tmp_path, *extra):
    bs = t452._bigscape(tmp_path / "bs"); out = tmp_path / "out"
    r = t452._run(tmp_path, "--run", f"Testgenus={bs}", "--isolates", t452._isolates(tmp_path / "iso.tsv"), *extra, "--out", out)
    assert r.returncode == 0, r.stderr
    return {x["strain"]: x for x in t452._rows(out / "PER_ISOLATE.tsv")}, json.loads((out / "TOTALS.json").read_text()), {x["family"]: x for x in t452._rows(out / "FAMILIES.tsv")}


def test_default_basis_is_set_aside_and_recorded(tmp_path):
    iso, tot, fams = _go(tmp_path)
    assert tot["basis"] == "set-aside" and tot["parked_families"] == 1
    assert fams["FAM_5"]["group"] == "parked"


def test_basis_all_classifies_parked_families(tmp_path):
    iso, tot, fams = _go(tmp_path, "--basis", "all")
    assert tot["basis"] == "all" and tot["parked_families"] == 0
    assert fams["FAM_5"]["group"] == "c_with_public"            # terpene majority, public member
    assert iso["AS-972"]["families"] == "3" and iso["AS-972"]["parked"] == "0"


def test_single_region_no_public_counts_only_one_member_families(tmp_path):
    iso, tot, fams = _go(tmp_path)
    assert fams["FAM_4"]["n_members"] == "1" and fams["FAM_3"]["n_members"] == "2"
    assert iso["AS-972"]["single_region_no_public"] == "1"     # FAM_4; FAM_3 has two isolate regions
    assert iso["AS-971"]["single_region_no_public"] == "0"     # FAM_2 holds a MIBiG record too
    assert tot["single_region_no_public"] == 1
