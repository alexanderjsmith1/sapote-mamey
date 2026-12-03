"""gap_rescue_locus_map.py — the clinker-style figure for tools/gap_directed_rescue.py.

Two rows. Top: the reference cluster, gene names above, matched genes coloured. Bottom: the genome, starting with the core
region's contig, then the contig holding the other piece of any CLEAR split gene (a red gap marker between the two pieces),
then contigs carrying a clear match to a named cluster gene, each cut to the part that carries it. Ribbons join each
reference gene to its match, shaded by protein identity; matched genes share the reference gene's colour, and each is
labelled below with its match and identity.

Which contigs are drawn:
- always the core contig and the contigs holding the pieces of a CLEAR split gene;
- otherwise a contig only when it carries a reciprocal-best clear match to a named cluster gene: a primary contig at 50%
  identity or more, a secondary contig at 35-50%. Secondary contigs are drawn after the primary ones and marked as such;
  real clusters with low homology to MIBiG sit in this range.
  A MIBiG entry names its cluster genes (valA, asuD3 ...) and leaves flanking genes under accession numbers (integrases,
  transposases, unknowns), so accession-named genes do not pull a contig into the figure. When fewer than three reference
  genes carry names, every gene counts as a cluster gene.
- never a contig whose find the partner checks call PARALOG_FAMILY or HOUSEKEEPING_CONTEXT; a lone find that passes
  them is drawn with the label "single-gene find";
- at most five such contigs, primary before secondary, best-matching first. Every other find stays in gap_rescue.tsv,
  and the footnote says how many were not drawn.

Claim-safety: homology is similarity, not product identity. A gap marker is two pieces of one reference protein at facing
contig ends, not a joined sequence.
"""
from __future__ import annotations

import collections
import re
import statistics
from pathlib import Path


def savefig_metadata(path, tool):
    """Renderer stamp for savefig (see mamey/figure_stamp.py and tools/check_figure_provenance.py)."""
    try:
        from mamey.figure_stamp import savefig_metadata as _meta
    except ImportError:  # bare-script run from a foreign cwd
        import os, sys
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from mamey.figure_stamp import savefig_metadata as _meta
    return _meta(path, tool)

PRIMARY_MIN_ID, SECONDARY_MIN_ID = 50.0, 35.0
EXCLUDED_VERDICTS = {"PARALOG_FAMILY", "HOUSEKEEPING_CONTEXT"}
MAX_EXTRA = 5
NEAR_GAP_KB = 30.0     # matches farther apart than this along one contig are separate blocks
REACH_KB = 100.0       # a block farther than this from the contig's anchor block is left off the map and counted
CONTEXT_FLANK = 3      # genes either side of an off-region match shown on an opt-in context row
CONTEXT_ROWS_MAX = 3   # at most this many context rows on one map
SPLIT_GAP_KB, CUT_GAP_KB = 0.6, 1.8
SEG_BREAK_KB = 15.0    # a stretch longer than this with no drawn gene on it is cut out of a contig's window
BREAK_GAP_KB = 2.4     # drawing width of that cut; the omitted length is printed on it
SPLIT_LABEL_KB = 10.0  # a split gene gets one label when its two drawn pieces are this close; otherwise one label per piece
GREY, LINE = "#D5D9DF", "#6B7280"
# v4 (12 Oct): a strain gene with no match to the reference is filled by its BLASTp function class when a gene-name table
# is given. Pale fills, so they never read as one of the reference colours above.
CLASS_FILL = {"biosynthetic core": "#F7D9A8", "tailoring": "#D9EBC9", "regulator": "#CFE0F1", "transport": "#E6D8F0",
              "resistance": "#F4CCCC", "housekeeping": "#E2E4E8", "other": "#F1F2F4", "hypothetical": "#FFFFFF"}
CLASS_ORDER = ["biosynthetic core", "tailoring", "regulator", "transport", "resistance", "housekeeping", "other",
               "hypothetical"]
CLASS_UNCLEAR_LABEL = "Class unclear"


def class_label(c: str) -> str:
    """Ruling 693: a key entry starts with a capital. The class keys stay lower case as data; only the drawn label changes."""
    return c[:1].upper() + c[1:]


_PRODUCT_LEAD = re.compile(r"^([a-z]{4,})(?=$|[\s\-/,(])")


def product_case(name: str) -> str:
    """Ruling 693: a grey product name starts with a capital ("Hypothetical protein", "Acyl-CoA dehydrogenase").
    Only a lead of four or more lower-case letters that ends the word is raised, so gene symbols keep their case
    (lomo14, vanR, sxnO2, orf) and so do names that start with a digit or a capital."""
    return _PRODUCT_LEAD.sub(lambda m: m.group(1)[:1].upper() + m.group(1)[1:], name, count=1)
# identity shading of the reference-to-strain bands; a figure that prints one shared key reads these (card
# attine_452_gap_rescue_panel_figure), so the key and the maps cannot drift apart
IDENTITY_RAMP = ("#EEF1F5", "#1F4E79")
IDENTITY_RANGE = (30, 100)
# GECCO track (ruling 116, 20 Oct: "The paper does not include any GECCO data. can we integrate that now with the most
# recent locus maps"): a strip of boxes under the strain row, one per drawn strain gene that GECCO scored, filled by
# GECCO's per-gene probability on a grey ramp (white -> the footnote grey #4B5563), so it cannot be read as protein identity.
# A dark line under the strip spans the drawn genes inside a GECCO cluster. The panel figure reads these for its key.
GECCO_RAMP = ("#FFFFFF", "#4B5563")
GECCO_RANGE = (0.0, 1.0)
# Canvas height in inches for the full y range (7.3 data units). A taller canvas, same width, spreads the reference row,
# ribbons, genome row and gene labels apart vertically (owner, 21 Oct, maduropeptin: "the loci could be stretched
# vertically significantly"); text sizes and the 8 pt check are unchanged. gap_directed_rescue --map-height sets it.
MAP_HEIGHT_IN = 6.2
GECCO_BOX_H = 0.16          # strip height, data units (rows are H = 0.32 tall)
GECCO_MIN_OVERLAP = 0.5     # a GECCO gene scores a strain gene when it covers at least half of the strain gene


def draw_gecco_strip(ax, place, probabilities, clusters, y0, height=GECCO_BOX_H):
    """Existing GECCO strip grammar, shared by single- and multi-reference maps.

    place maps gene keys to displayed (start, end, strand). Clusters carry
    their already-bound gene keys. Coordinate transforms belong to callers.
    """
    from matplotlib.colors import LinearSegmentedColormap, Normalize
    from matplotlib.patches import Rectangle
    ramp = LinearSegmentedColormap.from_list("gecco", list(GECCO_RAMP))
    norm = Normalize(*GECCO_RANGE)
    result = {"boxes": 0, "cluster_spans": []}
    for key, (start, end, _) in place.items():
        if key in probabilities:
            ax.add_patch(Rectangle((start, y0), end - start, height,
                                   fc=ramp(norm(probabilities[key])), ec="#6B7280", lw=0.3, zorder=2))
            result["boxes"] += 1
    for cluster in clusters:
        inside = [place[key] for key in cluster["genes"] if key in place]
        if inside:
            ax.plot([min(v[0] for v in inside), max(v[1] for v in inside)],
                    [y0 - 0.05, y0 - 0.05], color="#111827", lw=1.2, solid_capstyle="butt", zorder=2)
            result["cluster_spans"].append({"cluster_id": cluster["cluster_id"], "type": cluster.get("type", ""),
                                           "average_p": round(cluster["average_p"], 3), "genes_drawn": len(inside)})
    return result


def _node(contig: str) -> str:
    """NODE_n_length_L of a SPAdes contig name: GECCO rewrites the coverage part (cov_90.063149 -> cov_90.63149), never the
    node number or the length, so this alias names one contig unless two contigs share it."""
    m = re.match(r"(NODE_\d+_length_\d+)_", str(contig))
    return m.group(1) if m else str(contig)


def _gecco_contig_map(gecco_names, genome_contigs):
    """{GECCO sequence_id: genome contig}. An exact name match first; otherwise the NODE_n_length_L alias, only when it
    names exactly one genome contig and exactly one GECCO sequence. Anything else is not joined (audit F01: a reused node
    number with a different length is a different contig)."""
    genome = set(genome_contigs)
    by_alias = {}
    for c in genome:
        by_alias.setdefault(_node(c), []).append(c)
    gecco_alias = {}
    for g in gecco_names:
        gecco_alias.setdefault(_node(g), []).append(g)
    out = {}
    for g in gecco_names:
        if g in genome:
            out[g] = g
        elif len(by_alias.get(_node(g), [])) == 1 and len(gecco_alias[_node(g)]) == 1 and _node(g) != str(g):
            out[g] = by_alias[_node(g)][0]
    return out


def load_gecco(genes_tsv, clusters_tsv, prots, strain=None):
    """GECCO 0.11 *.genes.tsv and *.clusters.tsv -> {"p": {pid: per-gene average_p}, "clusters": [...], "binding": {...}}.
    GECCO contigs are joined to the genome's contigs by full name, else by a unique NODE_n_length_L alias (_gecco_contig_map);
    a GECCO contig that joins none is counted in the receipt and scores nothing. Each strain gene takes the GECCO gene on its
    own contig that covers the largest share of it, when that share is at least GECCO_MIN_OVERLAP; other strain genes get no
    box. Nothing is recomputed."""
    import csv
    genes = list(csv.DictReader(open(genes_tsv), delimiter="\t"))
    clusters = list(csv.DictReader(open(clusters_tsv), delimiter="\t")) if clusters_tsv else []
    cmap = _gecco_contig_map({g["sequence_id"] for g in genes} | {c["sequence_id"] for c in clusters},
                             {q["contig"] for q in prots.values()})
    by_contig = {}
    for g in genes:
        if g["sequence_id"] in cmap:
            by_contig.setdefault(cmap[g["sequence_id"]], []).append(
                (min(int(g["start"]), int(g["end"])), max(int(g["start"]), int(g["end"])), float(g["average_p"])))
    p, unbound = {}, 0
    for pid, q in prots.items():
        lo, hi = min(q["start"], q["end"]), max(q["start"], q["end"])
        here = by_contig.get(q["contig"], [])
        best = max(((min(hi, e) - max(lo, s)) / max(1, hi - lo), pr) for s, e, pr in here) if here else (0.0, None)
        if best[0] >= GECCO_MIN_OVERLAP:
            p[pid] = best[1]
        else:
            unbound += 1
    cl = [{"node": re.sub(r"^(NODE_\d+)_.*", r"\1", cmap[c["sequence_id"]]), "contig": cmap[c["sequence_id"]],
           "cluster_id": c["cluster_id"],   # node: display label only; joins use contig
           "start": int(c["start"]), "end": int(c["end"]), "type": c.get("type", ""), "average_p": float(c["average_p"])}
          for c in clusters if c["sequence_id"] in cmap]
    unjoined = sorted(({g["sequence_id"] for g in genes} | {c["sequence_id"] for c in clusters}) - set(cmap))
    return {"p": p, "clusters": cl, "binding": {"strain": strain, "strain_genes_scored": len(p),
                                                 "strain_genes_unscored": unbound, "gecco_genes_read": len(genes),
                                                 "gecco_clusters_read": len(clusters), "gecco_clusters_joined": len(cl),
                                                 "gecco_contigs_not_joined": len(unjoined)}}


def load_reference_gecco(genes_tsv, clusters_tsv, ref):
    """GECCO 0.11 tables of the reference record itself (a MIBiG GenBank file run through GECCO) -> per-gene probability for
    the reference row, keyed by the reference gene's position k in `ref`. GECCO numbers the record's proteins rather than
    reusing locus tags, so each reference gene takes the GECCO gene that covers the largest share of it (coordinates in base
    pairs, 1-based inclusive in GECCO), when that share is at least GECCO_MIN_OVERLAP. The file must describe one record."""
    import csv
    genes = list(csv.DictReader(open(genes_tsv), delimiter="\t"))
    clusters = list(csv.DictReader(open(clusters_tsv), delimiter="\t")) if clusters_tsv else []
    records = {g["sequence_id"] for g in genes} | {c["sequence_id"] for c in clusters}
    if len(records) > 1:
        raise ValueError(f"REFERENCE_GECCO_RECORDS: {genes_tsv} holds {len(records)} records; one reference record expected")
    spans = [(min(int(g["start"]), int(g["end"])) - 1, max(int(g["start"]), int(g["end"])), float(g["average_p"])) for g in genes]
    p, unbound = {}, 0
    for k, g in enumerate(ref):
        lo, hi = round(g["s"] * 1000), round(g["e"] * 1000)
        best = max(((min(hi, e) - max(lo, s)) / max(1, hi - lo), pr) for s, e, pr in spans) if spans else (0.0, None)
        if best[0] >= GECCO_MIN_OVERLAP:
            p[k] = best[1]
        else:
            unbound += 1
    cl = [{"cluster_id": c["cluster_id"], "start": int(c["start"]) - 1, "end": int(c["end"]), "type": c.get("type", ""),
           "average_p": float(c["average_p"])} for c in clusters]
    return {"p": p, "clusters": cl, "binding": {"reference_genes_scored": len(p), "reference_genes_unscored": unbound,
                                                 "gecco_genes_read": len(genes), "gecco_clusters_read": len(clusters)}}


def key_classes(named_here) -> tuple[list[str], bool]:
    """The gene classes a map fills, in CLASS_ORDER, and whether any fill is marked class unclear: the same rule the map's
    own class legend uses, so a shared key built from these lists exactly what the maps show."""
    rows = [r or {} for r in (named_here or {}).values()]
    present = [c for c in CLASS_ORDER if any(r.get("function_class") == c for r in rows)]
    return present, any(r.get("function_class_ambiguous") == "yes" for r in rows)
DB_SHORT = {"nr": "nr", "ClusteredNR": "ClusteredNR", "Swiss-Prot": "Swiss-Prot", "MIBiG": "MIBiG"}  # label prefix per database
NAME_CHARS = 38  # a BLASTp name is cut to this many characters on the map; the gene table keeps it whole


class GeneNames(dict):
    """{locus tag: name row}, with .binding: how many rows bound by sequence, by length, or not at all (and why), and
    .unbound_tags: tags whose row did not bind and that no other row names."""
    binding: dict = {}
    unbound_tags: frozenset = frozenset()

    @property
    def names_unbound(self) -> int:
        return sum(n for k, n in self.binding.items() if k.startswith("unbound"))


def load_gene_names(paths, strain, prots=None, prefer_db=None, length_fallback=None):
    """-> {locus tag: row} for one strain from one or more name tables in the GENE_BLASTP_NAMES.tsv columns (strain,
    gene, top10_consensus_name, top10_mean_identity, consensus_share, function_class, function_class_ambiguous, db).
    The first table that names a gene wins, so pass NCBI names before local ones. Empty when no path.

    prots: the genome being drawn (gap_directed_rescue.load_genome). Given, each row binds to a gene by its protein, not
    its tag (mamey.protein_binding): by protein_sha256 when the table has it, else by tag only when aa_length agrees within
    1 aa. Locus tags are numbered per antiSMASH run, so a name computed on another run can belong to a different gene.
    Rows that do not bind are left out and counted in .binding.

    prefer_db: None (default, unchanged: file order) or databases in priority order, e.g. ("nr",). A gene named by more
    than one database then takes the row of the first listed database; ties keep file order.

    length_fallback: None (default, unchanged) or a column read as the row's length when aa_length is empty, e.g.
    "query_aa_length" (the length of the protein the search actually sent). The tag still binds only when that length
    agrees with the genome's protein within 1 aa; a row with a checksum binds by the checksum as before."""
    import csv
    try:
        from mamey.protein_binding import bind_name_rows
    except ImportError:   # run as a script from tools/: the bundle root is one level up
        import os, sys
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from mamey.protein_binding import bind_name_rows
    if not paths:
        return GeneNames()
    if isinstance(paths, (str, Path)):
        paths = [paths]
    rows = []
    for path in paths:
        with open(path, newline="") as fh:
            rows += [r for r in csv.DictReader(fh, delimiter="\t") if r.get("strain") == strain]
    if length_fallback:   # copies, so the caller's table rows are not changed
        rows = [dict(r, aa_length=r.get(length_fallback, "")) if not (r.get("aa_length") or "").strip() else r
                for r in rows]
    if prefer_db:   # stable: within one priority the file order stands
        rank = {d: i for i, d in enumerate(prefer_db)}
        rows.sort(key=lambda r: rank.get(r.get("db", ""), len(rank)))
    if prots is None:
        out = GeneNames()
        for r in rows:
            out.setdefault(r["gene"], r)
        return out
    bound, how, lost = bind_name_rows(rows, {p["tag"]: p.get("aa", "") for p in prots.values()})
    out = GeneNames(bound)
    out.binding, out.unbound_tags = dict(how), frozenset(lost)
    return out


