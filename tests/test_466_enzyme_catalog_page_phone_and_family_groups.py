"""tools/cohort_enzyme_catalog_page.py: the page is a whole HTML document that fits a phone screen, and rows that share
a family name say which group of that family they are. Synthetic packages only."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import cohort_enzyme_catalog_page as ecp  # noqa: E402
from test_465_enzyme_catalog_page import built  # noqa: E402,F401  (fixture)


def test_page_is_a_whole_document_with_a_phone_viewport(built):
    ecp.build(built / "cat", built / "p.html")
    t = (built / "p.html").read_text()
    assert t.startswith("<!doctype html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n")
    assert '<meta name="viewport" content="width=device-width, initial-scale=1">' in t
    head, body = t.split("</head>\n<body>\n", 1)
    assert "<title>" in head and "<style>" in head and "<script>" not in head
    assert body.rstrip().endswith("</script>\n</body>\n</html>".rstrip())
    assert t.count("<body>") == 1 and t.count("</html>") == 1


def test_rows_sharing_a_family_name_say_which_group_they_are(built):
    ecp.build(built / "cat", built / "p.html")
    t = (built / "p.html").read_text()
    script = t.split("<script>", 1)[1]
    assert re.search(r"const FAMG = Object\.create\(null\); D\.forEach\(g => \(FAMG\[g\[1\]\] = FAMG\[g\[1\]\] \|\| \[\]\)\.push\(g\[0\]\)\);", script)
    assert "group ${a.indexOf(g[0]) + 1} of ${a.length} in this family" in script
    assert '<span class="gid">${esc(g[0])}</span>${famNote(g)}' in script
    assert "One family can hold several groups" in t.split("<script>", 1)[0]


def test_missing_mibig_hit_reads_as_no_saved_hit_not_none(built):
    ecp.build(built / "cat", built / "p.html")
    script = (built / "p.html").read_text().split("<script>", 1)[1]
    assert '<span class="gid">no saved hit</span>' in script and '<span class="gid">none</span>' not in script
    assert '|| "none"}' not in script and script.count('|| "none recorded"}') == 2


def test_special_family_names_do_not_break_embedded_javascript(built, tmp_path):
    import csv
    import json
    import shutil
    import subprocess
    import pytest

    jsc = Path('/System/Library/Frameworks/JavaScriptCore.framework/Versions/A/Helpers/jsc')
    runner = str(jsc) if jsc.is_file() else shutil.which('node')
    if not runner:
        pytest.skip('requires JavaScriptCore or node to execute the generated initializer')

    # Each build is isolated; these are legal TSV family values, not biological assignments.
    groups_path = built / 'cat' / 'SPECIFIC_GROUPS.tsv'
    with groups_path.open(newline='') as f:
        old = next(r['family'] for r in csv.DictReader(f, delimiter='\t')
                   if int(r['strains']) >= 2 and r['biosynthetic'] == 'True')
    paths = [built / 'cat' / name for name in
             ('SPECIFIC_GROUPS.tsv', 'ENZYME_FAMILY_SUMMARY.tsv', 'FAMILY_CONTEXT.tsv')]
    originals = {p: p.read_text() for p in paths}
    for idx, family in enumerate(('__proto__', 'constructor', 'toString', '</script><script>unsafe')):
        for p in paths:
            with p.open(newline='') as f:
                reader = csv.DictReader(f, delimiter='\t')
                fields = reader.fieldnames
                rows = list(reader)
            for row in rows:
                if row['family'] == old:
                    row['family'] = family
            with p.open('w', newline='') as f:
                writer = csv.DictWriter(f, fieldnames=fields, delimiter='\t')
                writer.writeheader()
                writer.writerows(rows)
        out = built / f'probe_{idx}.html'
        ecp.build(built / 'cat', out)
        page = out.read_text()
        assert page.lower().count('</script>') == 1
        source = page.split('<script>', 1)[1]
        lines = source.splitlines()
        prefixes = ('const D = ', 'const F = ', 'const FAMG = ', 'const FAMLIST = ')
        initializers = [next(line for line in lines if line.startswith(prefix)) for prefix in prefixes]
        argument = json.dumps(family)
        probe = '\n'.join(initializers) + f'''
if (!Object.prototype.hasOwnProperty.call(F, {argument})) throw Error('family missing');
if (!Object.prototype.hasOwnProperty.call(FAMG, {argument})) throw Error('group missing');
if (FAMG[{argument}].length !== 1) throw Error('wrong group count');
if (!FAMLIST.some(([name]) => name === {argument})) throw Error('family not listed');
'''
        script = tmp_path / f'probe_{idx}.js'
        script.write_text(probe)
        result = subprocess.run([runner, str(script)], text=True, capture_output=True)
        assert result.returncode == 0, result.stderr
        for p, content in originals.items():
            p.write_text(content)
