"""Card 466_nearest_type_map_fixed_host_colors.

--host-color HOST=KEY pins a host label to a palette colour, so a colour follows its host when the host set changes (dataviz rule:
colour follows the entity). Unpinned hosts keep the alphabetical rule on the colours left over; with no pins the output is unchanged.
Synthetic data.
"""
import json

import pytest

from mamey.figure_theme import PALETTE
from tools import nearest_type_strain_map as m


def _fixture(tmp_path, hosts):
    tmp_path.mkdir(parents=True, exist_ok=True)
    tree = tmp_path / "anchors.contree"; tree.write_text("((tipA:0.1,tipB:0.2):0.1,(tipC:0.1,tipD:0.1):0.2);\n")
    anchors = tmp_path / "anchors.tsv"
    anchors.write_text("tip\tdeposited_organism_name\n" + "".join(f"tip{c}\tStreptomyces example {c}\n" for c in "ABCD"))
    mapping = tmp_path / "map.tsv"
    mapping.write_text("isolate\tanchor_tip\thost_as_recorded\n" + "".join(f"SYN-{i}\ttip{'ABCD'[i % 4]}\t{h}\n" for i, h in enumerate(hosts)))
    return tree, anchors, mapping


def _colors(tmp_path, hosts, *pins):
    t, a, i = _fixture(tmp_path, hosts); out = tmp_path / "out"
    args = ["--tree", str(t), "--anchors", str(a), "--isolate-map", str(i), "--out", str(out)]
    for p in pins: args += ["--host-color", p]
    m.main(args)
    return json.loads((out / "RUN_INFO.json").read_text())["host_colors"]


R2 = ["Cladonia and Moss", "Moss", "Moss (Dicranum sp.)", "Moss (Leucobryum sp.)"]
PINS = ("Moss=teal", "Moss (Dicranum sp.)=coral", "Moss (Leucobryum sp.)=navy")


def test_no_pins_keeps_the_alphabetical_rule(tmp_path):
    c = _colors(tmp_path, R2)
    assert [c[h] for h in R2] == [PALETTE[k] for k in ("gold", "teal", "coral", "navy")]


def test_pins_hold_when_a_host_leaves(tmp_path):
    before = _colors(tmp_path / "a", R2, *PINS)
    after = _colors(tmp_path / "b", R2[1:], *PINS)            # "Cladonia and Moss" gone, as in Ch3 Fig. S1d r3
    assert {h: after[h] for h in R2[1:]} == {h: before[h] for h in R2[1:]}
    assert after["Moss"] == PALETTE["teal"] and after["Moss (Dicranum sp.)"] == PALETTE["coral"] and after["Moss (Leucobryum sp.)"] == PALETTE["navy"]


def test_unpinned_host_takes_a_free_colour_alphabetically(tmp_path):
    c = _colors(tmp_path, ["Lichen", "Moss", "Liverwort"], "Moss=teal")
    assert c["Moss"] == PALETTE["teal"] and c["Lichen"] == PALETTE["gold"] and c["Liverwort"] == PALETTE["coral"]


@pytest.mark.parametrize("pins,error", [(("Moss=purple",), "HOST_COLOR_KEY"), (("Moss=teal", "Lichen=teal"), "HOST_COLOR_DUPLICATE"),
                                         (("Moss",), "HOST_COLOR_FORMAT")])
def test_refusals(tmp_path, pins, error):
    with pytest.raises(ValueError, match=error):
        _colors(tmp_path, ["Lichen", "Moss"], *pins)
