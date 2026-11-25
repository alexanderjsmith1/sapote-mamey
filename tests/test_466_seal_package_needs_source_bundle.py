"""9.7.466: seal-package refuses with a clear reason where tools/ is missing, as in an installed wheel.

Fail-before on sealed 9.7.465: mamey/seal_package.py imported _wbio from tools/ at module level, and the wheel
ships mamey* only, so `mamey seal-package` ended in ModuleNotFoundError before reading the package. Pass-after: it
exits 1 with a message naming the source bundle, and no traceback. From the source tree nothing changes.
"""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PROGRAM = r'''
import sys
site, root = sys.argv[1], sys.argv[2]
sys.path[:] = [site] + [p for p in sys.path if p and not p.startswith(root)]
from mamey.cli import main
raise SystemExit(main(["seal-package", sys.argv[3]]))
'''


def test_seal_package_without_tools_says_it_needs_the_source_bundle(tmp_path):
    site = tmp_path / "site"
    shutil.copytree(ROOT / "mamey", site / "mamey", ignore=shutil.ignore_patterns("__pycache__"))
    pkg = tmp_path / "package"
    pkg.mkdir()
    run = tmp_path / "elsewhere"
    run.mkdir()
    r = subprocess.run([sys.executable, "-B", "-c", PROGRAM, str(site), str(ROOT), str(pkg)],
                       cwd=str(run), capture_output=True, text=True, timeout=300)
    assert "Traceback" not in r.stderr, r.stderr[-1500:]
    assert r.returncode == 1
    assert "seal-package needs the source bundle" in r.stderr


def test_from_the_source_tree_the_helpers_are_the_tools_ones():
    sys.path.insert(0, str(ROOT / "tools"))
    import _wbio
    from mamey import seal_package as sp
    assert sp.atomic_write_text is _wbio.atomic_write_text and sp.atomic_open is _wbio.atomic_open
    sp._require_source_bundle()
