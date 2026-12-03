"""A find set aside only for its paralog count is kept when it sits beside a supported find in both gene orders.

Real case (AS-609, SF2768, BGC0001574): reference gene 1, an MFS transporter, matched ctg172_11 at 72%. Its reciprocal
best MIBiG hit was the reference itself. Reference genes 2 to 5 sat at ctg172_12 to ctg172_15 on the same strand, all
SUPPORTED. The genome held 18 other proteins matching reference gene 1, so the paralog count (>= 5) set it aside.
The kept find needs a neighbour that was already SUPPORTED, within 2 genes on the same contig and strand, whose
reference gene lies within 2 positions. A kept find does not keep its own neighbour.
"""
from mamey import ref_completion as rc

CORE = {"contig": "core", "start": 0, "end": 10000, "n": 1, "identity": "T / core / region001 / BGC001", "edge": "True"}


def _p(tag, contig, start, strand=1):
    p = {"tag": tag, "contig": contig, "start": start, "end": start + 900, "strand": strand or 1,
         "contig_len": 50000, "aa": "M" + "A" * 300, "kind": ""}
    p["source_strand"] = strand
    return p


def _run(block, family=(), paralogs=18, strands=None):
    """block: (tag, reference gene) pairs placed 1 kb apart on contig P, in that order; a tag of None leaves an
    unmatched genome gene in that slot. family: reference genes given `paralogs` extra genome matches."""
    strands = strands or {}
    prots = {"c1": _p("c1", "core", 1000)}
    rows = [{"reference_gene": 1, "name": "r1", "status": "PRESENT_IN_CORE", "best_protein": "c1"}]
    hits = []
    for i, (tag, ref_gene) in enumerate(block):
        name = tag or f"gap{i}"
        prots[name] = _p(name, "P", 1000 * i, strands.get(name, 1))
        if tag is None:
            continue
        rows.append({"reference_gene": ref_gene, "name": f"r{ref_gene}", "status": "MISSING_FOUND_CLEAR",
                     "best_protein": tag, "best_identity_pct": 72.0})
        hits.append({"qseqid": f"g{ref_gene:03d}", "sseqid": tag, "pident": 72.0, "qcovhsp": 95.0, "bitscore": 400.0})
    for ref_gene in family:
        for j in range(paralogs):
            x = f"x{ref_gene}_{j}"
            prots[x] = _p(x, f"other{ref_gene}_{j}", 5000)
            hits.append({"qseqid": f"g{ref_gene:03d}", "sseqid": x, "pident": 40.0, "qcovhsp": 90.0,
                         "bitscore": 200.0})
    summary = rc.partner_checks(rows, prots, hits, CORE, "BGC0000001")
    return {r["best_protein"]: r["partner_verdict"] for r in rows[1:]}, summary


def test_sf2768_like_family_member_beside_a_supported_block_is_kept():
    v, s = _run([("m", 2), ("k3", 3), ("k4", 4), ("k5", 5)], family=[2])
    assert v == {"m": "SUPPORTED", "k3": "SUPPORTED", "k4": "SUPPORTED", "k5": "SUPPORTED"}
    assert s["paralog_count_overridden_by_gene_order"] == 1


def test_a_kept_find_does_not_keep_its_neighbour():
    # genome order m0 m1 (gap) k: m1 is 2 genes from k and kept; m0 is 3 genes from k and only beside m1
    v, s = _run([("m0", 2), ("m1", 3), (None, 0), ("k", 4)], family=[2, 3])
    assert v["m1"] == "SUPPORTED"
    assert v["m0"] == "PARALOG_FAMILY"
    assert s["paralog_count_overridden_by_gene_order"] == 1


def test_a_reference_order_gap_of_three_is_not_kept():
    v, s = _run([("m", 2), ("k5", 5), ("k6", 6)], family=[2])
    assert v["m"] == "PARALOG_FAMILY"
    assert s["paralog_count_overridden_by_gene_order"] == 0
    v, s = _run([("m", 3), ("k5", 5), ("k6", 6)], family=[3])
    assert v["m"] == "SUPPORTED"


def test_a_neighbour_on_the_other_strand_does_not_keep_it():
    v, s = _run([("m", 2), ("k3", 3), ("k4", 4)], family=[2], strands={"m": -1})
    assert v["m"] == "PARALOG_FAMILY"
    assert s["paralog_count_overridden_by_gene_order"] == 0


def test_an_unknown_strand_does_not_keep_it():
    v, _s = _run([("m", 2), ("k3", 3), ("k4", 4)], family=[2], strands={"m": None})
    assert v["m"] == "PARALOG_FAMILY"


def test_more_than_two_genes_away_is_not_kept():
    v, _s = _run([("m", 2), (None, 0), (None, 0), ("k3", 3), ("k4", 4)], family=[2])
    assert v["m"] == "PARALOG_FAMILY"


def test_below_the_paralog_limit_nothing_changes():
    v, s = _run([("m", 2), ("k3", 3), ("k4", 4)], family=[2], paralogs=2)
    assert v["m"] == "SUPPORTED"
    assert s["paralog_count_overridden_by_gene_order"] == 0


def test_a_failed_reciprocal_test_is_never_kept():
    def search(*_a, **_k):  # queries are named by genome protein. t2 has no family hit, so it fails. t3, t4 pass (850 / 900)
        hits = [{"qseqid": q, "sseqid": "BGC0000999.1|x", "pident": 90.0, "bitscore": 900.0}
                for q in ("t2", "t3", "t4")]
        hits += [{"qseqid": q, "sseqid": "BGC0000001.1|x", "pident": 70.0, "bitscore": 850.0}
                 for q in ("t3", "t4")]
        return {"ok": True, "hits": hits}
    prots = {"c1": _p("c1", "core", 1000)}
    rows = [{"reference_gene": 1, "name": "r1", "status": "PRESENT_IN_CORE", "best_protein": "c1"}]
    hits = []
    for i, g in enumerate((2, 3, 4)):
        t = f"t{g}"
        prots[t] = _p(t, "P", 1000 * i)
        rows.append({"reference_gene": g, "name": f"r{g}", "status": "MISSING_FOUND_CLEAR", "best_protein": t,
                     "best_identity_pct": 72.0})
        hits.append({"qseqid": f"g{g:03d}", "sseqid": t, "pident": 72.0, "qcovhsp": 95.0, "bitscore": 400.0})
    for j in range(18):
        prots[f"x{j}"] = _p(f"x{j}", f"o{j}", 5000)
        hits.append({"qseqid": "g002", "sseqid": f"x{j}", "pident": 40.0, "qcovhsp": 90.0, "bitscore": 200.0})
    s = rc.partner_checks(rows, prots, hits, CORE, "BGC0000001", mibig_db="db", search=search)
    v = {r["best_protein"]: r["partner_verdict"] for r in rows[1:]}
    assert v["t2"] == "PARALOG_FAMILY"
    assert v["t3"] == "SUPPORTED"
    assert s["paralog_count_overridden_by_gene_order"] == 0
