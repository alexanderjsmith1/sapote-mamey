#!/usr/bin/env python3
"""build_panel_figure.py — compose a labelled multi-panel figure from existing single-panel PNGs.

Two layouts.

Grid (default): arranges N existing figure PNGs into a grid with panel letters (A, B, C, ...). Because each input figure
is itself reproducible (ships its own *_data.csv + replot), the composite inherits reproducibility — edit a panel's CSV,
replot it, then recompose. The panel set is given as an editable manifest, so adding/removing/reordering panels is a
one-line change. Saved at --dpi (default 300; v9.7.466, was a fixed 150) with Arial panel letters (house font).

Stack (--stack, v9.7.466): for print figures. Panels are placed top to bottom at their own pixels, each scaled only DOWN
to --print-width-in (a panel narrower than that is refused, since enlarging it would enlarge its text past what it was
checked at), with an Arial-bold letter above it. Text at print size = each panel's checked size x its scale, recorded
per panel in <out>_compose.json. No matplotlib resampling, no fixed cells.

Both layouts stamp the output (mamey.figure_stamp) and write <out>_panels.txt.

Usage:
  python tools/build_panel_figure.py --in-dir figures --out figures/fig_cohort_landscape.png \
      --panels fig_genome_size_vs_bgc,fig_chitinase_load,fig_chemistry_landscape,\
fig_chitinase_normalization,fig_pangenome_rarefaction,fig_novelty_vs_fragmentation --cols 3 --title "Cohort landscape"
  python tools/build_panel_figure.py --in-dir panels --out fig6.png --panels fig6a,fig6b --stack --print-width-in 6.5 --dpi 600
"""
import os as _os, sys as _sys  # v9.7.407: resolve the tools-local emitter from any cwd
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
from _console import emit  # noqa: E402
import argparse, json, math, os, sys

TOOL = "build_panel_figure"
LETTER_FONTS = ["Arial", "Liberation Sans", "Helvetica", "DejaVu Sans"]   # house font first; fallbacks for other systems


def _stamp(path):
    try:
        from mamey.figure_stamp import stamp_file
        stamp_file(path, TOOL)
    except Exception as e:  # a missing stamp must not lose the figure; the provenance checker reports it
        sys.stderr.write(f"  stamp not written ({e})\n")


def _letter_font(px):
    from PIL import ImageFont
    from matplotlib import font_manager
    for fam in LETTER_FONTS:
        try:
            path = font_manager.findfont(font_manager.FontProperties(family=fam, weight="bold"), fallback_to_default=False)
            return ImageFont.truetype(path, px)
        except Exception:
            continue
    return ImageFont.load_default()


