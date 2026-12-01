#!/usr/bin/env python3
"""BLASTp coverage of every BGC, gene by gene, counted against the antiSMASH region, not against what was searched.

The store views (bgc_coverage, gene_coverage) count only genes that have query rows, so a BGC that was never searched or
was half searched looks complete there. This tool starts from the antiSMASH ZIP instead:

  denominator  every CDS of every region GenBank file, BGC alias, record and region as mamey.parsers.parse_bgcs_from_zip
               reads them (the alias of the Mamey package). A CDS with gene_kind "biosynthetic" is a core gene.
  numerator    hits rows of a BLASTp store (read-only), per channel. Each (strain, gene, source_file) of the store binds to
               a region gene with mamey.protein_binding.bind_one: by protein SHA-256 when a query index
               (tools/blastp_query_index.py output) gives one, else by the same locus tag and length within 1 aa. The
               length is the store's aa_length, or the index's query_aa_length when the store has none.
               Store genes that bind to no region gene are counted per strain as unbound, never guessed. A store row
               with neither a protein SHA nor a length whose locus tag names a region gene is counted apart, as
               tag_only: locus tags are numbered per antiSMASH run, so the tag alone does not prove the protein.
  lane state   optional --lanes <folder>: runner lanes (<lane>/_ledger.csv) and their query folders (_QUERIES*/<strain>/).
               A gene is "waiting" when a ledger row that names it is submitted, "fetched" when one is fetched, and
               "queued" when a query file names it with no ledger row. Query files and ledger rows name genes by their
               FASTA headers (mamey.protein_binding.header_key); a lane tag is matched to the region by locus tag only.

Channels: ncbi_clustered_nr, ncbi_nr, local_swissprot, ebi_uniprot. A gene is covered in a channel when the store holds at
least one hit row for it there. A completed search with no hit has no hit row: it shows as "fetched" with no channel, which
is a measurement state, not a finding.

Outputs in --out (refused if it exists):
  BLASTP_BGC_COVERAGE.tsv   one row per BGC: strain, record, region, BGC alias, products, gene and core counts, per-channel
                            counts, core genes with ClusteredNR, lane counts, genes with no result and no queue.
  BLASTP_BGC_GENES.tsv      one row per region gene: identity, locus tag, kind, length, protein SHA-256, channels,
                            binding, lane state.
  BLASTP_BGC_STRAINS.tsv    one row per strain: totals and the store genes that bound to no region gene.
  RECEIPT.json              inputs with SHA-256, counts and the command.

Usage:
  python3 tools/blastp_bgc_coverage.py --zip <strain>.zip [--zip ...] --store <snapshot.sqlite> \
      [--query-index QUERY_INDEX.tsv] [--lanes <folder of runner lanes>] --out <new folder>
  --strain-from-name strips a suffix such as _loose from the ZIP name to give the strain (default: ZIP stem).
"""
from __future__ import annotations

import argparse
import csv
import glob
import hashlib
import json
import os
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

CHANNELS = ("ncbi_clustered_nr", "ncbi_nr", "local_swissprot", "ebi_uniprot")
SHORT = {"ncbi_clustered_nr": "clnr", "ncbi_nr": "nr", "local_swissprot": "swissprot", "ebi_uniprot": "ebi"}


def _bundle_imports():
    root = Path(__file__).resolve().parent.parent
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from mamey import parsers, protein_binding
    from mamey.csv_safety import SafeWriter
    return parsers, protein_binding, SafeWriter


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def region_genes(parsers, protein_binding, zip_path):
    """[(bgc record, [(locus tag, kind, aa length, protein sha, sequence)])] in the parser's BGC order."""
    bgcs = parsers.parse_bgcs_from_zip(zip_path, json_mode="off")
    recs = {}
    for name, rec in parsers.read_genbank_records(zip_path, region_only=True):
        recs.setdefault(name, []).append(rec)
    out = []
    for b in bgcs:
        genes = []
        for rec in recs.get(b.source_gbk, []):
            for f in rec.features:
                if f.type != "CDS":
                    continue
                q = f.qualifiers
                tag = (q.get("locus_tag") or q.get("gene") or q.get("protein_id") or [""])[0]
                seq = re.sub(r"\s+", "", (q.get("translation") or [""])[0]).rstrip("*")
                kind = "core" if (q.get("gene_kind") or [""])[0] == "biosynthetic" else "other"
                if tag:
                    genes.append((tag, kind, len(seq), protein_binding.protein_sha256(seq), seq))
        out.append((b, genes))
    return out


