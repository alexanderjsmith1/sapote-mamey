"""trigger_bgc_counts gives the same counts in the same key order whatever the process hash seed."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = """
import json
from mamey.source_scans import trigger_bgc_counts
per_bgc = {"BGC001": ["T43-PHO_phosphonate", "T43-GPA_glycopeptide", "T43-PHO_phosphonate"],
           "BGC002": ["T43-GPA_glycopeptide", "T43-HAL_halogenase", "T43-PHO_phosphonate"],
           "BGC003": ["T43-HAL_halogenase"]}
print(json.dumps(list(trigger_bgc_counts(per_bgc).items())))
"""


def _items(seed):
    env = dict(os.environ, PYTHONHASHSEED=str(seed), PYTHONDONTWRITEBYTECODE="1")
    done = subprocess.run([sys.executable, "-B", "-c", SCRIPT], cwd=ROOT, env=env,
                          capture_output=True, text=True, check=True)
    return tuple(tuple(x) for x in json.loads(done.stdout))


def test_order_is_independent_of_hash_seed():
    assert len({_items(seed) for seed in range(8)}) == 1


def test_counts_are_distinct_bgcs_per_trigger():
    assert dict(_items(0)) == {"T43-GPA_glycopeptide": 2, "T43-PHO_phosphonate": 2, "T43-HAL_halogenase": 2}


def test_run_path_uses_the_helper():
    text = (ROOT / "mamey" / "source_scans.py").read_text(encoding="utf-8")
    assert 'cctt["trigger_bgc_counts"] = trigger_bgc_counts(cctt["per_bgc"])' in text
    assert "for _t in set(_trigs)" not in text
