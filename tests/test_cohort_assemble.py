"""Tests for mamey.cohort_assemble (ADD-01 substrate cohort assembler).

Builds tiny synthetic sealed packages (intake json + inventory csv + manifest)
and asserts row counts for strain_summary / bgc_inventory / class_by_strain and
that no per-run O(N^2) rewrite is needed (pure read of sealed files).
"""
import csv
import json
import os

import pytest

from mamey.cohort_assemble import (
    assemble_cohort,
    write_cohort_csv,
    STRAIN_SUMMARY_COLUMNS,
    BGC_INVENTORY_COLUMNS,
)

INV_HEADER = [
    "BGC_ID", "Release", "Contig", "Region", "antiSMASH_Region", "Boundary",
    "Length_kb", "Products", "Arch", "KCB_top", "KCB_score", "safe_claim",
]


def _write_package(runs_dir, strain, taxonomy, source, engine, bgcs):
    pkg = os.path.join(runs_dir, strain, "package")
    os.makedirs(pkg, exist_ok=True)
    intake = {
        "strain_id": strain,
        "display_name": strain,
        "taxonomy": taxonomy,
        "source": source,
        "release": "PUBLIC",
        "antismash_version": "8.0.4",
        "bgc_count": len(bgcs),
        "assembly": {"genome_bp": 5000000, "contigs": 200, "n50": 60000, "gc_pct": 70.0},
    }
    with open(os.path.join(pkg, f"{strain}_1_intake.json"), "w", encoding="utf-8") as fh:
        json.dump(intake, fh)
    with open(os.path.join(pkg, f"{strain}_2_inventory.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=INV_HEADER)
        w.writeheader()
        for b in bgcs:
            w.writerow(b)
    with open(os.path.join(pkg, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump({"strain_id": strain, "workflow_version": engine}, fh)
    return pkg


def _bgc(bgc, contig, products, arch="NRPS", kcb="", kcbscore="", claim="class-capacity only"):
    return {
        "BGC_ID": bgc, "Release": "PUBLIC", "Contig": contig, "Region": "region001",
        "antiSMASH_Region": "region001", "Boundary": "Full-contig", "Length_kb": "11.8",
        "Products": products, "Arch": arch, "KCB_top": kcb, "KCB_score": kcbscore,
        "safe_claim": claim,
    }


@pytest.fixture
def cohort_dir(tmp_path):
    runs = tmp_path / "runs"
    runs.mkdir()
    _write_package(
        str(runs), "AS-001", "Streptomyces sp.", "bee-associated", "Mamey v1.9.118",
        [
            _bgc("BGC001", "NODE_1", "NRPS", kcb="mannopeptimycin", kcbscore="1366"),
            _bgc("BGC002", "NODE_2", "RiPP; lassopeptide"),
        ],
    )
    _write_package(
        str(runs), "SYNTHETIC-CASE-002", "Nocardia sp.", "wasp-associated", "Mamey v1.9.118",
        [
            _bgc("BGC010", "NODE_9", "PKS"),
            _bgc("BGC011", "NODE_8", "NRPS; betalactone"),
            _bgc("BGC012", "NODE_7", "terpene"),
        ],
    )
    return str(runs)


def test_strain_and_bgc_counts(cohort_dir):
    cohort = assemble_cohort(cohort_dir)
    assert cohort["meta"]["n_strains"] == 2
    assert cohort["meta"]["n_bgcs"] == 5  # 2 + 3
    assert len(cohort["strain_summary"]) == 2
    assert len(cohort["bgc_inventory"]) == 5


def test_genus_and_source_extracted(cohort_dir):
    cohort = assemble_cohort(cohort_dir)
    by_strain = {r["strain"]: r for r in cohort["strain_summary"]}
    assert by_strain["AS-001"]["genus"] == "Streptomyces"
    assert by_strain["SYNTHETIC-CASE-002"]["genus"] == "Nocardia"
    assert by_strain["AS-001"]["source"] == "bee-associated"
    assert by_strain["AS-001"]["bgc_count"] == 2


def test_class_by_strain_matrix(cohort_dir):
    cohort = assemble_cohort(cohort_dir)
    # products are ';'-split into classes
    assert cohort["class_by_strain"]["AS-001"].get("lassopeptide") == 1
    assert cohort["class_by_strain"]["AS-001"].get("RiPP") == 1
    assert cohort["class_by_strain"]["SYNTHETIC-CASE-002"].get("NRPS") == 1
    assert cohort["class_by_strain"]["SYNTHETIC-CASE-002"].get("betalactone") == 1
    # union class list covers every observed class
    for c in ("NRPS", "RiPP", "lassopeptide", "PKS", "betalactone", "terpene"):
        assert c in cohort["classes"]


def test_safe_claim_carried_verbatim(cohort_dir):
    cohort = assemble_cohort(cohort_dir)
    assert all(r["safe_claim"] == "class-capacity only" for r in cohort["bgc_inventory"])


def test_write_cohort_csv_row_counts(cohort_dir, tmp_path):
    cohort = assemble_cohort(cohort_dir)
    out = tmp_path / "COHORT_MASTER.csv"
    paths = write_cohort_csv(cohort, str(out))
    # main = bgc_inventory: 5 data rows + header
    with open(paths["main"], newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 5
    assert list(rows[0].keys()) == BGC_INVENTORY_COLUMNS
    # strain_summary sibling: 2 rows
    with open(paths["strain_summary"], newline="", encoding="utf-8") as fh:
        srows = list(csv.DictReader(fh))
    assert len(srows) == 2
    assert list(srows[0].keys()) == STRAIN_SUMMARY_COLUMNS
    # class_by_strain sibling: 2 rows (one per strain)
    with open(paths["class_by_strain"], newline="", encoding="utf-8") as fh:
        crows = list(csv.DictReader(fh))
    assert len(crows) == 2


def test_optional_xlsx(cohort_dir, tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    from mamey.cohort_assemble import write_cohort_xlsx
    cohort = assemble_cohort(cohort_dir)
    out = tmp_path / "COHORT_MASTER.xlsx"
    write_cohort_xlsx(cohort, str(out))
    wb = openpyxl.load_workbook(str(out))
    assert set(wb.sheetnames) == {"strain_summary", "bgc_inventory", "class_by_strain"}



@pytest.mark.parametrize("label, expected", [("region007", "region007"), (" ", "7"), ("", "7")])
def test_cohort_csv_preserves_native_region_label(tmp_path, label, expected):
    row = _bgc("BGC001", "SYNTH_CONTIG_0007.1", "synthetic-class")
    row.update(Region="7", antiSMASH_Region=label)
    _write_package(str(tmp_path), "SYNTH-CASE", "not verified", "synthetic", "1.9.181", [row])

    cohort = assemble_cohort(str(tmp_path))
    paths = write_cohort_csv(cohort, str(tmp_path / "cohort.csv"))
    with open(paths["main"], newline="", encoding="utf-8") as stream:
        result, = csv.DictReader(stream)
    assert (result["strain"], result["contig"], result["region"], result["BGC_ID"]) == (
        "SYNTH-CASE", "SYNTH_CONTIG_0007.1", expected, "BGC001",
    )



@pytest.mark.parametrize("fault, message", [
    ("missing", "cannot read SYNTH-CASE_2_inventory.csv"),
    ("unreadable", "UnicodeDecodeError"),
    ("count", "intake reports 2 BGCs but inventory has 1 rows"),
    ("duplicate", "occurs in both"),
    ("empty", "no package intake JSON files found"),
])
def test_export_holds_with_no_new_outputs(tmp_path, capsys, fault, message):
    from argparse import Namespace
    from pathlib import Path
    from mamey.cli import cohort_assemble_command

    runs = tmp_path / "runs"
    runs.mkdir()
    if fault != "empty":
        rows = [_bgc("BGC001", "SYNTH_CONTIG_0001.1", "synthetic-class")]
        pkg = Path(_write_package(str(runs), "SYNTH-CASE", "not verified", "synthetic", "1.9.181", rows))
        inventory = pkg / "SYNTH-CASE_2_inventory.csv"
        if fault == "missing":
            inventory.unlink()
        elif fault == "unreadable":
            inventory.write_bytes(b"BGC_ID,Contig,Region,Products\n\xff")
        elif fault == "count":
            intake = pkg / "SYNTH-CASE_1_intake.json"
            payload = json.loads(intake.read_text())
            payload["bgc_count"] = 2
            intake.write_text(json.dumps(payload))
        else:
            import shutil
            shutil.copytree(pkg, runs / "second" / "package")

    out = tmp_path / "cohort.csv"
    out.write_bytes(b"earlier reviewed output")
    args = Namespace(runs_dir=str(runs), out=str(out), xlsx=True)
    assert cohort_assemble_command(args) == 1
    stderr = capsys.readouterr().err
    assert "COHORT_INPUT_HOLD" in stderr and message in stderr
    assert out.read_bytes() == b"earlier reviewed output"
    assert not list(tmp_path.glob("cohort_*"))
    assert not out.with_suffix(".xlsx").exists()


def test_zero_row_inventory_is_a_completed_export(tmp_path):
    from mamey.cohort_assemble import run

    _write_package(str(tmp_path), "SYNTH-EMPTY", "not verified", "synthetic", "1.9.181", [])
    result = run(str(tmp_path), str(tmp_path / "cohort.csv"))
    assert result["n_strains"] == 1 and result["n_bgcs"] == 0
    assert not result["input_holds"]
    assert set(result["paths"]) == {"main", "strain_summary", "class_by_strain"}


@pytest.mark.parametrize("format", ["csv", "xlsx"])
def test_library_writers_preserve_existing_output_on_input_hold(tmp_path, format):
    from mamey.cohort_assemble import write_cohort_xlsx

    runs = tmp_path / "runs"
    runs.mkdir()
    cohort = assemble_cohort(str(runs))
    path = tmp_path / f"cohort.{format}"
    path.write_bytes(b"earlier reviewed output")
    writer = write_cohort_csv if format == "csv" else write_cohort_xlsx
    with pytest.raises(ValueError, match="COHORT_INPUT_HOLD"):
        writer(cohort, str(path))
    assert path.read_bytes() == b"earlier reviewed output"
    assert not list(tmp_path.glob("cohort_*"))


def test_repeated_labels_count_once_per_locus_in_primary_and_sidecar(tmp_path):
    from mamey.cohort_assemble import run

    runs = tmp_path / "runs"
    _write_package(str(runs), "SYNTH-A", "not verified", "synthetic", "1.9.181", [
        _bgc("BGC001", "full_contig_a", "NRPS; PKS; NRPS"),
        _bgc("BGC002", "full_contig_b", "NRPS"),
    ])
    _write_package(str(runs), "SYNTH-B", "not verified", "synthetic", "1.9.181", [])
    output = tmp_path / "cohort.csv"
    result = run(str(runs), str(output))
    assert result["n_strains"] == 2 and result["n_bgcs"] == 2

    with output.open(newline="") as stream:
        primary, second = list(csv.DictReader(stream))
    assert primary["products"] == "NRPS; PKS; NRPS"
    assert [primary["n_classes"], second["n_classes"]] == ["2", "1"]
    with (tmp_path / "cohort_class_by_strain.csv").open(newline="") as stream:
        assert list(csv.DictReader(stream)) == [
            {"strain": "SYNTH-A", "NRPS": "2", "PKS": "1"},
            {"strain": "SYNTH-B", "NRPS": "0", "PKS": "0"},
        ]
    with (tmp_path / "cohort_strain_summary.csv").open(newline="") as stream:
        assert {row["strain"]: row["bgc_count"] for row in csv.DictReader(stream)} == {
            "SYNTH-A": "2", "SYNTH-B": "0",
        }


@pytest.mark.parametrize("literal,expected", [
    ('" 1.0 "', "1"), ("1.0", "1"), ("null", ""), ('"  "', ""),
    ('"2"', None), ("-1", None), ("true", None), ('"NaN"', None),
    ("1.0000000000000001", None), ('"unreported"', None),
    ("1e9999999999999999999999", None),
])
def test_cohort_intake_count_does_not_bypass_reconciliation(tmp_path, literal, expected):
    from pathlib import Path
    from mamey.cohort_assemble import run

    runs = tmp_path / "runs"
    pkg = _write_package(str(runs), "TEST", "not verified", "synthetic", "1.9.181",
                         [_bgc("BGC001", "full_contig", "NRPS")])
    intake = Path(pkg) / "TEST_1_intake.json"
    payload = json.loads(intake.read_text())
    payload["bgc_count"] = "COUNT_FIXTURE"
    intake.write_text(json.dumps(payload).replace('"COUNT_FIXTURE"', literal))
    out = tmp_path / "cohort.csv"
    result = run(str(runs), str(out))

    if expected is None:
        assert result["input_holds"] and "intake" in result["input_holds"][0]
        assert not list(tmp_path.glob("cohort*.csv"))
    else:
        assert not result["input_holds"]
        assert result["n_bgcs"] == 1
        with (tmp_path / "cohort_strain_summary.csv").open(newline="") as stream:
            row, = csv.DictReader(stream)
        assert row["bgc_count"] == expected



@pytest.mark.parametrize("prior_export", [False, True])
@pytest.mark.parametrize("failure", ["serialize", "replace"])
def test_csv_export_failure_keeps_previous_generation(
    cohort_dir, tmp_path, monkeypatch, prior_export, failure,
):
    from mamey import cohort_assemble

    output = tmp_path / "out"
    output.mkdir()
    paths = [output / name for name in (
        "cohort.csv", "cohort_strain_summary.csv", "cohort_class_by_strain.csv",
    )]
    if prior_export:
        for path in paths:
            path.write_bytes(f"old {path.name}\n".encode())
    before = {path.name: path.read_bytes() for path in output.iterdir()}

    cohort = assemble_cohort(cohort_dir)
    class_header, _ = cohort_assemble._class_matrix_rows(cohort)
    writeheader = cohort_assemble._SafeDictWriter.writeheader

    def fail_matrix_write(writer):
        writeheader(writer)
        if writer.fieldnames == class_header:
            raise OSError("injected serialization failure")

    replace = os.replace

    def fail_last_publish(src, dest):
        if os.fspath(dest) == str(paths[-1]):
            raise OSError("injected replacement failure")
        return replace(src, dest)

    if failure == "serialize":
        monkeypatch.setattr(cohort_assemble._SafeDictWriter, "writeheader", fail_matrix_write)
    else:
        monkeypatch.setattr(cohort_assemble.os, "replace", fail_last_publish)
    with pytest.raises(OSError, match="injected"):
        write_cohort_csv(cohort, str(paths[0]))
    assert sorted(p.name for p in output.iterdir()) == sorted(before)
    assert {path.name: path.read_bytes() for path in paths if path.exists()} == before



def test_csv_export_keeps_backup_when_restore_fails(cohort_dir, tmp_path, monkeypatch):
    main = tmp_path / "cohort.csv"
    main.write_text("previous inventory")
    replace = os.replace

    def fail_publish_and_restore(src, dest):
        if os.fspath(dest).endswith("_class_by_strain.csv") or str(src).endswith(".previous"):
            raise OSError("injected filesystem failure")
        return replace(src, dest)

    monkeypatch.setattr(os, "replace", fail_publish_and_restore)
    with pytest.raises(OSError, match="injected") as caught:
        write_cohort_csv(assemble_cohort(cohort_dir), str(main))
    stage, = tmp_path.glob(".cohort-csv-*")
    assert (stage / "main.previous").read_text() == "previous inventory"
    assert any(str(stage) in note for note in caught.value.__notes__)
    assert not (tmp_path / "cohort_strain_summary.csv").exists()


def test_csv_export_interrupt_after_replacement_restores_previous_files(cohort_dir, tmp_path, monkeypatch):
    output = tmp_path / "out"
    output.mkdir()
    main = output / "cohort.csv"
    main.write_text("previous inventory")
    replace = os.replace

    def replace_then_interrupt(src, dest):
        result = replace(src, dest)
        if os.fspath(dest) == str(main) and not os.fspath(src).endswith(".previous"):
            raise KeyboardInterrupt
        return result

    monkeypatch.setattr(os, "replace", replace_then_interrupt)
    with pytest.raises(KeyboardInterrupt):
        write_cohort_csv(assemble_cohort(cohort_dir), str(main))
    assert main.read_text() == "previous inventory"
    assert list(output.iterdir()) == [main]
