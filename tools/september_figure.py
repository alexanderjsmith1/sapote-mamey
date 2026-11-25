"""Portable entry point for the September counts, pairwise 16S and class panels.

--kind chooses the promoted producing script. --data-dir contains the original
named input TSVs; no Excel table is guessed. Nonstreptomyces counts accept
'genus_16s.tsv' with the recorded 'Genus (16S)' column. Heatmap needs both matrix
and totals. Rendering always uses bundle publication/minimum-text helpers.
"""
import argparse
import os
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools._figure_route_common import ROOT, bind, execute, output_dir, receipt


FILES = {
    "nonstrep_counts": ["genus_16s.tsv"],
    "pairwise_16s": ["pairwise_16S_identity_overlap.tsv"],
    "class_counts": ["fig_016d_class_summary.tsv"],
    "class_heatmap": ["cross_001b_matrix.tsv", "cross_001b_genome_totals.tsv"],
}
STEMS = {
    "nonstrep_counts": [
        "1C_candidate_A_Streptomyces_in_note_v2",
        "1C_candidate_B_Streptomyces_broken_bar_v2",
    ],
    "pairwise_16s": ["pairwise_16s"],
    "class_counts": ["class_counts"],
    "class_heatmap": [
        "CROSS_001b_class_heatmap_bee_wasp_genomes_PRINT",
        "CROSS_001b_class_heatmap_bee_wasp_genomes_PRINT_LANDSCAPE",
    ],
}


def main(argv=None):
    from mamey.figure_stamp import stamp_file

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kind", choices=FILES, required=True)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    tool = "september_" + args.kind
    tools = ROOT / "tools"
    script = tools / f"render_{args.kind}.R"
    rscript = shutil.which("Rscript")
    python = shutil.which("python3")
    if not rscript or not python:
        raise RuntimeError("Rscript and python3 are required")

    stamp_script = os.environ.get("SAPOTE_STAMP_SCRIPT") or "tools/stamp_figure.py"
    inputs = [args.data_dir / name for name in FILES[args.kind]]
    inputs += [
        Path(__file__), tools / "_figure_route_common.py", script,
        tools / "sapote_pub_layout.R",
        tools / "sapote_min_text.R", tools / "sapote_stamp_required.R",
        tools / "sapote_figure_theme.R", ROOT / stamp_script,
        ROOT / "mamey/figure_stamp.py", Path(rscript), Path(python),
    ]
    if args.kind == "nonstrep_counts":
        inputs.append(ROOT / "mamey/data/genus_palette.json")
    bind(inputs)
    out = output_dir(args.out)
    execute([rscript, str(script), str(args.data_dir.resolve()), str(tools), str(out.resolve())],
            out / "render.log")

    figures = [f"{stem}.{ext}" for stem in STEMS[args.kind] for ext in ("png", "pdf")]
    layout_checks = [
        f"{stem}{suffix}" for stem in STEMS[args.kind]
        for suffix in ("_text_check.svg", "_min_text.json")
    ]
    missing = [name for name in figures + layout_checks if not (out / name).is_file()]
    if missing:
        raise ValueError(f"{tool}: missing outputs: {', '.join(missing)}")
    for name in figures:
        stamp_file(out / name, tool)
    receipt(out, tool, inputs, {"artifact_roles": {
        "figures": figures, "layout_checks": layout_checks, "logs": ["render.log"],
    }}, figures=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
