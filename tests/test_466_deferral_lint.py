"""Tests for tools/deferral_lint.py (no unforced deferrals in generated reports)."""
import importlib.util
import pytest
from pathlib import Path

_spec = importlib.util.spec_from_file_location("deferral_lint", Path(__file__).resolve().parents[1] / "tools" / "deferral_lint.py")
dl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dl)


def test_untagged_deferral_fails():
    f = dl.lint_text("The attine regions were not searched against Swiss-Prot.")
    assert len(f) == 1 and not f[0]["ok"]


def test_allowed_class_passes():
    f = dl.lint_text("Region 7 was not searched because the service was down. [deferral:SERVICE_WAIT]")
    assert len(f) == 1 and f[0]["ok"]


def test_do_now_class_never_passes():
    for c in ("RUN_NOW", "STALE", "ONE_LINE", "CHECK_DISK", "LOOKUP"):
        f = dl.lint_text(f"The difference was not tested. [deferral:{c}]")
        assert len(f) == 1 and not f[0]["ok"] and "must be done" in f[0]["reason"]


def test_lab_limit_passes_and_plain_text_is_quiet():
    assert dl.lint_text("Host protection was not tested in vivo. [deferral:LAB_LIMIT]")[0]["ok"]
    assert dl.lint_text("Every region was searched; 812 genes had hits.") == []


def test_html_tags_ignored_and_paths(tmp_path):
    (tmp_path / "r.html").write_text("<p>The genome <b>was not searched</b>.</p>")
    (tmp_path / "ok.md").write_text("All done.")
    found = dl.lint_paths([tmp_path])
    assert len(found) == 1 and not found[0]["ok"]
    assert dl.main([str(tmp_path)]) == 1


@pytest.mark.parametrize("json_flag", [[], ["--json"]])
def test_missing_input_is_a_usage_error(tmp_path, capsys, json_flag):
    missing = tmp_path / "missing.md"
    with pytest.raises(SystemExit) as exc:
        dl.main([str(missing), *json_flag])
    assert exc.value.code == 2
    output = capsys.readouterr()
    assert "does not exist" in output.err
    assert not output.out


def test_unreadable_file_is_a_clean_input_error(tmp_path, monkeypatch, capsys):
    source = tmp_path / "source.md"
    source.write_text("All done.")
    original = Path.read_text
    def denied(self, *args, **kwargs):
        if self == source:
            raise PermissionError("synthetic unreadable input")
        return original(self, *args, **kwargs)
    monkeypatch.setattr(Path, "read_text", denied)
    with pytest.raises(SystemExit) as exc:
        dl.main([str(source)])
    assert exc.value.code == 2
    assert "synthetic unreadable input" in capsys.readouterr().err
