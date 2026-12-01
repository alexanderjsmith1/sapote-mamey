"""Study workflow graph (W02): a study-design flow chart with branches from node and edge tables, and an
optional image panel placed by cropping and scaling, never redrawn. The panel's printed text size is measured as native
pt x scale, recorded, and refused below the minimum unless allowed. Synthetic data only."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

pytest.importorskip("matplotlib")
from PIL import Image, ImageDraw  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
spec = importlib.util.spec_from_file_location("study_workflow_graph_467", ROOT / "tools" / "study_workflow_graph.py")
swg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(swg)

NODES = "id\tx0\tx1\tyc\th\tphoto\tframe\tcrop\tlines\tfill\n" \
        "A\t0.06\t1.30\t1.20\t0.62\t\t\t\tSamples|12 collected\t1\n" \
        "B\t1.50\t2.80\t1.80\t0.62\t\t\t\tGenomes|3 sequenced\t3\n" \
        "C\t1.50\t2.80\t0.70\t0.62\t\t\t\t16S rRNA gene|10 isolates\t3\n" \
        "D\t3.00\t4.30\t0.70\t0.62\t\t\t\tBioassays|in vitro\t3\n"
EDGES = "from\tto\tkind\nA\tB\telbow\nA\tC\telbow\nC\tD\th\nB\tPANEL\ths\n"


def _files(tmp_path, panel_w=900):
    (tmp_path / "nodes.tsv").write_text(NODES)
    (tmp_path / "edges.tsv").write_text(EDGES)
    im = Image.new("RGB", (panel_w, 300), "white"); d = ImageDraw.Draw(im)
    d.rectangle([10, 10, panel_w - 10, 120], outline="black", fill="#F7D9A8")
    im.save(tmp_path / "map.png", dpi=(300, 300))
    (tmp_path / "pieces.tsv").write_text(f"piece\tx0\tx1\ty0\ty1\tband\tpad_top\nrow\t0\t{panel_w}\t0\t200\t0\t0\n"
                                         f"scalebar\t0\t200\t250\t300\t1\t0\n")
    return tmp_path


def _args(t, out, slot="4.0,7.1,0.1,2.4", extra=(), label="S-1 / NODE_1 / region001 / BGC001"):
    return ["--nodes", str(t / "nodes.tsv"), "--edges", str(t / "edges.tsv"), "--out", str(t / out), "--height", "2.5",
            "--group", "B,C", "--panel", str(t / "map.png"), "--panel-pieces", str(t / "pieces.tsv"),
            "--panel-slot", slot, "--panel-label", label, *extra]


def test_draws_a_branching_chart_with_a_full_size_panel(tmp_path):
    t = _files(tmp_path)
    assert swg.main(_args(t, "fig")) == 0
    info = json.loads((t / "fig_RUN_INFO.json").read_text())
    assert (t / "fig.png").is_file() and (t / "fig.pdf").is_file() and (t / "fig_plot_only.png").is_file()
    assert info["figure_type"] == "W02" and info["group"] == ["B", "C"]
    assert info["panel"]["scale"] == 1.0 and info["panel"]["printed_min_text_pt"] == 8.0
    assert info["panel"]["below_min_text"] is False


def test_a_panel_squeezed_below_8_pt_is_refused_unless_allowed(tmp_path):
    t = _files(tmp_path, panel_w=1500)              # 5 in wide at 300 px per inch, slot 1.2 in
    with pytest.raises(SystemExit) as e:
        swg.main(_args(t, "small", slot="5.9,7.1,0.1,2.4", label="BGC001"))
    assert e.value.code == 2 and not (t / "small.png").exists()
    assert swg.main(_args(t, "small", slot="5.9,7.1,0.1,2.4", extra=["--allow-small-panel-text"], label="BGC001")) == 0
    p = json.loads((t / "small_RUN_INFO.json").read_text())["panel"]
    assert p["below_min_text"] is True and p["printed_min_text_pt"] == pytest.approx(8 * 1.2 / 5.0, abs=0.01)


def test_a_box_label_wider_than_its_box_is_refused(tmp_path):
    t = _files(tmp_path)
    (t / "nodes.tsv").write_text(NODES.replace("Samples|12 collected", "A very long label that cannot fit at eight points"))
    with pytest.raises(SystemExit):
        swg.main(_args(t, "wide"))


def test_a_panel_label_wider_than_the_page_is_refused(tmp_path):
    t = _files(tmp_path, panel_w=1500)
    with pytest.raises(SystemExit):
        swg.main(_args(t, "lab", slot="5.9,7.1,0.1,2.4", extra=["--allow-small-panel-text"]))


def test_a_panel_piece_outside_the_image_is_refused(tmp_path):
    t = _files(tmp_path)
    (t / "pieces.tsv").write_text("piece\tx0\tx1\ty0\ty1\tband\nrow\t0\t5000\t0\t200\t0\n")
    with pytest.raises(SystemExit):
        swg.main(_args(t, "bad"))


def test_an_existing_output_is_refused(tmp_path):
    t = _files(tmp_path)
    assert swg.main(_args(t, "fig")) == 0
    with pytest.raises(SystemExit):
        swg.main(_args(t, "fig"))


def test_compose_panel_places_a_scalebar_bottom_right_and_pads():
    import numpy as np
    img = np.full((100, 200, 3), 255, np.uint8); img[:, :, 0] = np.arange(200, dtype=np.uint8)[None, :]
    comp, offsets = swg.compose_panel(img, [{"piece": "row", "x0": 0, "x1": 200, "y0": 0, "y1": 40, "band": 0},
                                            {"piece": "legend", "x0": 0, "x1": 80, "y0": 50, "y1": 70, "band": 1, "pad_top": 10},
                                            {"piece": "scalebar", "x0": 150, "x1": 200, "y0": 90, "y1": 100, "band": 1}])
    assert offsets == {0: 0, 1: 60}                 # 40 rows + 20 px band gap
    assert comp.shape == (60 + 30, 200, 3)          # legend band: 10 pad + 20 rows
    assert comp[60:70, :80].min() == 255            # the pad is white
    assert (comp[-10:, 150:, 0] == img[90:100, 150:200, 0]).all()   # the bar sits at the band's bottom right


def _map_folder(tmp_path, boxes):
    d = tmp_path / "map"; d.mkdir()
    im = Image.new("RGB", (1200, 800), "white"); dr = ImageDraw.Draw(im)
    dr.rectangle([100, 100, 1100, 160], outline="black", fill="#D9EBC9")          # the isolate row
    dr.rectangle([200, 600, 500, 650], outline="black", fill="#F7D9A8")           # the legend body
    dr.line([900, 700, 1100, 700], fill="black", width=4)                         # the scale bar
    im.save(d / "gap_rescue.png", dpi=(300, 300))
    (d / "map_layout.json").write_text(json.dumps({"crop_boxes_px": boxes}))
    return d


BOXES = {"image_px": [1200, 800], "isolate_row": [0, 1200, 80, 200], "class_legend_body": [150, 600, 580, 680],
         "scale_bar": [880, 1120, 690, 720], "colour_bar": [0, 100, 600, 700]}


def test_map_pieces_follow_the_recorded_boxes(tmp_path):
    png, pieces = swg.map_pieces(_map_folder(tmp_path, BOXES), ["isolate_row", "class_legend_body", "scale_bar"], 52)
    assert png.name == "gap_rescue.png"
    assert [(p["piece"], p["band"], p["pad_top"]) for p in pieces] == [("isolate_row", 0, 0), ("class_legend_body", 1, 52),
                                                                       ("scalebar", 1, 0)]
    assert all(p["trim"] == "yes" for p in pieces)


def test_a_part_the_map_did_not_record_is_refused(tmp_path):
    with pytest.raises(swg.WorkflowGraphError):
        swg.map_pieces(_map_folder(tmp_path, {"image_px": [1200, 800]}), ["isolate_row"], 0)


def test_panel_map_draws_the_isolate_row_at_full_size(tmp_path):
    t = _files(tmp_path)
    m = _map_folder(tmp_path, BOXES)
    args = ["--nodes", str(t / "nodes.tsv"), "--edges", str(t / "edges.tsv"), "--out", str(t / "pm"), "--height", "2.5",
            "--group", "B,C", "--panel-map", str(m), "--panel-legend-title", "Other genes", "--panel-slot", "3.4,7.1,0.1,2.4",
            "--panel-label", "S-1 / NODE_1 / region001 / BGC001"]
    assert swg.main(args) == 0
    p = json.loads((t / "pm_RUN_INFO.json").read_text())["panel"]
    assert p["scale"] == 1.0 and p["printed_min_text_pt"] == 8.0
    assert [x["piece"] for x in p["pieces"]] == ["isolate_row", "class_legend_body", "scalebar"]


def test_trim_white_keeps_a_small_margin():
    import numpy as np
    a = np.full((50, 60, 3), 255, np.uint8); a[20:25, 30:40] = 0
    b = swg.trim_white(a, margin=2)
    assert b.shape[:2] == (5 + 4, 10 + 4)


# The renderer side of --panel-map: a full gap-rescue map records the pixel boxes of its parts in the saved PNG.
_glm_spec = importlib.util.spec_from_file_location("glm_467_crop", ROOT / "tools" / "gap_rescue_locus_map.py")
glm = importlib.util.module_from_spec(_glm_spec)
_glm_spec.loader.exec_module(glm)


def _gbk(tmp_path):
    SeqIO = pytest.importorskip("Bio.SeqIO")
    from Bio.Seq import Seq
    from Bio.SeqFeature import FeatureLocation, SeqFeature
    from Bio.SeqRecord import SeqRecord
    rec = SeqRecord(Seq("A" * 4000), id="REF1", name="REF1", description="test cluster", annotations={"molecule_type": "DNA"})
    for i, n in enumerate(["abcA", "abcB", "abcC", "abcD"]):
        rec.features.append(SeqFeature(FeatureLocation(i * 1000, i * 1000 + 900, strand=1), type="CDS",
                                       qualifiers={"gene": [n], "translation": ["M" * 290]}))
    gbk = tmp_path / "REF1.gbk"
    SeqIO.write(rec, str(gbk), "genbank")
    return gbk


def _draw(tmp_path, proteins):
    prots = {p: {"tag": f"t_{p}", "contig": "ctgA", "start": 10000 + 1000 * i, "end": 10900 + 1000 * i, "strand": 1,
                 "contig_len": 20000} for i, p in enumerate(sorted(set(proteins)))}
    rows = [{"reference_gene": str(i + 1), "status": "PRESENT_IN_CORE", "best_protein": p, "best_identity_pct": ident,
             "reciprocal_best": True} for i, (p, ident) in enumerate(zip(proteins, (80.0, 72.0, 70.0, 65.0)))]
    core = {"contig": "ctgA", "start": 9500, "end": 14500, "identity": "S / ctgA / region001 / BGC001"}
    return glm.draw_locus_map(_gbk(tmp_path), rows, [], prots, [core], core, "S", "test", tmp_path / "m.png", tmp_path / "m.pdf")


def test_full_map_records_crop_boxes_inside_the_saved_image(tmp_path):
    res = _draw(tmp_path, ["q1", "q2", "q3", "q4"])
    boxes = res["crop_boxes_px"]
    w, h = Image.open(tmp_path / "m.png").size
    assert boxes["image_px"] == [w, h]
    for k in ("isolate_row", "colour_bar", "scale_bar"):
        x0, x1, y0, y1 = boxes[k]
        assert 0 <= x0 < x1 <= w and 0 <= y0 < y1 <= h, k
    assert boxes["colour_bar"][2] > boxes["isolate_row"][3]   # the key sits under the isolate row
