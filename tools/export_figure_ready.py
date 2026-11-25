#!/usr/bin/env python3
"""export_figure_ready.py — emit tidy, figure-ready CSVs from a Sapote-Mamey master workbook.

Why: the master workbook is human-optimised (coded sheets, wide matrices, formulas, units in
headers). Downstream figure workflows (ggplot2, seaborn/matplotlib, Tableau) want TIDY data:
one observation per row, snake_case headers, no formulas, no merged cells, a data dictionary.
This tool converts the workbook into a portable `figure_ready/` folder anyone can plot from
without wrangling. Reads only B1_BGC_Master + A2_Strain_Registry (+ optional cross-strain /
TIGRFAM sheets); dependency-light (openpyxl + stdlib).

Usage:  python tools/export_figure_ready.py <master_workbook.xlsx> [out_dir]
"""
import os as _os, sys as _sys  # v9.7.407: resolve the tools-local emitter from any cwd
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from _console import emit  # noqa: E402
import sys, os, csv, re
try:  # v9.7.410 CSV formula-cell guard (CLAUDE_v9.7.410_tools_csv_writer_coverage)
    from mamey.csv_safety import SafeDictWriter as _SafeDictWriter, SafeWriter as _SafeWriter
except ImportError:  # bare-script run: bundle root is one level up
    import os as _cs_os, sys as _cs_sys
    _cs_sys.path.insert(0, _cs_os.path.dirname(_cs_os.path.dirname(_cs_os.path.abspath(__file__))))
    from mamey.csv_safety import SafeDictWriter as _SafeDictWriter, SafeWriter as _SafeWriter
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
import openpyxl

def rows(ws):
    it=ws.iter_rows(values_only=True); hdr=list(next(it))
    for r in it:
        if any(c is not None for c in r): yield dict(zip(hdr,r))

def diagnostic_rows(records):
    """Validate saved diagnostic counts before publishing any derived tables."""
    labels = {'TIGR01454': 'ansamycin', 'TIGR03604': 'thiopeptide',
              'TIGR03828': 'enediyne', 'TIGR04186': 'nucleoside'}
    for record in records:
        strain = record.get('strain')
        for accession, label in labels.items():
            raw = record.get(accession)
            text = '' if raw is None else str(raw).strip()
            if not text:
                continue
            try:
                count = Decimal(text)
                if (not count.is_finite() or not 0 <= count <= sys.maxsize
                        or count != count.to_integral_value()):
                    raise InvalidOperation
            except InvalidOperation:
                raise ValueError(
                    f"FIGURE_EXPORT_INVALID_DIAGNOSTIC_COUNT: TIGRFAM_Check "
                    f"strain={strain!r}, field={accession}: expected a nonnegative integer"
                ) from None
            yield [strain, accession, label, int(count > 0), int(count)]



def check_roster(registry, inventory):
    strains = set()
    for row in registry:
        strain = row.get('strain')
        if not isinstance(strain, str) or not strain or strain != strain.strip() or strain in strains:
            raise ValueError(
                f"FIGURE_EXPORT_ROSTER_HOLD: blank, padded or repeated A2_Strain_Registry strain {strain!r}"
            )
        strains.add(strain)

    aliases = set()
    regions = set()
    for row in inventory:
        strain, contig, region, alias = (row.get(key) for key in ('strain', 'contig', 'region', 'BGC_ID'))
        if strain not in strains:
            raise ValueError(f"FIGURE_EXPORT_ROSTER_HOLD: B1_BGC_Master strain {strain!r} is outside the registry")
        if any(value is None or not str(value).strip() for value in (contig, region, alias)):
            raise ValueError(f"FIGURE_EXPORT_ROSTER_HOLD: missing locus identity in B1_BGC_Master for strain {strain!r}")
        recorded_region = str(region).strip()
        ordinal = re.fullmatch(r'(?:region)?([0-9]+)(?:\.0+)?', recorded_region, re.IGNORECASE)
        region_key = recorded_region
        if ordinal:
            region_key = ordinal[1].lstrip('0') or '0'
        physical = (strain, str(contig).strip(), region_key)
        label = (strain, str(alias).strip())
        identity = f"{strain} / {contig} / {region} / {alias}"
        if label in aliases:
            raise ValueError(f"FIGURE_EXPORT_ROSTER_HOLD: repeated BGC alias in {identity}")
        if physical in regions:
            raise ValueError(f"FIGURE_EXPORT_ROSTER_HOLD: repeated contig/region in {identity}")
        aliases.add(label)
        regions.add(physical)



