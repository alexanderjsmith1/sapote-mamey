"""The placement support summary (best-edge LWR and coverage) prints a true median, not the upper middle value."""
import ast
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "tools" / "query_support_table.py"


def _upper_median_subscripts(path):
    """Subscripts of the form x[len(y) // 2]: the upper middle value when x is a sorted even-length list."""
    hits = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        s = node.slice if isinstance(node, ast.Subscript) else None
        if (isinstance(s, ast.BinOp) and isinstance(s.op, ast.FloorDiv) and isinstance(s.left, ast.Call)
                and getattr(s.left.func, "id", "") == "len" and getattr(s.right, "value", None) == 2):
            hits.append(node.lineno)
    return hits


def test_no_upper_median_subscript_remains():
    assert _upper_median_subscripts(TOOL) == []


def test_the_tool_uses_statistics_median():
    assert "statistics.median(" in TOOL.read_text(encoding="utf-8")
