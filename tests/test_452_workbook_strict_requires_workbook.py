"""validate --workbook-strict with no workbook to check is a typed failure, not a SKIP."""
from argparse import Namespace

import pytest

import mamey.cli as cli
import mamey.validate as validate_mod


@pytest.fixture
def package_status(monkeypatch):
    state = {"status": "PASS"}
    monkeypatch.setattr(cli, "validate_package", lambda *a, **k: {"status": state["status"]})
    return state


def _validate(pkg, strict):
    return cli.validate_command(Namespace(package_dir=str(pkg), manifest_contract=False, workbook_strict=strict))


def test_strict_without_workbook_fails_typed(tmp_path, capsys, package_status):
    assert _validate(tmp_path, True) == 1
    out = capsys.readouterr().out
    assert "FAIL_WORKBOOK_MISSING" in out and '"SKIP"' not in out


def test_ordinary_validation_without_workbook_still_skips(tmp_path, capsys, package_status):
    assert _validate(tmp_path, False) == 0
    out = capsys.readouterr().out
    assert '"SKIP"' in out and "FAIL_WORKBOOK_MISSING" not in out


@pytest.mark.parametrize("wb_status,strict,expected", [
    ("PASS", True, 0), ("FAIL", True, 1), ("FAIL", False, 0), ("PASS", False, 0),
])
def test_present_workbook_gate_unchanged(tmp_path, monkeypatch, package_status, wb_status, strict, expected):
    (tmp_path / "SYN-1_5_workbook.xlsx").write_bytes(b"")
    monkeypatch.setattr(validate_mod, "validate_workbook_content", lambda p: {"status": wb_status, "sheets": {}})
    assert _validate(tmp_path, strict) == expected


def test_failed_package_still_fails_without_strict(tmp_path, package_status):
    package_status["status"] = "FAIL"
    assert _validate(tmp_path, False) == 1



@pytest.mark.parametrize("strict,expected,workbook", [
    (True, 1, "FAIL_WORKBOOK_MISSING"),
    (False, 0, "SKIP"),
])
def test_receipt_preserves_command_verdict_and_base_status(tmp_path, monkeypatch, capsys, strict, expected, workbook):
    import json
    from mamey import recovery_status

    def base(pkg, **kwargs):
        receipt = recovery_status.package_status_receipt(pkg, validator_status="PASS")
        if kwargs.get("write_status_receipt", True):
            recovery_status.write_package_status_receipt(pkg, validator_status="PASS")
        return {"status": "PASS", "package_status_receipt": receipt}

    monkeypatch.setattr(cli, "validate_package", base)
    assert _validate(tmp_path, strict) == expected
    receipt = json.loads((tmp_path / "package_status.json").read_text())
    assert receipt["validator_status"] == "PASS"
    assert receipt["validation_command"] == {
        "exit_code": expected, "workbook_strict": strict, "workbook_status": workbook,
    }
    printed, _ = capsys.readouterr().out.split("WORKBOOK_CONTENT:", 1)
    assert json.loads(printed)["package_status_receipt"] == receipt


def test_workbook_remains_unchecked_if_package_containment_failed(tmp_path, monkeypatch, capsys):
    from mamey import validate

    workbook = tmp_path / "SYN_5_workbook.xlsx"
    workbook.touch()

    def unexpected(*args, **kwargs):
        pytest.fail("Workbook inspection should wait for a contained package")

    monkeypatch.setattr(cli, "validate_package", lambda *a, **k: {
        "status": "FAIL", "package_containment": "FAIL", "package_status_receipt": {},
    })
    monkeypatch.setattr(validate, "validate_workbook_content", unexpected)
    assert _validate(tmp_path, True) == 1
    assert not (tmp_path / "package_status.json").exists()
    assert "SKIP_PACKAGE_CONTAINMENT_FAILED" in capsys.readouterr().out


def test_command_exposes_receipt_write_failure(tmp_path, monkeypatch, capsys):
    import json
    from mamey import recovery_status

    previous = tmp_path / "package_status.json"
    previous.write_text("previous receipt")

    def failed_write(*args, **kwargs):
        raise OSError("synthetic receipt write failure")

    monkeypatch.setattr(cli, "validate_package", lambda *a, **k: {
        "status": "PASS", "package_status_receipt": {"validator_status": "PASS"},
    })
    monkeypatch.setattr(recovery_status, "persist_package_status_receipt", failed_write, raising=False)
    assert _validate(tmp_path, True) == 1
    output = json.loads(capsys.readouterr().out.split("WORKBOOK_CONTENT:", 1)[0])
    assert output["package_status_receipt_write"]["state"] == "FAILED"
    assert output["package_status_receipt"]["validation_command"]["exit_code"] == 1
    assert previous.read_text() == "previous receipt"
