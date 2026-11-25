"""mamey/data/genus_palette.json: Kribbella must be told apart from Streptomyces (both were greens)."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("pdr466", ROOT / "tools/palette_distance_report.py")
pdr = importlib.util.module_from_spec(spec); spec.loader.exec_module(pdr)


def test_kribbella_is_not_a_second_green():
    d = json.loads((ROOT / "mamey/data/genus_palette.json").read_text())["default"]
    k = d["Kribbella"]
    assert pdr.chroma(k) >= 25
    for g, c in d.items():
        if g in ("Kribbella", "Unassigned", "No 16S sequence", "No 16S genus on record"):
            continue
        assert pdr.de2000(k, c) >= 10, (g, c)
    for kind in ("protan", "deutan", "tritan"):
        assert pdr.de2000(pdr.simulate(k, kind), pdr.simulate(d["Streptomyces"], kind)) >= 30
