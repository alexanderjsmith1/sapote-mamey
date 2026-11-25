"""mamey/data/genus_palette.json: Sciscionella and Nocardioides have house colours, so no genus draws in the fallback grey
that another genus shares. Sciscionella #F59673 is the 13 Nov proposal (owner ruling 15 Nov); Nocardioides #FFA5FF is the
colour farthest from the Ch2 bee map key that no palette entry already uses."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("pdr466_sn", ROOT / "tools/palette_distance_report.py")
pdr = importlib.util.module_from_spec(spec); spec.loader.exec_module(pdr)
PAL = json.loads((ROOT / "mamey/data/genus_palette.json").read_text())
STATUS = ("Unassigned", "No 16S sequence", "No 16S genus on record")


def every_colour(skip):
    out = {(g, c) for g, c in PAL["default"].items() if g not in skip}
    for s in PAL["sets"].values():
        out |= {(g, c) for g, c in s.items() if g not in skip}
    return out | {("fallback", PAL["fallback"])}


def test_both_genera_have_a_house_colour():
    assert PAL["default"]["Sciscionella"].upper() == "#F59673"
    assert PAL["default"]["Nocardioides"].upper() == "#FFA5FF"


def test_new_colours_are_used_by_no_other_entry_and_readable():
    for g in ("Sciscionella", "Nocardioides"):
        c = PAL["default"][g]
        assert pdr.chroma(c) >= 25
        for other, oc in every_colour({g}):
            if other in STATUS:
                continue
            assert pdr.de2000(c, oc) >= 10, (g, other, oc)


def test_nocardioides_stands_apart_in_the_bee_map_key():
    bee = ["Streptomyces", "Nocardia", "Micromonospora", "Actinomadura", "Saccharopolyspora", "Saccharothrix",
           "Streptosporangium", "Actinacidiphila", "Actinomycetospora", "Amycolatopsis", "Pseudonocardia",
           "Nocardiopsis", "Kribbella"]
    n = PAL["default"]["Nocardioides"]
    for g in bee:
        c = PAL["default"][g]
        assert pdr.de2000(n, c) >= 19, (g, c)
        for kind in ("deutan", "protan"):
            assert pdr.de2000(pdr.simulate(n, kind), pdr.simulate(c, kind)) >= 10, (g, kind)
