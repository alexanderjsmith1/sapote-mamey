#!/usr/bin/env python3
"""AS explorer v9: the AS domain explorer plus Locus maps v9 (drawn from the filed gap-rescue gene tables of BGC pages 2026-11-17,
ruling 696) and recorded-fact badges. Built from build_as_domain_explorer.py (DOMAIN_EXPLORER, 16 Nov); the domain part is unchanged.
Original description: one self-contained HTML page of every protein domain on the region genes of the sequenced
AS isolates, in the style of the AS enzyme groups page.

Reads (never writes) the AS enzyme catalog (AS Strain Master New/04 Gene clusters/AS enzyme catalog):
  ENZYME_GENES.tsv   one row per region gene: identity, family, category, domains (antiSMASH sec_met_domain hits),
                     region classes, BLASTp top-10 mean identity and rank-1 hit. Low-coverage contigs are already out.
  inputs/all_as_genomes_zip_of_record.tsv   the genomes and their Mamey packages
Domain text: Pfam 39.0 names, descriptions and clans (Tools/databases/pfam_clans_current_2026-11-10/Pfam-A.clans.tsv.gz);
TIGRFAM and antiSMASH domain descriptions from each package's _3_antismash_modules.csv; antiSMASH motif names from
each package's _3_antismash_motifs.csv; the category of each domain from the bundle's domain dictionary
(mamey/domain_reference.py, categorize()).
Strains named with --drop are left out of every table and map.
Writes "AS explorer.html", DOMAIN_SUMMARY.tsv and MAP_CHECK.tsv into a new --out-dir.
Run: python3 -B tools/build_as_explorer.py --genes ... --genomes ... --root ... --manifest ... --maps ... --pfam-clans ... --out-dir <new folder>
"""
import argparse, csv, gzip, importlib.util, json, os, re, statistics, sys
from collections import Counter, defaultdict
try:  # CSV formula-cell guard
    from mamey.csv_safety import SafeWriter
except ImportError:  # bare-script run: the bundle root is one level up
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from mamey.csv_safety import SafeWriter