def store_rows(db, strain):
    """{(gene, source_file, aa_length): set(channels)} for one strain; read-only."""
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        rows = con.execute("SELECT gene, source_file, MAX(aa_length), channel FROM hits WHERE strain = ? "
                           "GROUP BY gene, source_file, channel", (strain,)).fetchall()
    finally:
        con.close()
    out = defaultdict(set)
    for gene, src, aa, ch in rows:
        out[(gene or "", src or "", aa)].add(ch)
    return out


def query_index(path):
    """{(strain, gene, source_file): (protein sha, query length)}: the index gives a SHA when it found the query protein,
    and a length when only the BLAST XML or the result file recorded it."""
    idx = {}
    if not path:
        return idx
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            sha = (r.get("protein_sha256") or "").lower()
            aa = (r.get("query_aa_length") or "").strip()
            if sha or aa:
                idx[(r["strain"], r["gene"], r["source_file"])] = (sha, aa or None)
    return idx


def lane_states(protein_binding, lanes_root):
    """{strain: {locus tag: state}} with fetched > waiting > queued."""
    rank = {"queued": 1, "waiting": 2, "fetched": 3}
    state = defaultdict(dict)
    sent = set()

    def put(strain, tag, st):
        if rank[st] > rank.get(state[strain].get(tag), 0):
            state[strain][tag] = st

    if not lanes_root:
        return state
    for led in sorted(glob.glob(os.path.join(lanes_root, "*", "_ledger.csv"))):
        with open(led, newline="") as fh:
            for r in csv.DictReader(fh):
                st = {"fetched": "fetched", "submitted": "waiting"}.get(r.get("status", ""))
                heads = (r.get("query_roster") or "").split('"')[1::2]
                for h in heads:
                    s, tag = protein_binding.header_key(h, r.get("strain", ""))
                    sent.add((s, tag))
                    if st:
                        put(s, tag, st)
    for faa in sorted(glob.glob(os.path.join(lanes_root, "_QUERIES*", "*", "**", "*.faa"), recursive=True)):
        try:
            with open(faa) as fh:
                heads = [line[1:].strip() for line in fh if line.startswith(">")]
        except OSError:
            continue
        for h in heads:
            s, tag = protein_binding.header_key(h)
            if s and (s, tag) not in sent:
                put(s, tag, "queued")
    return state


STATES = (  # (column, legend label, house workflow style or palette key)
    ("genes_clnr", "ClusteredNR hit, protein bound", "OBSERVED"),
    ("genes_clnr_tag_only", "ClusteredNR hit, locus tag only", "UNBOUND"),
    ("no_clnr_fetched", "Searched, no ClusteredNR hit", "NO_SIGNIFICANT_EXACT_BOUND_HIT"),
    ("no_clnr_waiting", "Waiting at NCBI", "NOT_RETURNED"),
    ("no_clnr_queued", "Queued, not sent", "NOT_RUN"),
    ("no_clnr_unstaged", "Not staged", "UNSTAGED"),
)


