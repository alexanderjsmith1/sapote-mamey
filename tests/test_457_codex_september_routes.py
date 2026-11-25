from pathlib import Path
import hashlib,json,shutil,subprocess,sys
import pytest
from tools._figure_route_common import ROOT
from tools.september_figure import FILES

@pytest.mark.parametrize('kind',FILES)
def test_synthetic_promoted_R_routes(tmp_path,kind):
    if not shutil.which('Rscript'):pytest.skip('Rscript unavailable')
    data=tmp_path/'inputs';data.mkdir()
    fixtures={
      'genus_16s.tsv': (
          'Genus (16S)\n' + 'Streptomyces\n' * 7 + 'Nocardia\n' * 6 + 'Actinomadura\n' * 5
      ),
      'pairwise_16S_identity_overlap.tsv':'a\tb\tpercent_identity\tshort_overlap\tgenus_a\tgenus_b\nSYN_A\tSYN_B\t99\t0\tNocardia\tNocardia\n',
      'fig_016d_class_summary.tsv':'display\tfamily\tregions\tgenomes\nNRPS\tNRPS\t4\t2\n',
      'cross_001b_matrix.tsv':'strain\tgenus\tfamily\tdisplay\tcount\nSYN_A\tNocardia\tNRPS\tNRPS\t2\n',
      'cross_001b_genome_totals.tsv':'strain\tgenus\tpct_edge\nSYN_A\tNocardia\t50\n'}
    for f in FILES[kind]:(data/f).write_text(fixtures[f])
    out=tmp_path/'out'
    subprocess.run([sys.executable,str(ROOT/'tools/september_figure.py'),'--kind',kind,'--data-dir',str(data),'--out',str(out)],check=True,timeout=120)
    r=json.loads((out/'ROUTE_RECEIPT.json').read_text())
    roles = r['artifact_roles']
    panel_count = 2 if kind in {'nonstrep_counts', 'class_heatmap'} else 1
    assert len(roles['figures']) == len(roles['layout_checks']) == 2 * panel_count
    assert {Path(name).suffix for name in roles['figures']} == {'.png', '.pdf'}
    assert {Path(name).suffix for name in roles['layout_checks']} == {'.svg', '.json'}
    assert roles['logs'] == ['render.log']
    assert {name for names in roles.values() for name in names} == {
        Path(output['path']).name for output in r['outputs']
    }
    assert all(hashlib.sha256(Path(row['path']).read_bytes()).hexdigest() == row['sha256']
               for row in r['inputs'] + r['outputs'])
    bound = {Path(row['path']).name for row in r['inputs']}
    assert {'september_figure.py', f'render_{kind}.R', 'sapote_pub_layout.R',
            'sapote_min_text.R', 'sapote_stamp_required.R', 'sapote_figure_theme.R',
            'stamp_figure.py', 'figure_stamp.py', '_figure_route_common.py'} <= bound
    assert ('genus_palette.json' in bound) == (kind == 'nonstrep_counts')
    from tools._min_text_check import enforce
    for pdf in out.glob('*.pdf'):enforce(pdf,8)


@pytest.mark.parametrize("rows, reason", [
    ("Example class\tNRPS\t4\t\n", "genomes must contain nonnegative whole counts"),
    ("Example class\tNRPS\t4\t5\n", "genomes cannot exceed regions"),
    ("Example class\tNRPS\t4.5\t2\n", "regions must contain nonnegative whole counts"),
    ("Example class\tNRPS\t4\n", "expected a header and complete TSV rows"),
    ("Example class\tNRPS\t4\t2\nExample class\tNRPS\t3\t1\n",
     "expected eligible rows with unique display labels and known families"),
])
def test_class_counts_rejects_malformed_input(tmp_path, rows, reason):
    rscript = shutil.which("Rscript")
    if not rscript:
        pytest.skip("Rscript unavailable")
    data = tmp_path / "inputs"
    data.mkdir()
    (data / "fig_016d_class_summary.tsv").write_text(
        "display\tfamily\tregions\tgenomes\n" + rows
    )
    out = tmp_path / "out"
    result = subprocess.run(
        [sys.executable, str(ROOT / "tools/september_figure.py"), "--kind", "class_counts",
         "--data-dir", str(data), "--out", str(out)],
        capture_output=True, text=True, timeout=120,
    )
    assert result.returncode != 0
    assert f"CLASS_COUNTS_INPUT_REFUSED: {reason}" in (out / "render.log").read_text()
    assert {item.name for item in out.iterdir()} == {"render.log"}



