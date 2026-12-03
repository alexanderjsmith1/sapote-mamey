#!/usr/bin/env python3
"""Study workflow graph (figure type W02): boxes joined by arrows that may branch and merge, with an optional image panel.

W01 (tools/study_workflow_figure.py) draws one row of chevrons. A thesis or paper study-design panel often branches
(isolates -> 16S identification and genomes -> bioassays -> in vivo) and may show one real result, for example a locus map
already drawn by the bundle. W02 draws that from tables, with W01's photo crops, fills, ink and 8 pt bold Arial.

  --nodes TSV   id, x0, x1, yc, h (inches; yc is the box centre from the page bottom), lines ("|" breaks a line; every line
                bold; --italic phrases in italics), photo (path, blank for none), frame (circle or card), crop ("cx,cy,side"
                for circle frames), fill (index into W01's FILL ramp, default 1)
  --edges TSV   from, to, kind:  v      down from the source's bottom to the target's top, at the target's centre x
                                 elbow  out of the source's right edge at its centre y, across half the gap, then to the
                                        target's centre y and into its left edge
                                 h      straight across at the target's centre y, source right edge to target left edge
                                 hs     straight across at the source's centre y, to the panel when to = PANEL
                A node in a --group is entered and left at the group frame's edge.
  --group IDS   comma-separated node ids drawn inside one dashed frame (one step with several outcomes)
  --panel PNG   an image placed in the slot --panel-slot x0,x1,y0,y1 (inches), cropped by --panel-pieces and scaled to fit,
                never redrawn. pieces TSV: piece, x0, x1, y0, y1 (source pixels), band (0 = top), optional pad_top (white
                rows above the piece). Pieces of one band sit left to right; a piece named scalebar sits at its band's bottom right.
  --panel-map   instead of --panel and --panel-pieces: a gap-rescue map folder. Its renderer records the pixel boxes of the
                isolate row, colour bar, class legend (and its body below the title) and 5 kb bar (map_layout.json,
                crop_boxes_px); --panel-map-parts picks them (default isolate_row,class_legend_body,scale_bar), each trimmed of
                white margins. --panel-legend-title sets a title above the legend body, for example "Other genes" when the
                reference row is left out. This is the isolate-row panel: the isolate genes at native size, never redrawn.
  --panel-text  TSV: band, x_px, y_px, text. Text set on the panel at the panel's own scale, for example a legend title
                that replaces one cropped off.
  --panel-label lines above the panel, 8 pt bold (repeatable), for example the four-part locus identity
  --panel-native-pt  the smallest text size the image was drawn with at --panel-dpi (default 8 pt at 300 px per inch, the
                gap-rescue maps). The panel's smallest printed text is native pt x scale. Below --min-text-pt the figure is
                refused, unless --allow-small-panel-text is given; RUN_INFO.json always records the printed size.
Writes <out>.png (600 dpi), <out>.pdf, <out>_plot_only.png and <out>_RUN_INFO.json. Refuses an output that exists, a
missing input, a box label wider than its box at 8 pt, and a panel crop outside the image.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
from study_workflow_figure import square_crop, styled, INK, FILL, MIN_PT  # noqa: E402

LINE, EDGE = "#7A8796", "#D5DCE5"


class WorkflowGraphError(ValueError):
    pass


def sha(p) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def read_tsv(p) -> list[dict]:
    with open(p, newline="", encoding="utf-8-sig") as fh:
        return [{k: (v or "").strip() for k, v in r.items()} for r in csv.DictReader(fh, delimiter="\t")]


def trim_white(a, level=245, margin=4):
    """Cut rows and columns that are all near-white (every channel >= level) from the edges, keeping `margin` pixels."""
    import numpy as np
    ink = (a < level).any(axis=2)
    rows, cols = np.where(ink.any(axis=1))[0], np.where(ink.any(axis=0))[0]
    if not len(rows):
        return a
    return a[max(0, rows[0] - margin):rows[-1] + 1 + margin, max(0, cols[0] - margin):cols[-1] + 1 + margin]


def map_pieces(map_dir, parts, legend_title_px=0) -> tuple[Path, list[dict]]:
    """Pieces for a gap-rescue locus map from the crop boxes its renderer recorded (map_layout.json, crop_boxes_px):
    `parts` in order, the first on its own band, the rest on the band below; a scale_bar goes to that band's bottom
    right. Every piece is trimmed of white margins."""
    layout = json.loads((Path(map_dir) / "map_layout.json").read_text())
    boxes = layout.get("crop_boxes_px") or {}
    png = Path(map_dir) / "gap_rescue.png"
    pieces = []
    for i, part in enumerate(parts):
        if part not in boxes:
            raise WorkflowGraphError(f"{map_dir}: the map records no {part} box (it has {', '.join(sorted(k for k in boxes if k != 'image_px')) or 'none'}); "
                                     "redraw it with a renderer that records crop boxes")
        x0, x1, y0, y1 = boxes[part]
        pieces.append({"piece": "scalebar" if part == "scale_bar" else part, "x0": x0, "x1": x1, "y0": y0, "y1": y1,
                       "band": 0 if i == 0 else 1, "trim": "yes",
                       "pad_top": legend_title_px if part == "class_legend_body" else 0})
    return png, pieces


def compose_panel(img, pieces, gap_px=20, hgap_px=30):
    """Stack the pieces band by band (band 0 on top, gap_px between bands); pieces of one band left to right (hgap_px
    apart), a 'scalebar' at its band's bottom right. A piece's pad_top adds that many white rows above it, for example
    room for a --panel-text title that replaces one cropped off."""
    import numpy as np
    H, W = img.shape[:2]
    cut = []
    for p in pieces:
        x0, x1, y0, y1 = (int(p[k]) for k in ("x0", "x1", "y0", "y1"))
        if not (0 <= x0 < x1 <= W and 0 <= y0 < y1 <= H):
            raise WorkflowGraphError(f"panel piece {p['piece']} ({x0}-{x1}, {y0}-{y1}) is outside the {W}x{H} image")
        a = img[y0:y1, x0:x1]
        if str(p.get("trim") or "").lower() in ("1", "yes", "true"):
            a = trim_white(a)
        pad = int(p.get("pad_top") or 0)
        if pad:
            a = np.concatenate([np.full((pad, a.shape[1], 3), 255, np.uint8), a])
        cut.append((int(p.get("band") or 0), p["piece"], a))
    bands = sorted({b for b, _, _ in cut})
    rows, offsets = [], {}
    width = max(sum(a.shape[1] for b2, _, a in cut if b2 == b) + hgap_px * (sum(1 for b2, _, _ in cut if b2 == b) - 1)
                for b in bands)
    y = 0
    for b in bands:
        items = [(n, a) for b2, n, a in cut if b2 == b]
        h = max(a.shape[0] for _, a in items)
        band = np.full((h, width, 3), 255, np.uint8); x = 0
        for n, a in items:
            if n == "scalebar":
                band[h - a.shape[0]:, width - a.shape[1]:] = a
            else:
                band[:a.shape[0], x:x + a.shape[1]] = a; x += a.shape[1] + hgap_px
        offsets[b] = y; rows.append(band); y += h
        if b != bands[-1]:
            rows.append(np.full((gap_px, width, 3), 255, np.uint8)); y += gap_px
    return np.concatenate(rows), offsets


def text_family() -> str:
    """The first installed of Arial and Liberation Sans (same character widths), else DejaVu Sans.

    Matplotlib doesn't follow fontconfig's Arial-to-Liberation alias, so on Linux without Arial it fell back to
    the wider DejaVu Sans, and 8 pt labels that fit in Arial were refused as too wide.
    """
    from matplotlib import font_manager
    for family in ("Arial", "Liberation Sans"):
        try:
            font_manager.findfont(font_manager.FontProperties(family=family), fallback_to_default=False)
            return family
        except ValueError:
            continue
    return "DejaVu Sans"


def run(a) -> dict:
    import numpy as np
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Circle, FancyArrowPatch, FancyBboxPatch, Rectangle
    from PIL import Image, ImageOps
    outs = [a.out.with_suffix(".png"), a.out.with_suffix(".pdf"), Path(str(a.out) + "_plot_only.png"), Path(str(a.out) + "_RUN_INFO.json")]
    if any(p.exists() for p in outs):
        raise FileExistsError(f"refusing to overwrite {a.out}.*")
    root = Path(a.root)
    nodes = {n["id"]: n for n in read_tsv(a.nodes)}
    edges = read_tsv(a.edges)
    group = [g for g in (a.group or "").split(",") if g]
    for g in group:
        if g not in nodes:
            raise WorkflowGraphError(f"--group names {g}, which is not a node")
    inputs = {str(a.nodes): sha(a.nodes), str(a.edges): sha(a.edges)}
    for n in nodes.values():
        if n.get("photo"):
            p = root / n["photo"]
            if not p.is_file():
                raise FileNotFoundError(f"node {n['id']}: photo not found: {p}")
            inputs[n["photo"]] = sha(p)
    fam = text_family()
    plt.rcParams.update({"font.family": [fam, "DejaVu Sans"], "mathtext.fontset": "custom", "mathtext.rm": f"{fam}:bold",
                         "mathtext.it": f"{fam}:italic:bold", "mathtext.bf": f"{fam}:bold", "pdf.fonttype": 42})
    W, H = a.width, a.height
    fig = plt.figure(figsize=(W, H)); ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(0, W); ax.set_ylim(0, H); ax.axis("off"); ax.set_aspect("equal")
    texts, box = [], {}
    for n in nodes.values():
        x0, x1, yc, bh = (float(n[k]) for k in ("x0", "x1", "yc", "h")); y0 = yc - bh / 2; xc = (x0 + x1) / 2
        box[n["id"]] = (x0, x1, y0, y0 + bh)
        ax.add_patch(FancyBboxPatch((x0, y0), x1 - x0, bh, boxstyle="round,pad=0,rounding_size=0.07",
                                    fc=FILL[int(n.get("fill") or 1) % len(FILL)], ec="white", lw=1.0, zorder=2))
        lines = n["lines"].split("|"); lh = 0.152; ytext = yc
        if n.get("photo"):
            r = 0.26
            if (n.get("frame") or "circle") == "card":
                im0 = ImageOps.exif_transpose(Image.open(root / n["photo"])).convert("RGB"); w, h = im0.size
                bw_, bh_ = 2 * r * 1.45, 2 * r * 0.96; sc = min(bw_ / w, bh_ / h); iw, ih = w * sc, h * sc; cy = y0 + bh - 0.07 - bh_ / 2
                ax.add_patch(FancyBboxPatch((xc - bw_ / 2 - 0.03, cy - bh_ / 2 - 0.03), bw_ + 0.06, bh_ + 0.06,
                                            boxstyle="round,pad=0,rounding_size=0.05", fc="white", ec=EDGE, lw=0.6, zorder=3))
                ax.imshow(np.asarray(im0), extent=(xc - iw / 2, xc + iw / 2, cy - ih / 2, cy + ih / 2), zorder=4)
            else:
                cy = y0 + bh - 0.07 - r
                im = ax.imshow(square_crop(root / n["photo"], n.get("crop") or ""), extent=(xc - r, xc + r, cy - r, cy + r), zorder=3)
                im.set_clip_path(Circle((xc, cy), r, transform=ax.transData))
                ax.add_patch(Circle((xc, cy), r, fc="none", ec="white", lw=1.2, zorder=4))
            ytext = y0 + 0.07 + len(lines) * lh / 2
        for k, t in enumerate(lines):
            texts.append((ax.text(xc, ytext + (len(lines) - 1) * lh / 2 - k * lh, styled(t, a.italic), ha="center", va="center",
                                  fontsize=MIN_PT, fontweight="bold", color=INK, zorder=5), x0 + 0.04, x1 - 0.04, n["id"]))
    grp = None
    if group:
        gx0 = min(box[g][0] for g in group) - 0.06; gx1 = max(box[g][1] for g in group) + 0.06
        gy0 = min(box[g][2] for g in group) - 0.06; gy1 = max(box[g][3] for g in group) + 0.06
        grp = (gx0, gx1, gy0, gy1)
        ax.add_patch(Rectangle((gx0, gy0), gx1 - gx0, gy1 - gy0, fc="none", ec=LINE, lw=0.6, ls=(0, (3, 2)), zorder=1))

    def right(i): return grp[1] if (grp and i in group) else box[i][1]
    def left(i): return grp[0] if (grp and i in group) else box[i][0]
    def cy(i): return (box[i][2] + box[i][3]) / 2
    def cx(i): return (box[i][0] + box[i][1]) / 2
    def arrow(p0, p1): ax.add_patch(FancyArrowPatch(p0, p1, arrowstyle="-|>", mutation_scale=7, color=LINE, lw=0.9, shrinkA=0, shrinkB=0, zorder=1))

    panel_info, mx0 = None, None
    title_rows = []
    if a.panel_map:
        parts = [x for x in a.panel_map_parts.split(",") if x]
        title_px = 52 if a.panel_legend_title and "class_legend_body" in parts else 0
        a.panel, pieces = map_pieces(a.panel_map, parts, title_px)
        inputs[str(Path(a.panel_map) / "map_layout.json")] = sha(Path(a.panel_map) / "map_layout.json")
        if title_px:
            title_rows = [{"band": "1", "x_px": "2", "y_px": str(title_px * 0.55), "text": a.panel_legend_title}]
    if a.panel:
        img = np.asarray(Image.open(a.panel).convert("RGB")); inputs[str(a.panel)] = sha(a.panel)
        if not a.panel_map:
            pieces = read_tsv(a.panel_pieces) if a.panel_pieces else [{"piece": "all", "x0": 0, "x1": img.shape[1], "y0": 0, "y1": img.shape[0], "band": 0}]
        if a.panel_pieces:
            inputs[str(a.panel_pieces)] = sha(a.panel_pieces)
        comp, offsets = compose_panel(img, pieces)
        sx0, sx1, sy0, sy1 = (float(v) for v in a.panel_slot.split(","))
        head = len(a.panel_label) * 0.15 + (0.08 if a.panel_label else 0)
        nat_w, nat_h = comp.shape[1] / a.panel_dpi, comp.shape[0] / a.panel_dpi
        scale = min((sx1 - sx0) / nat_w, (sy1 - sy0 - head) / nat_h, 1.0); dw, dh = nat_w * scale, nat_h * scale
        mx0, my1 = sx0, sy1 - head; my0 = my1 - dh
        printed = a.panel_native_pt * scale
        if printed < a.min_text_pt - 1e-6 and not a.allow_small_panel_text:
            plt.close(fig)
            raise WorkflowGraphError(f"panel text would print at {printed:.2f} pt (scale {scale:.3f}), below {a.min_text_pt} pt; "
                                     "widen --panel-slot, crop more, or pass --allow-small-panel-text")
        ax.imshow(comp, extent=(mx0, mx0 + dw, my0, my1), interpolation="lanczos", zorder=3)
        text_rows = list(title_rows)
        if a.panel_text:
            inputs[str(a.panel_text)] = sha(a.panel_text)
            text_rows += read_tsv(a.panel_text)
        if text_rows:
            for t in text_rows:
                yy = offsets[int(t["band"])] + float(t["y_px"])
                ax.text(mx0 + float(t["x_px"]) / a.panel_dpi * scale, my1 - yy / a.panel_dpi * scale, t["text"],
                        ha="left", va="center", fontsize=a.panel_native_pt * scale, color="#000000", zorder=5)
        ax.add_patch(Rectangle((mx0 - 0.05, my0 - 0.05), dw + 0.1, dh + 0.1 + head, fc="none", ec=EDGE, lw=0.8, zorder=2))
        for k, t in enumerate(a.panel_label):
            texts.append((ax.text(mx0, my1 + head - 0.1 - k * 0.15, t, ha="left", va="center", fontsize=MIN_PT, fontweight="bold",
                                  color=INK, zorder=5), mx0 - 0.05, W, "panel label"))
        panel_info = {"image": str(a.panel), "pieces": pieces, "native_in": [round(nat_w, 3), round(nat_h, 3)],
                      "scale": round(scale, 4), "drawn_in": [round(dw, 3), round(dh, 3)],
                      "native_min_text_pt": a.panel_native_pt, "printed_min_text_pt": round(printed, 2),
                      "below_min_text": printed < a.min_text_pt - 1e-6}
    for e in edges:
        f, t, kind = e["from"], e["to"], e.get("kind") or "h"
        if t == "PANEL":
            if mx0 is None:
                raise WorkflowGraphError("an edge goes to PANEL but no --panel is given")
            ax.plot([right(f), mx0 - 0.07], [cy(f), cy(f)], color=LINE, lw=0.9, zorder=1); arrow((mx0 - 0.25, cy(f)), (mx0 - 0.05, cy(f)))
        elif kind == "v":
            x = cx(t); y_top = grp[2] if (grp and f in group) else box[f][2]
            arrow((x, y_top), (x, box[t][3]))
        elif kind == "elbow":
            xm = (box[f][1] + left(t)) / 2
            ax.plot([box[f][1], xm, xm], [cy(f), cy(f), cy(t)], color=LINE, lw=0.9, zorder=1); arrow((xm, cy(t)), (left(t), cy(t)))
        elif kind == "h":
            arrow((right(f), cy(t)), (left(t), cy(t)))
        elif kind == "hs":
            arrow((right(f), cy(f)), (left(t), cy(f)))
        else:
            raise WorkflowGraphError(f"edge {f}->{t}: kind must be v, elbow, h or hs")
    fig.canvas.draw(); inv = ax.transData.inverted(); rend = fig.canvas.get_renderer()
    for t, lo, hi, who in texts:
        bb = t.get_window_extent(rend).transformed(inv)
        if bb.x0 < lo - 1e-6 or bb.x1 > hi + 1e-6:
            plt.close(fig)
            raise WorkflowGraphError(f"{who}: text '{t.get_text()}' is wider than its box at {MIN_PT} pt; break it with |")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(outs[0], dpi=600, facecolor="white"); fig.savefig(outs[1], facecolor="white"); plt.close(fig)
    from mamey.figure_stamp import stamp_file
    for p in outs[:2]:
        stamp_file(p, "study_workflow_graph")
    shutil.copyfile(outs[0], outs[2])
    info = {"tool": "study_workflow_graph", "figure_type": "W02", "page_in": [W, H], "min_text_pt": MIN_PT,
            "group": group, "panel": panel_info, "inputs_sha256": inputs, "outputs_sha256": {p.name: sha(p) for p in outs[:3]}}
    outs[3].write_text(json.dumps(info, indent=1) + "\n")
    return info


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--nodes", type=Path, required=True); ap.add_argument("--edges", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True); ap.add_argument("--root", default=".", help="photo paths are relative to this")
    ap.add_argument("--width", type=float, default=7.2); ap.add_argument("--height", type=float, required=True)
    ap.add_argument("--group", default=""); ap.add_argument("--italic", action="append", default=["in vitro", "in vivo"])
    ap.add_argument("--panel", type=Path); ap.add_argument("--panel-pieces", type=Path); ap.add_argument("--panel-text", type=Path)
    ap.add_argument("--panel-slot", default=""); ap.add_argument("--panel-label", action="append", default=[])
    ap.add_argument("--panel-map", type=Path, help="a gap-rescue map folder; its recorded crop boxes give the panel pieces")
    ap.add_argument("--panel-map-parts", default="isolate_row,class_legend_body,scale_bar",
                    help="crop boxes to place, first on its own band (default: the isolate row, the class legend body and the 5 kb bar)")
    ap.add_argument("--panel-legend-title", default="", help="with --panel-map: a title set above the class legend body, for example Other genes")
    ap.add_argument("--panel-dpi", type=float, default=300.0); ap.add_argument("--panel-native-pt", type=float, default=8.0)
    ap.add_argument("--min-text-pt", type=float, default=MIN_PT); ap.add_argument("--allow-small-panel-text", action="store_true")
    a = ap.parse_args(argv)
    if (a.panel or a.panel_map) and not a.panel_slot:
        ap.error("--panel and --panel-map need --panel-slot x0,x1,y0,y1")
    if a.panel and a.panel_map:
        ap.error("give --panel or --panel-map, not both")
    try:
        info = run(a)
    except (WorkflowGraphError, FileExistsError, FileNotFoundError) as exc:
        ap.exit(2, f"study_workflow_graph: {exc}\n")
    p = info["panel"]
    sys.stdout.write(f"[study_workflow_graph] {a.out}.png" + (f"; panel scale {p['scale']}, smallest panel text {p['printed_min_text_pt']} pt" if p else "") + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