def plot_strain(rows, strain, folder, store_sha, omitted):
    """One horizontal bar per BGC (pure-saccharide regions left out by figure policy), split by ClusteredNR state."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch
    from mamey.figure_stamp import savefig_metadata
    from mamey.figure_theme import PALETTE, WORKFLOW_STYLES
    style = dict(WORKFLOW_STYLES)
    style["UNSTAGED"] = {"color": PALETTE["white"], "hatch": "", "marker": ""}
    if not rows:
        return None
    for r in rows:
        parts = sum(int(r[col]) for col, _l, _k in STATES)
        if parts != int(r["genes"]):
            raise ValueError(f"BAR_STATES_DO_NOT_SUM: {strain} {r['bgc_alias']} states {parts} != genes {r['genes']}")
    n = len(rows)
    height = 1.25 + 0.3 * n
    fig = plt.figure(figsize=(7.2, height))
    ax = fig.add_axes([0.36, 1.0 / height, 0.63, (height - 1.45) / height])
    y = list(range(n))[::-1]
    for i, r in enumerate(rows):
        left = 0
        for col, _lab, key in STATES:
            v = int(r[col])
            if v:
                st = style[key]
                ax.barh(y[i], v, left=left, height=0.72, color=st["color"], hatch=st["hatch"],
                        edgecolor=PALETTE["ink"], linewidth=0.3)
                left += v
        ax.text(left + 0.6, y[i], f"{r['genes_clnr']}/{r['genes']}  core {r['core_clnr']}/{r['core_genes']}",
                va="center", ha="left", fontsize=8, color="#333")
    ax.set_yticks(y)
    ax.set_yticklabels([f"{r['bgc_alias']}  {r['region']}\n{r['record']}" for r in rows], fontsize=8, linespacing=1.1)
    ax.set_xlabel("Region genes", fontsize=8, labelpad=2)
    ax.tick_params(axis="x", labelsize=8)
    ax.set_xlim(0, max(int(r["genes"]) for r in rows) / 0.68)
    ax.set_ylim(-0.7, n - 0.3)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    ax.set_title(f"{strain}: ClusteredNR BLASTp coverage by BGC", fontsize=10, loc="left")
    handles = [Patch(facecolor=style[k]["color"], hatch=style[k]["hatch"], edgecolor=PALETTE["ink"], linewidth=0.3,
                     label=lab) for _c, lab, k in STATES]
    fig.legend(handles=handles, fontsize=8, frameon=False, ncol=3, loc="lower center", bbox_to_anchor=(0.5, 0.0))
    folder.mkdir(parents=True)
    stem = folder / f"BLASTP_BGC_COVERAGE_{strain}"
    outs = []
    for ext in (".svg", ".pdf"):
        p = Path(str(stem) + ext)
        fig.savefig(p, metadata=savefig_metadata(p, "blastp_bgc_coverage.py"))
        outs.append(p)
    p = Path(str(stem) + "_plot_only.png")
    fig.savefig(p, dpi=300, metadata=savefig_metadata(p, "blastp_bgc_coverage.py"))
    outs.append(p)
    plt.close(fig)
    tot = {k: sum(int(r[k]) for r in rows) for k in ("genes", "core_genes", "genes_clnr", "core_clnr",
                                                     "genes_clnr_tag_only")}
    cap = (f"# {strain}: ClusteredNR BLASTp coverage by BGC\n\n"
           f"One bar per antiSMASH region of {strain} (BGC alias, full record name, region), length = the region's genes "
           f"(CDS). Segments give each gene's ClusteredNR state: a hit bound to the searched protein (protein SHA-256, or "
           f"the same locus tag and length within 1 aa), a hit tied by locus tag alone, a search that returned no hit, a "
           f"search waiting at NCBI, a query file not yet sent, or no query staged. The label after each bar gives genes "
           f"with a protein-bound ClusteredNR hit over all genes, then the same for core (biosynthetic) genes.\n\n"
           f"Shown: {n} BGCs, {tot['genes']} genes ({tot['core_genes']} core); {tot['genes_clnr']} genes "
           f"({tot['core_clnr']} core) with a protein-bound ClusteredNR hit and {tot['genes_clnr_tag_only']} more tied by "
           f"locus tag alone. Left out by figure policy: {omitted} pure-saccharide regions, which stay in "
           f"BLASTP_BGC_COVERAGE.tsv.\n\n"
           f"A search with no hit is a measurement state, not evidence that a gene is novel. A locus-tag-only hit may "
           f"belong to a different protein, because locus tags are numbered per antiSMASH run. Lane states are read from "
           f"the runner ledgers at the time of drawing.\n\n"
           f"Methods: tools/blastp_bgc_coverage.py; BLASTp store SHA-256 {store_sha}; BGCs and genes from the strain's "
           f"antiSMASH ZIP read by mamey.parsers.parse_bgcs_from_zip; binding by mamey.protein_binding.bind_one.\n")
    (folder / f"BLASTP_BGC_COVERAGE_{strain}_CAPTION.md").write_text(cap)
    return outs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--zip", action="append", required=True, help="antiSMASH result ZIP of one strain (repeat)")
    ap.add_argument("--store", required=True, help="BLASTp store or snapshot (opened read-only)")
    ap.add_argument("--query-index", default="", help="tools/blastp_query_index.py output (protein SHA per result row)")
    ap.add_argument("--lanes", default="", help="folder holding runner lanes and their _QUERIES* folders")
    ap.add_argument("--strip-suffix", default="_loose", help="suffix removed from the ZIP stem to give the strain")
    ap.add_argument("--out", required=True, help="new output folder")
    ap.add_argument("--plot", action="store_true", help="also draw one figure per strain in <out>/figures/<strain>/")
    a = ap.parse_args(argv)
    csv.field_size_limit(1 << 30)
    parsers, protein_binding, SafeWriter = _bundle_imports()
    out = Path(a.out)
    if out.exists():
        sys.stderr.write(f"REFUSED: --out exists: {out}\n")
        return 2
    for z in a.zip:
        if not Path(z).is_file():
            sys.stderr.write(f"REFUSED: no ZIP {z}\n")
            return 2
    if not Path(a.store).is_file():
        sys.stderr.write(f"REFUSED: no store {a.store}\n")
        return 2
    idx = query_index(a.query_index)
    lanes = lane_states(protein_binding, a.lanes)
    bgc_rows, gene_rows, strain_rows = [], [], []
    for z in sorted(a.zip):
        stem = Path(z).stem
        strain = stem[: -len(a.strip_suffix)] if a.strip_suffix and stem.endswith(a.strip_suffix) else stem
        regions = region_genes(parsers, protein_binding, z)
        seq_by_tag = {}
        for _b, genes in regions:
            for tag, _k, _n, _s, seq in genes:
                seq_by_tag.setdefault(tag, seq)
        by_sha, length = protein_binding.genome_index(seq_by_tag)
        chans = defaultdict(set)
        tag_only = defaultdict(set)
        how_bound = defaultdict(set)
        how = Counter()
        for (gene, src, aa), chs in store_rows(a.store, strain).items():
            tag = protein_binding.tag_of(gene)
            sha, idx_aa = idx.get((strain, gene, src), ("", None))
            tags, h = protein_binding.bind_one(tag, sha, aa if aa is not None else idx_aa, by_sha, length)
            how[h] += 1
            if not tags and h == "unbound_no_sha_no_length" and tag in length:
                tag_only[tag] |= chs
            for t in tags:
                chans[t] |= chs
                how_bound[t].add(h)
        lane = lanes.get(strain, {})
        for b, genes in regions:
            c = Counter()
            for tag, kind, n, sha, _seq in genes:
                ch = chans.get(tag, set())
                st = lane.get(tag, "")
                c["genes"] += 1
                c["core"] += kind == "core"
                for k in CHANNELS:
                    c[SHORT[k]] += k in ch
                c["any"] += bool(ch & set(CHANNELS))
                c["core_clnr"] += kind == "core" and "ncbi_clustered_nr" in ch
                tag_hit = "ncbi_clustered_nr" not in ch and "ncbi_clustered_nr" in tag_only.get(tag, set())
                c["clnr_tag_only"] += tag_hit
                if "ncbi_clustered_nr" not in ch and not tag_hit:  # each gene in exactly one ClusteredNR state
                    c["no_clnr_" + (st or "unstaged")] += 1
                gene_rows.append([strain, b.contig, b.antismash_region, b.bgc_id, tag, kind, n, sha]
                                 + [int(k in ch) for k in CHANNELS]
                                 + [int(tag_hit),
                                    "+".join(sorted(how_bound.get(tag, ()))), st])
            bgc_rows.append([strain, b.contig, b.antismash_region, b.bgc_id, ";".join(b.products), c["genes"], c["core"],
                             c["clnr"], c["core_clnr"], c["clnr_tag_only"], c["nr"], c["swissprot"], c["ebi"], c["any"],
                             c["no_clnr_fetched"], c["no_clnr_waiting"], c["no_clnr_queued"], c["no_clnr_unstaged"]])
        tot = Counter()
        for r in bgc_rows:
            if r[0] == strain:
                tot.update(dict(zip(("genes", "core", "clnr", "core_clnr", "tag"), (r[5], r[6], r[7], r[8], r[9]))))
        strain_rows.append([strain, len(regions), tot["genes"], tot["core"], tot["clnr"], tot["core_clnr"], tot["tag"],
                            sum(n for k, n in how.items() if not k.startswith("unbound")),
                            protein_binding.unbound(how),
                            ";".join(f"{k}={n}" for k, n in sorted(how.items()))])
    out.mkdir(parents=True)

    def write(name, head, rows):
        with open(out / name, "w", newline="") as fh:
            w = SafeWriter(fh, delimiter="\t", lineterminator="\n")
            w.writerow(head)
            for r in rows:
                w.writerow(r)

    write("BLASTP_BGC_COVERAGE.tsv",
          ["strain", "record", "region", "bgc_alias", "products", "genes", "core_genes", "genes_clnr", "core_clnr",
           "genes_clnr_tag_only", "genes_nr", "genes_swissprot", "genes_ebi", "genes_any_channel", "no_clnr_fetched", "no_clnr_waiting",
           "no_clnr_queued", "no_clnr_unstaged"], bgc_rows)
    write("BLASTP_BGC_GENES.tsv",
          ["strain", "record", "region", "bgc_alias", "locus_tag", "kind", "aa_length", "protein_sha256"]
          + [SHORT[k] for k in CHANNELS] + ["clnr_tag_only", "binding", "lane_state"], gene_rows)
    write("BLASTP_BGC_STRAINS.tsv",
          ["strain", "bgcs", "genes", "core_genes", "genes_clnr", "core_clnr", "genes_clnr_tag_only", "store_rows_bound",
           "store_rows_unbound", "binding_counts"], strain_rows)
    figures = []
    if a.plot:
        from mamey.figure_policy import is_pure_saccharide
        head = ["strain", "record", "region", "bgc_alias", "products", "genes", "core_genes", "genes_clnr", "core_clnr",
                "genes_clnr_tag_only", "genes_nr", "genes_swissprot", "genes_ebi", "genes_any_channel",
                "no_clnr_fetched", "no_clnr_waiting", "no_clnr_queued", "no_clnr_unstaged"]
        store_sha = sha256_file(a.store)
        for st in [r[0] for r in strain_rows]:
            rows = [dict(zip(head, r)) for r in bgc_rows if r[0] == st]
            keep = [r for r in rows if not is_pure_saccharide(r["products"].split(";"))]
            outs = plot_strain(keep, st, out / "figures" / st, store_sha, len(rows) - len(keep))
            figures += [str(p) for p in (outs or [])]
    receipt = {"command": " ".join(["blastp_bgc_coverage.py"] + list(argv if argv is not None else sys.argv[1:])),
               "store": {"path": os.path.abspath(a.store), "sha256": sha256_file(a.store)},
               "query_index": ({"path": os.path.abspath(a.query_index), "sha256": sha256_file(a.query_index)}
                               if a.query_index else None),
               "lanes": os.path.abspath(a.lanes) if a.lanes else None,
               "zips": [{"path": os.path.abspath(z), "sha256": sha256_file(z)} for z in sorted(a.zip)],
               "bgcs": len(bgc_rows), "genes": len(gene_rows),
               "figures": [{"path": p, "sha256": sha256_file(p)} for p in figures]}
    (out / "RECEIPT.json").write_text(json.dumps(receipt, indent=1, sort_keys=True) + "\n")
    sys.stdout.write(f"[blastp-bgc-coverage] {len(strain_rows)} strain(s), {len(bgc_rows)} BGCs, {len(gene_rows)} "
                     f"region genes -> {out}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