def test_class_counts_refuses_missing_named_render(monkeypatch, tmp_path):
    from tools import september_figure

    def partial_render(_argv, log):
        log.write_text("synthetic incomplete render")
        for name in ("class_counts.png", "unrelated.pdf", "class_counts_text_check.svg",
                     "class_counts_min_text.json"):
            (log.parent / name).touch()

    data = tmp_path / "data"
    data.mkdir()
    (data / "fig_016d_class_summary.tsv").touch()
    out = tmp_path / "out"
    monkeypatch.setattr(shutil, "which", lambda _name: sys.executable)
    monkeypatch.setattr(september_figure, "execute", partial_render)
    with pytest.raises(ValueError, match=r"missing outputs: class_counts\.pdf"):
        september_figure.main(["--kind", "class_counts", "--data-dir", str(data), "--out", str(out)])
    assert not (out / "ROUTE_RECEIPT.json").exists()


@pytest.mark.parametrize("streptomyces, nocardia, label, occurrences", [
    (7, 6, "7", 1),
    (25, 6, "25", 2),
    (26, 6, "26", 1),
    (34, 31, "31", 1),
])
def test_nonstrep_counts_preserves_tallies(tmp_path, streptomyces, nocardia, label, occurrences):
    from xml.etree import ElementTree

    if not shutil.which("Rscript"):
        pytest.skip("Rscript unavailable")
    data = tmp_path / "inputs"
    data.mkdir()
    rows = (["Streptomyces"] * streptomyces + ["Nocardia"] * nocardia
            + [" Actinomadura sp. "] * 5 + ["No 16S", "No 16S sequence", "NA"])
    (data / "genus_16s.tsv").write_text("Genus (16S)\n" + "\n".join(rows) + "\n")
    out = tmp_path / "out"
    subprocess.run(
        [sys.executable, str(ROOT / "tools/september_figure.py"), "--kind", "nonstrep_counts",
         "--data-dir", str(data), "--out", str(out)],
        check=True, timeout=120,
    )

    def labels(pattern):
        root = ElementTree.parse(next(out.glob(pattern)))
        return [item.text for item in root.findall(".//{http://www.w3.org/2000/svg}text")]

    note = labels("*in_note*_text_check.svg")
    broken = labels("*broken_bar*_text_check.svg")
    assert f": {streptomyces} isolates (not shown)" in " ".join(note)
    assert "Actinomadura" in note and "5" in note
    assert broken.count(label) == occurrences
    if nocardia > 25:
        assert str(nocardia) in note


@pytest.mark.parametrize("table, reason", [
    ("Other\nNocardia\n", "expected one Genus (16S) column"),
    ("Genus (16S)\tGenus (16S)\nNocardia\tActinomadura\n", "expected one Genus (16S) column"),
    ("Genus (16S)\tID\nNocardia\n", "expected a header and complete TSV rows"),
    ("Genus (16S)\nNocardia\nActino??\n", "expected genus names or a declared missing 16S value"),
    ("Genus (16S)\nStreptomyces\nNo 16S\n", "no named non-Streptomyces genera"),
])
def test_nonstrep_counts_refuses_malformed_roster(tmp_path, table, reason):
    if not shutil.which("Rscript"):
        pytest.skip("Rscript unavailable")
    data = tmp_path / "inputs"
    data.mkdir()
    (data / "genus_16s.tsv").write_text(table)
    out = tmp_path / "out"
    result = subprocess.run(
        [sys.executable, str(ROOT / "tools/september_figure.py"), "--kind", "nonstrep_counts",
         "--data-dir", str(data), "--out", str(out)],
        capture_output=True, text=True, timeout=120,
    )
    assert result.returncode != 0
    assert f"GENUS_ROSTER_REFUSED: {reason}" in (out / "render.log").read_text()
    assert {item.name for item in out.iterdir()} == {"render.log"}