def main(argv=None):
    sys.dont_write_bytecode = True
    csv.field_size_limit(max(csv.field_size_limit(), 10**9))
    ap = argparse.ArgumentParser(description="AS explorer: domain explorer plus Locus maps v9, one offline HTML page")
    ap.add_argument("--genes", required=True, help="enzyme catalog ENZYME_GENES.tsv")
    ap.add_argument("--genomes", required=True, help="TSV strain, genus, block, gene_context (path relative to --root)")
    ap.add_argument("--root", required=True, help="folder the gene_context paths are relative to")
    ap.add_argument("--manifest", required=True, help="LOCUS_MANIFEST.tsv (contig_edge, named, rggmci_high, gecco_clusters)")
    ap.add_argument("--maps", required=True, help="folder of gap-rescue map folders (gap_rescue_receipt.json, gene_table.tsv, gene_table_counts.tsv)")
    ap.add_argument("--pfam-clans", required=True, help="Pfam-A.clans.tsv.gz")
    ap.add_argument("--pfam-hmm", help="Pfam-A.hmm, read for NAME/ACC/DESC lines only (optional fallback)")
    ap.add_argument("--drop", default="", help="comma-separated strains to leave out")
    ap.add_argument("--out-dir", required=True, help="new folder for the page, DOMAIN_SUMMARY.tsv and MAP_CHECK.tsv")
    A = ap.parse_args(argv)
    if os.path.exists(A.out_dir): raise SystemExit(f"STOP: {A.out_dir} exists; use a new folder")
    W = A.root
    HERE = A.out_dir
    os.makedirs(HERE)
    TPL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "as_explorer_template.html")
    BUNDLE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    DROP = {x.strip() for x in A.drop.split(",") if x.strip()}
    BLOCK = {"Bee- and wasp-associated isolates": "Bee/wasp", "Moss study isolates": "Moss", "Attine-ant isolates": "Attine"}

    spec = importlib.util.spec_from_file_location("domain_reference", f"{BUNDLE}/mamey/domain_reference.py")
    domref = importlib.util.module_from_spec(spec); spec.loader.exec_module(domref)

    pfam, pfam_acc = {}, {}
    with gzip.open(A.pfam_clans, "rt") as fh:
        for acc, clan, cname, name, desc in csv.reader(fh, delimiter="\t"):
            pfam[name] = (acc, clan, cname, desc); pfam_acc[acc] = name

    genomes = [r for r in csv.DictReader(open(A.genomes, encoding="utf-8"), delimiter="\t") if r["strain"] not in DROP]
    asdesc, motifs, oldacc = defaultdict(Counter), set(), {}
    for r in genomes:
        pk = os.path.join(W, os.path.dirname(r["gene_context"])); s = r["strain"]
        for x in csv.DictReader(open(f"{pk}/{s}_3_antismash_modules.csv", encoding="utf-8")):
            if x["feature_type"] == "aSDomain" and x["domain"]:
                try:
                    d = (json.loads(x["detail_json"]).get("description") or [""])[0]
                except (ValueError, AttributeError):
                    d = ""
                if d: asdesc[x["domain"]][d] += 1
        for x in csv.DictReader(open(f"{pk}/{s}_domains.csv", encoding="utf-8")):   # Pfam accession of each Pfam hit, older names included
            if x["domain"] and x["pfam_acc"]: oldacc.setdefault(x["domain"], x["pfam_acc"].split(".")[0])
        mp = f"{pk}/{s}_3_antismash_motifs.csv"
        if os.path.exists(mp):
            motifs |= {x["motif"] for x in csv.DictReader(open(mp, encoding="utf-8")) if x["motif"]}

    # a Pfam name used by antiSMASH that Pfam 39.0 has renamed: found by its accession
    renamed = {d: pfam_acc[a] for d, a in oldacc.items() if d not in pfam and a in pfam_acc}
    # fallback: the full Pfam-A.hmm kept for BiG-SCAPE (OFFICIAL_DATA/ASSET_REGISTRY.tsv pfam_a_hmm), name and description lines only
    hmm, cur = {}, None
    with (open(A.pfam_hmm, encoding="utf-8", errors="replace") if A.pfam_hmm else open(os.devnull)) as fh:
        for line in fh:
            if line.startswith("NAME "): cur = line.split(None, 1)[1].strip(); hmm[cur] = ["", ""]
            elif line.startswith("ACC ") and cur: hmm[cur][0] = line.split(None, 1)[1].strip().split(".")[0]
            elif line.startswith("DESC ") and cur: hmm[cur][1] = line.split(None, 1)[1].strip()
    def pfam_of(d):
        if d in pfam: return pfam[d]
        if d in renamed: return pfam[renamed[d]]
        if d in hmm: return (hmm[d][0], "", "", hmm[d][1])
        return None

    MOTIF_TEXT = [(r"NRPS-A_a(\d+)", "Adenylation-domain core motif A{0} (antiSMASH NRPS/PKS motif)."),
                  (r"PKSI-(KS|AT-M|AT-mM|KR|DH|ER)_m(\d+)", "Type I PKS {0} domain motif {1} (antiSMASH NRPS/PKS motif)."),
                  (r"C(\d+)_(LCL|DCL|dual|starter)_.*", "Condensation-domain subtype motif C{0}, {1} type (antiSMASH NRPS/PKS motif)."),
                  (r"(?:after)?Cy(\d+)", "Heterocyclization-domain motif (antiSMASH NRPS/PKS motif)."),
                  (r"NRPS-E(\d+)", "Epimerization-domain motif E{0} (antiSMASH NRPS/PKS motif)."),
                  (r"NRPS-(?:before)?te(\d+)", "Thioesterase-region motif (antiSMASH NRPS/PKS motif).")]
    def motif_text(d):
        for pat, txt in MOTIF_TEXT:
            m = re.fullmatch(pat, d)
            if m: return txt.format(*m.groups()).replace("AT-M ", "AT (malonyl) ").replace("AT-mM ", "AT (methylmalonyl) ")
        return ""

    def library(d):
        if d in motifs: return "motif"
        if re.fullmatch(r"TIGR\d{5}", d): return "TIGRFAM"
        if pfam_of(d): return "Pfam"
        if d in asdesc or domref.is_curated(d): return "antiSMASH"
        return "other"

    regions, rix, fams, fix, cats, cix, orgs, oix = [], {}, [], {}, [], {}, [], {}
    def ix(lst, idx, v):
        if v not in idx: idx[v] = len(lst); lst.append(v)
        return idx[v]
    genes, dgenes, strains_seen = [], defaultdict(list), set()
    for r in csv.DictReader(open(A.genes, encoding="utf-8"), delimiter="\t"):
        if r["strain"] in DROP: continue
        strains_seen.add(r["strain"])
        doms = [d for d in r["domains"].split(";") if d]
        if not doms: continue
        p = r["region_identity"].split(" / ")
        if len(p) != 4 or not all(x.strip() for x in p):
            raise SystemExit(f"identity hold: {r['region_identity']!r}")
        ri = rix.get(r["region_identity"])
        if ri is None:
            ri = rix[r["region_identity"]] = len(regions)
            regions.append([p[0], p[1], p[2], p[3], r["products"], BLOCK.get(r["block"], r["block"]), r["genus"]])
        bl = float(r["blastp_top10_mean"]) if r["blastp_top10_mean"] else None
        tp = float(r["top_hit_pct"]) if r["top_hit_pct"] else None
        gi = len(genes)
        genes.append([ri, r["locus_tag"], int(r["aa_length"] or 0), ix(fams, fix, r["family"]), ix(cats, cix, r["category"]),
                      round(bl, 1) if bl is not None else None, ix(orgs, oix, r["top_hit_organism"]) if r["top_hit_organism"] else -1,
                      round(tp, 1) if tp is not None else None, r["top_hit_acc"], doms])
        for d in sorted(set(doms)): dgenes[d].append(gi)

    names = sorted(dgenes, key=lambda d: (-len(dgenes[d]), d.lower()))
    dix = {d: i for i, d in enumerate(names)}
    for g in genes: g[9] = sorted(dix[d] for d in set(g[9]))
    doms_out, rows = [], []
    for d in names:
        gs = dgenes[d]; lib = library(d)
        st = {regions[genes[i][0]][0] for i in gs}; rg = {genes[i][0] for i in gs}
        bl = [genes[i][5] for i in gs if genes[i][5] is not None]
        blocks = sorted({regions[genes[i][0]][5] for i in gs})
        acc, clan, cname, pdesc = pfam_of(d) or ("", "", "", "")
        adesc = asdesc[d].most_common(1)[0][0] if asdesc.get(d) else ""
        cat, ctx = domref.categorize(d, pdesc or adesc)
        desc = pdesc or adesc or (ctx if domref.is_curated(d) else "")
        src = (("Pfam 39.0" + (f", where it is named {renamed[d]}" if d in renamed else "")) if (d in pfam or d in renamed) else "Pfam-A.hmm kept for BiG-SCAPE") if pdesc else ("antiSMASH" if adesc else ("Sapote-Mamey domain dictionary" if desc else ""))
        if domref.is_curated(d) and not pdesc: desc, src = ctx, "Sapote-Mamey domain dictionary"
        if not desc and lib == "motif": desc, src = motif_text(d), "named from the antiSMASH motif profile"
        med = round(statistics.median(bl), 1) if bl else None
        below = round(sum(1 for x in bl if x < 70) / len(bl), 3) if bl else None
        doms_out.append([d, lib, desc, src, cat, len(gs), len(st), len(rg), med, below, acc, clan if clan != d else "", cname if clan != d else "", blocks])
        rows.append([d, lib, acc, clan, cname, cat, len(gs), len(st), len(rg), med if med is not None else "", below if below is not None else "", "; ".join(blocks), desc, src])

    with open(os.path.join(HERE, "DOMAIN_SUMMARY.tsv"), "w", newline="", encoding="utf-8") as fh:
        w = SafeWriter(fh, delimiter="\t")
        w.writerow(["domain", "library", "pfam_acc", "pfam_clan", "clan_name", "category", "genes", "strains", "regions", "median_blastp_top10", "share_genes_below_70", "blocks", "description", "description_source"])
        w.writerows(rows)
    # ---- v9: locus context, Locus maps v9 and badges -------------------------------------------------------------
    MAN = A.manifest
    MAPS = A.maps
    key2id = {}
    for r in csv.DictReader(open(A.genes, encoding="utf-8"), delimiter="\t"):
        if r["strain"] in DROP: continue
        p = r["region_identity"].split(" / "); key2id[(p[0], p[3])] = r["region_identity"]
        if r["region_identity"] not in rix:   # region with no domain-carrying gene: still a region of the thesis
            rix[r["region_identity"]] = len(regions); regions.append([p[0], p[1], p[2], p[3], r["products"], BLOCK.get(r["block"], r["block"]), r["genus"]])
    man = {r["identity"]: r for r in csv.DictReader(open(MAN, encoding="utf-8"), delimiter="\t")}
    gkey = {(regions[g[0]][0], regions[g[0]][3], g[1]): i for i, g in enumerate(genes)}
    loc = [None] * len(regions)
    for r in genomes:
        for line in open(os.path.join(W, r["gene_context"]), encoding="utf-8"):
            o = json.loads(line)
            if "bgc_id" not in o: continue
            rid = key2id.get((r["strain"], o["bgc_id"]))
            if rid is None: continue   # low-coverage contig left out of the catalog (ruling 625)
            ri = rix[rid]
            loc[ri] = [[c["locus_tag"], c["start"], c["end"], c["strand"], c["gene_kind"] or "", gkey.get((r["strain"], o["bgc_id"], c["locus_tag"]), -1)] for c in o["cds"]]
    missing_loc = [regions[i] for i, x in enumerate(loc) if x is None]
    if missing_loc: raise SystemExit(f"no gene context for {len(missing_loc)} regions, e.g. {missing_loc[0]}")
    badge = []
    for i, rg in enumerate(regions):
        m = man.get(" / ".join(rg[:4]))
        if m is None: raise SystemExit(f"region not in locus manifest: {' / '.join(rg[:4])}")
        badge.append([1 if m["contig_edge"].strip().lower() == "true" else 0, 1 if m["named"].strip() else 0,
                      1 if m["rggmci_high"].strip() else 0, 1 if m["gecco_clusters"].strip() else 0])
    maps, check = [], []
    for d in sorted(os.listdir(MAPS)):
        rc = os.path.join(MAPS, d, "gap_rescue_receipt.json")
        if not os.path.exists(rc): continue
        rec = json.load(open(rc, encoding="utf-8")); core = rec["core"]
        if core not in rix: raise SystemExit(f"map core not a catalog region: {core}")
        cnt = next(csv.DictReader(open(os.path.join(MAPS, d, "gene_table_counts.tsv"), encoding="utf-8"), delimiter="\t"))
        refs = []
        for t in csv.DictReader(open(os.path.join(MAPS, d, "gene_table.tsv"), encoding="utf-8"), delimiter="\t"):
            cds, locn = t["CDS"].strip(), t["Location"]
            st = "nf" if cds == "not found" else ("nc" if "not counted" in locn else ("core" if "(core)" in locn else "oc"))
            refs.append([t["Reference gene"], int(float(t["Reference size (aa)"] or 0)), t["Reference annotation"], "" if st == "nf" else cds,
                         (float(re.match(r"[\d.]+", t["Identity (%)"]).group(0)) if re.match(r"[\d.]+", t["Identity (%)"] or "") else None), st, locn, t["Contig"], t["Identity (%)"]])   # split genes read "63.7 / 52.7": first value drives line shade, text kept
        n_core = sum(1 for x in refs if x[5] == "core")
        ok = n_core == int(cnt["core"]) and len(refs) == int(cnt["reference_genes"])
        check.append([core, rec.get("reference_name", ""), cnt["reference_genes"], len(refs), cnt["core"], n_core, "OK" if ok else "MISMATCH"])
        maps.append([rix[core], rec.get("reference_name", ""), rec.get("reference", "").replace(".gbk", ""), {k: cnt[k] for k in cnt}, refs])
    with open(os.path.join(HERE, "MAP_CHECK.tsv"), "w", newline="", encoding="utf-8") as fh:
        w = SafeWriter(fh, delimiter="\t"); w.writerow(["locus", "reference", "reference_genes_counts_tsv", "reference_rows_drawn", "core_counts_tsv", "core_rows_drawn", "check"]); w.writerows(check)
    bad = [c for c in check if c[-1] != "OK"]
    if bad: raise SystemExit(f"{len(bad)} maps do not reproduce gene_table_counts.tsv, e.g. {bad[0]}")
    info = dict(genomes=len(strains_seen), genes=len(genes), domains=len(names), regions=len(regions), maps=len(maps),
                libs=dict(Counter(x[1] for x in doms_out)), catorder=domref.CAT_ORDER)
    data = json.dumps(dict(loc=loc, badge=badge, maps=maps, regions=regions, genes=genes, doms=doms_out, fams=fams, cats=cats, orgs=orgs, info=info),
                      ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    tpl = open(TPL, encoding="utf-8").read()
    assert tpl.count("__DATA__") == 1
    open(os.path.join(HERE, "AS explorer.html"), "w", encoding="utf-8").write(tpl.replace("__DATA__", data))
    sys.stdout.write(json.dumps({k: v for k, v in info.items() if k != "catorder"}) + " " + f"{os.path.getsize(os.path.join(HERE, 'AS explorer.html'))/1e6:.1f} MB" + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
