from pathlib import Path
import os
import subprocess


def test_missing_strain_explains_expected_format_without_an_example_id(tmp_path):
    script = Path(__file__).resolve().parents[1] / "tools/blastp_crawl/run_lane.sh"
    env = dict(os.environ, SAPOTE_WORKSPACE_ROOT=str(tmp_path))
    run = subprocess.run(["bash", str(script)], env=env, text=True, capture_output=True)
    assert run.returncode != 0
    assert "AS-<number> format" in run.stderr
    assert "AS-1" not in run.stderr