def _blastp_label(row, other=None, name_chars=NAME_CHARS) -> str:
    """A grey label for a strain gene with no match to this map's reference. The percentage always says what it is
    measured against: `nr` = mean identity of the top 10 NCBI nr hits; `<name> ref` = identity to a gene of another
    reference cluster that a different map of the same region matched (other = (short name, identity))."""
    from html import unescape
    name = unescape((row.get("top10_consensus_name") or "").strip()) if row else ""
    name = name or "unnamed protein"   # a hit with no usable consensus name (12 Oct: was "no BLASTp name")
    if len(name) > name_chars:
        name = name[:name_chars - 1].rstrip() + "…"
    name = product_case(name)   # ruling 693, after the cut so a shortened word keeps its case
    if other:
        return f"{name} ({other[0]} ref {other[1]:.0f}%)"
    db = DB_SHORT.get((row or {}).get("db", ""), (row or {}).get("db", "") or "nr")
    if not ((row or {}).get("top10_mean_identity") or "").strip():   # a name with no identity (e.g. an antiSMASH
        return f"{name} ({db})"                                        # domain call): name and source, no percent
    try:
        return f"{name} ({db} {float(row.get('top10_mean_identity') or 0):.0f}%)"
    except (TypeError, ValueError, AttributeError):
        return name


def load_other_references(run_folder, core_identity):
    """-> {locus tag: (reference short name, identity)} from other gap-rescue runs of the same core region, found as
    sibling folders of run_folder (same `core` in gap_rescue_receipt.json, different reference). A tag matched by
    several references keeps its highest identity. Split-gene rows (two tags) are skipped."""
    import csv
    import json
    out = {}
    if not run_folder:
        return out
    run_folder = Path(run_folder)
    for sib in sorted(p for p in run_folder.parent.iterdir() if p.is_dir() and p != run_folder):
        try:
            rec = json.loads((sib / "gap_rescue_receipt.json").read_text())
        except (OSError, ValueError):
            continue
        if rec.get("core") != core_identity:
            continue
        nm = (rec.get("reference_name") or rec.get("reference", "")).split("/")[0].strip()
        nm = nm[:24]
        try:
            rows = list(csv.DictReader(open(sib / "gap_rescue.tsv"), delimiter="\t"))
        except OSError:
            continue
        from gap_rescue_shared_protein import apply_one_protein_one_reference_gene
        rows = apply_one_protein_one_reference_gene(rows)
        for r in rows:
            tag, st = r.get("best_locus") or "", r.get("status") or ""
            if not tag or st not in ("PRESENT_IN_CORE", "MISSING_FOUND_CLEAR"):
                continue
            try:
                ident = float(r.get("best_identity_pct") or 0)
            except ValueError:
                continue
            if tag not in out or ident > out[tag][1]:
                out[tag] = (nm, ident)
    return out
PAL = ["#56B4E9", "#D55E00", "#CC79A7", "#8FBC5A", "#009E73", "#F0E442", "#E69F00", "#0072B2", "#B07AA1", "#9C755F",
       "#76B7B2", "#EDC948", "#FF9DA7", "#59A14F", "#4E79A7", "#F28E2B", "#E15759", "#BAB0AC"]
ACCESSION = re.compile(r"^([A-Z]{1,6}_?\d{3,}(\.\d+)?|orf\d+[a-z]?)$")
ORF = re.compile(r"^orf\d+[a-z]?$", re.I)
MOBILE = re.compile(r"transposase|integrase|excisionase|excisonase|recombinase|resolvase|insertion element|insertion sequence", re.I)
BIOSYNTHETIC = {"biosynthetic", "biosynthetic-additional"}
H = 0.32
EDGE_BP = 1000          # a region within this many bp of a contig end touches that end
LINK = "#6D28D9"        # the RG-GMCI link marker: homology-guided linkage, not a joined sequence


def _true(v) -> bool:
    return v is True or str(v) == "True"


def reference_genes(gbk_path) -> tuple[list[dict], float]:
    """Reference CDSs in record order (kb from the record start) and the record length in kb."""
    try:
        from Bio import SeqIO
    except ImportError as exc:
        raise RuntimeError("the locus map needs the optional Biopython package to read the reference GenBank file") from exc
    rec = next(SeqIO.parse(str(gbk_path), "genbank"))
    cds = sorted([c for c in rec.features if c.type == "CDS" and "translation" in c.qualifiers],
                 key=lambda c: int(c.location.start))
    out = []
    for i, c in enumerate(cds, 1):
        q = c.qualifiers
        out.append({"i": i, "name": (q.get("gene") or q.get("locus_tag") or q.get("protein_id") or [f"g{i}"])[0],
                    "product": q.get("product", [""])[0], "kind": q.get("gene_kind", [""])[0],
                    "s": int(c.location.start) / 1000,
                    "e": int(c.location.end) / 1000, "strand": c.location.strand or 1})
    return out, len(rec.seq) / 1000


def named(g: dict) -> bool:
    """A curated gene name (valC, asuD3, polH), not an accession, a locus tag or an orf number."""
    return not (ACCESSION.match(g["name"]) or ORF.match(g["name"]))


def cluster_genes(ref: list[dict]) -> set[int]:
    """Reference genes that may pull a contig into the figure: named genes; when a reference names fewer than three,
    the genes antiSMASH calls biosynthetic; never a mobile-element gene."""
    keep = {k for k, g in enumerate(ref) if named(g)}
    if len(keep) < 3:
        keep = {k for k, g in enumerate(ref) if g.get("kind") in BIOSYNTHETIC}
    if len(keep) < 3:
        keep = set(range(len(ref)))
    return {k for k in keep if not MOBILE.search(ref[k].get("product") or "")}


def saved_crop_boxes(fig, ax, res, dpi=300) -> dict:
    """Pixel boxes [x0, x1, y0, y1] (origin top left) of the map's parts in the PNG that savefig(bbox_inches="tight")
    writes at `dpi`, for a figure that shows one part of the map without redrawing it:
      isolate_row   the isolate genes, their GECCO strip and their gene labels, from the arrow tops down to the lowest
                    gene label; across the plotted genes only (the row label and contig captions are outside it)
      colour_bar    the protein-identity colour bar with its label and ticks (full maps only)
      class_legend  the class legend; class_legend_body is the same box below the legend title (full maps only)
      scale_bar     the 5 kb bar and its label
    Measured with the renderer and the same tight box and padding savefig uses, so a crop matches the saved image."""
    import matplotlib.pyplot as plt
    screen_dpi = fig.dpi
    fig.set_dpi(dpi)   # lay the text out at the save resolution, as savefig does, so the boxes match the saved pixels
    try:
        fig.canvas.draw()
        rend = fig.canvas.get_renderer()
        return _crop_boxes(fig, ax, res, rend, dpi, plt)
    finally:
        fig.set_dpi(screen_dpi)
        fig.canvas.draw()


def _crop_boxes(fig, ax, res, rend, dpi, plt) -> dict:
    bb = fig.get_tightbbox(rend).padded(float(plt.rcParams["savefig.pad_inches"]))
    H_px = int(bb.height * dpi); W_px = int(bb.width * dpi)   # savefig truncates, so a box never passes the edge

    def px(ext, pad=2, pad_top=None):   # a display-space box -> [x0, x1, y0, y1] in saved pixels, clipped to the image
        x0 = (ext.x0 / fig.dpi - bb.x0) * dpi; x1 = (ext.x1 / fig.dpi - bb.x0) * dpi
        y0 = (bb.y1 - ext.y1 / fig.dpi) * dpi; y1 = (bb.y1 - ext.y0 / fig.dpi) * dpi
        top = pad if pad_top is None else pad_top
        y_top = int(y0) - top if top > 0 else int(y0 + 0.999) - top   # pad_top <= 0: start at or inside the box top
        return [max(0, int(x0) - pad), min(W_px, int(x1 + 0.999) + pad), max(0, y_top), min(H_px, int(y1 + 0.999) + pad)]

    from matplotlib.transforms import Bbox
    out = {"image_px": [W_px, H_px]}
    if res.get("isolate_rows"):
        top, bottom, xmin, xmax = res["isolate_rows"]
        (dx0, dy0), (dx1, dy1) = ax.transData.transform([(xmin, bottom), (xmax, top)])
        # the box starts one pixel inside the arrow tops: the ribbons end on that line, and none of them is kept
        out["isolate_row"] = px(Bbox([[dx0, dy0], [dx1, dy1]]), pad_top=-1)
    if res.get("cax") is not None:
        out["colour_bar"] = px(res["cax"].get_tightbbox(rend))
    leg = ax.get_legend()
    if leg is not None:
        lb = leg.get_window_extent(rend)
        out["class_legend"] = px(lb)
        title = leg.get_title()
        if title.get_text():
            tb = title.get_window_extent(rend)
            # the body starts a few pixels under the title box, so no descender of the title is kept
            out["class_legend_body"] = px(Bbox([[lb.x0, lb.y0], [lb.x1, min(lb.y1, tb.y0) - 4 * fig.dpi / dpi]]), pad_top=0)
    if res.get("scale_bar"):
        line, text = res["scale_bar"]
        out["scale_bar"] = px(Bbox.union([line.get_window_extent(rend), text.get_window_extent(rend)]))
    return out


def ribbon_record(drawn, ref, prots) -> list[dict]:
    """One row per ribbon the map draws, in drawing order: the reference gene (its map label), the isolate protein
    (locus tag and contig), the identity, and whether the ribbon is the protein's solid band or a dashed band
    (ruling 813: a further reference gene on a protein that already has a stronger ribbon). The same best-of rule as the
    drawing loop decides solid or dashed, so the record and the image cannot disagree."""
    best_of = {}
    for k, pid, ident in drawn:
        if pid not in best_of or ident > best_of[pid][1]:
            best_of[pid] = (k, ident)
    return [{"reference_gene": short(ref[k]), "reference_index": int(k), "protein": prots[pid].get("tag", str(pid)),
             "contig": prots[pid].get("contig", ""), "identity_pct": round(float(ident), 2),
             "band": "solid" if best_of[pid][0] == k else "dashed"} for k, pid, ident in drawn]


def ribbon_summary(ribbons: list[dict]) -> dict:
    """Counts for a map's ribbon record: ribbons drawn, solid, dashed, and isolate proteins with a ribbon."""
    return {"ribbons": len(ribbons), "solid": sum(r["band"] == "solid" for r in ribbons),
            "dashed": sum(r["band"] == "dashed" for r in ribbons),
            "proteins_with_ribbon": len({r["protein"] for r in ribbons})}


def short(g: dict) -> str:
    """A gene's label: its name with a capital (ValC), else the accession the gene table prints for it, with a
    short product in brackets. The table's Reference gene column prints the accession, so a map that showed only
    the product left a reader unable to match a row to an arrow."""
    if named(g):
        return g["name"][:1].upper() + g["name"][1:]
    p = re.sub(r"\s+(protein|family protein)$", "", g["product"] or "", flags=re.I)
    acc = g.get("name") or ""
    if not p:
        return acc
    if len(p) > 28:
        p = p[:27] + "…"
    return f"{acc} ({p})" if acc else p


def shared_tag_prefix(labels, min_labels=8):
    """The locus-tag stem (text up to and including the first underscore, such as "AMYAL_") that most gene labels start with,
    or "" when fewer than min_labels labels, or under half of them, share one, or when stripping it would leave under 3
    characters. A reference taken from a genome record labels most genes by locus tag; the stem repeats on every label."""
    stems = {}
    for lab in labels:
        m = re.match(r"^[A-Za-z0-9]+_", lab or "")
        if m and len(lab) - m.end() >= 3:
            stems[m.group(0)] = stems.get(m.group(0), 0) + 1
    if not stems:
        return ""
    stem, n = max(stems.items(), key=lambda kv: kv[1])
    return stem if n >= min_labels and 2 * n >= len([x for x in labels if x]) else ""


def short_panel(g: dict) -> str:
    """A gene's label in a figure panel: its name with a capital, else the bare accession the gene table prints (the
    product in brackets is left to the table). With no accession, the short product label."""
    name = g.get("name") or ""
    if not name:   # no name or accession at all: the short product, as short() would print it without one
        p = re.sub(r"\s+(protein|family protein)$", "", g.get("product") or "", flags=re.I)
        return p if len(p) <= 28 else p[:27] + "…"
    return short(g) if named(g) else name


def anchor_gene(ref, drawn, prots, core_contig, name=None):
    """The reference gene both rows are centred on, as (ref index, protein id), or None.

    A named gene when one is asked for; otherwise the longest matched reference gene that antiSMASH calls biosynthetic
    (the PKS, NRPS or other core enzyme), on the core contig first, then anywhere; then the longest matched gene on the
    core contig, then the longest matched gene anywhere. The longest core enzyme is the gene a reader looks for first;
    a transporter or a hypothetical protein is a poor centre even when it sits on the core contig."""
    on_core = [(k, pid) for k, pid, _ in drawn if prots[pid]["contig"] == core_contig]
    length = lambda m: ref[m[0]]["e"] - ref[m[0]]["s"]
    if name:
        hit = [(k, pid) for k, pid, _ in drawn if ref[k]["name"].lower() == name.lower()]
        if hit:
            return max(hit, key=lambda m: (prots[m[1]]["contig"] == core_contig, length(m)))
    every = [(k, pid) for k, pid, _ in drawn]
    core_enzyme = lambda ms: [m for m in ms if ref[m[0]].get("kind") == "biosynthetic"]
    for pool in (core_enzyme(on_core), core_enzyme(every), on_core, every):
        if pool:
            return max(pool, key=length)
    return None


