"""Card 466_biosample_accession_resolved_by_esearch: tools/resolve_reference_metadata.py resolves a
BioSample accession to its UID with esearch <accession>[accn] before efetch, and refuses a reply whose
accession differs from the one asked for.

Why: efetch db=biosample given an accession string reads only its digits as the UID. For a DDBJ (SAMD)
or EBI (SAME) accession that is an unrelated NCBI (SAMN) record. On 13 Nov 2026, efetch id=SAMD00245448
returned SAMN00245448 (Oryza sativa, strain "NE0184") instead of Streptomyces rubiginosohelvolus JCM 4415,
and efetch id=SAMD00253136 returned SAMN00253136 (human metagenome, isolation source "introitus") for
Pseudonocardia halophobica VKM Ac-1069. The strain gate only catches this when a strain is known; with
no /strain on the record and none expected, the wrong record's values were assigned.
No network: _http_get is routed to fixtures."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import resolve_reference_metadata as m  # noqa: E402

# A SOURCE feature with a DDBJ BioSample cross-reference and NO /strain: the strain gate has nothing to compare.
GB_SAMD_NO_STRAIN = (
    "LOCUS       BSFQ01000001   1 bp    DNA     linear   CON\n"
    "FEATURES             Location/Qualifiers\n"
    "     source          1..100\n"
    '                     /organism="Pseudonocardia halophobica"\n'
    '                     /db_xref="BioSample:SAMD00253136"\n'
    "     gene            1..1000\n"
)
GB_SAMD_WITH_STRAIN = GB_SAMD_NO_STRAIN.replace(
    '                     /db_xref', '                     /strain="VKM Ac-1069"\n                     /db_xref')
# What NCBI really holds for SAMD00253136 (UID 99000001 here; synthetic): no source, geo 'not applicable'.
BS_RIGHT = """<BioSampleSet><BioSample accession="SAMD00253136" id="99000001">
 <Attributes>
  <Attribute harmonized_name="strain">VKM Ac-1069</Attribute>
  <Attribute harmonized_name="geo_loc_name">not applicable</Attribute>
  <Attribute harmonized_name="type-material">type strain of Pseudoamycolata halophobica</Attribute>
 </Attributes>
</BioSample></BioSampleSet>"""
# What the digits-only efetch returns: an unrelated SAMN record (shape of SAMN00253136).
BS_WRONG = """<BioSampleSet><BioSample accession="SAMN00253136" id="253136">
 <Attributes>
  <Attribute harmonized_name="isolation_source">introitus</Attribute>
  <Attribute harmonized_name="geo_loc_name">USA</Attribute>
 </Attributes>
</BioSample></BioSampleSet>"""


def esearch(*uids):
    return json.dumps({"esearchresult": {"count": str(len(uids)), "idlist": list(uids)}})


def _route(monkeypatch, table):
    """Route _http_get by URL substring, first match wins; refuse anything unrouted."""
    calls = []

    def fake(url, timeout=30):
        calls.append(url)
        for key, body in table.items():
            if key in url:
                return body
        raise AssertionError(f"unrouted URL in test: {url}")
    monkeypatch.setattr(m, "_http_get", fake)
    monkeypatch.setattr(m.time, "sleep", lambda *_: None)
    return calls


def test_samd_accession_is_resolved_by_esearch_before_efetch(monkeypatch):
    calls = _route(monkeypatch, {"efetch.fcgi?db=nuccore": GB_SAMD_WITH_STRAIN,
                                 "esearch.fcgi": esearch("99000001"),
                                 "db=biosample&id=99000001": BS_RIGHT})
    r = m.resolve("BSFQ01000001.1", expected_strain="VKM Ac-1069")
    assert any("esearch.fcgi" in c and "SAMD00253136%5Baccn%5D" in c for c in calls)
    assert not any("efetch.fcgi" in c and "id=SAMD" in c for c in calls)   # never efetch by accession string
    assert r["checked_biosample"] == "SAMD00253136"
    assert r["type_material"] == "type strain of Pseudoamycolata halophobica"
    assert r["country"] == "not applicable"                                 # deposited null kept verbatim
    assert r["isolation_source"] == "Not recorded"


def test_empty_strain_gate_never_takes_another_records_values(monkeypatch):
    """No /strain on the record and none expected: before this card, the wrong SAMN record's values
    ('introitus', 'USA') were assigned. Now the accession check refuses them."""
    _route(monkeypatch, {"efetch.fcgi?db=nuccore": GB_SAMD_NO_STRAIN,
                         "esearch.fcgi": esearch("253136"),       # as if esearch had resolved wrongly too
                         "db=biosample&id=253136": BS_WRONG})
    r = m.resolve("BSFQ01000001.1")
    assert "BIOSAMPLE_ACCESSION_MISMATCH" in r["unresolved"]
    assert "SAMD00253136" in r["unresolved"] and "SAMN00253136" in r["unresolved"]
    assert r["isolation_source"] == "Not recorded" and r["country"] == "Not recorded"
    assert "introitus" not in json.dumps(r) and r["type_material"] == ""
    assert r["checked_biosample"] == "SAMD00253136"


def test_accession_with_no_record_is_reported_not_guessed(monkeypatch):
    _route(monkeypatch, {"efetch.fcgi?db=nuccore": GB_SAMD_NO_STRAIN, "esearch.fcgi": esearch()})
    r = m.resolve("BSFQ01000001.1")
    assert "BIOSAMPLE_NOT_FOUND" in r["unresolved"]
    assert r["isolation_source"] == "Not recorded" and r["type_material"] == ""


def test_more_than_one_hit_is_an_error(monkeypatch):
    _route(monkeypatch, {"esearch.fcgi": esearch("1", "2")})
    with pytest.raises(RuntimeError, match="returned 2 BioSamples"):
        m.biosample_uid("SAMD00253136")


def test_unparseable_esearch_is_an_error(monkeypatch):
    _route(monkeypatch, {"esearch.fcgi": "<html>Temporarily unavailable</html>"})
    with pytest.raises(RuntimeError, match="not parseable"):
        m.biosample_uid("SAME7321367")


def test_numeric_uid_from_elink_needs_no_esearch(monkeypatch):
    calls = _route(monkeypatch, {"esearch.fcgi": esearch("0")})
    assert m.biosample_uid("16066224") == "16066224" and calls == []
    assert m.biosample_uid("") == ""


def test_main_writes_the_mismatch_into_the_table(monkeypatch, tmp_path):
    _route(monkeypatch, {"efetch.fcgi?db=nuccore": GB_SAMD_NO_STRAIN,
                         "esearch.fcgi": esearch("253136"), "db=biosample&id=253136": BS_WRONG})
    out = tmp_path / "t.tsv"
    assert m.main(["--accessions", "BSFQ01000001.1", "--out", str(out)]) == 0
    head, row = out.read_text().splitlines()[:2]
    d = dict(zip(head.split("\t"), row.split("\t")))
    assert "BIOSAMPLE_ACCESSION_MISMATCH" in d["unresolved_issue"]
    assert d["isolation_source"] == "Not recorded" and d["checked_biosample"] == "SAMD00253136"