def stack(paths, letters, out, dpi, print_width_in, gap_pt=6.0):
    from PIL import Image, ImageDraw
    W = int(round(print_width_in * dpi)); px_pt = dpi / 72.0
    font = _letter_font(int(round(10 * px_pt))); strip = int(round(14 * px_pt)); gap = int(round(gap_pt * px_pt))
    ims, report = [], []
    for p, letter in zip(paths, letters):
        with Image.open(p) as source:
            src_dpi = float((source.info.get("dpi") or (dpi,))[0])
            rgba = source.convert("RGBA")
            background = Image.new("RGBA", rgba.size, "white")
            background.alpha_composite(rgba)
            im = background.convert("RGB")
        native_in = im.width / src_dpi; scale = print_width_in / native_in
        if scale > 1.0001:
            sys.stderr.write(f"  {p}: {native_in:.2f} in wide at {src_dpi:.0f} dpi, narrower than {print_width_in} in; "
                             "enlarging would enlarge its text, refused\n")
            sys.exit(2)
        ims.append((im.resize((W, int(round(im.height * W / im.width))), Image.LANCZOS), letter))
        report.append({"panel": p, "letter": letter, "native_width_in": round(native_in, 3), "text_scale": round(scale, 4)})
    H = sum(strip + im.height for im, _ in ims) + gap * (len(ims) - 1)
    canvas = Image.new("RGB", (W, H), "white"); d = ImageDraw.Draw(canvas); y = 0
    for im, letter in ims:
        if letter:
            d.text((0, y), letter, fill="black", font=font)
        canvas.paste(im, (0, y + strip)); y += strip + im.height + gap
    canvas.save(out, dpi=(dpi, dpi))
    with open(os.path.splitext(out)[0] + "_compose.json", "w") as f:
        json.dump({"out": out, "dpi": dpi, "print_width_in": print_width_in, "height_in": round(H / dpi, 3), "panels": report}, f, indent=1)
    return W, H, [r["text_scale"] for r in report]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--in-dir', default='figures'); ap.add_argument('--out', required=True)
    ap.add_argument('--panels', required=True, help='comma-separated figure basenames (no .png)')
    ap.add_argument('--cols', type=int, default=3); ap.add_argument('--title', default='')
    ap.add_argument('--dpi', type=int, default=300, help='output dpi (default 300)')
    ap.add_argument('--stack', action='store_true', help='print layout: panels top to bottom at native pixels (see docstring)')
    ap.add_argument('--print-width-in', type=float, default=6.5, help='with --stack: printed width of the figure')
    ap.add_argument('--letters', default='', help='comma-separated panel letters (default A, B, C, ...)')
    a = ap.parse_args()
    names = [p.strip() for p in a.panels.split(',') if p.strip()]
    paths = [os.path.join(a.in_dir, n + '.png') for n in names]
    missing = [p for p in paths if not os.path.exists(p)]
    if missing:
        # v9.7.151 (bunny-hop 60-file): fail loudly instead of silent
        # success. A composite figure can't be built without its inputs;
        # returning exit 0 on missing panels hid the error in upstream
        # batch pipelines.
        emit('  missing panels:', missing, file=sys.stderr)
        sys.exit(1)
    letters = [s.strip() for s in a.letters.split(',')] if a.letters else [chr(65 + i) for i in range(len(paths))]
    if len(letters) != len(paths):
        sys.stderr.write(f'  --letters gives {len(letters)} letters for {len(paths)} panels\n'); sys.exit(1)
    os.makedirs(os.path.dirname(a.out) or '.', exist_ok=True)
    if a.stack:
        W, H, scales = stack(paths, letters, a.out, a.dpi, a.print_width_in)
        _stamp(a.out)
        with open(os.path.splitext(a.out)[0] + '_panels.txt', 'w') as f:
            f.write('\n'.join(names) + '\n')
        sys.stderr.write(f"  {os.path.basename(a.out)}: {len(paths)} panels stacked, {W}x{H} px = {a.print_width_in} x {H / a.dpi:.2f} in; "
                         f"text scale {scales} + _compose.json, _panels.txt\n")
        return
    import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt, matplotlib.image as mpimg
    cols = a.cols; rows = math.ceil(len(paths) / cols)
    fig, axes = plt.subplots(rows, cols, figsize=(cols * 4.6, rows * 3.4))
    axes = axes.flatten() if hasattr(axes, 'flatten') else [axes]
    for i, ax in enumerate(axes):
        if i < len(paths):
            ax.imshow(mpimg.imread(paths[i])); ax.axis('off')
            ax.text(-0.02, 1.02, letters[i], transform=ax.transAxes, fontsize=16, fontweight='bold', va='top', ha='right', family=LETTER_FONTS)
        else: ax.axis('off')
    if a.title: fig.suptitle(a.title, fontsize=14, fontweight='bold', y=0.998, family=LETTER_FONTS)
    plt.tight_layout()
    plt.savefig(a.out, dpi=a.dpi, bbox_inches='tight'); plt.close()
    _stamp(a.out)
    # write an editable manifest beside the output (records the panel set + order)
    with open(os.path.splitext(a.out)[0] + '_panels.txt', 'w') as f:
        f.write('\n'.join(names) + '\n')
    emit(f"  {os.path.basename(a.out)}: {len(paths)} panels ({rows}x{cols}) at {a.dpi} dpi + _panels.txt manifest")


if __name__ == '__main__': main()
