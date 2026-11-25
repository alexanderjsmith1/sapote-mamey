from pathlib import Path


def test_reviewed_sources_do_not_reintroduce_specific_lane_labels():
    root = Path(__file__).resolve().parents[1]
    files = ("mamey/bigscape_namespace.py", "mamey/cohort_figures.py", "mamey/concordance.py",
             "mamey/master_workbook.py", "mamey/rggmci.py", "mamey/source_scans.py",
             "mamey/validate.py", "mamey/wise_fragmented_pks.py", "tools/strain_bigscape_report.py",
             "tools/tree_sanity_check.py", "tools/hooks/pre-push")
    tokens = ("AM" + "BER_CORRECTNESS", "AM" + "BER_EXCLUSION_HARDENING", "EGG" + "PLANT_432",
              "EGG" + "PLANT_413", "BC" + "2_399", "AM" + "BER_PREPUSH_POLICY")
    for name in files:
        text = (root / name).read_text()
        assert all(token not in text for token in tokens)
