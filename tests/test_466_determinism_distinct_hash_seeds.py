"""Package cases run A and B under different, recorded hash seeds, even when the caller pins one."""
import importlib.util
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("determinism_fingerprint", ROOT / "tools" / "determinism_fingerprint.py")
df = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(df)


def _run_case(monkeypatch, tmp_path):
    seen = []

    def fake_run(command, cwd, env):
        seen.append(env.get("PYTHONHASHSEED"))
        out = Path(command[command.index("--outdir") + 1])
        (out / "S" / "package").mkdir(parents=True, exist_ok=True)
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(df, "_run", fake_run)
    monkeypatch.setattr(df, "sha256", lambda path: "0" * 64)
    monkeypatch.setattr(df, "fingerprint_pair", lambda *a, **k: {"non_timestamp_byte_parity": True, "identity_holds": []})
    case = {"id": "c", "input": "x.zip", "strain": "S", "mode": "gold", "flags": []}
    return df._run_package_case(case, tmp_path, {}), seen


def test_a_and_b_get_distinct_seeds(monkeypatch, tmp_path):
    result, seen = _run_case(monkeypatch, tmp_path)
    assert seen == ["0", "1"]
    assert [r["python_hash_seed"] for r in result["runs"]] == ["0", "1"]


def test_a_pinned_caller_seed_does_not_make_both_runs_equal(monkeypatch, tmp_path):
    monkeypatch.setenv("PYTHONHASHSEED", "0")   # as tools/_release_partition_runner.py sets it
    _, seen = _run_case(monkeypatch, tmp_path)
    assert len(set(seen)) == 2
