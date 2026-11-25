#!/usr/bin/env python3
"""plot_examples.py — reference figures built ONLY from the figure_ready/ tidy CSVs.
Proves the export is plot-ready and gives downstream users a starting recipe.
Usage: python tools/plot_examples.py <figure_ready_dir> [--out-dir DIR]
The three PNGs go to --out-dir (default: the figure_ready folder). An existing PNG is refused, never
replaced (exit 2); use a fresh --out-dir to redraw.
Deps: matplotlib (stdlib csv). No seaborn/pandas required.
"""


def _heatmap_grid(rows, strains, classes):
    """Return observed class counts; mask every absent combination as unreported."""
    import numpy as np
    observed = {}
    for row in rows:
        key = (row["product_class"], row["strain"])
        if key in observed:
            raise ValueError(f"duplicate class/strain row: {key}")
        count = int(row["n_bgcs"])
        if count < 0:
            raise ValueError(f"negative n_bgcs for class/strain: {key}")
        observed[key] = count
    grid = [[observed.get((c, s), 0) for s in strains] for c in classes]
    mask = [[(c, s) not in observed for s in strains] for c in classes]
    return np.ma.masked_array(grid, mask=mask)


def _load_plot_data(directory):
    import csv
    import math
    from pathlib import Path

    def load(name, fields):
        with (Path(directory) / name).open(newline="", encoding="utf-8") as stream:
            reader = csv.DictReader(stream, strict=True)
            headers = reader.fieldnames or []
            if len(set(headers)) != len(headers) or not set(fields) <= set(headers):
                raise ValueError(f"{name}: missing or duplicate required columns")
            rows = list(reader)
        if not rows:
            raise ValueError(f"{name}: table has no data rows")
        if any(None in row or None in row.values() for row in rows):
            raise ValueError(f"{name}: malformed row")
        return rows

    def numeric_field(row, field, *, positive=False):
        raw = row[field].strip()
        if not raw:
            return None
        number = float(raw)
        if not math.isfinite(number) or number < 0 or (positive and number == 0):
            raise ValueError(f"invalid {field} for strain {row['strain']!r}")
        return number

    summary = load('strain_summary.csv', ('strain', 'assembly_tier', 'n50', 'fragmentation_loss'))
    prevalence = load('class_prevalence.csv', ('product_class', 'n_strains', 'band'))
    counts = load('class_by_strain.csv', ('strain', 'product_class', 'n_bgcs'))
    strains = [row['strain'] for row in summary]
    strain_set = set(strains)
    if len(strain_set) != len(strains) or any(not name.strip() for name in strains):
        raise ValueError("strain_summary.csv: blank or repeated strain")

    points = {}
    for row in summary:
        n50 = numeric_field(row, 'n50', positive=True)
        loss = numeric_field(row, 'fragmentation_loss')
        if n50 is not None and loss is not None:
            points.setdefault(row['assembly_tier'], []).append((n50, loss))

    class_set = set()
    for row in prevalence:
        label = row['product_class']
        if not label.strip() or label in class_set:
            raise ValueError(f"class_prevalence.csv: blank or repeated class {label!r}")
        if not 0 <= int(row['n_strains']) <= len(strains):
            raise ValueError(f"class_prevalence.csv: n_strains outside registry size for {label!r}")
        class_set.add(label)
    prevalence.sort(key=lambda row: -int(row['n_strains']))
    for row in counts:
        if row['strain'] not in strain_set or row['product_class'] not in class_set:
            raise ValueError("class_by_strain.csv: row has an unregistered strain or product class")
    classes = [row['product_class'] for row in prevalence[:20]]
    grid = _heatmap_grid(counts, strains, classes)
    no_rows = len(strain_set - {row['strain'] for row in counts})
    return strains, points, prevalence, classes, grid, no_rows