def choose(ref, rows, splits, prots, core_contig, partner_contig=None, partner_rows=None, draw_all_accepted=False):
    """-> (matches [(ref index, protein id, identity)], split info {ref index: (pid1, pid2, id1, id2)},
    ordered contig list, number of clear finds not drawn, secondary contigs).
    partner_contig: an RG-GMCI pair map. The partner contig is drawn next to the core and no other contig is pulled in,
    so the figure shows the pair and nothing else; every other find is counted as not drawn.
    partner_rows: the same gene table searched from the partner's side. Its in-region matches are drawn too, so a
    reference gene matched in both fragments gets two ribbons: overlap shows as overlap, complement as complement.
    draw_all_accepted: False (default, unchanged) or True: on a contig the map already draws, an accepted match gets its
    ribbon even when its reference gene is not a cluster gene (not named, or not biosynthetic when few genes are named);
    mobile-element genes still get none. Which contigs are drawn does not change: the cluster-gene rule, the
    SUPPORTED-contig rule, the partner-check exclusions, the reciprocal-best guard, the identity floors and MAX_EXTRA
    all stay as they are."""
    # an unnamed find stays off a new contig even when SUPPORTED: partner support is adjacency, and a conserved housekeeping
    # operon from the reference's flanks is adjacent too (6 Oct screen: NADH dehydrogenase and topoisomerase genes on
    # phosphonoglycan maps). Tagging reference-flank finds is a separate step.
    cluster = cluster_genes(ref)
    # which reference genes may carry a ribbon on a drawn contig other than the core; contig choice still uses cluster
    ribbon = {k for k, g in enumerate(ref) if not MOBILE.search(g.get("product") or "")} if draw_all_accepted else cluster
    tag_to_pid = {p["tag"]: pid for pid, p in prots.items()}
    found, verdict = [], {}
    pid_of = lambda r: r.get("best_protein") if r.get("best_protein") in prots else tag_to_pid.get(r.get("best_locus"))
    # When partner checks ran, a contig other than the core is drawn only if it holds a SUPPORTED find. A set-aside
    # gene beside it remains an ordinary gray CDS in the contig window, never a coloured reference match or ribbon.
    checked = any(r.get("partner_verdict") for r in rows)
    anchored = {prots[pid_of(r)]["contig"] for r in rows if r.get("partner_verdict") == "SUPPORTED" and pid_of(r)}
    for k, r in enumerate(rows):
        pid = pid_of(r)
        if checked and r.get("status") != "PRESENT_IN_CORE" and pid and prots[pid]["contig"] != core_contig \
                and prots[pid]["contig"] not in anchored and prots[pid]["contig"] != partner_contig:
            continue
        if r.get("partner_verdict") in EXCLUDED_VERDICTS:
            continue  # adjacency to a supported find does not promote a rejected gene into a reference match
        # A reciprocal-best test is the right guard for a match pulled in from elsewhere in the genome, where a
        # paralog can pose as the missing gene. Inside the core region it is the wrong guard: the table has already
        # decided the row is present, and when one protein is the best match for two reference genes only one of
        # those rows can be reciprocal best, so the other was dropped and its reference gene drawn grey while the
        # table still counted it. Draw one ribbon per core row the table counts.
        if (r.get("status") == "PRESENT_IN_CORE"
                or (r.get("status") == "MISSING_FOUND_CLEAR" and _true(r.get("reciprocal_best")))):
            pid = r.get("best_protein") if r.get("best_protein") in prots else tag_to_pid.get(r.get("best_locus"))
            if pid:
                found.append((k, pid, float(r["best_identity_pct"])))
                verdict[pid] = r.get("partner_verdict") or ""
    if partner_rows:
        have = {pid for _, pid, _ in found}
        for k, r in enumerate(partner_rows):
            pid = r.get("best_protein")
            if (r.get("status") == "PRESENT_IN_CORE" and _true(r.get("reciprocal_best")) and pid in prots
                    and prots[pid]["contig"] == partner_contig and pid not in have):
                found.append((k, pid, float(r["best_identity_pct"])))
    # the shared rule (split_display): only a split the table shows as a split row is drawn as one; a gene already
    # called core keeps its core match, and a split whose pieces are not both in this genome is not drawn
    split_info = {}
    for k, e in split_display(rows, splits, "", tag_to_pid).items():
        if e["shown"]:
            s = e["record"]
            split_info[k] = (tag_to_pid[s["piece1_locus"]], tag_to_pid[s["piece2_locus"]],
                             float(s["piece1_identity_pct"]), float(s["piece2_identity_pct"]))
    found = [m for m in found if m[0] not in split_info]
    for k, (p1, p2, i1, i2) in split_info.items():
        found += [(k, p1, i1), (k, p2, i2)]
    fixed = [core_contig]
    if partner_contig and partner_contig != core_contig:
        fixed.append(partner_contig)
    for p1, p2, _, _ in split_info.values():
        for pid in (p1, p2):
            if prots[pid]["contig"] not in fixed:
                fixed.append(prots[pid]["contig"])
    best_by_contig = {}
    for k, pid, ident in found:
        c = prots[pid]["contig"]
        if c not in fixed and k in cluster and ident >= SECONDARY_MIN_ID:
            best_by_contig[c] = max(best_by_contig.get(c, 0), ident)
    extra = [] if partner_contig else \
        sorted(best_by_contig, key=lambda c: (best_by_contig[c] < PRIMARY_MIN_ID, -best_by_contig[c]))[:MAX_EXTRA]
    secondary = {c for c in extra if best_by_contig[c] < PRIMARY_MIN_ID}
    shown = set(fixed) | set(extra)
    drawn = [m for m in found if prots[m[1]]["contig"] in shown and
             (prots[m[1]]["contig"] in fixed or (m[0] in ribbon and m[2] >= SECONDARY_MIN_ID))]
    not_drawn = len({(k, pid) for k, pid, _ in found} - {(k, pid) for k, pid, _ in drawn})
    ref_mid = lambda c: statistics.median((ref[k]["s"] + ref[k]["e"]) / 2 for k, pid, _ in drawn if prots[pid]["contig"] == c)
    order = fixed + sorted(extra, key=ref_mid)
    return drawn, split_info, order, not_drawn, secondary


def _arrow(ax, x0, x1, y, strand, fc, ls="solid"):
    from matplotlib.patches import Polygon
    hd = min(0.5, (x1 - x0) * 0.35); h = H / 2
    pts = ([(x0, y - h), (x1 - hd, y - h), (x1, y), (x1 - hd, y + h), (x0, y + h)] if strand >= 0 else
           [(x1, y - h), (x0 + hd, y - h), (x0, y), (x0 + hd, y + h), (x1, y + h)])
    ax.add_patch(Polygon(pts, closed=True, fc=fc, ec="#333333", lw=0.6, ls=ls, zorder=3))


NOTE_WRAP = 140  # footnote characters per line
# Print widths (bundle docs/FIGURE_STYLE.md, publication artwork gate): SINGLE_COLUMN 3.5 in and DOUBLE_COLUMN 7.2 in,
# every plot label at least 8 pt at that width, and no touching or overlapping labels (house rule 10). The 13.5 in screen
# layout drew 6-7.5 pt text, which printed near 3.7 pt on a 7.2 in page. print_width=None keeps that layout exactly.
PRINT_WIDTHS = {"single": 3.5, "double": 7.2, "landscape": 9.0,   # landscape: a map on its own landscape page (9.0 in text width of a landscape letter page)
                # the text column of the thesis papers: a map placed there at 7.2 in printed its 8 pt text at 6.7-7.2 pt
                "page6.0": 6.0, "page6.5": 6.5}
MIN_PRINT_PT = 8.0
NUMERIC_WIDTH_RANGE = (3.0, 10.0)   # inches; a number lets the map match the width it is placed at


def print_width_inches(print_width):
    """Inches for a named width (PRINT_WIDTHS) or a number such as 7.99 or "7.99"; None stays None."""
    if print_width is None:
        return None
    if print_width in PRINT_WIDTHS:
        return PRINT_WIDTHS[print_width]
    try:
        inches = float(print_width)
    except (TypeError, ValueError):
        inches = None
    lo, hi = NUMERIC_WIDTH_RANGE
    if inches is None or not lo <= inches <= hi:
        raise ValueError(f"print_width must be None, one of {sorted(PRINT_WIDTHS)}, or inches from {lo} to {hi}, "
                         f"not {print_width!r}")
    return inches
PRINT_NAME_CHARS = 26   # a BLASTp name is cut to this many characters at print width; the gene table keeps it whole
PRINT_DRIFT = 2.0       # an unmatched-gene label may sit at most this many label spacings from its gene; otherwise it is
                        # left to the gene table and counted in the footnote
# at print width, which unmatched-gene labels are kept first when a row is crowded (house rule: core and tailoring first)
PRINT_CLASS_RANK = {"biosynthetic core": 0, "tailoring": 1, "regulator": 2, "transport": 3, "resistance": 4,
                    "other": 5, "housekeeping": 6, "hypothetical": 7}


def fill_label_gaps(fixed, cands, min_dx, drift):
    """Place labels into the free gaps of a row. fixed: anchor x of labels already placed (never moved). cands:
    [(gene mid, key)] in priority order. Each candidate takes the position nearest its gene, no farther than drift, that
    clears every placed anchor by min_dx (labels at 60 degrees are parallel lines, so anchor spacing alone keeps them
    apart). -> (placed [(x, mid, key)], dropped [key])."""
    xs, placed, dropped = sorted(fixed), [], []
    for mid, key in cands:
        best = None
        bounds = [float("-inf")] + xs + [float("inf")]
        for a, b in zip(bounds, bounds[1:]):
            lo, hi = max(a + min_dx, mid - drift), min(b - min_dx, mid + drift)
            if lo > hi:
                continue
            p = min(max(mid, lo), hi)
            if best is None or abs(p - mid) < abs(best - mid):
                best = p
        if best is None:
            dropped.append(key)
            continue
        xs.append(best); xs.sort()
        placed.append((best, mid, key))
    return placed, dropped


def spread_labels(mids, min_dx, lo=None, hi=None):
    """Anchor x for labels on one row, in the order of mids (sorted ascending), at least min_dx apart. A crowded run
    is centred on its genes instead of being pushed right one by one (pushing right marched a crowded row's labels
    past the drawing: a two-record Saccharothrix map ran 1.9 in over a 7.2 in page). Runs that touch merge. lo/hi keep
    each run inside the drawing when it fits. -> list of x."""
    runs = []   # [start, count, sum of (mid - i * min_dx)]
    for m in mids:
        runs.append([m, 1, m])
        while len(runs) > 1:
            a, b = runs[-2], runs[-1]
            if a[0] + a[1] * min_dx <= b[0] + 1e-12:
                break
            n = a[1] + b[1]
            tot = a[2] + b[2] - b[1] * a[1] * min_dx   # b's members sit a[1] places further along the merged run
            runs[-2:] = [[tot / n, n, tot]]
    out = []
    for i, (start, n, _) in enumerate(runs):
        if lo is not None and hi is not None and (n - 1) * min_dx <= hi - lo:
            start = min(max(start, lo), hi - (n - 1) * min_dx)
        out += [start + j * min_dx for j in range(n)]
    # clamping can push a run back into its neighbour; one left-to-right pass restores the spacing
    for i in range(1, len(out)):
        out[i] = max(out[i], out[i - 1] + min_dx)
    return out


def _text_quad(t, rend):
    """Display-space corners of a drawn text item, rotation included (an axis-aligned box of a rotated label is far
    larger than the label and would report false collisions)."""
    import numpy as np
    ang = t.get_rotation()
    if not ang:
        bb = t.get_window_extent(rend)
        return [(bb.x0, bb.y0), (bb.x1, bb.y0), (bb.x1, bb.y1), (bb.x0, bb.y1)]
    t.set_rotation(0)
    bb = t.get_window_extent(rend)
    t.set_rotation(ang)
    ax_, ay_ = t.get_transform().transform(t.get_position())
    c, s_ = np.cos(np.radians(ang)), np.sin(np.radians(ang))
    return [(ax_ + (x - ax_) * c - (y - ay_) * s_, ay_ + (x - ax_) * s_ + (y - ay_) * c)
            for x, y in ((bb.x0, bb.y0), (bb.x1, bb.y0), (bb.x1, bb.y1), (bb.x0, bb.y1))]


def _quads_touch(p, q, gap=0.0):
    """Separating-axis test for two convex quads; touching (separation <= gap) counts as a collision."""
    for poly in (p, q):
        for i in range(4):
            (x1, y1), (x2, y2) = poly[i], poly[(i + 1) % 4]
            nx, ny = y2 - y1, x1 - x2
            n = (nx * nx + ny * ny) ** 0.5 or 1.0
            pa = [(x * nx + y * ny) / n for x, y in p]; qa = [(x * nx + y * ny) / n for x, y in q]
            if max(pa) + gap < min(qa) or max(qa) + gap < min(pa):
                return False
    return True


def wrap_to_width(ax, rend, text, max_px, **kw):
    """Greedy word wrap of each paragraph so no line is wider than max_px when drawn with kw (fontsize, weight):
    measured, not estimated from a character count, so bold and wide glyphs cannot run past the drawing."""
    probe = ax.text(0, 0, "", **kw)

    def fits(s):
        probe.set_text(s)
        return probe.get_window_extent(rend).width <= max_px

    def pieces(word):
        # a word wider than the line (a systematic compound name has no spaces) breaks after a hyphen or comma,
        # the usual break points in a chemical name; a piece with no such point stays whole
        if fits(word):
            return [word]
        cuts = [i + 1 for i, ch in enumerate(word[:-1]) if ch in "-,"]
        out_p, start = [], 0
        while start < len(word):
            end = len(word)
            if not fits(word[start:end]):
                ok = [c for c in cuts if c > start and fits(word[start:c])]
                end = ok[-1] if ok else next((c for c in cuts if c > start), len(word))
            out_p.append(word[start:end]); start = end
        return out_p

    out = []
    for para in text.split("\n"):
        line = ""
        for part in para.split(" "):
          for k, word in enumerate(pieces(part)):
            if k:   # a broken name continues on the next line with no space
                out.append(line); line = word; continue
            trial = word if not line else line + " " + word
            probe.set_text(trial)
            if line and probe.get_window_extent(rend).width > max_px:
                out.append(line); line = word
            else:
                line = trial
        out.append(line)
    probe.remove()
    return "\n".join(out)


def text_overlaps(ax, rend, bands=(), gap=0.0):
    """Text collisions on a finished map: label against label, and label against a gene row (bands: display-space
    rectangles (x0, y0, x1, y1)). The "//" break glyphs sit on the row line by design and are not tested against it.
    -> list of (text a, text b or "gene row") for every touching or overlapping pair."""
    items = [(t, _text_quad(t, rend)) for t in ax.texts if t.get_visible() and t.get_text().strip()]
    out = []
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            if _quads_touch(items[i][1], items[j][1], gap):
                out.append((items[i][0].get_text(), items[j][0].get_text()))
    for t, q in items:
        if t.get_text().strip() == "//":
            continue
        for x0, y0, x1, y1 in bands:
            if _quads_touch(q, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], gap):
                out.append((t.get_text(), "gene row"))
                break
    return out


def drop_scale_bar_if_crowded(fig, ax, rend, cax, sb_line, sb_text, y0, y1, fig_w):
    """Print width: if the identity colour bar (with its tick labels and title) touches the 5 kb scale bar or its
    label, move the scale bar under the colour bar, right-aligned, and grow the page. -> the new lower y limit."""
    to_data = lambda bb: bb.transformed(ax.transData.inverted())
    cb = to_data(cax.get_tightbbox(rend))
    sb = to_data(sb_text.get_window_extent(rend))
    xs = sb_line.get_xdata()
    if cb.x1 < min(xs[0], sb.x0) - 0.05:
        return y0
    ynew = cb.y0 - 0.25
    sb_line.set_ydata([ynew, ynew])
    sb_text.set_y(ynew - 0.07)
    lo = to_data(sb_text.get_window_extent(rend)).y0
    if lo < y0 + 0.05:
        y0 = lo - 0.15
        ax.set_ylim(y0, y1)
        fig.set_size_inches(fig_w, MAP_HEIGHT_IN * (y1 - y0) / 7.3)
    return y0


