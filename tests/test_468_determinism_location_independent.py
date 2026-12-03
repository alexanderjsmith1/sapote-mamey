"""A package's canonical bytes do not depend on where its input ZIP or work folder sits.

The manifest records the resolved input ZIP path (a post-seal locator) and its SHA-256 (the
input identity). The manifest_write receipt records the manifest's byte length, which grows with
that path. Moving the same run to another folder or machine changed both, so a stored baseline
could never match across machines although every table cell matched.
"""
import json

from tools import determinism_fingerprint as owner


def _package(root, input_zip, manifest_bytes, digest="a" * 64):
    package = root / "package"
    package.mkdir(parents=True)
    manifest = {"strain_id": "PUBLIC-FIX", "input_zip": input_zip, "input_zip_sha256": digest, "files": []}
    (package / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    rows = [
        {"phase": "manifest_write", "status": "END", "time": "10:00:00", "mono_ns": 1, "version": "x",
         "manifest_bytes": manifest_bytes, "checksums_bytes": 100},
        {"phase": "zip_package", "status": "END", "time": "10:00:01", "mono_ns": 2, "version": "x",
         "zip": "PUBLIC-FIX.zip", "bytes": 5},
    ]
    (package / "run_phase_receipts.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return package


def _canonical(package, name):
    return owner._canonical_file_bytes(package / name, package.resolve(), {})


def test_input_zip_location_does_not_change_canonical_manifest(tmp_path):
    left = _package(tmp_path / "a", "/one/place/inputs/fixture.zip", 600)
    right = _package(tmp_path / "b", "/another/much/longer/place/inputs/fixture.zip", 628)
    assert _canonical(left, "manifest.json") == _canonical(right, "manifest.json")


def test_manifest_length_does_not_change_canonical_receipts(tmp_path):
    left = _package(tmp_path / "a", "/one/place/inputs/fixture.zip", 600)
    right = _package(tmp_path / "b", "/another/much/longer/place/inputs/fixture.zip", 628)
    assert _canonical(left, "run_phase_receipts.jsonl") == _canonical(right, "run_phase_receipts.jsonl")


def test_input_digest_still_distinguishes_inputs(tmp_path):
    left = _package(tmp_path / "a", "/same/fixture.zip", 600, digest="a" * 64)
    right = _package(tmp_path / "b", "/same/fixture.zip", 600, digest="b" * 64)
    assert _canonical(left, "manifest.json") != _canonical(right, "manifest.json")


def test_checksums_length_is_not_masked(tmp_path):
    left = _package(tmp_path / "a", "/same/fixture.zip", 600)
    right = _package(tmp_path / "b", "/same/fixture.zip", 600)
    receipts = right / "run_phase_receipts.jsonl"
    receipts.write_text(receipts.read_text(encoding="utf-8").replace('"checksums_bytes": 100', '"checksums_bytes": 101'),
                        encoding="utf-8")
    assert _canonical(left, "run_phase_receipts.jsonl") != _canonical(right, "run_phase_receipts.jsonl")


def test_masks_are_declared_in_the_inventory():
    declared = json.loads((owner.ROOT / "mamey" / "data" / "determinism_inventory.json").read_text())
    volatile = declared["legitimate_volatile_fields"]
    assert any("input_zip" in entry for entry in volatile.get("manifest.json", []))
    assert any("manifest_bytes" in entry for entry in volatile["run_phase_receipts.jsonl"])
