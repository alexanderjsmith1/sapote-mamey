from tests._uploads_fixture import UPLOADS as _UPLOADS, OUTPUTS as _OUTPUTS  # v9.7.416
"""F3 source-ZIP routing controls.

Resolver order is explicit > manifest locator > portable basename fallback. Any
resolved bytes are content-bound to manifest input_zip_sha256; unavailable bytes
route to the domain-level producer's separately receipted LIMITED mode.
"""
import json
import hashlib
import tempfile
import zipfile
from pathlib import Path

from mamey.render_all_figures import _resolve_source_zip



def test_no_input_zip_returns_none():
    d = Path(tempfile.mkdtemp())
    (d / "manifest.json").write_text(json.dumps({}))
    assert _resolve_source_zip(d) is None  # honest 0, no crash


def test_missing_manifest_returns_none():
    assert _resolve_source_zip(Path(tempfile.mkdtemp())) is None


import pytest


@pytest.fixture
def bound_source(tmp_path):
    """Routing needs content-bound archive bytes, with no biological dataset."""
    source = tmp_path / "source.zip"
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr("fixture.txt", "synthetic resolver fixture\n")
    package = tmp_path / "package"
    package.mkdir()
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    (package / "manifest.json").write_text(json.dumps({
        "input_zip": str(source), "input_zip_sha256": digest,
    }))
    return package, source


def test_manifest_input_zip_resolves(bound_source):
    package, source = bound_source
    assert _resolve_source_zip(package) == str(source)


def test_explicit_override(bound_source):
    package, source = bound_source
    explicit = source.with_name("explicit.zip")
    explicit.write_bytes(source.read_bytes())
    assert _resolve_source_zip(package, str(explicit)) == str(explicit)