def place_class_legend(fig, ax, rend, cax, handles, xmin, xmax, ybar, y0, y1, fig_w, per_in, fs):
    """Print width: put the gene-class legend beside the identity colour bar, clear of its tick labels and of the
    5 kb scale bar, using the most columns that fit; below the colour bar when even one column does not fit. The
    page grows downward when the legend needs it. -> the new lower y limit."""
    kw = dict(fontsize=fs(6.5), frameon=False, title="Genes not in the reference, by protein-search name",
              title_fontsize=fs(7), handlelength=1.6, bbox_transform=ax.transData)
    to_data = lambda bb: bb.transformed(ax.transData.inverted())
    cb = to_data(cax.get_tightbbox(rend))
    x_left, x_right = cb.x1 + 0.3 * per_in, xmax - 5.6 - 0.2 * per_in   # the scale bar starts at xmax - 5.6
    leg = None
    for ncol in range(min(4, len(handles)), 0, -1):
        leg = ax.legend(handles=handles, loc="upper left", bbox_to_anchor=(x_left, ybar + 0.12), ncol=ncol, **kw)
        if to_data(leg.get_window_extent(rend)).x1 <= x_right:
            break
    else:   # no room beside the bar: a row of its own under it
        for ncol in range(min(4, len(handles)), 0, -1):
            leg = ax.legend(handles=handles, loc="upper left", bbox_to_anchor=(xmin + 0.1, cb.y0 - 0.1), ncol=ncol, **kw)
            if to_data(leg.get_window_extent(rend)).x1 <= xmax:
                break
    for _ in range(2):   # growing the page moves nothing in data units; measure again after the resize
        lb = to_data(leg.get_window_extent(rend))
        if lb.y0 >= y0 + 0.05:
            break
        y0 = lb.y0 - 0.15
        ax.set_ylim(y0, y1)
        fig.set_size_inches(fig_w, MAP_HEIGHT_IN * (y1 - y0) / 7.3)
    return y0


def footer_overlaps(ax, cax, rend):
    """Collisions among the footer pieces that text_overlaps cannot see: the colour bar with its tick labels and
    title, the gene-class legend, and every text on the map axes (footnote, scale-bar label, captions).
    -> list of (a, b) name pairs whose boxes touch."""
    boxes = []
    if cax is not None:
        boxes.append(("identity colour bar", cax.get_tightbbox(rend)))
    leg = ax.get_legend()
    if leg is not None:
        boxes.append(("gene-class legend", leg.get_window_extent(rend)))
    texts = [(t.get_text(), t.get_window_extent(rend)) for t in ax.texts if t.get_visible() and t.get_text().strip()]
    out = []
    for i, (na, a) in enumerate(boxes):
        for nb, b in boxes[i + 1:] + texts:
            if a.x0 <= b.x1 and b.x0 <= a.x1 and a.y0 <= b.y1 and b.y0 <= a.y1:
                out.append((na, nb if isinstance(nb, str) else str(nb)))
    return out


def bulk_offset(ref, drawn, xpos, prots, core_contig):
    """Horizontal shift that lines the core contig's matches up under their reference genes: the median, over matches,
    of (reference gene mid - match mid). None when the core contig has no drawn match."""
    d = sorted((ref[k]["s"] + ref[k]["e"]) / 2 - (xpos[pid][0] + xpos[pid][1]) / 2
               for k, pid, _ in drawn if pid in xpos and prots[pid]["contig"] == core_contig)
    return statistics.median(d) if d else None


def edge_side(region: dict, contig_len: int) -> str | None:
    """Which contig end a region touches: "left", "right", or None (interior, or both ends: a whole-contig region)."""
    left, right = region["start"] <= EDGE_BP, region["end"] >= contig_len - EDGE_BP
    return "left" if left and not right else "right" if right and not left else None


STATUS_ORDER = ("PRESENT_IN_CORE", "MISSING_FOUND_CLEAR", "MISSING_FOUND_AMBIGUOUS", "MISSING_NOT_FOUND",
                "SHARED_WEAKER_MATCH")
SPLIT_STATUS = "SPLIT_ACROSS_CONTIG_ENDS"


def split_eligible(x: dict) -> bool:
    """Whether a split-gene record can be drawn and counted as a split at all. split_display, the rule the map, the
    counts and the gene table share, then binds an eligible record to its row and applies the core-call and genome checks.

    Eligible: a CLEAR call with both piece loci named, and a status that is the split status or absent (older and
    synthetic records carry no status column). A record with a CLEAR call but another status, or with a piece missing,
    is inconsistent and is neither drawn nor counted as a split."""
    return (x.get("split_call") == "CLEAR" and bool(x.get("piece1_locus")) and bool(x.get("piece2_locus"))
            and (x.get("status") or SPLIT_STATUS) == SPLIT_STATUS)


def split_display(rows, splits, core_identity: str = "", known_tags=None) -> dict:
    """The one split rule the map, the counts and the gene table share, so the three cannot disagree.

    Returns {row index in `rows`: entry} for each reference gene with an eligible split record (split_eligible):
      entry["record"]      the record; duplicate records for one gene count once (the last one is kept)
      entry["shown"]       True when the table shows the gene as one split row and the map draws its two pieces.
                           False when the gene is already called core: a split never overrides a PRESENT_IN_CORE call,
                           so the core row stands and the split is noted beside it.
      entry["core_piece"]  the locus of a piece lying in the core region, or None. A shown split counts once: in the core
                           when a piece is there, otherwise as found clearly elsewhere, never as not found.
    A record binds to the row with its reference-gene number (by position when rows carry no number), and only when the
    two name the same gene. A record with no number, or a number this run does not have, binds by name when exactly one
    row has that name. A record that binds to no row, or (when `known_tags` is given) whose pieces are not both in this
    genome, is left out: its gene keeps its own status everywhere."""
    by_ref = {str(r.get("reference_gene")): i for i, r in enumerate(rows) if str(r.get("reference_gene") or "")}
    by_name = collections.defaultdict(list)
    for i, r in enumerate(rows):
        if r.get("name"):
            by_name[r["name"]].append(i)
    out = {}
    for x in splits or []:
        if not split_eligible(x):
            continue
        ref = str(x.get("reference_gene") or "")
        i = by_ref.get(ref) if by_ref else (int(ref) - 1 if ref.isdigit() else None)
        if i is not None and not 0 <= i < len(rows):
            i = None
        if i is None and len(by_name.get(x.get("name") or "", [])) == 1:
            i = by_name[x["name"]][0]
        if i is None:
            continue
        if x.get("name") and rows[i].get("name") and x["name"] != rows[i]["name"]:
            continue
        if known_tags is not None and not (x["piece1_locus"] in known_tags and x["piece2_locus"] in known_tags):
            continue
        core_piece = next((x[f"piece{n}_locus"] for n in (1, 2)
                           if core_identity and x.get(f"piece{n}_region_identity") == core_identity), None)
        out[i] = {"record": x, "shown": rows[i].get("status") != "PRESENT_IN_CORE", "core_piece": core_piece}
    return out


def count_summary(rows, splits=(), core_identity: str = "", known_tags=None, edge=None) -> dict:
    """The counts every caption of a gap-rescue run prints, as one partition of the reference genes.

    Each reference gene is counted once, as the gene table shows it, so core + clear + ambiguous + not found (+ other) is
    always the number of reference genes. A gene shown as a split (split_display) counts in the core when a piece lies
    there, otherwise as found clearly elsewhere; every other gene counts under its own status. "Set aside by partner
    checks" is a partner verdict, not a status: it is a subset of those genes and is printed as one, never beside them as
    a peer (the old footnote added it in and a reader got 31 + 20 + 16 = 67 of 60). The core count is of reference genes;
    core_proteins counts the distinct local proteins behind them (by locus tag), because one protein can be the best
    match for several reference genes. The owner's ruling (7 Oct): print both. The split count is the number of reference
    genes shown as split rows. core_crossing counts the core reference genes whose protein crosses the region edge
    (edge: best_locus -> percent inside, from gap_rescue_gene_table.edge_shares); they stay in the core, as the table
    rows do. The gene table passes edge, so its caption and counts name them; the map footnote does not, because the
    map draws the region boundary and a redraw of an older run must still agree with that run's saved table."""
    disp = split_display(rows, splits, core_identity, known_tags)
    st, prot = collections.Counter(), set()
    for i, r in enumerate(rows):
        e = disp.get(i)
        if e and e["shown"]:
            st["PRESENT_IN_CORE" if e["core_piece"] else "MISSING_FOUND_CLEAR"] += 1
            if e["core_piece"]:
                prot.add(e["core_piece"])
            continue
        st[r.get("status") or ""] += 1
        if r.get("status") == "PRESENT_IN_CORE":
            prot.add(r.get("best_locus") or r.get("best_protein"))
    prot.discard(None); prot.discard("")
    shared = {"shared_weaker": st["SHARED_WEAKER_MATCH"]} if st["SHARED_WEAKER_MATCH"] else {}
    return {"reference_genes": len(rows), "core": st["PRESENT_IN_CORE"], "core_proteins": len(prot),
            "clear": st["MISSING_FOUND_CLEAR"], "ambiguous": st["MISSING_FOUND_AMBIGUOUS"],
            "not_found": st["MISSING_NOT_FOUND"], "other": len(rows) - sum(st[k] for k in STATUS_ORDER),
            "set_aside": sum(1 for r in rows if r.get("partner_verdict") in EXCLUDED_VERDICTS),
            "split": sum(1 for e in disp.values() if e["shown"]), **shared,
            "core_crossing": sum(1 for i, r in enumerate(rows) if r.get("status") == "PRESENT_IN_CORE"
                                 and not (disp.get(i) or {}).get("shown")
                                 and (edge or {}).get(r.get("best_locus")) is not None)}


def count_sentence(c: dict, where: str = "the core") -> str:
    """count_summary as one sentence: '12 of 27 reference genes in <where>, on 7 distinct proteins; ...'."""
    s = f"{c['core']} of {c['reference_genes']} reference genes in {where}"
    if c["core"]:
        s += f", on {c['core_proteins']} distinct protein{'' if c['core_proteins'] == 1 else 's'}"
    parts = [f"{c['clear']} found clearly elsewhere", f"{c['ambiguous']} found ambiguously", f"{c['not_found']} not found"]
    if c.get("shared_weaker"):   # ruling 696: counted nowhere above
        parts.append(f"{c['shared_weaker']} matched more strongly to another reference gene on the same protein")
    if c["other"]:
        parts.append(f"{c['other']} with another status")
    s += "; " + "; ".join(parts)
    if c["set_aside"]:
        s += (f". Of these, {c['set_aside']} {'was' if c['set_aside'] == 1 else 'were'} set aside by partner checks "
              "(housekeeping or paralog family)")
    if c["split"] and c["set_aside"]:
        s += ". Partner-check flags refer to the original match, not necessarily to both displayed split pieces"
    if c["split"]:
        # the gene table lists both pieces together in one row per reference gene (table_rows), so say exactly that
        s += (f". {c['split']} reference gene{' is' if c['split'] == 1 else 's are'} split across contigs, with both "
              "pieces listed together in one row per reference gene")
    if c.get("core_crossing"):   # last, so no "Of these" before it can be read as referring to it
        n = c["core_crossing"]
        s += (f". {n} of the {c['core']} core gene{'' if c['core'] == 1 else 's'} "
              f"{'crosses' if n == 1 else 'cross'} the region edge and {'lies' if n == 1 else 'lie'} partly outside it")
    return s


def contig_parts(lo, hi, L, spans, gap_kb=SEG_BREAK_KB, pad=2500):
    """One contig's drawn window, cut into parts wherever the drawn genes leave a stretch longer than gap_kb with
    nothing on it. -> [(lo, hi), ...] in contig order; the window unchanged when nothing is that far apart.

    spans: (start, end) of every drawn gene on the contig, plus the core region on the core contig. One distant match
    used to set the whole window, so a 10 kb cluster was drawn as slivers across a 150 kb axis. The parts are drawn
    as separate segments of the same contig with the omitted length printed on the cut: they are one molecule, the
    stretch between them is simply not drawn, and nothing about the drawing joins them."""
    if L <= 12000 or not spans:
        return [(lo, hi)]
    blocks = []
    for a, b in sorted(spans):
        if blocks and a - blocks[-1][1] <= gap_kb * 1000:
            blocks[-1][1] = max(blocks[-1][1], b)
        else:
            blocks.append([a, b])
    if len(blocks) == 1:
        return [(lo, hi)]
    return [(max(0, a - pad), min(L, b + pad)) for a, b in blocks]


def main_blocks(drawn, prots, core, split_info, gap_kb=NEAR_GAP_KB, reach_kb=REACH_KB):
    """Keep, on each contig, the matches near its anchor block; return (kept, number dropped).
    Matches form blocks where consecutive matches lie within gap_kb of each other. The anchor on the core contig is every block
    inside the core region, or the nearest block when none is inside; on another contig it is the block with the most matches
    (then the highest summed identity). Every block within reach_kb of an anchor block (or, on the core contig, of the core region)
    is kept with it, and so is a block holding a split-gene piece, so the split marker keeps both its pieces. Only matches farther away are dropped.
    6 Oct screen of 617 maps: the drops 107-534 kb from the core region were housekeeping genes from the reference's flanks
    (helicase, topoisomerase, proton pump); those within 70 kb included named cluster genes (CmnP, PauY4)."""
    pieces = {pid for p1, p2, _, _ in split_info.values() for pid in (p1, p2)}
    lo = lambda b: min(prots[x[1]]["start"] for x in b)
    hi = lambda b: max(prots[x[1]]["end"] for x in b)
    by = {}
    for m in drawn:
        by.setdefault(prots[m[1]]["contig"], []).append(m)
    kept = []
    for c, ms in by.items():
        ms = sorted(ms, key=lambda m: prots[m[1]]["start"])
        blocks, cur = [], [ms[0]]
        for m in ms[1:]:
            if prots[m[1]]["start"] - hi(cur) > gap_kb * 1000:
                blocks.append(cur); cur = [m]
            else:
                cur.append(m)
        blocks.append(cur)
        if c == core["contig"]:
            dist = lambda b: max(0, lo(b) - core["end"], core["start"] - hi(b))
            anchor = [b for b in blocks if dist(b) == 0] or [min(blocks, key=lambda b: (dist(b), -len(b)))]
        else:
            anchor = [max(blocks, key=lambda b: (len(b), sum(x[2] for x in b)))]
        near = lambda b: any(max(0, lo(b) - hi(a), lo(a) - hi(b)) <= reach_kb * 1000 for a in anchor) or \
            (c == core["contig"] and dist(b) <= reach_kb * 1000)
        kept += [m for b in blocks if near(b) or any(x[1] in pieces for x in b) for m in b]
    return kept, len(drawn) - len(kept)


def context_contigs(rows, prots, drawn, core_contig, flank=CONTEXT_FLANK, max_rows=CONTEXT_ROWS_MAX):
    """-> {contig: (lo, hi, number of matches on it)} for off-region matches the map does not draw.
    A context row shows what sits around such a match on its own contig, because a reader cannot otherwise tell whether
    the match stands alone or inside a neighbourhood. It is NOT a rescue and never becomes one: its genes are not
    ribboned to a reference gene, not coloured, not added to `drawn`, and not counted in any caption. An excluded
    verdict (paralog family, housekeeping context) stays excluded from every count; the row only lets the reader see
    where it sits. Contigs already on the map are skipped. Ranked by number of matches, then summed identity."""
    shown = {prots[pid]["contig"] for _, pid, _ in drawn} | {core_contig}
    by = {}
    for r in rows:
        pid = r.get("best_protein")
        if not pid or pid not in prots or not _true(r.get("reciprocal_best")):
            continue
        if r.get("status") not in ("MISSING_FOUND_CLEAR", "MISSING_FOUND_AMBIGUOUS"):
            continue
        c = prots[pid]["contig"]
        if c in shown:
            continue
        try:
            ident = float(r.get("best_identity_pct") or 0)
        except (TypeError, ValueError):
            ident = 0.0
        by.setdefault(c, []).append((pid, ident))
    out = {}
    for c in sorted(by, key=lambda c: (-len(by[c]), -sum(i for _, i in by[c]), c))[:max_rows]:
        genes = sorted((p for p in prots.values() if p["contig"] == c), key=lambda p: p["start"])
        at = [i for i, p in enumerate(genes) if any(p is prots[pid] for pid, _ in by[c])]
        if not at:
            continue
        window = genes[max(0, min(at) - flank):max(at) + flank + 1]
        out[c] = (min(g["start"] for g in window), max(g["end"] for g in window), len(by[c]))
    return out


