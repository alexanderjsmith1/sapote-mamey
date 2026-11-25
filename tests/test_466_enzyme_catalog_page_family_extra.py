"""cohort_enzyme_catalog_page --family-extra: a TSV keyed by family adds a plain-language entry, Pfam links (shown as
InterPro links) and data facts to each family; blank cells are left out, and *name* in an entry is drawn in italics.
Refusals: no family column, a family listed twice, a Pfam link without a PFnnnnn accession. Uses the synthetic cohort of
test_465_enzyme_catalog_page."""
import importlib.util
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("_t465_page", Path(__file__).with_name("test_465_enzyme_catalog_page.py"))
_t = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_t)
built, page_data, ecp, cec = _t.built, _t.page_data, _t.ecp, _t.cec  # built is the 465 card's pytest fixture

COLS = ["family", "what_it_is", "how_it_works", "in_clusters", "caution", "entry_status", "pfam_links", "genes_with_blastp",
        "median_blastp", "share_below_70", "share_core_or_within_2", "median_genes_to_core",
        "genes_in_regions_without_core", "most_distant", "blastp_pages"]


def _extra(root, rows, name="extra.tsv"):
    p = root / name
    p.write_text("\t".join(COLS) + "\n" + "".join("\t".join(r.get(c, "") for c in COLS) + "\n" for r in rows))
    return p


def test_extra_context_is_carried_and_drawn(built):
    root = built
    x = _extra(root, [
        dict(family="SMCOG1022: Beta-ketoacyl synthase", what_it_is="A ketosynthase like the *E. coli* FabB.",
             how_it_works="It joins acyl units.", in_clusters="Core of PKS.", caution="Also in fatty acid synthesis.",
             entry_status="citation_needed", pfam_links="ketoacyl-synt|PF00109; Ketoacyl-synt_C|PF02801",
             genes_with_blastp="2", median_blastp="70.5", share_below_70="0.50", share_core_or_within_2="1.00",
             median_genes_to_core="0", genes_in_regions_without_core="0",
             most_distant="W-1 / NODE_1 / region001 / BGC001 / k1 (61.0%)", blastp_pages="Family pages, page 1"),
        dict(family="ABC_tran", pfam_links="ABC_tran|PF00005"),
        dict(family="Not_in_catalog", what_it_is="x"),
    ])
    info = ecp.build(root / "cat", root / "p.html", family_extra=x)
    t = (root / "p.html").read_text()
    fams = page_data(t, "F")
    ks = fams["SMCOG1022: Beta-ketoacyl synthase"][12]
    assert ks["what_it_is"].startswith("A ketosynthase") and ks["pfam"] == [["ketoacyl-synt", "PF00109"], ["Ketoacyl-synt_C", "PF02801"]]
    assert ks["most_distant"] == ["W-1 / NODE_1 / region001 / BGC001 / k1 (61.0%)"] and ks["share_core_or_within_2"] == "1.00"
    abc = fams["ABC_tran"][12]
    assert abc == {"pfam": [["ABC_tran", "PF00005"]]}                       # blank cells are left out
    assert info["families_with_extra"] == 2 and info["family_extra_not_in_catalog"] == ["Not_in_catalog"]
    assert "https://www.ebi.ac.uk/interpro/entry/pfam/" in t and "function extraCtx" in t
    assert '<i>$1</i>' in t                                                    # *name* becomes italics in entries


def test_without_extra_the_family_record_is_unchanged(built):
    root = built
    ecp.build(root / "cat", root / "a.html")
    fams = page_data((root / "a.html").read_text(), "F")
    assert all(len(f) == 12 for f in fams.values())


@pytest.mark.parametrize("body,msg", [
    ("name\twhat_it_is\nX\ty\n", "needs a family column"),
    ("family\twhat_it_is\nABC_tran\ta\nABC_tran\tb\n", "listed twice"),
    ("family\tpfam_links\nABC_tran\tABC_tran|00005\n", "PFnnnnn"),
])
def test_family_extra_refusals(built, body, msg):
    root = built
    p = root / "bad.tsv"
    p.write_text(body)
    with pytest.raises(cec.CatalogError, match=msg):
        ecp.build(root / "cat", root / "bad.html", family_extra=p)
    assert not (root / "bad.html").exists()