def saved_count(value, strain, field, *, integer=False):
    text = '' if value is None else str(value).strip()
    if not text:
        return None
    try:
        count = Decimal(text)
        if (not count.is_finite() or not 0 <= count <= sys.maxsize
                or (integer and count != count.to_integral_value())):
            raise InvalidOperation
    except InvalidOperation:
        kind = 'nonnegative integer' if integer else 'finite nonnegative number'
        raise ValueError(f"FIGURE_EXPORT_RUN_COUNT_HOLD: {strain!r} {field} must be a {kind}") from None
    return int(count) if integer else count


def current_run_counts(registry, history):
    """Select the last appended run per strain and check its recorded registry bindings."""
    latest = {row.get('strain'): row for row in history}
    counts = {}
    for row in registry:
        strain = row['strain']
        run = latest.get(strain, {})
        registry_version = str(row.get('workflow_version') or '').strip().lower().removeprefix('mamey ').removeprefix('v')
        run_version = str(run.get('version') or '').strip().lower().removeprefix('mamey ').removeprefix('v')
        if registry_version and run_version and registry_version != run_version:
            raise ValueError(f"FIGURE_EXPORT_RUN_COUNT_HOLD: {strain!r} workflow version disagrees with the last A3 row")
        registry_raw = saved_count(row.get('bgc_count'), strain, 'A2.bgc_count', integer=True)
        raw = saved_count(run.get('raw_bgcs'), strain, 'A3.raw_bgcs', integer=True)
        if raw is not None and registry_raw is not None and raw != registry_raw:
            raise ValueError(f"FIGURE_EXPORT_RUN_COUNT_HOLD: {strain!r} raw count disagrees with the last A3 row")
        if raw is None:
            raw = registry_raw
        corrected = saved_count(run.get('corrected_bgcs'), strain, 'A3.corrected_bgcs')
        loss = None
        if raw is not None and corrected is not None:
            if corrected > raw:
                raise ValueError(f"FIGURE_EXPORT_RUN_COUNT_HOLD: {strain!r} corrected count exceeds raw count")
            loss = round(raw - corrected, 2)
        counts[strain] = (raw, corrected, loss)
    return counts