def named_ambiguous_contexts(identities, label, prots, regions, rows, drawn, core_contig, flank=CONTEXT_FLANK):
    """Explicit review-only contigs; no new matches, ribbons, split calls, or rescue counts."""
    shown = {prots[pid]["contig"] for _, pid, _ in drawn} | {core_contig}
    windows, records = {}, []
    for identity in identities or ():
        parts = identity.split(" / ")
        if len(parts) != 4 or any(not p.strip() or p != p.strip() or p == "IDENTITY_HOLD" for p in parts):
            raise ValueError("NAMED_CONTIG_IDENTITY_HOLD: need strain / full contig / region / BGC alias")
        strain, node, region, alias = parts
        if strain != label:
            raise ValueError("NAMED_CONTIG_IDENTITY_HOLD: strain does not match this genome")
        matches = [r for r in regions if r.get("identity") == identity]
        if region == "NO_ANTISMASH_REGION" and alias == "NO_BGC_ALIAS":
            contig = node
            if any(r.get("contig") == contig for r in regions):
                raise ValueError("NAMED_CONTIG_IDENTITY_HOLD: contig has an antiSMASH region")
            identity_state = "NO_CALLED_REGION_IN_SUPPLIED_INPUT"
        elif len(matches) == 1:
            contig = matches[0]["contig"]
            if contig != node:
                raise ValueError("NAMED_CONTIG_IDENTITY_HOLD: region identity node differs from its contig")
            identity_state = "EXACT_REGION_RECORD"
        else:
            raise ValueError("NAMED_CONTIG_IDENTITY_HOLD: exact region identity missing or conflicting")
        if contig in windows:
            raise ValueError("NAMED_CONTIG_DUPLICATE: select each contig once")
        if contig in shown:
            raise ValueError("NAMED_CONTIG_ALREADY_DRAWN: explicit context is for undrawn contigs")
        genes = sorted((p for p in prots.values() if p["contig"] == contig), key=lambda p: p["start"])
        if not genes:
            raise ValueError("NAMED_CONTIG_IDENTITY_HOLD: contig has no genome proteins")
        candidates = []
        for r in rows:
            pid = r.get("best_protein")
            if r.get("status") != "MISSING_FOUND_AMBIGUOUS" or pid not in prots or prots[pid]["contig"] != contig:
                continue
            if matches and not (prots[pid]["end"] > matches[0]["start"] and prots[pid]["start"] < matches[0]["end"]):
                continue
            if not r.get("best_locus") or r["best_locus"] != prots[pid]["tag"]:
                raise ValueError("NAMED_CONTIG_PROTEIN_BINDING_HOLD: protein id and locus disagree")
            candidates.append((pid, r))
        if not candidates:
            raise ValueError("NAMED_CONTIG_EVIDENCE_HOLD: no existing ambiguous candidate on this contig")
        ids = {pid for pid, _ in candidates}
        positions = [i for i, p in enumerate(genes) if any(p is prots[pid] for pid in ids)]
        window = genes[max(0, min(positions) - flank):max(positions) + flank + 1]
        windows[contig] = (min(p["start"] for p in window), max(p["end"] for p in window), len(candidates))
        records.append({"identity": identity, "contig": contig, "identity_state": identity_state,
                        "display_state": "AMBIGUOUS", "role": "REVIEW_CONTEXT", "window_bp": list(windows[contig][:2]),
                        "candidates": [{"reference_gene": r.get("name", ""), "protein": pid, "locus_tag": r["best_locus"],
                                        "status": r["status"], "partner_verdict": r.get("partner_verdict", ""),
                                        "identity_pct_raw": r.get("best_identity_pct")} for pid, r in candidates]})
    return windows, records


def split_gap_layout(segments, split_info, proteins, reference, face_split_gene=None, pair_map=False):
    """Choose which drawn track edges may be marked as facing one another."""
    from mamey.ref_completion import SPLIT_END_BP, _open_end_distance

    def open_side(segment, entry):
        first, second = entry[:2]
        protein_id, terminus = (first, "C") if proteins[first]["contig"] == segment["contig"] else (second, "N")
        protein = proteins[protein_id]
        distance = _open_end_distance(protein, terminus)
        if distance is None or distance > SPLIT_END_BP:
            return None
        strand = protein.get("source_strand", protein.get("strand"))
        right = (terminus == "C") == (strand == 1)
        includes_end = segment["hi"] == protein["contig_len"] if right else segment["lo"] == 0
        if not includes_end:
            return None
        return right != segment["flip"]

    def pair(entry):
        return {proteins[protein]["contig"] for protein in entry[:2]}

    selected = []
    if face_split_gene is not None:
        selected = [key for key in split_info if face_split_gene.casefold() in
                    {short(reference[key]).casefold(), str(reference[key].get("name", "")).casefold()}]
        if pair_map or len(selected) != 1:
            raise ValueError("SPLIT_LAYOUT_HOLD: provide one uniquely named displayed split gene on a non-pair map")
        entry = split_info[selected[0]]
        pieces = pair(entry)
        if len(pieces) != 2 or not pieces <= {s["contig"] for s in segments}:
            raise ValueError("SPLIT_LAYOUT_HOLD: both pieces must be on distinct displayed contigs")
        left, right = (s for s in segments if s["contig"] in pieces)

        if any(open_side(s, entry) is None for s in (left, right)):
            raise ValueError("SPLIT_LAYOUT_HOLD: both recorded open contig ends must be visible")

        def option(a, b):
            return not open_side(a, entry), open_side(b, entry)

        original, reversed_order = option(left, right), option(right, left)
        index = segments.index(left)
        if sum(reversed_order) < sum(original):
            left, right, original = right, left, reversed_order
        segments = [s for s in segments if s["contig"] not in pieces]
        segments[index:index] = [dict(s, flip=s["flip"] != flip, by_strand=True)
                                 for s, flip in zip((left, right), original)]

    gaps, unaligned = {}, []
    gap_priority = [*selected, *(key for key in split_info if key not in selected)]
    for key in gap_priority:
        entry = split_info[key]
        contigs = pair(entry)
        positions = [i for i, s in enumerate(segments) if s["contig"] in contigs]
        if len(positions) != 2 or positions[1] - positions[0] != 1:
            unaligned.append(short(reference[key]))
            continue
        for index, want_right in zip(positions, (True, False)):
            segment = segments[index]
            side = open_side(segment, entry)
            if not segment["by_strand"] and side is not None and side != want_right:
                segment["flip"] = not segment["flip"]
    # A later split on a shared contig may have changed an earlier decision.
    for key in gap_priority:
        entry = split_info[key]
        contigs = pair(entry)
        positions = [i for i, s in enumerate(segments) if s["contig"] in contigs]
        if len(positions) != 2 or positions[1] - positions[0] != 1:
            continue
        left, right = (segments[i] for i in positions)
        edge = tuple(positions)
        if open_side(left, entry) is True and open_side(right, entry) is False and edge not in gaps:
            gaps[edge] = key
        else:
            unaligned.append(short(reference[key]))
    return segments, gaps, unaligned


