"""A package with two triage boards fails the seal gates instead of reading the first.

`_triage_rows` and the compound-name loader both took the first `*_4_triage_board.csv` in sort
order. Two boards means two runs, or a stray copy, in one package, and the cards cannot be tied
to either one.
"""
from pathlib import Path

from mamey import judgment_store
from mamey import seal_package as seal_mod

HEADER = "BGC_ID,KCB_top,KCB_clusterblast\n"


def _pkg(tmp_path: Path, boards) -> Path:
    pkg = tmp_path / "package"
    pkg.mkdir()
    for name, row in boards:
        (pkg / name).write_text(HEADER + row + "\n", encoding="utf-8")
    return pkg


def test_two_boards_are_a_load_error(tmp_path):
    pkg = _pkg(tmp_path, [("A_4_triage_board.csv", "BGC001,BGC0000001.1 | alphamycin | kcb #1,"),
                          ("B_4_triage_board.csv", "BGC002,BGC0000002.1 | betamycin | kcb #1,")])
    rows, err = seal_mod._triage_rows(pkg)
    assert rows == {} and err.startswith("AMBIGUOUS_TRIAGE_BOARDS")
    gate = seal_mod._gate_locator(pkg, rows, err)
    assert gate.status == "FAIL" and "AMBIGUOUS_TRIAGE_BOARDS" in gate.detail
    errors = []
    assert judgment_store._strain_compound_names(pkg, errors) == set()
    assert errors and errors[0]["error_type"] == "AMBIGUOUS_TRIAGE_BOARDS"


def test_one_board_still_loads(tmp_path):
    pkg = _pkg(tmp_path, [("A_4_triage_board.csv", "BGC001,BGC0000001.1 | alphamycin | kcb #1,")])
    rows, err = seal_mod._triage_rows(pkg)
    assert err is None and set(rows) == {"BGC001"}
    assert "alphamycin" in judgment_store._strain_compound_names(pkg)



def test_compiled_sections_hold_when_two_native_boards_match(tmp_path):
    from mamey import compile_report

    pkg = _pkg(tmp_path, [("A_4_triage_board.csv", "BGC001,SOURCE_CONTROL_A,"),
                          ("B_4_triage_board.csv", "BGC002,SOURCE_CONTROL_B,")])
    for section in (compile_report._triage_board(pkg), compile_report._decision_matrix(pkg),
                    compile_report._key_findings(pkg, {})):
        assert "AMBIGUOUS_TRIAGE_BOARDS" in section
        assert "SOURCE_CONTROL" not in section


def test_standard_render_refuses_two_boards_without_drawing(tmp_path):
    from types import SimpleNamespace
    from mamey.chatgpt_commands import render_figures_command

    pkg = _pkg(tmp_path, [("A_4_triage_board.csv", "BGC001,SOURCE_CONTROL_A,"),
                          ("B_4_triage_board.csv", "BGC002,SOURCE_CONTROL_B,")])
    (pkg / "manifest.json").write_text('{"strain_id": "SOFTWARE_FIXTURE"}')
    out = tmp_path / "figures"
    assert render_figures_command(SimpleNamespace(package=str(pkg), outdir=str(out))) == 1
    qa = (out / "FIGURE_QA.md").read_text()
    assert "AMBIGUOUS_TRIAGE_BOARDS" in qa
    assert all(name in qa for name in ("A_4_triage_board.csv", "B_4_triage_board.csv"))
    assert not list(out.glob("*.png"))


def test_report_preserves_single_legacy_board_fallback(tmp_path):
    from mamey import compile_report

    pkg = _pkg(tmp_path, [("old_triage_board.csv", "BGC001,LEGACY_CONTROL,")])
    assert "LEGACY_CONTROL" in compile_report._triage_board(pkg)
    (pkg / "other_triage_board.csv").write_text(HEADER, encoding="utf-8")
    assert "AMBIGUOUS_TRIAGE_BOARDS" in compile_report._triage_board(pkg)


def test_compiled_report_withholds_new_figures_when_boards_are_ambiguous(tmp_path, monkeypatch):
    from mamey import compile_report, locus_map

    pkg = _pkg(tmp_path, [("A_4_triage_board.csv", "BGC001,SOURCE_CONTROL_A,"),
                          ("B_4_triage_board.csv", "BGC002,SOURCE_CONTROL_B,")])
    calls = []
    monkeypatch.setattr(locus_map, "render_for_compile_report", lambda *a, **k: calls.append("map"))
    monkeypatch.setattr(compile_report, "_try_generate_figures", lambda *a, **k: calls.append("fallback"))
    report = compile_report.build_report(pkg)
    assert calls == []
    assert "New figures withheld. AMBIGUOUS_TRIAGE_BOARDS" in report
    assert "SOURCE_CONTROL" not in report