def main(argv=None):
    import os as _os, sys as _sys  # v9.7.407: resolve the tools-local emitter from any cwd
    _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
    from _console import emit  # noqa: E402
    import sys, os, csv
    # -h/--help only; the positional use is unchanged, and extra words are ignored as before.
    import argparse
    ap = argparse.ArgumentParser(prog='plot_examples.py', description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('figure_ready_dir', nargs='?', default='figure_ready',
                    help='folder written by tools/export_figure_ready.py (default: figure_ready)')
    ap.add_argument('--out-dir', default=None,
                    help='folder for the three PNGs (default: the figure_ready folder); existing PNGs are refused')
    ns = ap.parse_known_args(sys.argv[1:] if argv is None else argv)[0]
    d = ns.figure_ready_dir
    out_dir = ns.out_dir or d
    names = ('fig1_fragmentation_gradient.png', 'fig2_class_prevalence.png', 'fig3_class_by_strain_heatmap.png')
    targets = [os.path.join(out_dir, n) for n in names]
    existing = [t for t in targets if os.path.lexists(t)]
    if existing:
        sys.stderr.write('OUTPUT_REFUSED: will not replace existing figure(s): ' + ', '.join(existing)
                         + '; use a fresh --out-dir\n')
        return 2
    try:
        sids, points, prevalence, classes, grid, no_rows = _load_plot_data(d)
    except (OSError, ValueError, csv.Error) as exc:
        sys.stderr.write(f"PLOT_INPUT_HOLD: {exc}\n")
        return 2

    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    os.makedirs(out_dir, exist_ok=True)

    # ---- Fig 1: fragmentation-loss gradient (the Application Note figure) ----
    col={'GOOD':'#2a7','MODERATE':'#e0a030','MOD':'#e0a030','POOR':'#c44'}
    order={'GOOD':0,'MODERATE':1,'MOD':1,'POOR':2}
    grades = sorted(points, key=lambda grade: order.get(grade, 9))
    fig,ax=plt.subplots(figsize=(7,4.4))
    for grade in grades:
        pts = points[grade]
        if pts:
            xs,ys=zip(*pts); ax.scatter(xs,ys,s=60,c=col.get(grade,'#888'),label=grade,edgecolor='k',linewidth=.5,zorder=3)
    ax.set_xscale('log'); ax.set_xlabel('Assembly N50 (bp, log scale)'); ax.set_ylabel('BGC count lost to correction\n(raw − corrected)')
    n_plotted = sum(len(group) for group in points.values())
    ax.set_title('Fragmentation-loss gradient (n=%d of %d isolates)'%(n_plotted,len(sids))); ax.grid(True,alpha=.3,zorder=0)
    if points: ax.legend(title='Assembly')
    fig.tight_layout(); fig.savefig(targets[0],dpi=300); plt.close(fig)

    # ---- Fig 2: class prevalence (top 16), banded ----
    cp = prevalence[:16]
    bandcol={'CORE':'#244','COMMON':'#48a','ACCESSORY':'#9bd','UNIQUE':'#ddd'}
    fig,ax=plt.subplots(figsize=(7,5))
    names=[r['product_class'] for r in cp][::-1]; vals=[int(r['n_strains']) for r in cp][::-1]
    cols=[bandcol.get(r['band'],'#bbb') for r in cp][::-1]
    ax.barh(names,vals,color=cols,edgecolor='k',linewidth=.4)
    ax.set_xlabel('Isolates carrying class (of %d)'%len(sids)); ax.set_title('Product-class prevalence across the cohort')
    import matplotlib.patches as mp
    ax.legend(handles=[mp.Patch(color=c,label=b) for b,c in bandcol.items()],fontsize=8,title='band')
    fig.tight_layout(); fig.savefig(targets[1],dpi=300); plt.close(fig)

    # ---- Fig 3: class x strain heatmap (n_bgcs) ----
    # Sparse rows do not establish that absent strain/class combinations were assessed.
    n_unrecorded = int(grid.mask.sum())
    cmap=matplotlib.colormaps['viridis'].copy(); cmap.set_bad('#d9d9d9')
    fig,ax=plt.subplots(figsize=(9,6))
    im=ax.imshow(grid,aspect='auto',cmap=cmap)
    ax.set_xticks(range(len(sids))); ax.set_xticklabels(sids,rotation=90,fontsize=7)
    ax.set_yticks(range(len(classes))); ax.set_yticklabels(classes,fontsize=8)
    ax.set_title('BGCs per product class x isolate (top 20 classes)'
                 + ('; grey = %d unreported strain/class cell(s)' % n_unrecorded if n_unrecorded else ''))
    fig.colorbar(im,ax=ax,label='n_BGCs',shrink=.7)
    fig.tight_layout(); fig.savefig(targets[2],dpi=300); plt.close(fig)
    emit('wrote fig1_fragmentation_gradient.png, fig2_class_prevalence.png, fig3_class_by_strain_heatmap.png ->', out_dir
         + (f'\n  heatmap: {n_unrecorded} strain/class cell(s) unreported; shown grey, not as zero' if n_unrecorded else '')
         + (f'\n  {no_rows} isolate(s) have no class_by_strain rows' if no_rows else ''))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
