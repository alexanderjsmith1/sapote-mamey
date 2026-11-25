"""doctor wording: the summary names a missing core dependency, and the no-ZIP warning points at real options.

Before: a missing ijson (a core dependency in pyproject.toml) was summarized as "optional items only", and the
no-ZIP warning told the user to supply `--input-zip`, which `doctor` does not have. Severity and exit code are
unchanged; this card only fixes the words.
"""
import argparse
import importlib.util
import tomllib
import zipfile
from pathlib import Path

import pytest

from mamey import cli

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def synthetic_bundle(tmp_path, monkeypatch):
    root = tmp_path / "SYNTHETIC_DOCTOR_OUTPUT"
    root.mkdir()
    monkeypatch.setattr(cli, "BUNDLE_ROOT", root)
    monkeypatch.chdir(root)
    return root


def _absent(monkeypatch, *names):
    real = importlib.util.find_spec
    monkeypatch.setattr(importlib.util, "find_spec", lambda n, *a, **k: None if n.split(".")[0] in names else real(n, *a, **k))


def _doctor(capsys):
    status = cli.doctor_command(argparse.Namespace())
    return status, capsys.readouterr().out


def _summary(out):
    return next(line for line in out.splitlines() if line.startswith("DOCTOR:"))


def test_missing_ijson_is_not_called_optional(synthetic_bundle, monkeypatch, capsys):
    _absent(monkeypatch, "ijson")
    status, out = _doctor(capsys)
    summary = _summary(out)
    assert "ijson absent" in out
    assert "optional items only" not in summary
    assert "core dependency" in summary and "ijson" in summary
    assert "pyproject.toml" in summary
    assert status == 0                      # severity unchanged: the line is still a warning, not a failure


def test_only_optional_items_missing_keeps_the_old_wording(synthetic_bundle, monkeypatch, capsys):
    _absent(monkeypatch, "matplotlib")      # an optional extra; ijson and reportlab stay as the environment has them
    if any(importlib.util.find_spec(m) is None for m in ("ijson", "reportlab", "yaml")):
        pytest.skip("needs the core dependencies ijson, reportlab and PyYAML installed")
    status, out = _doctor(capsys)
    summary = _summary(out)
    assert "optional items only" in summary and "core dependency" not in summary
    assert status == 0


def test_the_core_names_doctor_flags_are_core_in_pyproject():
    deps = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]
    core = {d.split(">")[0].split("<")[0].split("=")[0].strip().lower() for d in deps}
    assert {"ijson", "reportlab"} <= core


def test_no_zip_warning_does_not_offer_a_flag_doctor_lacks(synthetic_bundle, capsys):
    _, out = _doctor(capsys)
    line = next(l for l in out.splitlines() if "no antiSMASH ZIPs found" in l)
    assert "--input-zip" not in line.split("mamey run")[0]      # doctor's own advice never names it
    assert "mamey inspect <zip>" in line and "mamey run --input-zip <zip>" in line
    doctor_flags = {a.option_strings[0] for a in _doctor_parser()._actions if a.option_strings}
    assert "--input-zip" not in doctor_flags


def _doctor_parser():
    sub = next(a for a in cli.build_parser()._actions if a.dest == "command")
    return sub.choices["doctor"]


def test_external_data_guidance_accepts_both_build_steps_and_urls(synthetic_bundle, monkeypatch, capsys):
    from mamey import external_data
    monkeypatch.setattr(external_data, "status", lambda: {
        "literature": {"provisioned": False, "what": "corpus", "env_var": "CORPUS",
                       "upstream": "build locally from saved PDFs"},
        "mibig": {"provisioned": False, "what": "reference", "env_var": "MIBIG",
                  "upstream": "https://example.org/download"},
    })
    _, out = _doctor(capsys)
    assert "source or instructions: build locally from saved PDFs" in out
    assert "source or instructions: https://example.org/download" in out
    assert "get it from build locally" not in out


def test_doctor_reports_regions_without_counting_other_zip_contents(synthetic_bundle, capsys):
    for name, member in (
        ("saved_result.zip", "package/manifest.json"),
        ("whole_record.zip", "sequence.gbk"),
        ("region_export.zip", "fixture.region001.gbk"),
    ):
        with zipfile.ZipFile(synthetic_bundle / name, "w") as archive:
            archive.writestr(member, "synthetic content")
    _, out = _doctor(capsys)
    line = next(line for line in out.splitlines() if "ZIP(s) detected in current dir" in line)
    assert "region_export.zip" in line
    assert "saved_result.zip" not in line
    assert "whole_record.zip" not in line
    assert "candidate region filenames only" in line


def test_doctor_samples_the_first_five_zip_names_in_sorted_order(synthetic_bundle, monkeypatch, capsys):
    names = ("z_region.zip", "e.zip", "d.zip", "c.zip", "b.zip", "a.zip")
    for name in names:
        with zipfile.ZipFile(synthetic_bundle / name, "w") as archive:
            member = "fixture.region001.gbk" if name.startswith("z") else "manifest.json"
            archive.writestr(member, "synthetic content")
    glob = Path.glob

    def unsorted_glob(folder, pattern, *args, **kwargs):
        if folder == Path(".") and pattern == "*.zip":
            return iter(folder / name for name in names)
        return glob(folder, pattern, *args, **kwargs)

    monkeypatch.setattr(Path, "glob", unsorted_glob)
    _, out = _doctor(capsys)
    assert "ZIP(s) detected in current dir" not in out
    assert "doctor samples up to five ZIPs" in out
