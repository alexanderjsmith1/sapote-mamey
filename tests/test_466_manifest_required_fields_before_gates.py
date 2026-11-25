"""9.7.466: a manifest without strain_id, mode or bgcs fails validation instead of switching gates off.

Fail-before on sealed 9.7.465: manifest.json is outside the checksum set. A parseable manifest with its core fields
removed made identity binding NOT_EVALUABLE (no strain_id) and skipped the gold and depth-floor block (no mode), and
the package still validated. Pass-after: validate_package records manifest_required_fields and returns FAIL. An
intact manifest validates as before.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SMOKE = ROOT / "examples" / "test_data" / "smoke_antismash_small.zip"


@pytest.fixture(scope="module")
def sealed_package(tmp_path_factory):
    out = tmp_path_factory.mktemp("run")
    r = subprocess.run([sys.executable, str(ROOT / "mamey_run.py"), "run", "--strain", "TEST-01", "--input-zip", str(SMOKE),
                        "--outdir", str(out), "--mode", "gold", "--capped-session", "--json-evidence", "off"],
                       cwd=str(ROOT), capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stdout[-600:] + r.stderr[-600:]
    return out / "TEST-01" / "package"


def _with_manifest(src, tmp_path, edit):
    pkg = tmp_path / "package"
    shutil.copytree(src, pkg)
    m = json.loads((pkg / "manifest.json").read_text(encoding="utf-8"))
    m = edit(m)
    (pkg / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    return pkg


def _validate(pkg):
    from mamey.validate import validate_package
    return validate_package(pkg, write_status_receipt=False)


def test_an_intact_manifest_validates_as_before(sealed_package, tmp_path):
    res = _validate(_with_manifest(sealed_package, tmp_path, lambda m: m))
    assert res["manifest_required_fields"] == "PASS"
    assert res["status"] in {"PASS", "MAMEY_COMPLETE"}, res["status"]


def test_an_emptied_manifest_fails(sealed_package, tmp_path):
    res = _validate(_with_manifest(sealed_package, tmp_path, lambda m: {}))
    assert res["manifest_required_fields"] == ["strain_id", "mode", "bgcs"]
    assert res["status"] == "FAIL"


@pytest.mark.parametrize("value", ["remove", None, 5, ""])
def test_strain_id_missing_null_wrong_type_or_empty_fails(sealed_package, tmp_path, value):
    def edit(m):
        if value == "remove":
            m.pop("strain_id", None)
        else:
            m["strain_id"] = value
        return m
    res = _validate(_with_manifest(sealed_package, tmp_path, edit))
    assert res["manifest_required_fields"] == ["strain_id"] and res["status"] == "FAIL"


@pytest.mark.parametrize("key", ["mode", "bgcs"])
def test_mode_or_bgcs_removed_fails(sealed_package, tmp_path, key):
    res = _validate(_with_manifest(sealed_package, tmp_path, lambda m: {k: v for k, v in m.items() if k != key}))
    assert res["manifest_required_fields"] == [key] and res["status"] == "FAIL"
