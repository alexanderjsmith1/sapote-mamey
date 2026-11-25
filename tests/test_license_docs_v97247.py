"""v9.7.247 (F5): LICENSE-DOCS.txt granted CC-BY-4.0 over three files that do not ship."""
import pathlib
import shutil
import subprocess
import sys
ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_every_granted_doc_exists():
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "check_license_docs.py")],
                       capture_output=True, text=True, cwd=str(ROOT))
    assert r.returncode == 0, r.stdout + r.stderr


def test_guard_fails_when_a_granted_doc_is_missing(tmp_path):
    tools = tmp_path / "tools"
    tools.mkdir()
    for name in ("check_license_docs.py", "_console.py"):
        shutil.copyfile(ROOT / "tools" / name, tools / name)
    (tmp_path / "README.md").write_text("present fixture\n", encoding="utf-8")
    (tmp_path / "LICENSE-DOCS.txt").write_text(
        "The following files are licensed under CC-BY-4.0:\n\n"
        "  README.md\n"
        "  docs/DEFINITELY_NOT_SHIPPED.md\n\n"
        "Copyright (c) 2026 Example\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [sys.executable, str(tools / "check_license_docs.py")],
        capture_output=True,
        text=True,
        cwd=tmp_path,
    )
    assert result.returncode == 1, result.stdout + result.stderr
    assert "docs/DEFINITELY_NOT_SHIPPED.md" in result.stdout