def main(wb_path, out=None):
    out=out or os.path.join(os.path.dirname(wb_path) or '.', 'figure_ready')
    from pathlib import Path
    destination = Path(out)
    if (destination.is_symlink() or (destination.exists() and not destination.is_dir())
            or (destination.is_dir() and any(destination.iterdir()))):
        raise ValueError("FIGURE_EXPORT_REQUIRES_FRESH_OUTPUT")
    from io import BytesIO
    import hashlib, json
    source_bytes = Path(wb_path).read_bytes()
    wb=openpyxl.load_workbook(BytesIO(source_bytes), read_only=True, data_only=True)
    from mamey.report_release_policy import policy_for_master_rows, row_policy
    A2 = list(rows(wb["A2_Strain_Registry"]))
    B1 = list(rows(wb["B1_BGC_Master"]))
    check_roster(A2, B1)
    history = list(rows(wb["A3_Run_Manifest"])) if "A3_Run_Manifest" in wb.sheetnames else []
    counts = current_run_counts(A2, history)
    policy_rows = A2 + B1 + history
    # Passthrough evidence participates in the same conservative export scope.
    # A legacy diagnostic/finding without its own identity and authority stays local.
    optional_rows = {name: list(rows(wb[name])) for name in
                     ("TIGRFAM_Check", "Cross_Strain_Findings") if name in wb.sheetnames}
    for records in optional_rows.values():
        policy_rows += records
    diagnostics = list(diagnostic_rows(optional_rows.get('TIGRFAM_Check', ())))
    os.makedirs(out, exist_ok=True)
    source_sha = hashlib.sha256(source_bytes).hexdigest()
    export_policy = policy_for_master_rows(policy_rows)
    provenance = {"source_master_sha256": source_sha, "policy": export_policy,
                  "scope": "Local derivative; recorded policy is not distribution authorization"}
    policy_bytes = (json.dumps(provenance, sort_keys=True, indent=2) + "\n").encode()
    Path(out, "release_policy.json").write_bytes(policy_bytes)
    policy_sha = hashlib.sha256(policy_bytes).hexdigest()
    def W(csvname, header, records):
        with open(os.path.join(out,csvname),'w',newline='',encoding='utf-8') as f:
            metadata = {**row_policy(export_policy), "source_master_sha256": source_sha, "release_policy_sha256": policy_sha}
            w=_SafeWriter(f); w.writerow(header + list(metadata))
            for rec in records: w.writerow(list(rec) + list(metadata.values()))
        return len(records)

    # ---- strain_summary ----
    # Read from the canonical v1.1 sheets: A2_Strain_Registry holds assembly/taxonomy fields,
    # A3_Run_Manifest holds raw_bgcs + corrected_bgcs (the only place the corrected count is stored).
    # (Pre-v1.1 this read Raw_BGCs/Corrected_BGCs/Genus/Host_Source/Assembly_Grade from A2 — those
    # columns never existed under the canonical schema, so every row silently emitted blanks. Fixed.)
    N=len(A2)
    def genus_of(tax):
        # genus = first whitespace-delimited token of the taxonomy string
        return (str(tax).split()[0] if tax else '') or ''
    ss=[]
    for r in A2:
        strain=r.get('strain')
        raw, corr, loss = counts[strain]
        ss.append([strain, r.get('taxonomy'), genus_of(r.get('taxonomy')), r.get('ecology_source'),
                   r.get('assembly_tier'), r.get('contigs'), r.get('n50'), r.get('assembly_bp'),
                   r.get('gc_pct'), r.get('interior_pct'), raw, corr, loss])
    # v9.7.374: named so DATA_DICTIONARY.md below can quote the REAL header instead of a
    # hand-typed copy -- a hand-typed copy is exactly how "sid"/"organism"/"host_source"/
    # "genome_bp" (none of which this function has ever written) ended up in the shipped
    # dictionary, undetected until now, right next to a comment about fixing this same class
    # of drift for one single column ("assembly_tier") at v9.7.371.
    ss_hdr = ['strain','taxonomy','genus','ecology_source','assembly_tier','contigs','n50','assembly_bp',
              'gc_pct','interior_pct','raw_bgcs','corrected_bgcs','fragmentation_loss']
    n1=W('strain_summary.csv', ss_hdr,
         sorted(ss, key=lambda r:-(r[11] or 0)))  # corrected-BGC rank order (convention)

    # ---- bgc_inventory + class explode ----
    # Canonical B1_BGC_Master headers are lowercase: products, contig, region, boundary, length_kb,
    # kcb_top, kcb_score (not Products/Edge_Status/KCB_Top_Hit/KCB_Cumulative). Pre-v1.1 names here
    # silently produced empty inventories — fixed to match CANONICAL_V1_HEADERS.
    inv=[]; clong=[]
    for r in B1:
        cls = dict.fromkeys(c.strip() for c in str(r.get('products') or '').split(';') if c.strip())
        kcb_present=1 if (r.get('kcb_top') not in (None,'','NOT_APPLICABLE')) else 0
        inv.append([r.get('strain'), r.get('BGC_ID'), r.get('contig'), r.get('region'),
                    r.get('boundary'), r.get('length_kb'), len(cls), kcb_present,
                    r.get('kcb_score'), r.get('kcb_top'), r.get('safe_claim')])
        for c in cls:
            clong.append([r.get('strain'), r.get('BGC_ID'), r.get('contig'), r.get('region'), c])
    inv_hdr = ['strain','bgc_id','contig','region','boundary','length_kb','n_product_classes',
               'kcb_top_present','kcb_score','kcb_top','safe_claim']
    n2=W('bgc_inventory.csv', inv_hdr, inv)
    n3=W('bgc_class_long.csv', ['strain','bgc_id','contig','region','product_class'], clong)

    # ---- class_by_strain + class_prevalence ----
    by=Counter((r[0],r[4]) for r in clong); cls_strains=defaultdict(set); cls_bgc=Counter()
    for r in clong: cls_strains[r[4]].add(r[0]); cls_bgc[r[4]]+=1
    n4=W('class_by_strain.csv', ['strain','product_class','n_bgcs'],
         [[s,c,n] for (s,c),n in sorted(by.items())])
    UNIV={'saccharide','fatty_acid','other','terpene'}
    def band(n): return 'CORE' if n==N else 'COMMON' if n>=N*0.5 else 'UNIQUE' if n==1 else 'ACCESSORY'
    prev=[[c, len(cls_strains[c]), round(100*len(cls_strains[c])/N,1), cls_bgc[c], band(len(cls_strains[c])),
           'no' if c in UNIV else 'yes']
          for c in sorted(cls_strains, key=lambda x:(-len(cls_strains[x]),-cls_bgc[x]))]
    n5=W('class_prevalence.csv',
         ['product_class','n_strains','pct_strains','n_bgcs','band','informative_for_comparison'], prev)

    # ---- optional: diagnostics + findings passthrough ----
    n6=n7=0
    if diagnostics:
        n6 = W('diagnostics_long.csv', ['strain','tigrfam_acc','diagnostic_name','present','n_hits'], diagnostics)
    if 'Cross_Strain_Findings' in wb.sheetnames:
        fr=[[r.get('#'),r.get('finding'),r.get('metric'),r.get('value'),r.get('claim_status'),r.get('note')]
            for r in optional_rows['Cross_Strain_Findings'] if r.get('finding')]
        if fr: n7=W('cross_strain_findings.csv',['n','finding','metric','value','claim_status','note'],fr)

    # ---- data dictionary ----
    dd=f"""# Figure-Ready Export — Data Dictionary

Tidy long-format CSVs derived from `{os.path.basename(wb_path)}` ({N} strains).
All headers are snake_case; one observation per row; no formulas; UTF-8.
Class-level labels are antiSMASH product-class calls (hypotheses), never assayed chemistry.
Every CSV appends policy/provenance columns from release_policy.json: these describe the entire input master conservatively.
Missing or mixed authority remains PRIVATE/HOLD. Recorded PUBLIC metadata does not authorize distribution.
Source master SHA-256: {source_sha}. Policy SHA-256: {policy_sha}.

## strain_summary.csv  ({n1} rows — one per strain)
Data columns (followed by policy/provenance columns): {', '.join(ss_hdr)}.
The last appended A3 row for each strain supplies the run counts. A2 supplies the raw
count if that A3 field is blank. If both sheets record an engine version or raw count,
the values must agree. Earlier A3 rows remain in the source workbook.
strain (id), taxonomy, genus, ecology_source, assembly_tier (GOOD/MODERATE/POOR/VERY_POOR/UNKNOWN), contigs (int),
n50 (bp), assembly_bp (bp), gc_pct (%), interior_pct (%), raw_bgcs (int), corrected_bgcs
(Interior + 0.5*Edge + 0.25*FullContig), fragmentation_loss (raw - corrected; blank when either
count is missing; 0 when the recorded values are equal).

## bgc_inventory.csv  ({n2} rows — one per BGC)
Data columns (followed by policy/provenance columns): {', '.join(inv_hdr)}.
strain (id), bgc_id, contig, region, boundary (Interior/Edge/Full-contig), length_kb,
n_product_classes (int), kcb_top_present (1/0; presence of a KnownClusterBlast top hit — a CLASS
anchor, NOT a known-compound call), kcb_score (cumulative SCORE, not a percent identity), kcb_top
(the KnownClusterBlast top-hit reference id), safe_claim (claim-safe display text for this BGC).

## bgc_class_long.csv  ({n3} rows — one per BGC x product_class)
strain, bgc_id, contig, region, product_class. The tidy table for class-based figures.

## class_by_strain.csv  ({n4} rows — one per strain x class)
strain, product_class, n_bgcs. Plot directly as a heatmap or stacked bar.

## class_prevalence.csv  ({n5} rows — one per class)
The denominator is the strain registry, including strains without exported BGC rows.
The numerator is the number of those strains with at least one exported BGC in the class.
Each locus contributes once per product class.
product_class, n_strains, pct_strains, n_bgcs, band (CORE/COMMON/ACCESSORY/UNIQUE),
informative_for_comparison (no = universal non-discriminating class; exclude from shared/novel claims).

## diagnostics_long.csv  ({n6} rows — one per strain x TIGRFAM diagnostic)
strain, tigrfam_acc, diagnostic_name, present (1/0), n_hits. Blank source
cells produce no row. A recorded zero produces `present=0` and `n_hits=0`.

## cross_strain_findings.csv  ({n7} rows)
n, finding, metric, value, claim_status (GROUNDED/FLAG/METHOD CAVEAT/PRIORITY/UNEXERCISED), note.

## Caveats that travel with the data
- kcb_score is a cumulative SCORE, not a % identity — never plot/label it as "% known".
- The four universal classes (saccharide, fatty_acid, other, terpene) are non-discriminating
  (informative_for_comparison = no).
- Strain-unique classes are sample-limited and provisional.
"""
    open(os.path.join(out,'DATA_DICTIONARY.md'),'w',encoding='utf-8').write(dd)
    emit(f"figure-ready export -> {out}")
    for f in ['strain_summary.csv','bgc_inventory.csv','bgc_class_long.csv','class_by_strain.csv',
              'class_prevalence.csv','diagnostics_long.csv','cross_strain_findings.csv','DATA_DICTIONARY.md']:
        p=os.path.join(out,f); emit(f"  {'OK ' if os.path.exists(p) else 'skip'} {f}")

def _parse_args(argv):
    """Same positional usage as before (<workbook> [out_dir]); this only adds -h/--help. Extra words are ignored, as before."""
    import argparse
    ap = argparse.ArgumentParser(prog='export_figure_ready.py', description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('workbook', help='master workbook (.xlsx)')
    ap.add_argument('out_dir', nargs='?', default=None,
                    help='output folder (default: figure_ready/ beside the workbook; must be new or empty)')
    return ap.parse_known_args(argv)[0]

if __name__=='__main__':
    if len(sys.argv)<2: emit(__doc__); sys.exit(1)
    _a = _parse_args(sys.argv[1:])
    main(_a.workbook, _a.out_dir)
