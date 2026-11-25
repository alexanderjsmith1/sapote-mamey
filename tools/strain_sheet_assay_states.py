"""Recorded Candida and MRSA screening states from the owner's strain sheets, one row per strain and target group.

The sheets record one state per strain for "Candida inhibition" (C. albicans and C. auris together, no species) and
"MRSA Inhibition", with no material (crude or fraction): "+", "-", "n.t.", a crude/fraction percentage text, or blank.
E. coli and P. larvae have no column on any sheet. Values are copied as recorded, except that the minus sign U+2212 is
written as "-" (the same state); blank stays blank.
usage: strain_sheet_assay_states.py <out.tsv> <sheet.xlsx>[:<sheet name>] ...
"""
import re
import sys

import openpyxl

try:  # CSV formula-cell guard (mamey/csv_safety.py)
    from mamey.csv_safety import SafeDictWriter as _SafeDictWriter, SafeWriter as _SafeWriter
except ImportError:  # bare-script run from a foreign cwd
    import os as _cs_os, sys as _cs_sys
    _cs_sys.path.insert(0, _cs_os.path.dirname(_cs_os.path.dirname(_cs_os.path.abspath(__file__))))
    from mamey.csv_safety import SafeDictWriter as _SafeDictWriter, SafeWriter as _SafeWriter

def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    out, specs = argv[0], argv[1:]
    rows, seen = [], {}
    for spec in specs:
        path, _, sheet = spec.partition(".xlsx:")
        path = path if path.endswith(".xlsx") else path + ".xlsx"
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        ws = wb[sheet] if sheet else wb.worksheets[0]
        it = ws.iter_rows(values_only=True)
        head = [str(c).strip() if c else "" for c in next(it)]
        si = head.index("Strain Number")
        cols = {"Candida": head.index("Candida inhibition"), "MRSA": head.index("MRSA Inhibition")}
        for r in it:
            if not r or r[si] is None:
                continue
            codes = {int(m.group(1)) for m in re.finditer(r"(?<!\w)AS-?\s*(\d+)(?!\w)", str(r[si]))}
            if not codes:
                continue
            if len(codes) != 1:
                raise SystemExit(f"ambiguous strain codes in {path}:{ws.title}: {r[si]!r}")
            strain = f"AS-{next(iter(codes))}"
            for grp, i in cols.items():
                v = "" if r[i] is None else str(r[i]).strip()
                v = {"−": "-"}.get(v, v)
                key = (strain, grp)
                if key in seen and seen[key][2] != v:
                    raise SystemExit(f"conflict for {strain} {grp}: {seen[key][2]!r} vs {v!r}")
                if key not in seen:
                    seen[key] = (strain, grp, v, f"{path.split('/')[-1]}:{ws.title}")
                    rows.append(seen[key])
    with open(out, "w", newline="") as fh:
        w = _SafeWriter(fh, delimiter="\t", lineterminator="\n")
        w.writerow(["strain", "target_group", "recorded_state", "source_sheet"])
        w.writerows(sorted(rows, key=lambda x: (int(x[0][3:]), x[1])))
    sys.stdout.write(f"{len(rows)} rows\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