def draw_locus_map(ref_gbk, rows, splits, prots, regions, core, label, ref_name, out_png, out_pdf=None, pdf_pages=None,
                   partner=None, pair_note="", partner_rows=None, link_label="RG-GMCI link", link_colour=LINK,
                   anchor=None, context_partners=False, gene_names=None, other_refs=None, print_width=None,
                   row_label=None, trim_kb=None, panel=False, key=True, named_contigs=None, gecco=None,
                   scale_bar_up=False, ref_gecco=None, draw_all_accepted=False, face_split_gene=None):
    """rows, splits: gap_directed_rescue tables (dicts; strings or typed). prots, regions, core: its genome structures.
    partner: a second region (same keys as core) for an RG-GMCI pair map. Fragment A (the core) is turned so its contig
    end faces right, fragment B so its contig end faces left, with a link marker between them. The marker is
    homology-guided linkage, never a joined sequence. pair_note opens the footnote. link_label and link_colour let the
    caller say what the pair is: a purple link for complementary fragments, a grey "overlap" marker for two copies of
    the same part of the reference, which is not a rescue. anchor: the reference gene both rows are centred on
    (anchor_gene). context_partners: add a context row for each off-region match this map does not draw (see
    context_contigs). Off by default; it changes nothing that is drawn, ribboned or counted.
    print_width: None (the 13.5 in screen layout, unchanged), "single" (3.5 in), "double" (7.2 in), "page6.0" or "page6.5"
    (6.0 or 6.5 in, the text column of the thesis papers). At a print width
    the map is drawn at that width with every text item at least 8 pt; matched-gene labels are all kept, unmatched-gene
    labels fill the free space by function class and the rest are counted in the footnote (the gene table lists every
    gene); the finished drawing is checked for touching text and refused (GAP_RESCUE_MAP_TEXT_OVERLAP) before any
    file is written.
    row_label: the text drawn left of the strain row (house rule 6: a reference strain by its deposited name and strain,
    accession in brackets). Default: label; at a print width an underscored label is shown with spaces.
    trim_kb: None (default, unchanged) or a margin in kb. Both rows are cropped to the drawn matches plus that margin
    on each side: the reference row to its matched genes, the core contig to its matched genes (not the whole
    antiSMASH region). Genes outside the window are not drawn; the title gives the full and shown reference length and
    the footnote says the rows are cropped. Counts and the gene table are unchanged. Not used for pair maps.
    panel: False (default, unchanged) or True for a panel of a multi-panel figure, at a print width only. The footnote is
    not drawn (it is returned as before, for the caption), and a reference gene with no gene name is labelled by its
    accession alone (short_panel); the gene table keeps the product. key: False leaves out the identity colour bar and
    the gene-class legend, for a figure that prints one shared key; panel only. The scale bar is always drawn.
    ref_gecco: None (default, unchanged) or load_reference_gecco(...): the same GECCO track for the reference record, drawn
    under the reference row; the ribbons then start below it.
    draw_all_accepted: False (default, unchanged) or True: see choose(). Not used for pair maps.
    gecco: None (default, unchanged) or load_gecco(...): a GECCO track under the strain row (per-gene probability boxes
    and a line under the genes of each GECCO cluster); the strain-gene labels move down by the strip's height.
    scale_bar_up: False (default, unchanged) or True: the 5 kb bar sits on the line of the contig captions, at the
    right, instead of under them, when it touches none of them (owner, 19 Oct, Moss Fig. 5: "5 kb can move up")."""
    print_width_inches(print_width)   # refuses an unknown name or an out-of-range number
    if draw_all_accepted and partner:
        raise ValueError("GAP_RESCUE_MAP_DRAW_ALL: draw_all_accepted is not used for pair maps")
    if panel and print_width is None:
        raise ValueError("GAP_RESCUE_MAP_PANEL: panel needs a print width ('single' or 'double')")
    if not key and not panel:
        raise ValueError("GAP_RESCUE_MAP_PANEL: key=False is for a panel (panel=True) only")
    label_of = short_panel if panel else short
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.cm import ScalarMappable
    from matplotlib.colors import LinearSegmentedColormap, Normalize
    from matplotlib.patches import Polygon

    import logging
    logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
    plt.rcParams["font.family"] = "sans-serif"
    plt.rcParams["font.sans-serif"] = ["Arial", "Helvetica", "Liberation Sans", "DejaVu Sans"]
    ref, ref_len = reference_genes(ref_gbk)
    core_contig = core["contig"]
    from gap_rescue_shared_protein import apply_one_protein_one_reference_gene   # ruling 696; idempotent
    rows = apply_one_protein_one_reference_gene(rows)
    partner_rows = apply_one_protein_one_reference_gene(partner_rows) if partner_rows else partner_rows
    drawn, split_info, order, not_drawn, secondary = choose(ref, rows, splits, prots, core_contig,
                                                            partner["contig"] if partner else None, partner_rows,
                                                            draw_all_accepted=draw_all_accepted)
    if partner:  # a pair map shows the two regions only: a match elsewhere on either contig is counted, not drawn
        win = {core_contig: (core["start"] - 2500, core["end"] + 2500),
               partner["contig"]: (partner["start"] - 2500, partner["end"] + 2500)}
        inside = [m for m in drawn if prots[m[1]]["contig"] in win
                  and prots[m[1]]["end"] > win[prots[m[1]]["contig"]][0] and prots[m[1]]["start"] < win[prots[m[1]]["contig"]][1]]
        not_drawn += len(drawn) - len(inside)
        drawn = inside
    far = 0
    if not partner:   # 6 Oct: one far match stretched a 1.2 Mb core contig across the figure, so every gene became a sliver
        drawn, far = main_blocks(drawn, prots, core, split_info)
        not_drawn += far
    ref_full_len, trim = ref_len, (float(trim_kb) if trim_kb is not None and drawn and not partner else None)
    if trim is not None:
        if trim < 0:
            raise ValueError("trim_kb must be zero or more")
        ks_drawn = {k for k, _, _ in drawn}
        r0 = max(0.0, min(ref[k]["s"] for k in ks_drawn) - trim)
        r1 = min(ref_len, max(ref[k]["e"] for k in ks_drawn) + trim)
        ref = [dict(g, s=max(g["s"], r0) - r0, e=min(g["e"], r1) - r0, _out=g["e"] <= r0 or g["s"] >= r1) for g in ref]
        ref_len = r1 - r0
    tag_prefix = ""
    if print_width is not None:   # a print width is a paper figure: the shared locus-tag stem is named once, in the title
        tag_prefix = shared_tag_prefix([label_of(g) for g in ref if not g.get("_out")])
        if tag_prefix:
            _label_full = label_of
            label_of = lambda g, _f=_label_full, _p=tag_prefix: _f(g)[len(_p):] if _f(g).startswith(_p) else _f(g)
    verdict_of = {r.get("best_protein"): r.get("partner_verdict") for r in rows if r.get("best_protein")}
    single_gene = {c for c in order[1:] if c not in {prots[p]["contig"] for s in split_info.values() for p in s[:2]}
                   and not (partner and c == partner["contig"])
                   and all(verdict_of.get(pid) == "SINGLE_GENE" for k, pid, _ in drawn if prots[pid]["contig"] == c)}
    by_contig = {c: [m for m in drawn if prots[m[1]]["contig"] == c] for c in order}
    # a contig whose matches all fell outside a pair map's window has nothing to draw (min() of nothing)
    order = [c for c in order if c == core_contig or (partner and c == partner["contig"]) or by_contig[c]]
    # opt-in context rows: a contig holding a match this map does not draw, shown so the reader can see what sits
    # around that match. Never a rescue: nothing here enters `drawn`, `not_drawn` or any caption count.
    ctx = context_contigs(rows, prots, drawn, core_contig) if (context_partners and not partner) else {}
    if named_contigs and partner:
        raise ValueError("NAMED_CONTIG_PAIR_HOLD: a pair map retains its two-region scope")
    named_ctx, named_records = named_ambiguous_contexts(named_contigs, label, prots, regions, rows, drawn, core_contig)
    named_by_contig = {r["contig"]: r for r in named_records}
    ctx.update(named_ctx)
    for c in ctx:
        by_contig.setdefault(c, [])
        order.append(c)
    L = {c: next((p["contig_len"] for p in prots.values() if p["contig"] == c), 0) for c in order}
    seg = []
    for c in order:
        ms = by_contig[c]
        if c == core_contig or (partner and c == partner["contig"]):
            base = core if c == core_contig else partner
            lo, hi = base["start"], base["end"]
            if trim is not None and ms:   # cropped: the window follows the matched genes, not the whole region
                lo, hi = min(prots[pid]["start"] for _, pid, _ in ms), max(prots[pid]["end"] for _, pid, _ in ms)
            for _, pid, _ in ([] if partner else ms):   # a pair map keeps each fragment to its own region
                lo, hi = min(lo, prots[pid]["start"]), max(hi, prots[pid]["end"])
        elif c in ctx:
            lo, hi, _ = ctx[c]
        else:
            lo = min(prots[pid]["start"] for _, pid, _ in ms); hi = max(prots[pid]["end"] for _, pid, _ in ms)
        pad = 2500 if trim is None else int(trim * 1000)
        lo, hi = (0, L[c]) if L[c] <= 12000 else (max(0, lo - pad), min(L[c], hi + pad))
        mids = [((prots[pid]["start"] + prots[pid]["end"]) / 2, (ref[k]["s"] + ref[k]["e"]) / 2) for k, pid, _ in ms]
        # strand first (2 Oct: after an order-based flip a siderophore map had every arrow pointing the wrong way): the
        # length-weighted share of matches whose strand disagrees with their reference gene decides; gene order (length-
        # weighted correlation) decides only when the strand evidence is split evenly
        w = [max(1, prots[pid]["end"] - prots[pid]["start"]) for _, pid, _ in ms]
        agree = sum(k for (kk, pid, _), k in zip(ms, w) if (prots[pid]["strand"] >= 0) == (ref[kk]["strand"] >= 0))
        disagree = sum(w) - agree
        if ms and agree != disagree:
            flip = disagree > agree
        elif len({a for a, _ in mids}) >= 2 and len({b for _, b in mids}) >= 2:
            ma = sum(a * k for (a, _), k in zip(mids, w)) / sum(w); mb = sum(b * k for (_, b), k in zip(mids, w)) / sum(w)
            flip = sum(k * (a - ma) * (b - mb) for (a, b), k in zip(mids, w)) < 0
        else:
            flip = False
        seg.append({"contig": c, "lo": lo, "hi": hi, "L": L[c], "flip": flip, "by_strand": bool(ms) and agree != disagree})
    # contigs run left to right in the order their matches fall on the reference, the core included, so ribbons do not
    # cross the figure (the owner, 3 Oct: a bottromycin-like BGC's NODE_8 holds botT and botOMT, the reference's first genes, yet was
    # drawn after the core). A pair map keeps its core-then-partner order for the link.
    if not partner:
        def ref_pos(s):
            xs = [(ref[k]["s"] + ref[k]["e"]) / 2 for k, _, _ in by_contig[s["contig"]]]
            return statistics.median(xs) if xs else float("inf")
        seg.sort(key=ref_pos)
    # the two pieces of a split gene face each other across the gap, and the two ends of a pair link face each other, but
    # neither may turn a contig whose strand evidence decided it (the owner, 3 Oct: a bottromycin-like BGC's core was drawn backwards
    # against the bottromycin reference because a split-gene piece on the next contig re-flipped it)
    seg, pair_of, unaligned_splits = split_gap_layout(
        seg, split_info, prots, ref, face_split_gene=face_split_gene, pair_map=bool(partner))
    link = bool(partner) and len(seg) > 1 and seg[1]["contig"] == partner["contig"]
    if link and (0, 1) not in pair_of:  # the two contig ends face each other across the link
        for s, base, want in ((seg[0], core, "right"), (seg[1], partner, "left")):
            side = edge_side(base, s["L"])
            if side and not s["by_strand"]:
                s["flip"] = side != want
    # A contig whose drawn genes lie far apart is drawn as several parts (contig_parts). Order, turning and split-gene
    # facing are all decided above for the whole contig, so every part of a contig shares its turn; the parts are then
    # laid out in the order the turned contig reads, and a split-gene gap that sat between two contigs now sits between
    # the last part of the one and the first part of the next. A pair map keeps its two windows whole.
    if not partner:
        parted, first, last = [], {}, {}
        for i, s in enumerate(seg):
            c = s["contig"]
            spans = [(prots[pid]["start"], prots[pid]["end"]) for _, pid, _ in by_contig[c]]
            if c == core_contig and trim is None:
                spans.append((core["start"], core["end"]))
            parts = contig_parts(s["lo"], s["hi"], s["L"], spans)
            if s["flip"]:
                parts = parts[::-1]
            first[i] = len(parted)
            for j, (plo, phi) in enumerate(parts):
                parted.append(dict(s, lo=plo, hi=phi, part=j + 1, parts=len(parts)))
            last[i] = len(parted) - 1
        pair_of = {(last[i], first[j]): k for (i, j), k in pair_of.items()}
        seg = parted
    x, xpos = 0.0, {}
    for i, s in enumerate(seg):
        if i:
            if (i - 1, i) in pair_of or (link and i == 1):
                x += SPLIT_GAP_KB
            elif seg[i - 1]["contig"] == s["contig"]:
                x += BREAK_GAP_KB
            else:
                x += CUT_GAP_KB
        s["x0"], s["w"] = x, (s["hi"] - s["lo"]) / 1000
        x += s["w"]
        for pid, p in prots.items():
            if p["contig"] == s["contig"] and p["end"] > s["lo"] and p["start"] < s["hi"]:
                a, b = (max(p["start"], s["lo"]) - s["lo"]) / 1000, (min(p["end"], s["hi"]) - s["lo"]) / 1000
                if s["flip"]:
                    a, b = s["w"] - b, s["w"] - a
                xpos[pid] = (s["x0"] + a, s["x0"] + b, -p["strand"] if s["flip"] else p["strand"])
    end = x
    ks = sorted({k for k, _, _ in drawn})
    colour = {k: PAL[j % len(PAL)] for j, k in enumerate(ks)}
    # the rows are lined up on the majority of the matched genes: the offset is the median of (reference mid - match
    # mid) over the core contig's matches (bulk_offset). Centring on one anchor gene (v3) left most genes fanned out
    # whenever the locus has an insertion or a different spacing (2 Oct). The anchor is still chosen, but no longer
    # marked; it sets the offset only when the core contig has no match of its own.
    anc = anchor_gene(ref, drawn, prots, core_contig, anchor)
    off = bulk_offset(ref, drawn, xpos, prots, core_contig)
    if off is None:
        if anc:
            k, pid = anc
            off = (ref[k]["s"] + ref[k]["e"]) / 2 - (xpos[pid][0] + xpos[pid][1]) / 2
        else:
            off = 0.0
    xmin, xmax = min(0.0, off) - 0.6, max(ref_len, end + off) + 0.6
    # a panel used a shorter ribbon band (1.5); the owner, 19 Oct (Attine Fig. 5a, Moss Fig. 5): "stretch out (lengthen) the
    # ribbons. make the mibig and isolate loci farther from each other" -> panels now use the full band of the screen map
    Y_V, Y_A = 2.3, 0.0
    gene_names, other_refs = gene_names or {}, other_refs or {}
    W = print_width_inches(print_width)       # None: the 13.5 in screen layout, unchanged
    fs = (lambda v: v) if W is None else (lambda v: max(MIN_PRINT_PT, v))
    note_wrap = NOTE_WRAP   # screen layout only; at a print width the footnote is wrapped by measurement
    name_chars = NAME_CHARS if W is None else PRINT_NAME_CHARS

    def _render(fig_w, level=0):
        """Draw the whole map on a canvas fig_w inches wide. -> (fig, ax, rend, result dict); nothing is saved.
        level (print width only) is how far the map is shrunk to fit: 1 = no unmatched-gene names, 2 = also short
        segment captions, 3 = also a wrapped row label (a narrower left gutter)."""
        fig, ax = plt.subplots(figsize=(fig_w, MAP_HEIGHT_IN))
        ax.set_xlim(xmin, xmax); ax.set_ylim(-3.6, 3.7); ax.axis("off")
        fig.canvas.draw()
        rend = fig.canvas.get_renderer()
        inv = ax.transData.inverted()
        omitted = {"reference": 0, "strain": 0}
        cmap = LinearSegmentedColormap.from_list("id", list(IDENTITY_RAMP)); norm = Normalize(*IDENTITY_RANGE)
        rg_y1 = Y_V - H / 2 - 0.06; rg_y0 = rg_y1 - GECCO_BOX_H          # reference GECCO strip, when drawn
        rib_top = (rg_y0 - 0.12) if ref_gecco else (Y_V - H / 2)
        # ruling 813 (option B): when one isolate protein carries two or more reference genes, its best-identity
        # match is the solid band and each further match is a dashed band (lighter fill, dashed outline). Counts unchanged.
        best_of = {}
        for k, pid, ident in drawn:
            if pid not in best_of or ident > best_of[pid][1]: best_of[pid] = (k, ident)
        extra_drawn = 0
        for k, pid, ident in drawn:
            a, b, _ = xpos[pid]; g = ref[k]
            pts = [(g["s"], rib_top), (g["e"], rib_top), (b + off, Y_A + H / 2), (a + off, Y_A + H / 2)]
            if best_of[pid][0] == k:
                ax.add_patch(Polygon(pts, closed=True, fc=cmap(norm(ident)), ec="none", alpha=0.85, zorder=1))
            else:
                extra_drawn += 1
                ax.add_patch(Polygon(pts, closed=True, fc=cmap(norm(ident)), ec="none", alpha=0.30, zorder=1))
                ax.add_patch(Polygon(pts, closed=True, fill=False, ec="#33415C", lw=0.7, ls=(0, (3, 2)), zorder=1.5))
        ax.plot([0, ref_len], [Y_V, Y_V], color=LINE, lw=0.8, zorder=2)
        # labels at 60 degrees are parallel lines: keep their anchors far enough apart that neighbours cannot touch
        line_px = fs(7.5) * fig.dpi / 72 * 1.3
        min_dx = abs(inv.transform((line_px / 0.866, 0))[0] - inv.transform((0, 0))[0])
        highs, last = [], None
        for k, g in enumerate(ref):
            if g.get("_out"):
                continue
            _arrow(ax, g["s"], g["e"], Y_V, g["strand"], colour.get(k, GREY))
        ref_gecco_drawn = {"boxes": 0, "cluster_spans": []}
        if ref_gecco:
            ref_place = {k: (g["s"], g["e"], g["strand"]) for k, g in enumerate(ref) if not g.get("_out")}
            clusters = [dict(c, genes=[k for k, g in enumerate(ref) if not g.get("_out")
                                      and c["start"] <= (g["s"] + g["e"]) * 500 <= c["end"]])
                        for c in ref_gecco["clusters"]]
            ref_gecco_drawn = draw_gecco_strip(ax, ref_place, ref_gecco["p"], clusters, rg_y0)
            ax.text(xmin - 0.4, (rg_y0 + rg_y1) / 2 - 0.02, "GECCO", fontsize=fs(8), va="center", ha="right",
                    color="#374151", clip_on=False)

        def ref_label(k, g, lx, mx, ceiling=None):
            lead = None
            if lx - mx > 0.05 or mx - lx > 0.05:  # a label pushed sideways keeps a thin lead to its gene
                lead = ax.plot([mx, lx], [Y_V + H / 2 + 0.02, Y_V + H / 2 + 0.07], color="#9CA3AF", lw=0.5, zorder=3)
            t = ax.text(lx, Y_V + H / 2 + 0.08, label_of(g) if k in colour else g["name"], ha="left", va="bottom",
                        fontsize=fs(7.5), rotation=60, rotation_mode="anchor", style="italic" if named(g) else "normal",
                        weight="bold" if k in colour else "normal", color="#111827" if k in colour else "#6B7280")
            y1_t = t.get_window_extent(rend).transformed(inv).y1
            if ceiling is not None and y1_t > ceiling + 1e-6:   # an optional label may not lengthen the page
                t.remove()
                for ln in lead or []:
                    ln.remove()
                return False
            highs.append(y1_t)
            return True
        if W is None:
            for k, g in enumerate(ref):
                if g.get("_out"):
                    continue
                if not (named(g) or k in colour):
                    continue
                mx = lx = (g["s"] + g["e"]) / 2
                if last is not None and lx < last + min_dx:
                    lx = last + min_dx
                last = lx
                ref_label(k, g, lx, mx)
        else:
            # print width: every matched gene keeps its label (pushed right as before); named genes with no match fill
            # the free space within PRINT_DRIFT spacings of their gene, and the rest are counted
            ks_m = sorted((k for k in range(len(ref)) if k in colour), key=lambda k: (ref[k]["s"] + ref[k]["e"]) / 2)
            mids_m = [(ref[k]["s"] + ref[k]["e"]) / 2 for k in ks_m]
            fixed = spread_labels(mids_m, min_dx, xmin, xmax)
            for k, mx, lx in zip(ks_m, mids_m, fixed):
                ref_label(k, ref[k], lx, mx)
            cands = [((g["s"] + g["e"]) / 2, k) for k, g in enumerate(ref) if named(g) and k not in colour and not g.get("_out")]
            placed_r, dropped_r = fill_label_gaps(fixed, cands if level < 1 else [], min_dx, PRINT_DRIFT * min_dx)
            dropped_r += [k for _, k in cands] if level >= 1 else []
            matched_ceiling = max(highs) if highs else None
            for lx, mx, k in placed_r:
                if not ref_label(k, ref[k], lx, mx, ceiling=matched_ceiling):
                    dropped_r.append(k)
            omitted["reference"] = len(dropped_r)
        top = max(highs + [Y_V + H / 2 + 0.3]) + 0.2
        acc = str(ref_gbk).replace("\\", "/").split("/")[-1].rsplit(".", 1)[0]
        # the accession is only a MIBiG id when it looks like one: a reference taken from a GenBank record was being
        # titled "MIBiG <GenBank accession>", which names the wrong database
        kind = "MIBiG " if re.match(r"^BGC\d+", acc) else ""
        if not kind:   # a GenBank-record reference: title it by the record's accession, not by the local file name
            m_acc = re.search(r"^ACCESSION\s+(\S+)", Path(ref_gbk).read_text(errors="replace"), re.M) if Path(ref_gbk).exists() else None
            acc = m_acc.group(1) if m_acc else acc
        title_chars = 70 if W is None else max(30, int((W - 0.3) * 72 / (fs(9) * 0.58)))
        if ref_name:
            name = ref_name[:1].upper() + ref_name[1:]
            # a compound list is wrapped, never cut: the cut used to land mid-word ("everninomici cluster")
            if len(name) > title_chars:
                parts, line, out_lines = name.split("/"), "", []
                for q in parts:
                    line = q if not line else (line + "/" + q)
                    if len(line) > title_chars:
                        out_lines.append(line); line = ""
                if line:
                    out_lines.append(line)
                name = "/\n".join(x.strip("/") for x in out_lines if x)
            head = f"{name} cluster ({kind}{acc}, {ref_full_len:.1f} kb" + (f"; {ref_len:.1f} kb shown)" if trim is not None else ")")
        else:
            head = f"Reference cluster {acc} ({ref_full_len:.1f} kb" + (f"; {ref_len:.1f} kb shown)" if trim is not None else ")")
        if tag_prefix:
            head += f"; labels omit {tag_prefix}"
        if W is not None:   # at a column width the whole title wraps, measured against the reference row's width
            head = re.sub(r"(\d) kb\b", "\\1\u00a0kb", head)   # a size and its unit never split across lines ("24.3 kb shown" too)
            span = ax.transData.transform([(0, 0), (xmax, 0)])
            head = wrap_to_width(ax, rend, head, span[1][0] - span[0][0], fontsize=9, weight="bold")
        ax.text(0, top, head, fontsize=9, weight="bold", va="bottom")

        for i, s in enumerate(seg):
            a, b = s["x0"] + off, s["x0"] + s["w"] + off
            ax.plot([a, b], [Y_A, Y_A], color=LINE, lw=0.8, zorder=2)
            if i and (i - 1, i) in pair_of:
                ax.text(a - SPLIT_GAP_KB / 2, Y_A, "//", ha="center", va="center", fontsize=10, color="#B91C1C",
                        weight="bold", zorder=4)
                ax.text(a - SPLIT_GAP_KB / 2, Y_A + H / 2 + 0.12, "gap" + (" (RG-GMCI pair)" if link and i == 1 else ""),
                        ha="center", va="bottom", fontsize=fs(8), color="#B91C1C")
            elif link and i == 1:
                ax.text(a - SPLIT_GAP_KB / 2, Y_A, "//", ha="center", va="center", fontsize=10, color=link_colour, weight="bold",
                        zorder=4)
                ax.text(a - SPLIT_GAP_KB / 2, Y_A + H / 2 + 0.12, link_label, ha="center", va="bottom", fontsize=fs(7),
                        color=link_colour)
            elif i and seg[i - 1]["contig"] == s["contig"]:
                p = seg[i - 1]
                omitted_kb = (max(p["lo"], s["lo"]) - min(p["hi"], s["hi"])) / 1000
                ax.text(a - BREAK_GAP_KB / 2, Y_A, "//", ha="center", va="center", fontsize=10, color=LINE, zorder=4)
                ax.text(a - BREAK_GAP_KB / 2, Y_A + H / 2 + 0.12, f"{omitted_kb:.0f} kb\nnot drawn", ha="center", va="bottom",
                        fontsize=fs(6.5), color=LINE, linespacing=1.1)
            elif i:
                ax.text(a - CUT_GAP_KB / 2, Y_A, "//", ha="center", va="center", fontsize=10, color=LINE, zorder=4)
        named_here = {}   # pid -> gene-name row, for strain genes with no reference match and a BLASTp name
        for pid, (a, b, st) in xpos.items():
            k = next((k for k, q, _ in drawn if q == pid), None)
            row = gene_names.get(prots[pid]["tag"]) if k is None else None
            if k is None and (row or prots[pid]["tag"] in other_refs):
                row = named_here[pid] = row or {}
                _arrow(ax, a + off, b + off, Y_A, st, CLASS_FILL.get(row.get("function_class"), GREY),
                       ls="--" if row.get("function_class_ambiguous") == "yes" else "solid")
            else:
                _arrow(ax, a + off, b + off, Y_A, st, colour.get(k, GREY) if k is not None else GREY)
        gecco_drawn = {"boxes": 0, "cluster_spans": []}
        if gecco:
            gy1 = Y_A - H / 2 - 0.06; gy0 = gy1 - GECCO_BOX_H
            place = {pid: (a + off, b + off, st) for pid, (a, b, st) in xpos.items()}
            clusters = [dict(c, genes=[pid for pid in xpos if prots[pid]["contig"] == c["contig"]
                                      and c["start"] <= (prots[pid]["start"] + prots[pid]["end"]) / 2 <= c["end"]])
                        for c in gecco["clusters"]]
            gecco_drawn = draw_gecco_strip(ax, place, gecco["p"], clusters, gy0)
            ax.text(xmin - 0.4, (gy0 + gy1) / 2 - 0.02, "GECCO", fontsize=fs(8), va="center", ha="right", color="#374151",
                    clip_on=False)
        # labels at 60 degrees are parallel lines: keep their anchors far enough apart that neighbours cannot touch
        line_px = fs(7) * fig.dpi / 72 * 1.3
        min_dx = abs(inv.transform((line_px / 0.866, 0))[0] - inv.transform((0, 0))[0])
        lows, done, last, entries = [], set(), None, []
        gap_label_keys = set(pair_of.values())
        for k, pid, ident in sorted(drawn, key=lambda m: xpos[m[1]][0]):
            a, b, _ = xpos[pid]
            mid = lambda p: (xpos[p][0] + xpos[p][1]) / 2
            if k in gap_label_keys and all(p in xpos for p in split_info[k][:2]) \
                    and abs(mid(split_info[k][0]) - mid(split_info[k][1])) <= SPLIT_LABEL_KB:  # pieces side by side: one label
                if k in done:
                    continue
                done.add(k)
                p1, p2, i1, i2 = split_info[k]
                lx = (mid(p1) + mid(p2)) / 2
                lab = (f"{label_of(ref[k])}-like split {i1:.0f}|{i2:.0f}%" if W is not None else f"{label_of(ref[k])}-like, split {i1:.0f}% | {i2:.0f}%")
            elif k in split_info and all(p in xpos for p in split_info[k][:2]):
                # Without a nearby facing gap, label each piece where it is drawn.
                n = split_info[k][:2].index(pid) + 1
                lx, lab = (a + b) / 2, (f"{label_of(ref[k])}-like split {n}/2, {split_info[k][1 + n]:.0f}%" if W is not None else f"{label_of(ref[k])}-like, split piece {n} of 2, {split_info[k][1 + n]:.0f}%")
            else:
                lx, lab = (a + b) / 2, f"{label_of(ref[k])}-like {ident:.0f}%"
            entries.append((lx, lab, (a + b) / 2, True))
        # v4: strain genes with no reference match are labelled with their BLASTp name and top-10 mean identity, in grey,
        # in the same spacing pass, so the two kinds of label never overprint each other
        grey_rank = {}
        for pid, row in named_here.items():
            a, b, _ = xpos[pid]
            lab = _blastp_label(row, other_refs.get(prots[pid]["tag"]), name_chars)
            entries.append(((a + b) / 2, lab, (a + b) / 2, False))
            grey_rank[(a + b) / 2, lab] = (PRINT_CLASS_RANK.get((row or {}).get("function_class"), 8), (a + b) / 2)

        g_dy = (0.06 + GECCO_BOX_H + 0.12) if gecco else 0.0   # the GECCO strip sits between the strain row and its labels

        def strain_label(lx, lab, mx, is_match, floor=None):
            # the reference row already leads a displaced label back to its gene; the strain row did not, so a label
            # spread sideways by min_dx could sit several genes away from the gene it names with nothing joining them
            lead = None
            if lx - mx > 0.05 or (W is not None and mx - lx > 0.05):
                lead = ax.plot([mx + off, lx + off], [Y_A - H / 2 - g_dy - 0.02, Y_A - H / 2 - g_dy - 0.07],
                               color="#9CA3AF", lw=0.5, zorder=3)
            t = ax.text(lx + off, Y_A - H / 2 - g_dy - 0.08, lab, ha="right", va="top",
                        fontsize=fs(7) if is_match else fs(6.4),
                        rotation=60, rotation_mode="anchor", color="#111827" if is_match else "#6B7280",
                        style="normal" if is_match else "italic")
            y0_t = t.get_window_extent(rend).transformed(inv).y0
            if floor is not None and y0_t < floor - 1e-6:   # an optional label may not lengthen the page
                t.remove()
                for ln in lead or []:
                    ln.remove()
                return False
            lows.append(y0_t)
            return True
        if W is None:
            for lx, lab, mx, is_match in sorted(entries, key=lambda e: e[0]):
                if last is not None and lx < last + min_dx:
                    lx = last + min_dx
                last = lx
                strain_label(lx, lab, mx, is_match)
        else:
            ms = sorted((e for e in entries if e[3]), key=lambda e: e[0])
            fixed = spread_labels([e[0] for e in ms], min_dx, xmin - off, xmax - off)
            for (_, lab, mx, _), lx in zip(ms, fixed):
                strain_label(lx, lab, mx, True)
            greys = sorted((e for e in entries if not e[3]), key=lambda e: grey_rank[e[0], e[1]])
            placed_s, dropped_s = fill_label_gaps(fixed, [(e[0], e[1]) for e in greys] if level < 1 else [], min_dx,
                                                  PRINT_DRIFT * min_dx)
            dropped_s += [e[1] for e in greys] if level >= 1 else []
            matched_floor = min(lows) if lows else None
            for lx, mx, lab in placed_s:
                if not strain_label(lx, lab, mx, False, floor=matched_floor):
                    dropped_s.append(lab)
            omitted["strain"] = len(dropped_s)
        # Where two or more ribbons meet one local gene, say so under it: a reader should not have to infer a shared
        # match from crossing ribbons. The count is of reference-gene rows the table counts, not of ribbons drawn.
        shared = {}
        for k, pid, _ in drawn:
            shared.setdefault(pid, set()).add(k)
        # Shared genes often sit next to each other, so these notes are stacked in rows rather than overprinted: each
        # one goes on the lowest row whose last note ends clear of it.
        note_w = None
        row_end = []
        note_pos = []   # (text, left, right, row), returned for tests
        note_h = 0.13
        multi = sorted((p for p, ks_here in shared.items() if len(ks_here) >= 2 and p in xpos), key=lambda p: xpos[p][0])
        for pid in (multi if W is None else []):   # at a print width the count goes to the footnote, off the ribbons
            a, b, _ = xpos[pid]
            cx = (a + b) / 2 + off
            txt = f"matches {len(shared[pid])} reference genes"
            if note_w is None:   # measure once; every note is the same length bar the digit
                probe = ax.text(0, 0, txt, fontsize=fs(6))
                bb = probe.get_window_extent(rend).transformed(inv)
                note_w = bb.x1 - bb.x0
                if W is not None:   # rows a full line apart at print size, so stacked notes cannot touch
                    note_h = (bb.y1 - bb.y0) * 1.25
                probe.remove()
            lo = cx - note_w / 2
            # a note must clear the last note on its row by a visible gap: two notes that merely did not overlap were drawn
            # flush, and read as one run-on line ("matches 2 reference genesmatches 9 reference genes")
            r = next((i for i, x_end in enumerate(row_end) if lo > x_end + 0.15 * note_w), len(row_end))
            if r == len(row_end):
                row_end.append(cx + note_w / 2)
            else:
                row_end[r] = cx + note_w / 2
            note_pos.append((txt, cx - note_w / 2, cx + note_w / 2, r))
            t = ax.text(cx, Y_A + H / 2 + 0.06 + r * note_h, txt,
                        ha="center", va="bottom", fontsize=fs(6), color="#6B7280")
            lows.append(t.get_window_extent(rend).transformed(inv).y0)
        ylab = min(lows + [Y_A - 0.5]) - 0.2
        seg_labels = []
        for s in seg:
            a, b = s["x0"] + off, s["x0"] + s["w"] + off
            node = re.match(r"(NODE_\d+)", s["contig"]); node = node.group(1) if node else s["contig"][:18]
            regs = [r for r in regions if r["contig"] == s["contig"] and r["end"] > s["lo"] and r["start"] < s["hi"]]
            alias = ", ".join(r["identity"].split(" / ")[-1] for r in regs if len(r["identity"].split(" / ")) == 4)
            if s.get("parts", 1) > 1:   # one of several parts of this contig
                extra = ", ".join(t for t in ("reversed" if s["flip"] else "", f"part {s['part']} of {s['parts']}") if t)
            else:
                extra = ", ".join(t for t in ("reversed" if s["flip"] else "", "part" if s["hi"] - s["lo"] < s["L"] else "") if t)
            in_core = s["contig"] == core_contig and core["end"] > s["lo"] and core["start"] < s["hi"]
            if partner and s["contig"] == core_contig:
                who = "fragment A, " + core["identity"].split(" / ")[-1]
            elif partner and s["contig"] == partner["contig"]:
                who = "fragment B, " + partner["identity"].split(" / ")[-1]
            else:
                # only the part holding the core region is called the core; another part of the core contig is named by
                # its own region, or by none
                who = "core, " + core["identity"].split(" / ")[-1] if in_core else (alias or "no antiSMASH region")
            if s["contig"] in named_by_contig:
                identity_parts = named_by_contig[s["contig"]]["identity"].split(" / ")
                node = identity_parts[1]
                who = identity_parts[2] + " / " + identity_parts[3] + "\nAMBIGUOUS"
            elif s["contig"] in ctx:
                who += "\ncontext only, not a rescue"
            if s["contig"] in secondary:
                who += "\nsecondary (35-50%)"
            if s["contig"] in single_gene:
                who += "\nsingle-gene find"
            s["caption"] = f"{node}{' (' + extra + ')' if extra else ''}\n{who}"
            shown = s["caption"]
            if level >= 2 and s["contig"] not in named_by_contig:   # shrink step 2: the contig name only, cut to 14 characters, and the region on one line
                shown = f"{node[:14]}\n{who.split(chr(10))[0]}"
            t = ax.text((a + b) / 2, ylab, shown, ha="center", va="top",
                        fontsize=fs(7.2), color="#374151", linespacing=1.3)
            bb = t.get_window_extent(rend).transformed(inv)
            seg_labels.append((t, bb.x0, bb.x1, bb.y1 - bb.y0, (a + b) / 2))
        step = max((h for *_, h, _ in seg_labels), default=0.5) + 0.12
        placed = []
        for t, x0, x1, h, cx in seg_labels:  # a label that would touch its neighbour drops one level
            lvl = 0
            while any(l == lvl and not (x1 + 0.3 < p0 or x0 - 0.3 > p1) for p0, p1, l in placed):
                lvl += 1
            placed.append((x0, x1, lvl))
            t.set_position((cx, ylab - lvl * step))
        # The isolate label sits left of the plot, level with the isolate row. Drawn above the row at xmin, it fell inside the
        # ribbon band whenever the isolate genes started at the left edge (seen on a candicidin-like map).
        shown_label = row_label or label
        if W is not None:
            if not row_label:   # a file-safe reference label (Genus_species_strain) reads as its name
                shown_label = label.replace("_", " ")
            # a long label wraps in the gutter (house rule 6 names run long); shrink step 3 narrows the gutter further
            shown_label = wrap_to_width(ax, rend, shown_label, (0.9 if level >= 3 else 1.5) * fig.dpi,
                                        fontsize=9, weight="bold")
        if "\n" in shown_label:   # a wrapped label grows upward from the row, clear of the gene labels hanging below it
            ax.text(xmin - 0.4, Y_A - H / 2 + 0.02, shown_label, fontsize=9, weight="bold", va="bottom", ha="right",
                    clip_on=False)
        else:
            ax.text(xmin - 0.4, Y_A, shown_label, fontsize=9, weight="bold", va="center", ha="right", clip_on=False)
        # the counts use split_display with this genome's locus tags, the rule the gene table uses, so the map footnote,
        # the table caption and the table's rows agree
        note = count_sentence(count_summary(rows, splits, core["identity"], {p["tag"] for p in prots.values()}),
                              core["identity"])
        if partner:  # one count per figure: the pair line carries the counts, the second line only what is not drawn
            note = (pair_note + "\n" if pair_note else "") + (
                f"{not_drawn} matches elsewhere in the genome are not drawn; see rggmci_pair_map.tsv" if not_drawn else
                "Every match to this reference lies in the two fragments drawn")
        elif not_drawn:
            # a sentence of its own: after "Of these, N were set aside", a trailing "; 2 more not drawn" read as part of it
            note += (f". {not_drawn} match{' found is' if not_drawn == 1 else 'es found are'} not drawn (flanking or unnamed reference genes, under {SECONDARY_MIN_ID:.0f}% identity, "
                     f"beyond {MAX_EXTRA} contigs" + (f", or {far} more than {REACH_KB:.0f} kb along a contig from the drawn genes"
                     if far else "") + "; see gap_rescue.tsv)")
        if trim is not None:
            note += (f". Both rows are cropped to the matched genes plus {trim:g} kb on each side; genes outside that window"
                     " are not drawn (the gene table lists every gene)")
        if ctx:
            # named, so a reader can check the contig; counted separately, so a context row can never be read as a rescue
            note += (". Context row" + ("s" if len(ctx) > 1 else "") + " for "
                     + ", ".join(f"{(re.match(r'NODE_\d+', c) or re.match(r'.{1,18}', c)).group(0)} "
                                 f"({n} match{'' if n == 1 else 'es'} not drawn)" for c, (_, _, n) in ctx.items())
                     + ": the genes around a match that this map does not draw, shown for context only. They are not"
                     " matched to a reference gene and are in no count on this figure")
        if any(s.get("parts", 1) > 1 for s in seg):
            note += ". A long stretch of a contig with no matched gene is cut out, and its length is printed at the cut"
        if named_here:
            n_other = sum(prots[p]["tag"] in other_refs for p in named_here)
            n_dom = sum(((gene_names or {}).get(prots[p]["tag"]) or {}).get("db") == "antiSMASH" for p in named_here)
            note += (f". Grey labels: {len(named_here)} strain gene{'s' if len(named_here) != 1 else ''} with no match to this "
                     "reference, named by protein search (NCBI BLASTp, or DIAMOND against Swiss-Prot or MIBiG; the commonest name "
                     "among the top 10 hits) and filled by function class; "
                     "a dashed outline marks a name used for both fatty-acid and polyketide enzymes. \"<database> N%\" is the mean "
                     "identity of the top 10 hits in that database (nr, ClusteredNR, Swiss-Prot or MIBiG)")
            if n_dom:   # names from the antiSMASH table (no protein search): say so, and that they carry no identity
                note += (f"; \"(antiSMASH)\" marks {n_dom} gene{'s' if n_dom != 1 else ''} with no protein-search name, named "
                         "instead by its first antiSMASH core-domain call or smCOG family, with no identity")
            if n_other:
                refs = sorted({other_refs[prots[p]["tag"]][0] for p in named_here if prots[p]["tag"] in other_refs})
                note += (f"; \"<name> ref N%\" is identity to a gene of another reference cluster matched to this same region "
                         f"in a separate map ({', '.join(refs)}; {n_other} gene{'s' if n_other != 1 else ''})")
            # house rule 3 (FIGURE_HOUSE_RULES.md): no claim-safety wording on the figure; that limit is in the receipt
        # drawn strain genes with no reference match whose name row did not bind to this genome's protein
        lost = getattr(gene_names, "unbound_tags", frozenset())
        left_out = sum(1 for pid in xpos if prots[pid]["tag"] in lost and not any(q == pid for _, q, _ in drawn))
        if left_out:
            note += (f". {left_out} protein-search name{'s were' if left_out != 1 else ' was'} left out because the protein searched "
                     "is not this genome's gene with that tag (tags are numbered per antiSMASH run)")
        if omitted["reference"] or omitted["strain"]:   # print width only: names left off for space are counted, never lost
            n_om = omitted["reference"] + omitted["strain"]
            note += (f". {n_om} gene name{'s are' if n_om != 1 else ' is'} not printed for space "
                     f"({omitted['reference']} reference, {omitted['strain']} strain); the gene table lists every gene")
        if W is not None and multi:   # print width: the shared-match notes, as one sentence instead of text on the ribbons
            per = collections.Counter(len(shared[p]) for p in multi)
            note += (". " + "; ".join(f"{n} strain gene{'s' if n != 1 else ''} each match{'' if n != 1 else 'es'} {k} reference "
                                      f"genes" for k, n in sorted(per.items()))
                     + " (" + ", ".join(prots[p]["tag"] for p in multi) + ")")
        if extra_drawn:   # ruling 813 legend sentence, on every map that draws a dashed band
            note += ". Dashed links show additional reference genes matched by the same isolate protein"
        if level >= 2:   # shrink step 2 shortened the segment captions; the receipt and gap_rescue.tsv keep full names
            note += ". Contig names under the rows are shortened to fit; gap_rescue.tsv gives them in full"
        if anc:
            note += ". Rows are lined up on the majority of matched genes"  # no anchor arrow (3 Oct: "why are they there?")
        ybot = ylab - (max((l for *_, l in placed), default=0) + 1) * step - 0.05
        # wrapped, so the footnote never runs past the drawing and widens the saved figure (the owner, 2 Oct: "wrap the long line
        # of text so the locus maps can be larger")
        import textwrap
        footnote = note   # returned unwrapped, so callers compare text, not line breaks
        if W is None:
            note = "\n".join(textwrap.fill(part, note_wrap) for part in note.split("\n"))
        else:
            span = ax.transData.transform([(xmin + 0.1, 0), (xmax, 0)])
            note = wrap_to_width(ax, rend, note, span[1][0] - span[0][0], fontsize=fs(6.8))
        if panel:   # a figure panel: the footnote goes to the caption (returned in res), not on the page
            ybar = ybot - 0.2
        else:
            nt = ax.text(xmin + 0.1, ybot, note, fontsize=fs(6.8), color="#4B5563", va="top")
        if panel:
            pass
        elif W is None:
            ybar = ybot - 0.3 - 0.25 * (note.count("\n") + 1)
        else:   # measured: at 8 pt a line is taller than the 0.25 units the screen layout allowed
            nb = nt.get_window_extent(rend).transformed(inv)
            ybar = nb.y0 - 0.35
        sb_y, moved_up = ybar, False
        if scale_bar_up:   # the caption line's right end, when no contig caption reaches it
            up = ylab - 0.12
            if not any(t.get_window_extent(rend).transformed(inv).x1 + 0.3 > xmax - 5.6
                       and t.get_window_extent(rend).transformed(inv).y1 > up - 0.45 for t, *_ in seg_labels):
                sb_y, moved_up = up, True
        sb_line, = ax.plot([xmax - 5.6, xmax - 0.6], [sb_y, sb_y], color="#111827", lw=1.2)
        sb_text = ax.text(xmax - 3.1, sb_y - 0.07, "5 kb", ha="center", va="top", fontsize=fs(7.5))
        if moved_up and panel and not key:   # nothing is left under the captions: end the page there
            y0, y1 = min(ybot, sb_text.get_window_extent(rend).transformed(inv).y0) - 0.15, top + 0.5
        else:
            y0, y1 = ybar - (0.75 if key else 0.35), top + 0.5
        ax.set_ylim(y0, y1)
        fig.set_size_inches(fig_w, MAP_HEIGHT_IN * (y1 - y0) / 7.3)  # grow the page, never squeeze the text
        if not key:   # a panel without its own key: the figure prints one shared colour bar and class legend
            res = {"dashed_links": extra_drawn, "footnote": footnote, "note_pos": note_pos, "named_here": named_here, "omitted": omitted,
                   "rows_y": (Y_V, Y_A), "cax": None, "gecco_drawn": gecco_drawn, "ref_gecco_drawn": ref_gecco_drawn, "scale_bar_moved_up": moved_up, "isolate_rows": (Y_A + H / 2, min(lows + [Y_A - H / 2]), xmin, xmax), "scale_bar": (sb_line, sb_text)}
            return fig, ax, rend, res
        if W is None:
            cax = ax.inset_axes([xmin + 0.1, ybar - 0.07, 0.2 * (xmax - xmin), 0.14], transform=ax.transData)
        else:   # at print width the bar keeps room for its 8 pt label: at least 1.6 in
            per_in = (xmax - xmin) / (ax.get_position().width * fig_w)
            cax = ax.inset_axes([xmin + 0.1, ybar - 0.07, max(0.2 * (xmax - xmin), 1.6 * per_in), 0.14],
                                transform=ax.transData)
        cb = fig.colorbar(ScalarMappable(norm=norm, cmap=cmap), cax=cax, orientation="horizontal")
        cb.set_label("Protein identity (%)", fontsize=fs(7.5), labelpad=2); cb.ax.tick_params(labelsize=fs(7))
        if W is not None:   # a narrow page: when the colour bar reaches the scale bar, the scale bar takes a line below
            y0 = drop_scale_bar_if_crowded(fig, ax, rend, cax, sb_line, sb_text, y0, y1, fig_w)
        if named_here:
            from matplotlib.patches import Patch
            present, unclear = key_classes(named_here)
            handles = [Patch(fc=CLASS_FILL[c], ec="#333333", lw=0.6, label=class_label(c)) for c in present]
            if unclear:
                handles.append(Patch(fc="white", ec="#333333", lw=0.6, ls="--", label=CLASS_UNCLEAR_LABEL))
            if handles and W is None:
                ax.legend(handles=handles, loc="lower center", bbox_to_anchor=(0.55, 0.0), fontsize=fs(6.5), frameon=False,
                          ncol=min(5, len(handles)), title="Genes not in the reference, by protein-search name",
                          title_fontsize=fs(7), handlelength=1.6)
            elif handles:
                y0 = place_class_legend(fig, ax, rend, cax, handles, xmin, xmax, ybar, y0, y1, fig_w, per_in, fs)
        res = {"dashed_links": extra_drawn, "footnote": footnote, "note_pos": note_pos, "named_here": named_here, "omitted": omitted,
               "rows_y": (Y_V, Y_A), "cax": cax, "gecco_drawn": gecco_drawn, "ref_gecco_drawn": ref_gecco_drawn, "scale_bar_moved_up": moved_up, "isolate_rows": (Y_A + H / 2, min(lows + [Y_A - H / 2]), xmin, xmax), "scale_bar": (sb_line, sb_text)}
        return fig, ax, rend, res

    if W is None:
        fig, ax, rend, res = _render(13.5)
        tight_w = None
    else:
        # draw at the print width: redraw until the saved (tight) figure is no wider than W, so nothing shrinks on the
        # page. Text sizes are absolute, so each pass only moves data, not type size.
        pad = 2 * float(plt.rcParams["savefig.pad_inches"])   # savefig(bbox_inches="tight") adds this to the width
        fitted, tried, under = False, [], []   # under: (width, level, fig_w) of every pass no wider than the column
        # Shrink only as far as needed, in this order (owner, 12 Oct): drop unmatched-gene names, then shorten segment
        # captions, then narrow the row-label gutter, and only then refuse.
        for level in range(4):
            fig_w, prev = W, None
            for _ in range(12):
                fig, ax, rend, res = _render(fig_w, level)
                fig.canvas.draw()
                tight_w = fig.get_tightbbox(fig.canvas.get_renderer()).width + pad
                if W * 0.96 <= tight_w <= W:   # never wider than the column: wider would print every text below 8 pt
                    fitted = True
                    break
                if tight_w <= W:
                    under.append((tight_w, level, fig_w))
                plt.close(fig)
                target = W * 0.985
                if prev and abs(fig_w - prev[0]) > 1e-6:   # secant step: part of the drawing does not scale with the canvas
                    slope = (tight_w - prev[1]) / (fig_w - prev[0])
                else:
                    slope = (tight_w - pad) / fig_w
                prev = (fig_w, tight_w)
                if slope < 0.05:
                    break
                fig_w = fig_w + (target - tight_w) / slope
                if fig_w < 1.0:   # what does not scale is wider than the column at this level
                    break
            tried.append(round(float(tight_w), 2))
            if fitted:
                break
        if not fitted and under and max(under)[0] >= 0.9 * W:
            # the search can step over the 4 % band when a label appears or disappears between two canvas widths: take the widest
            # pass that was no wider than the column (still never wider, so no text prints below 8 pt)
            tight_w, level, fig_w = max(under)
            fig, ax, rend, res = _render(fig_w, level)
            fig.canvas.draw()
            tight_w = fig.get_tightbbox(fig.canvas.get_renderer()).width + pad
            fitted = tight_w <= W
        if not fitted:
            raise ValueError(f"GAP_RESCUE_MAP_PRINT_WIDTH: could not fit the map to {W} in after every shrink step "
                             f"(widths {tried} in)")
        res["shrink_level"] = level
        # every text item on the page, at the size it prints: the canvas is no wider than W, so nothing is reduced
        sizes = [t.get_fontsize() for t in ax.texts] + [t.get_fontsize() for a_ in fig.axes for t in a_.texts]
        for a_ in fig.axes:
            sizes += [lab.get_fontsize() for lab in a_.get_xticklabels() + a_.get_yticklabels() if lab.get_text()]
            sizes += [a_.xaxis.label.get_fontsize()] if a_.xaxis.label.get_text() else []
        leg = ax.get_legend()
        if leg is not None:
            sizes += [t.get_fontsize() for t in leg.get_texts()] + [leg.get_title().get_fontsize()]
        res["min_font_pt"] = float(min(sizes) * W / max(tight_w, W))
        # collisions: label against label, and label against a gene row
        r_ = fig.canvas.get_renderer()
        bands = []
        for yy in res["rows_y"]:
            (bx0, by0), (bx1, by1) = ax.transData.transform([(xmin, yy - H / 2), (xmax, yy + H / 2)])
            bands.append((bx0, by0, bx1, by1))
        res["overlaps"] = text_overlaps(ax, r_, bands) + footer_overlaps(ax, res["cax"], r_)
        if res["min_font_pt"] < MIN_PRINT_PT - 1e-9:
            plt.close(fig)
            raise ValueError(f"GAP_RESCUE_MAP_PRINT_WIDTH: smallest text {res['min_font_pt']:.2f} pt at {W} in")
        if res["overlaps"]:
            plt.close(fig)
            raise ValueError(f"GAP_RESCUE_MAP_TEXT_OVERLAP: {len(res['overlaps'])} touching text pair(s) at {W} in; "
                             f"first: {res['overlaps'][:3]}")
    crop_boxes = saved_crop_boxes(fig, ax, res, dpi=300)
    fig.savefig(out_png, dpi=300, bbox_inches="tight", facecolor="white",
                metadata=savefig_metadata(out_png, "gap_rescue_locus_map"))
    if out_pdf:
        fig.savefig(out_pdf, bbox_inches="tight", facecolor="white",
                    metadata=savefig_metadata(out_pdf, "gap_rescue_locus_map"))
    if pdf_pages is not None:
        pdf_pages.savefig(fig, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    named_here = res["named_here"]
    ribbons = ribbon_record(drawn, ref, prots)
    out = {"contigs_drawn": list(dict.fromkeys(s["contig"] for s in seg)), "not_drawn": not_drawn, "link_drawn": link,
           "segments": [{"contig": s["contig"], "lo": s["lo"], "hi": s["hi"], "part": s.get("part", 1),
                         "parts": s.get("parts", 1), "flip": s["flip"], "caption": s.get("caption", "")} for s in seg],
           "split_gaps": sorted(pair_of), "split_layout_override": face_split_gene,
           "split_genes_without_own_gap_marker": unaligned_splits, "footnote": res["footnote"], "dashed_links": res["dashed_links"], "shared_notes": res["note_pos"], "ribbons": ribbons, "crop_boxes_px": crop_boxes,
           "flipped": {s["contig"]: s["flip"] for s in seg},
           "anchor": short(ref[anc[0]]) if anc else "", "anchor_contig": prots[anc[1]]["contig"] if anc else "",
           "blastp_named": sorted(prots[p]["tag"] for p in named_here),
           "key_classes": key_classes(named_here)[0], "key_class_unclear": key_classes(named_here)[1],
           "trim_kb": trim, "reference_kb": {"full": round(ref_full_len, 3), "shown": round(ref_len, 3)}}
    if gecco:
        out["gecco"] = dict(res.get("gecco_drawn", {}), binding=gecco.get("binding", {}))
    if ref_gecco:
        out["ref_gecco"] = dict(res.get("ref_gecco_drawn", {}), binding=ref_gecco.get("binding", {}))
    if scale_bar_up:
        out["scale_bar_moved_up"] = bool(res.get("scale_bar_moved_up"))
    if named_records:
        out["named_contig_contexts"] = named_records
    if W is not None:   # receipt fields for the print-width gate
        out.update({"print_width_in": W, "saved_width_in": round(float(tight_w), 3),
                    "min_font_pt": round(res["min_font_pt"], 2),
                    "text_overlaps": len(res["overlaps"]), "labels_omitted": res["omitted"],
                    "shrink_level": res["shrink_level"]})
    return out
