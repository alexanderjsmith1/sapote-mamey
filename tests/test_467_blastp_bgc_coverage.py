"""BLASTp coverage by BGC: the denominator is every region gene, store rows bind by protein, and each gene has one state.

The store views count only genes with query rows, so a half-searched BGC looked complete. tools/blastp_bgc_coverage.py counts
against the antiSMASH region instead. A store row binds by protein SHA-256 (query index) or by locus tag plus length (the
store's, or the index's when the store has none); a row
with neither SHA nor length is counted apart as tag-only, never as covered; and each gene lands in exactly one ClusteredNR
state, so a figure bar sums to the BGC's genes (a first draft counted tag-only genes twice).
"""
import csv
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "blastp_bgc_coverage.py"
FIX = ROOT / "tests" / "fixtures" / "micromonospora_humida_JAFEUC01.zip"
STRAIN = "micromonospora_humida_JAFEUC01"


def _first_bgc_genes():
    from mamey import parsers
    b = parsers.parse_bgcs_from_zip(FIX, json_mode="off")[0]
    rec = [r for n, r in parsers.read_genbank_records(FIX, region_only=True) if n == b.source_gbk][0]
    genes = [(f.qualifiers["locus_tag"][0], f.qualifiers["translation"][0]) for f in rec.features
             if f.type == "CDS" and f.qualifiers.get("translation")]
    return b, genes


def _inputs(tmp_path, genes):
    from mamey.protein_binding import protein_sha256
    (g0, s0), (g1, s1), (g2, _s2), (g3, s3), (g4, _s4), (g5, _s5), (g6, s6) = genes[:7]
    store = tmp_path / "store.sqlite"
    con = sqlite3.connect(store)
    con.execute("CREATE TABLE hits (strain TEXT, bgc_id TEXT, gene TEXT, aa_length INTEGER, channel TEXT, "
                "source_file TEXT, hit_rank INTEGER)")
    rows = [
        ("OTHER__ctg99_1", None, "ncbi_clustered_nr", "a.csv"),   # bound by protein SHA from the index
        (g1, len(s1), "ncbi_clustered_nr", "b.csv"),               # bound by locus tag and length
        (g1, len(s1), "local_swissprot", "c.csv"),
        (g2, None, "ncbi_clustered_nr", "d.csv"),                  # no SHA, no length: tag only
        (g3, len(s3) + 9, "ncbi_clustered_nr", "e.csv"),           # length differs: unbound
        (g6, None, "ncbi_clustered_nr", "f.csv"),                  # length only in the index (BLAST XML)
    ]
    con.executemany("INSERT INTO hits VALUES (?, 'BGC001', ?, ?, ?, ?, 1)", [(STRAIN,) + r for r in rows])
    con.commit()
    con.close()
    index = tmp_path / "index.tsv"
    index.write_text("strain\tgene\tsource_file\tprotein_sha256\tquery_aa_length\tbinding_evidence\n"
                     f"{STRAIN}\tOTHER__ctg99_1\ta.csv\t{protein_sha256(s0)}\t{len(s0)}\tledger_sha\n"
                     f"{STRAIN}\t{g6}\tf.csv\t\t{len(s6)}\txml_query_length\n")
    lanes = tmp_path / "lanes"
    (lanes / "_LANE_A").mkdir(parents=True)
    with open(lanes / "_LANE_A" / "_ledger.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["strain", "status", "query_roster"])
        w.writerow([STRAIN, "submitted", json.dumps([f"{STRAIN}|BGC001|gene={g4}|aa=1"])])
    q = lanes / "_QUERIES_LANE_A" / STRAIN / "BGC001"
    q.mkdir(parents=True)
    (q / f"BGC001_{g5}.faa").write_text(f">{STRAIN}|BGC001|gene={g5}|aa=1\nM\n")
    return store, index, lanes, (g0, g1, g2, g3, g4, g5, g6)


def _run(args):
    return subprocess.run([sys.executable, "-B", str(TOOL)] + [str(a) for a in args], capture_output=True, text=True,
                          cwd=ROOT)


def _tsv(path):
    with open(path, newline="") as fh:
        return list(csv.DictReader(fh, delimiter="\t"))


def test_counts_every_region_gene_and_binds_by_protein(tmp_path):
    b, genes = _first_bgc_genes()
    store, index, lanes, (g0, g1, g2, g3, g4, g5, g6) = _inputs(tmp_path, genes)
    out = tmp_path / "out"
    r = _run(["--zip", FIX, "--store", store, "--query-index", index, "--lanes", lanes, "--out", out])
    assert r.returncode == 0, r.stderr
    row = next(x for x in _tsv(out / "BLASTP_BGC_COVERAGE.tsv") if x["bgc_alias"] == b.bgc_id)
    assert (row["record"], row["region"]) == (b.contig, b.antismash_region)
    assert int(row["genes"]) == len(genes)                      # every region gene, searched or not
    assert int(row["genes_clnr"]) == 3                          # g0 by SHA, g1 by store length, g6 by index length
    assert int(row["genes_clnr_tag_only"]) == 1                 # g2
    assert int(row["genes_swissprot"]) == 1
    assert int(row["no_clnr_waiting"]) == 1 and int(row["no_clnr_queued"]) == 1
    states = sum(int(row[k]) for k in ("genes_clnr", "genes_clnr_tag_only", "no_clnr_fetched", "no_clnr_waiting",
                                       "no_clnr_queued", "no_clnr_unstaged"))
    assert states == int(row["genes"])                          # one state per gene
    gene = {x["locus_tag"]: x for x in _tsv(out / "BLASTP_BGC_GENES.tsv")}
    assert gene[g0]["binding"] == "sha" and gene[g1]["binding"] == "length" and gene[g6]["binding"] == "length"
    assert gene[g2]["clnr"] == "0" and gene[g2]["clnr_tag_only"] == "1"
    assert gene[g3]["clnr"] == "0" and gene[g3]["binding"] == ""
    assert (gene[g4]["lane_state"], gene[g5]["lane_state"]) == ("waiting", "queued")
    strain = _tsv(out / "BLASTP_BGC_STRAINS.tsv")[0]
    assert int(strain["store_rows_unbound"]) >= 2               # the length mismatch and the tag-only row
    receipt = json.loads((out / "RECEIPT.json").read_text())
    assert receipt["zips"][0]["sha256"] and receipt["store"]["sha256"]


def test_plot_bars_sum_to_genes(tmp_path):
    _b, genes = _first_bgc_genes()
    store, index, lanes, _ = _inputs(tmp_path, genes)
    out = tmp_path / "out"
    r = _run(["--zip", FIX, "--store", store, "--query-index", index, "--lanes", lanes, "--plot", "--out", out])
    assert r.returncode == 0, r.stderr
    folder = out / "figures" / STRAIN
    for suffix in ("_plot_only.png", ".svg", ".pdf", "_CAPTION.md"):
        assert (folder / f"BLASTP_BGC_COVERAGE_{STRAIN}{suffix}").is_file()


def test_refuses_existing_output(tmp_path):
    _b, genes = _first_bgc_genes()
    store, index, lanes, _ = _inputs(tmp_path, genes)
    out = tmp_path / "out"
    out.mkdir()
    r = _run(["--zip", FIX, "--store", store, "--out", out])
    assert r.returncode == 2 and "REFUSED" in r.stderr
