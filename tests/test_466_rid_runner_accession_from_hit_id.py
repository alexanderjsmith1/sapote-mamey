"""ClusteredNR RID runner: a hit with an <id> but no <accession> is read, with the accession taken from the id.

Synthetic BLAST XML2 only; no network calls."""
import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "tools/blastp_crawl/nr_rid_runner.py"
TITLE = "AS-683|NODE_78|region001|NRPS|ctg78_3"


def runner(tmp_path, monkeypatch):
    monkeypatch.setenv("SAPOTE_WORKSPACE_ROOT", str(tmp_path))
    monkeypatch.setenv("RID_DATABASE", "nr_cluster_seq")
    monkeypatch.setenv("RID_QUERIES", "_QUERIES_T")
    monkeypatch.setenv("RID_BASE", "_LANE_T")
    spec = importlib.util.spec_from_file_location("rid_runner_466_acc", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def hit(num, descr, bits):
    return (f"<Hit><num>{num}</num><description><HitDescr>{descr}</HitDescr></description><len>148</len><hsps><Hsp>"
            f"<num>1</num><bit-score>{bits}</bit-score><score>1</score><evalue>1e-50</evalue><identity>90</identity>"
            f"<positive>100</positive><align-len>100</align-len><gaps>0</gaps></Hsp></hsps></Hit>")


def xml(*hits):
    return ('<?xml version="1.0"?><BlastXML2 xmlns="http://www.ncbi.nlm.nih.gov"><BlastOutput2><report><Report>'
            f"<results><Results><search><Search><query-title>{TITLE}</query-title><query-len>144</query-len>"
            f"<hits>{''.join(hits)}</hits></Search></search></Results></results></Report></report></BlastOutput2></BlastXML2>")


FULL = "<id>ref|WP_345498989.1|</id><accession>WP_345498989</accession><title>Rv1443c family protein [Nocardia callitridis]</title><taxid>648753</taxid><sciname>Nocardia callitridis</sciname>"


def test_hit_with_id_only_is_read_with_the_accession_from_the_id(tmp_path, monkeypatch):
    mod = runner(tmp_path, monkeypatch)
    rows = mod.parse_xml2(xml(hit(1, FULL, 200), hit(2, "<id>ref|WP_330955914.1|</id>", 190)), "AS-683", "BGC001", {})
    assert [r[7] for r in rows] == ["WP_345498989", "WP_330955914"]
    assert [r[6] for r in rows] == [1, 2]
    assert rows[1][8] == "" and rows[1][9] == ""          # organism and title stay blank
    assert rows[0][8] == "Nocardia callitridis"


def test_hit_with_no_accession_and_no_usable_id_still_stops_the_read(tmp_path, monkeypatch):
    mod = runner(tmp_path, monkeypatch)
    for descr in ("<id>WP_330955914.1</id>", "<title>no id at all</title>", "<id></id>"):
        with pytest.raises(mod.RetrievalUnverified, match="Hit missing required result field"):
            mod.parse_xml2(xml(hit(1, FULL, 200), hit(2, descr, 190)), "AS-683", "BGC001", {})


def test_an_existing_accession_is_never_replaced(tmp_path, monkeypatch):
    mod = runner(tmp_path, monkeypatch)
    descr = "<id>ref|WP_999999999.1|</id><accession>WP_111111111</accession>"
    rows = mod.parse_xml2(xml(hit(1, descr, 200)), "AS-683", "BGC001", {})
    assert rows[0][7] == "WP_111111111"


@pytest.mark.parametrize("hid, acc", [("ref|WP_330955914.1|", "WP_330955914"), ("gb|MBT1234567.1|", "MBT1234567"),
                                      ("emb|CAB12345.2|", "CAB12345"), ("ref|WP_000000001|", "WP_000000001")])
def test_id_forms(tmp_path, monkeypatch, hid, acc):
    mod = runner(tmp_path, monkeypatch)
    rows = mod.parse_xml2(xml(hit(1, f"<id>{hid}</id>", 200)), "AS-683", "BGC001", {})
    assert rows[0][7] == acc


@pytest.mark.parametrize('first,second,expected', [
    ('<id>ref|WP_111111111.1|</id><title>first</title><sciname>First organism</sciname>',
     '<id>ref|WP_222222222.1|</id><accession>WP_222222222</accession><title>second</title><sciname>Second organism</sciname>',
     ('WP_111111111', 'First organism', 'first')),
    ('<id>ref|WP_111111111.1|</id><accession>WP_111111111</accession>',
     '<id>ref|WP_222222222.1|</id><accession>WP_222222222</accession><title>second</title><sciname>Second organism</sciname>',
     ('WP_111111111', '', '')),
    ('<id>unusable</id><title>first</title><sciname>First organism</sciname>',
     '<id>ref|WP_222222222.1|</id><accession>WP_222222222</accession><title>second</title><sciname>Second organism</sciname>',
     ('WP_222222222', 'Second organism', 'second')),
])
def test_multiple_descriptions_keep_subject_fields_together(tmp_path, monkeypatch, first, second, expected):
    mod = runner(tmp_path, monkeypatch)
    descriptions = first + '</HitDescr><HitDescr>' + second
    rows = mod.parse_xml2(xml(hit(1, descriptions, 200)), 'SYNTH', 'BGC001', {})
    assert (rows[0][7], rows[0][8], rows[0][9]) == expected
