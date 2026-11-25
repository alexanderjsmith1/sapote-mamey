"""v9.7.466: tools/build_as_explorer.py builds one offline page: the AS domain explorer plus Locus maps v9 (gap-rescue maps
drawn from filed gene tables) and recorded-fact badges. Synthetic data only (AS-971); Pfam names are made up (DomA, DomB)."""
from pathlib import Path
import csv, gzip, json, re, subprocess, sys

TOOL = Path(__file__).resolve().parents[1] / "tools/build_as_explorer.py"
GENE_HDR = ["strain", "genus", "block", "region_identity", "gene_identity", "locus_tag", "aa_length", "family", "smcog_subtype_token",
            "category", "category_before_override", "override", "gene_kind", "domains", "products", "blastp_top10_mean", "blastp_hold",
            "top_hit_acc", "top_hit_organism", "top_hit_pct", "top_hit_def"]
R1 = "AS-971 / NODE_1_length_50000_cov_10.0 / region001 / BGC001"
R2 = "AS-971 / NODE_2_length_20000_cov_10.0 / region001 / BGC002"


def _tsv(p, hdr, rows):
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", newline="") as fh:
        w = csv.writer(fh, delimiter="\t", lineterminator="\n"); w.writerow(hdr); w.writerows(rows)


def _fixture(t, core_count="1"):
    def g(rid, lt, doms, bl):
        return ["AS-971", "Testgenus", "Moss study isolates", rid, f"{rid} / {lt}", lt, "300", "famX", "", "other", "", "", "", doms, "NRPS", bl, "", "WP_1", "Testorg", "70", "x"]
    _tsv(t / "genes.tsv", GENE_HDR, [g(R1, "ctg1_1", "DomA;DomB", "65.0"), g(R1, "ctg1_2", "DomA", "90.0"), g(R2, "ctg2_1", "DomB", "")])
    pk = t / "root" / "pkg"; pk.mkdir(parents=True)
    with open(pk / "AS-971_gene_context.jsonl", "w") as fh:
        fh.write(json.dumps({"schema_version": "gene_context/1.0"}) + "\n")
        fh.write(json.dumps({"bgc_id": "BGC001", "cds": [
            {"locus_tag": "ctg1_1", "contig": "NODE_1_length_50000_cov_10.0", "start": 100, "end": 1000, "strand": 1, "gene_kind": "biosynthetic"},
            {"locus_tag": "ctg1_2", "contig": "NODE_1_length_50000_cov_10.0", "start": 1100, "end": 2000, "strand": -1, "gene_kind": ""},
            {"locus_tag": "ctg1_3", "contig": "NODE_1_length_50000_cov_10.0", "start": 2100, "end": 2500, "strand": 1, "gene_kind": "transport"}]}) + "\n")
        fh.write(json.dumps({"bgc_id": "BGC002", "cds": [
            {"locus_tag": "ctg2_1", "contig": "NODE_2_length_20000_cov_10.0", "start": 5, "end": 905, "strand": 1, "gene_kind": ""}]}) + "\n")
    with open(pk / "AS-971_3_antismash_modules.csv", "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["feature_type", "domain", "detail_json"])
    with open(pk / "AS-971_domains.csv", "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["domain", "pfam_acc"]); w.writerow(["DomA", "PF99991.1"])
    _tsv(t / "genomes.tsv", ["strain", "genus", "block", "gene_context"], [["AS-971", "Testgenus", "Moss study isolates", "pkg/AS-971_gene_context.jsonl"]])
    with gzip.open(t / "clans.tsv.gz", "wt") as fh:
        fh.write("PF99991\tCL9999\tTestclan\tDomA\tTest domain A\nPF99992\t\t\tDomB\tTest domain B\n")
    _tsv(t / "manifest.tsv", ["identity", "contig_edge", "named", "rggmci_high", "gecco_clusters"],
         [[R1, "True", "yes", "", "c1"], [R2, "False", "", "yes", ""]])
    m = t / "maps" / "AS-971_BGC001_testcluster"; m.mkdir(parents=True)
    (m / "gap_rescue_receipt.json").write_text(json.dumps({"core": R1, "reference_name": "testcluster", "reference": "BGC9999999.gbk"}))
    _tsv(m / "gene_table_counts.tsv", ["reference_genes", "core", "core_proteins", "clear", "ambiguous", "not_found", "other", "set_aside", "split", "shared_weaker", "core_crossing"],
         [["4", core_count, "1", "1", "0", "1", "0", "0", "0", "1", "0"]])
    _tsv(m / "gene_table.tsv", ["CDS", "Size (aa)", "Protein family (antiSMASH)", "Reference gene", "Reference size (aa)", "Local/reference size ratio",
                                "Reference annotation", "Identity (%)", "Location", "Contig", "Start", "End", "Strand", "Position note"],
         [["ctg1_1", "300", "", "refA", "310", "0.97", "synthase", "62.5", "BGC001, NODE_1 (core)", "NODE_1_length_50000_cov_10.0", "100", "1000", "+", ""],
          ["ctg9_4", "200", "", "refB", "210", "0.95", "oxidase", "55.0 / 41.0", "NODE_9, no antiSMASH region, other contig", "NODE_9", "1", "600", "+", ""],
          ["ctg1_2", "300", "", "refC", "290", "1.03", "synthase", "30.1", "matched more strongly to refA; not counted here", "NODE_1_length_50000_cov_10.0", "1100", "2000", "-", ""],
          ["not found", "", "", "refD", "150", "", "regulator", "", "not found", "", "", "", "", ""]])
    return t


def _run(t, out="out"):
    return subprocess.run([sys.executable, str(TOOL), "--genes", t / "genes.tsv", "--genomes", t / "genomes.tsv", "--root", t / "root",
                           "--manifest", t / "manifest.tsv", "--maps", t / "maps", "--pfam-clans", t / "clans.tsv.gz", "--out-dir", t / out],
                          capture_output=True, text=True, timeout=120)


def _data(t):
    html = (t / "out" / "AS explorer.html").read_text()
    assert "__DATA__" not in html
    return json.loads(re.search(r"const D = (\{.*?\});\n", html, re.S).group(1).replace("<\\/", "</"))


def test_builds_page_with_maps_badges_and_context(tmp_path):
    t = _fixture(tmp_path); r = _run(t)
    assert r.returncode == 0, r.stderr
    D = _data(t)
    regions = [" / ".join(x[:4]) for x in D["regions"]]
    assert sorted(regions) == sorted([R1, R2])
    i1 = regions.index(R1)
    assert [g[0] for g in D["loc"][i1]] == ["ctg1_1", "ctg1_2", "ctg1_3"]          # every CDS, catalogue genes or not
    assert D["loc"][i1][2][5] == -1 and D["loc"][i1][0][5] >= 0                    # ctg1_3 has no domain-carrying catalogue row
    assert D["badge"][i1] == [1, 1, 0, 1] and D["badge"][regions.index(R2)] == [0, 0, 1, 0]
    (mi, name, ref, counts, refs), = D["maps"]
    assert mi == i1 and name == "testcluster" and ref == "BGC9999999"
    assert [x[5] for x in refs] == ["core", "oc", "nc", "nf"]
    assert refs[1][4] == 55.0 and refs[1][8] == "55.0 / 41.0"                      # split-gene identity: first value shades, text kept
    chk = list(csv.DictReader(open(t / "out" / "MAP_CHECK.tsv"), delimiter="\t"))
    assert [c["check"] for c in chk] == ["OK"]


def test_stops_when_map_does_not_reproduce_its_counts(tmp_path):
    t = _fixture(tmp_path, core_count="2"); r = _run(t)
    assert r.returncode != 0 and "do not reproduce gene_table_counts" in (r.stderr + r.stdout)


def test_stops_when_out_dir_exists(tmp_path):
    t = _fixture(tmp_path); (t / "out").mkdir(); r = _run(t)
    assert r.returncode != 0 and "exists" in (r.stderr + r.stdout)


def test_stops_when_region_missing_from_manifest(tmp_path):
    t = _fixture(tmp_path)
    _tsv(t / "manifest.tsv", ["identity", "contig_edge", "named", "rggmci_high", "gecco_clusters"], [[R1, "True", "", "", ""]])
    r = _run(t)
    assert r.returncode != 0 and "not in locus manifest" in (r.stderr + r.stdout)
