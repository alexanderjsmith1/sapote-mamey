"""Opt-in figure cross-references in tools/chapter_table_crossrefs.py.

Defect: a chapter cited "Figure 6.3" when only Figures 6.1 and 6.2 had captions.
The table-only audit could not see it.
"""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("crossrefs_468_figures", ROOT / "tools/chapter_table_crossrefs.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

CHAPTER = (
    "**Figure 6.1.** Site map.\n"
    "**Figure 6.2.** Counts per host.\n"
    "**Table 6.1.** Hosts.\n"
    "Hosts differ (Figure 6.1; Table 6.1). Counts are in Fig. 6.2b and Figure 6.3.\n"
)


def events(text, figures=True, scope="chapter6"):
    return m.scan_rows(m.visible_md(text), "ch6", scope, figures)


def test_missing_figure_caption_is_unresolved():
    e, holds = events(CHAPTER)
    assert holds == []
    r = {(x["kind"], x["label"], x["role"]): x["status"] for x in m.resolve(e)}
    assert r[("Figure", "6.3", "citation")] == "UNRESOLVED_IN_SUPPLIED_SCOPE"
    assert r[("Figure", "6.1", "citation")] == "RESOLVED"
    assert r[("Figure", "6.2b", "citation")] == "RESOLVED"  # panel letter resolves to Figure 6.2
    assert r[("Table", "6.1", "citation")] == "RESOLVED"


def test_panel_letters_cite_the_figure_but_table_suffixes_stay():
    e, holds = events("**Figure 4.2.** Maps.\nSee Figure 4.2b, Fig. 4.2(c) and Fig 4.2.\n"
                      "**Table 5.0b.** Older counts.\nSee Table 5.0b.")
    assert holds == []
    figs = [x for x in m.resolve(e) if x["kind"] == "Figure" and x["role"] == "citation"]
    assert [x["label"] for x in figs] == ["4.2b", "4.2", "4.2"]
    assert {x["status"] for x in figs} == {"RESOLVED"}
    assert {x["targets"][0]["location"] for x in figs} == {"line:1"}
    assert [x["label"] for x in e if x["kind"] == "Table"] == ["5.0b", "5.0b"]


def test_separate_panel_caption_is_not_a_duplicate():
    # Real layout: a chapter captions Figure 6.2 and, separately, Figure 6.2b.
    text = "**Figure 6.2.** Placement.\n**Figure 6.2b.** One locus.\nSee Figure 6.2b and Figure 6.2a.\n"
    e, holds = events(text)
    assert holds == []
    r = m.resolve(e)
    assert [x["status"] for x in r] == ["DEFINED", "DEFINED", "RESOLVED", "RESOLVED"]
    assert r[2]["targets"][0]["location"] == "line:2"
    assert r[3]["targets"][0]["location"] == "line:1"
    assert m.uncited_definitions(e) == []


def test_figure_lists_and_ranges():
    e, holds = events("Figures S1–S3 and S5. Figs. 6.1 and 6.2. Figures 3a–3c.")
    assert holds == []
    assert [x["label"] for x in e] == ["S1", "S2", "S3", "S5", "6.1", "6.2", "3"]


def test_unparseable_figure_label_is_held():
    _, holds = events("See Figure 3xy.")
    assert holds[0]["code"] == "FIGURE_LABEL_PARSE_HOLD"


def test_default_stays_table_only():
    e, _ = events(CHAPTER, figures=False)
    assert {x["kind"] for x in e} == {"Table"}


def test_manifest_lists_uncited_captions_without_changing_status(tmp_path):
    src = tmp_path / "ch6.md"
    src.write_text("**Figure S12.** Never cited.\n**Figure 6.1.** Cited.\nSee Figure 6.1.\n")
    plain = m.audit_manifest({"documents": [{"id": "ch6", "scope": "chapter6", "path": str(src)}]})
    assert "kinds" not in plain and "uncited_definitions" not in plain
    result = m.audit_manifest({"figures": True, "documents": [{"id": "ch6", "scope": "chapter6", "path": str(src)}]})
    assert result["kinds"] == ["Table", "Figure"]
    assert [(x["kind"], x["label"]) for x in result["uncited_definitions"]] == [("Figure", "S12")]
    assert result["status"] == "ACCOUNTED"


def test_cli_flag_writes_figure_events(tmp_path):
    src = tmp_path / "ch6.md"
    src.write_text(CHAPTER)
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"documents": [{"id": "ch6", "scope": "chapter6", "path": str(src)}]}))
    out = tmp_path / "out"
    m.main(["--manifest", str(manifest), "--out", str(out), "--figures"])
    audit = json.loads((out / "CROSSREF_AUDIT.json").read_text())
    assert audit["status"] == "ACCOUNTED_WITH_HOLDS"
    assert audit["event_status_counts"]["UNRESOLVED_IN_SUPPLIED_SCOPE"] == 1
    assert "Figure\t6.3" in (out / "CROSSREF_EVENTS.tsv").read_text()
