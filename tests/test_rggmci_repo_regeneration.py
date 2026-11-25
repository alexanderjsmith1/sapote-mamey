"""Regeneration refuses changed files and can restore a partial replacement."""
import importlib.util
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "packaging/rggmci/make_repo_candidate.py"
pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="Git required")


@pytest.fixture
def builder():
    spec = importlib.util.spec_from_file_location("standalone_checkout_builder", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def checkout(tmp_path):
    out = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(out)], check=True)
    (out / ".gitignore").write_text("ignored.txt\n")
    (out / "tracked.txt").write_text("original")
    subprocess.run(["git", "-C", str(out), "add", "."], check=True)
    subprocess.run(
        ["git", "-C", str(out), "-c", "user.name=Scratch", "-c", "user.email=scratch@example.invalid",
         "commit", "-qm", "fixture"],
        check=True,
    )
    return out


@pytest.mark.parametrize("name", ["tracked.txt", "untracked.txt", "ignored.txt"])
def test_dirty_checkout_is_refused(builder, checkout, tmp_path, name):
    (checkout / name).write_text("local work")
    rc = builder.main(["--bundle", str(tmp_path / "missing"), "--out", str(checkout)])
    assert rc == 2
    assert (checkout / name).read_text() == "local work"
    assert not (tmp_path / "repo.regen_tmp").exists()


def test_clean_replacement_keeps_git_and_previous_files(builder, checkout, tmp_path):
    stage = tmp_path / "stage"
    backup = tmp_path / "backup"
    stage.mkdir()
    backup.mkdir()
    (stage / "tracked.txt").write_text("regenerated")
    assert builder.checkout_is_clean(checkout)
    assert builder.publish_checkout(checkout, stage, backup) == 0
    assert (checkout / ".git").is_dir()
    assert (checkout / "tracked.txt").read_text() == "regenerated"
    assert (backup / "tracked.txt").read_text() == "original"


def test_partial_replacement_restores_original_checkout(builder, checkout, tmp_path, monkeypatch):
    stage = tmp_path / "stage"
    backup = tmp_path / "backup"
    stage.mkdir()
    backup.mkdir()
    (stage / "tracked.txt").write_text("regenerated")
    rename = Path.rename

    def fail_install(path, dest):
        if path.parent == stage:
            raise OSError("simulated installation failure")
        return rename(path, dest)

    monkeypatch.setattr(Path, "rename", fail_install)
    assert builder.publish_checkout(checkout, stage, backup) == 1
    assert (checkout / "tracked.txt").read_text() == "original"
    assert (checkout / ".gitignore").is_file()
    assert (checkout / ".git").is_dir()
    assert (stage / "tracked.txt").read_text() == "regenerated"
