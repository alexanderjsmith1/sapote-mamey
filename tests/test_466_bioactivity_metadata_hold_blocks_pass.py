"""9.7.466: bioactivity metadata that the admission rules reject fails validation.

Fail-before on sealed 9.7.465: validate.py stored the rejection code in bioactivity_metadata_gate and never read it,
so a package whose manifest carried example-only, malformed or unknown-schema bioactivity metadata still validated
as complete. Pass-after: any gate value other than PASS makes the status FAIL, and the package status follows the
fresh verdict. Typed absence (NOT_SUPPLIED) still validates as before.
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


def _validate_with(src, tmp_path, bioactivity):
    from mamey.validate import validate_package
    pkg = tmp_path / "package"
    shutil.copytree(src, pkg)
    m = json.loads((pkg / "manifest.json").read_text(encoding="utf-8"))
    m["bioactivity"] = bioactivity
    (pkg / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    return validate_package(pkg, write_status_receipt=False)


def _canonical(**over):
    from mamey.bioactivity_metadata import not_supplied
    value = not_supplied()
    value.update(over)
    return value


@pytest.mark.parametrize("bioactivity,code", [
    (_canonical(usage_scope="EXAMPLE_ONLY"), "BIOACTIVITY_EXAMPLE_ONLY_HOLD"),
    (_canonical(schema_version="bioactivity_metadata_v0"), "BIOACTIVITY_LEGACY_SHAPE_HOLD"),
    (5, "BIOACTIVITY_LEGACY_SHAPE_HOLD"),
], ids=["example_only", "unknown_schema", "malformed"])
def test_rejected_bioactivity_metadata_fails_the_package(sealed_package, tmp_path, bioactivity, code):
    res = _validate_with(sealed_package, tmp_path, bioactivity)
    assert res["bioactivity_metadata_gate"] == code
    assert res["status"] == "FAIL"
    assert res["package_status"] == "PARTIAL_FAILED"


def test_typed_absence_still_validates(sealed_package, tmp_path):
    from mamey.validate import validate_package
    before = validate_package(sealed_package, write_status_receipt=False)["status"]
    res = _validate_with(sealed_package, tmp_path, _canonical())
    assert res["bioactivity_metadata_gate"] == "PASS" and res["bioactivity_metadata_state"] == "NOT_SUPPLIED"
    assert res["status"] == before and before in {"PASS", "MAMEY_COMPLETE"}
