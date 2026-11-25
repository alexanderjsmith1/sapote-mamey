"""The deferral check is shared by tools/deferral_lint.py and the two authored-file verifiers, as advisory warnings."""
import subprocess, sys
from pathlib import Path
from mamey.deferral_check import deferral_warnings, lint_text

ROOT = Path(__file__).resolve().parents[1]


def test_warning_text_for_untagged_deferral():
    w = deferral_warnings("The attine regions were not searched against Swiss-Prot.")
    assert len(w) == 1 and w[0].startswith("UNFORCED_DEFERRAL")


def test_allowed_tag_gives_no_warning():
    assert deferral_warnings("Not searched while the service was down. [deferral:SERVICE_WAIT]") == []


def test_tool_still_runs_and_uses_the_shared_check(tmp_path):
    f = tmp_path / "r.md"
    f.write_text("This difference was not tested.")
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "deferral_lint.py"), str(f)], capture_output=True, text=True)
    assert r.returncode == 1 and "1 flagged, 1 failing" in r.stdout


def test_verifiers_reference_the_check():
    src = (ROOT / "mamey" / "authored_verify.py").read_text()
    assert "deferral_warnings" in src and "UNFORCED_DEFERRAL" in src
    assert lint_text("All regions were searched.") == []
