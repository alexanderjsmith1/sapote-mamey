"""The tree-gate snapshot pins the bytes of tools/tree_sanity_check.py and of its wrapper. Any edit to either file,
a comment included, must move the pins with it, or the snapshot gate stops matching the shipped gate."""
import hashlib
import importlib.util
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1] / "tools"


def _load(name):
    spec = importlib.util.spec_from_file_location(name + "_466pins", TOOLS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    import sys
    sys.path.insert(0, str(TOOLS))
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.path.remove(str(TOOLS))
    return mod


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_invocation_pins_match_the_gate_and_wrapper():
    inv = _load("gate_snapshot_invocation")
    assert inv.GATE_SHA256 == _sha(TOOLS / "tree_sanity_check.py")
    assert inv.WRAPPER_SHA256 == _sha(TOOLS / "gate_structured_snapshot.py")


def test_wrapper_supports_the_shipped_gate():
    wrapper = _load("gate_structured_snapshot")
    assert wrapper.SUPPORTED_GATE_SHA256 == _sha(TOOLS / "tree_sanity_check.py")
