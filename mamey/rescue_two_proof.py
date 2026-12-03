"""rescue_two_proof.py — the CORE join: RG-GMCI (_4A, reference-based) × KS-clade (_4B, reference-free).

This is where the fragment-rescue channels become an adjudicable VERDICT. It emits
`{strain}_4D_two_proof_rescue.csv`: for every contig pair, whether the two orthogonal proofs AGREE.

the review lane's two-proof rule (C06), operationalized:
  * RG-GMCI logic proof present  = rggmci_confidence in {HIGH_RG_GMCI_RESCUE, MODERATE_RG_GMCI_CANDIDATE}
        AND functional_rescue_class != ACCESSORY_ONLY
        AND (functional_rescue_class == 'COMPLEMENTARY'
             OR (complementary_disjoint_refs >= 3 AND overlapping_subject_refs == 0))  # .377
  * KS-clade proof present       = the pair's two contigs co-occur in one _4B cross-contig KS clade (every
                                   cross-contig clade counts, including those flagged ITERATIVE/SAME-GENE_SPLIT)
  * VERDICT:
      TWO_PROOF_RESCUE   both proofs present on a HIGH pair -> corroborated candidate (strongest; for human
                         adjudication). A MODERATE pair with both proofs stays RGGMCI_ONLY (owner ruling, 20 Oct).
      MULTI_CHANNEL_HOLD RG-GMCI ranked HIGH/MODERATE but complementarity proof NOT met, AND KS-clade present
                         -> two HOMOLOGY channels concordant, complementarity still owed -> advisory HOLD, NOT a rescue
      RGGMCI_ONLY        logic proof only     -> tailoring/NRPS rescue KS can't see (e.g. no shared KS)
      KS_CLADE_ONLY      KS proof only, reference-DARK -> RG-GMCI never ranked the pair (surface it!)
      WEAK               neither clears its bar

MULTI_CHANNEL_HOLD (.368, an audit lane RFC KS_PHYLO_MULTI_CHANNEL_RESCUE, ruled by BOTH lane owners 2026-08-17):
the review lane (two-proof): RG-GMCI homology + KS-clade homology is proof-1 + proof-1 (a STRONGER homology signal),
NOT proof-1 + independent proof-2. So a pair the RG-GMCI channel ranked HIGH/MODERATE but that FAILED the
complementarity (logic) proof, and which the KS channel independently groups, is exactly "two homology channels
agree these fragments are related, but the independent COMPLEMENTARY_SPLIT proof is still owed." That is a HOLD,
never a promotion: MULTI_CHANNEL_HOLD is a pure advisory SURFACER — it feeds NO score, rank, or prior, and it
does NOT promote to TWO_PROOF_RESCUE. COMPLEMENTARY_SPLIT (the `_logic_proof` gate) remains the SOLE gate for
any rescue. This verdict is engine-NEUTRAL: `_4D_two_proof_rescue.csv` is not in packaging.py::DETERMINISM_WHITELIST,
so it never moves the repro fingerprint. The phylogeny lane (`_4B` owner): the KS-clade partition it reads is unchanged —
`_4B` is byte-identical, its subtype partition and pairwise-UNCLASSIFIED policy intact — so this adds no
cross-subtype bridge. AS-XXX chimera control (2026-08-17): the in-engine KS channel is 5-mer containment
single-linkage (subtype-gated, UNCLASSIFIED pairwise), NOT an "any shared ancestor UFBoot>=80" tree query, so
the naive-backbone false-positive that control warned about cannot arise here by construction.

A verdict is a CANDIDATE for adjudication, NEVER a merge or a nucleotide join. Judgment deferred; the Developer or User seals;
the review lane adjudicates. Deterministic; reads existing artifacts; never fails the core run.
"""
from __future__ import annotations

try:  # pragma: no cover - import shape depends on package vs direct-script use
    from .console import emit
except ImportError:  # direct execution: no parent package to resolve against.
    # v9.7.407: a bare-script run (documented for workbook_schema_check.py) has neither a
    # parent package NOR the bundle root on sys.path, so put the root there first.
    import os, sys
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from mamey.console import emit
import csv
try:
    from .csv_safety import SafeDictWriter as _SafeDictWriter, SafeWriter as _SafeWriter  # v9.7.410 CSV formula-cell guard (CLAUDE_410_csv_writer_coverage)
except ImportError:
    from mamey.csv_safety import SafeDictWriter as _SafeDictWriter, SafeWriter as _SafeWriter
import os
import re

HIGH = {"HIGH_RG_GMCI_RESCUE", "MODERATE_RG_GMCI_CANDIDATE"}


def _short(contig):
    m = re.search(r"(NODE_\d+)", contig or "")
    return m.group(1) if m else (contig or "")


def _clade_index(scan):
    """map short-contig -> set of clade_ids it belongs to (from a run_pks_ks_scan result)."""
    idx = {}
    for c in scan.get("cross_contig_clades", []):
        for ct in c["contigs"]:
            idx.setdefault(_short(ct), set()).add(c["clade_id"])
    return idx


# P300-144: a count cell is admitted only as a whole, nonnegative number. Blank, malformed, negative, fractional
# and non-finite cells read as None, never as 0.
_COUNT_CELL = re.compile(r"\s*(\d+)(?:\.0*)?\s*")


def _count_cell(value):
    m = _COUNT_CELL.fullmatch(str(value)) if value is not None else None
    return int(m.group(1)) if m else None


def _logic_proof_state(row):
    """PRESENT, NOT_MET or UNRESOLVED for the RG-GMCI biosynthetic-logic proof of one _4A row.

    UNRESOLVED: the disjoint-reference fallback cleared its bar but the overlapping_subject_refs cell is
    blank or malformed, so the absence of contradicting evidence is not established.
    UNRESOLVED_NO_OVERLAP_COLUMN: the same, for a legacy _4A table with no overlapping_subject_refs column.
    A missing count is unmeasured, never zero (owner ruling 6 Nov 2026, superseding 14 Oct).
    """
    conf = (row.get("rggmci_confidence") or "").strip()
    frc = (row.get("functional_rescue_class") or "").strip()
    if conf not in HIGH:
        return "NOT_MET"
    if frc == "ACCESSORY_ONLY":
        return "NOT_MET"
    if frc == "COMPLEMENTARY":
        return "PRESENT"
    # A blank or unreadable disjoint count is no positive evidence, so the fallback is not met.
    cdr = _count_cell(row.get("complementary_disjoint_refs")) or 0
    # AUDIT_377: the complementary_disjoint_refs fallback (for a frc that didn\'t clear
    # COMPLEMENTARY, e.g. BOTH_CORE/AMBIGUOUS) is only genuine complementarity evidence when
    # UNCONTRADICTED. cd and overlapping_subject_refs come from the SAME rggmci.py subject-tiling
    # accumulator (Phase 4) -- and that module\'s own subject_tiling_verdict computation already
    # demotes cd>=1-AND-ov>=1 to MIXED_SUBJECT_SIGNAL (never a clean COMPLEMENTARY_SPLIT) for
    # exactly this reason: a pile of co-present overlapping/paralogous subject hits means the two
    # contigs also look like duplicate copies of the SAME machinery, not solely disjoint halves of
    # one pathway. A raw cdr>=3 count that ignores that contradiction would grant this proof from
    # data the module that computed it has already flagged as ambiguous (real cohort case, .368
    # AS-XXX BGC014+BGC033: cd=6 but ov=22 -- a 22:6 paralogy-dominant signal -- subject_tiling_verdict
    # MIXED_SUBJECT_SIGNAL, yet the unfixed cdr>=3 check alone still returned True).
    if cdr < 3:
        return "NOT_MET"
    if "overlapping_subject_refs" not in row:
        # Legacy _4A schema without the column. Owner ruling 6 Nov 2026: hold it as unmeasured, exactly like a
        # blank cell (LOGIC_EVIDENCE_HOLD). It never reads as zero overlap and never lets the logic proof pass.
        return "UNRESOLVED_NO_OVERLAP_COLUMN"
    ov = _count_cell(row.get("overlapping_subject_refs"))
    if ov is None:
        return "UNRESOLVED"
    return "PRESENT" if ov == 0 else "NOT_MET"


_LOGIC_PRESENT = ("PRESENT",)
_LOGIC_UNRESOLVED = ("UNRESOLVED", "UNRESOLVED_NO_OVERLAP_COLUMN")


def _logic_proof(row):
    return _logic_proof_state(row) in _LOGIC_PRESENT


def two_proof_join(rggmci_4a_csv, ks_scan):
    """Return (rows, summary). rows = list of dicts for _4D. ks_scan = run_pks_ks_scan result."""
    cidx = _clade_index(ks_scan)
    rows = []
    counts = {"TWO_PROOF_RESCUE": 0, "MULTI_CHANNEL_HOLD": 0, "LOGIC_EVIDENCE_HOLD": 0, "RGGMCI_ONLY": 0,
              "KS_CLADE_ONLY": 0, "WEAK": 0}
    seen_pairs = set()
    # 1) walk RG-GMCI ranked pairs
    if rggmci_4a_csv and os.path.exists(rggmci_4a_csv):
        with open(rggmci_4a_csv, newline="") as fh:
            for row in csv.DictReader(fh):
                ca, cb = _short(row.get("contig_a")), _short(row.get("contig_b"))
                seen_pairs.add(frozenset((ca, cb)))
                logic_state = _logic_proof_state(row)
                logic = logic_state in _LOGIC_PRESENT
                conf = (row.get("rggmci_confidence") or "").strip()
                shared = cidx.get(ca, set()) & cidx.get(cb, set())
                ks = bool(shared)
                if logic and ks and conf == "HIGH_RG_GMCI_RESCUE":
                    v = "TWO_PROOF_RESCUE"
                elif logic:
                    # Owner ruling 20 Oct (.455): a rescue needs a HIGH pair on both routes. A MODERATE pair with
                    # both proofs stays RGGMCI_ONLY; its shared KS clade is still recorded in ks_clade_id.
                    v = "RGGMCI_ONLY"
                elif ks and conf in HIGH:
                    # .368: RG-GMCI ranked this pair HIGH/MODERATE but the complementarity (logic) proof did
                    # NOT clear, and the KS channel independently groups it -> two homology channels concordant,
                    # complementarity still owed. Advisory HOLD, never a rescue (surfacer only). This is the
                    # subset previously mislabeled KS_CLADE_ONLY even though RG-GMCI DID rank the pair.
                    v = "MULTI_CHANNEL_HOLD"
                elif logic_state in _LOGIC_UNRESOLVED:
                    # P300-144: the overlap cell is blank or malformed, so the logic proof is neither met nor
                    # refuted. Hold it; never WEAK ("below both bars") and never a rescue.
                    v = "LOGIC_EVIDENCE_HOLD"
                elif ks:
                    v = "KS_CLADE_ONLY"
                else:
                    v = "WEAK"
                counts[v] += 1
                rows.append({
                    "contig_a": ca, "contig_b": cb, "verdict": v,
                    "rggmci_confidence": (row.get("rggmci_confidence") or "").strip(),
                    "rggmci_score": (row.get("rggmci_score") or "").strip(),
                    "functional_rescue_class": (row.get("functional_rescue_class") or "").strip(),
                    "ks_clade_id": ";".join(sorted(shared)) if shared else "",
                    "bgc_a": (row.get("bgc_a") or "").strip(), "bgc_b": (row.get("bgc_b") or "").strip(),
                    "_overlap_column_absent": logic_state == "UNRESOLVED_NO_OVERLAP_COLUMN",
                })
    # 2) KS-clade links RG-GMCI never ranked (reference-dark) -> KS_CLADE_ONLY
    for c in ks_scan.get("cross_contig_clades", []):
        conts = [_short(x) for x in c["contigs"]]
        for i in range(len(conts)):
            for j in range(i + 1, len(conts)):
                fp = frozenset((conts[i], conts[j]))
                if fp in seen_pairs:
                    continue
                seen_pairs.add(fp)
                counts["KS_CLADE_ONLY"] += 1
                rows.append({
                    "contig_a": conts[i], "contig_b": conts[j], "verdict": "KS_CLADE_ONLY",
                    "rggmci_confidence": "", "rggmci_score": "", "functional_rescue_class": "",
                    "ks_clade_id": c["clade_id"], "bgc_a": "", "bgc_b": "",
                })
    summary = (f"two-proof rescue: {counts['TWO_PROOF_RESCUE']} TWO_PROOF, "
               f"{counts['MULTI_CHANNEL_HOLD']} MULTI_CHANNEL_HOLD (2 homology channels, complementarity owed), "
               f"{counts['LOGIC_EVIDENCE_HOLD']} LOGIC_EVIDENCE_HOLD (overlap count blank, unreadable or absent), "
               f"{counts['KS_CLADE_ONLY']} KS-only (reference-dark), {counts['RGGMCI_ONLY']} RGGMCI-only. "
               f"Candidates for adjudication — not merges. Second-proof channels share the candidate's source archive; "
               f"they corroborate computationally and are not independent source evidence. Judgment deferred.")
    return rows, summary, counts


TWO_PROOF_LOGIC_VERSION = "4"  # .368: +MULTI_CHANNEL_HOLD (2). .452: +LOGIC_EVIDENCE_HOLD, legacy-overlap note (3). .464: missing overlap column held as unmeasured (4). bump on gate change.
_LEGACY_OVERLAP_NOTE = ("overlap count absent (legacy _4A without overlapping_subject_refs); held as unmeasured, "
                        "not read as zero; re-run the package to measure it")
_INTERP = {
    "TWO_PROOF_RESCUE": "complementary two-proof candidate (RG-GMCI logic + KS-clade homology)",
    "MULTI_CHANNEL_HOLD": ("two homology channels concordant (RG-GMCI HIGH/MODERATE + KS-clade), complementarity "
                           "proof NOT met — advisory HOLD, NOT a rescue; COMPLEMENTARY_SPLIT still required"),
    "LOGIC_EVIDENCE_HOLD": ("RG-GMCI HIGH/MODERATE with disjoint references, but the overlapping-reference count is absent, "
                            "blank or unreadable — logic proof unresolved, HOLD, NOT a rescue"),
    "KS_CLADE_ONLY": "reference-dark KS-clade link (surface for adjudication)",
    "RGGMCI_ONLY": "logic-only rescue (no shared KS clade)",
    "WEAK": "below both bars",
}


# Every second-proof channel is computed from the same antiSMASH result the candidate pair came from.
# A separate computational feature is corroboration, not independent source evidence or validated linkage.
SOURCE_DEPENDENCY = {
    "KS_CLADE": ("SAME_SOURCE: KS clades come from the package's own KS scan of the same assembly; "
                 "computational corroboration, not independent source evidence"),
    "CORE_COMPLETION": ("SAME_SOURCE: class-core reading from the same antiSMASH archive as the candidate review; "
                        "separate from homology but not independent source evidence"),
    "INTACT_RELATIVE_POSITION": ("SAME_SOURCE_AND_SHARED_HOMOLOGY: reads the same ClusterBlast hits as RG-GMCI; "
                                 "not independent of the candidate channel"),
    "NONE": "",
}


def write_4d_csv(rows, out_path, strain_id=""):
    cols = ["strain", "contig_a", "contig_b", "verdict", "interpretation", "rggmci_confidence", "rggmci_score",
            "functional_rescue_class", "ks_clade_id", "bgc_a", "bgc_b", "two_proof_logic_version", "claim_note", "rule_policy", "identity_a", "identity_b",
            "second_proof_channel", "independent_proof_state", "position_verdict", "position_reference", "kcb_role",
            "core_completion", "second_proof_source_dependency", "position_gap_genes", "position_relative_identity_a",
            "position_relative_identity_b", "position_relative_assembly"]
    note = ("two-proof candidate for adjudication; homology-guided linkage, NOT a merge or nucleotide join; "
            "the review lane adjudicates; judgment deferred")
    order = {"TWO_PROOF_RESCUE": 0, "MULTI_CHANNEL_HOLD": 1, "LOGIC_EVIDENCE_HOLD": 2, "KS_CLADE_ONLY": 3,
             "RGGMCI_ONLY": 4, "WEAK": 5}
    # Reuse the bundle's unique sibling staging owner. Preserve final replacement policy
    # and every serialized row; a predictable foreign out_path + '.tmp' is never touched.
    out_path = str(out_path)
    try:
        from .packaging import atomic_open
    except ImportError:  # direct-script console fallback already adds the bundle root
        from mamey.packaging import atomic_open
    with atomic_open(out_path, "w", newline="") as fh:
        w = _SafeDictWriter(fh, fieldnames=cols)
        w.writeheader()
        for r in sorted(rows, key=lambda x: order.get(x["verdict"], 9)):
            r2 = dict(r); r2["strain"] = strain_id
            r2["claim_note"] = note + "; " + _LEGACY_OVERLAP_NOTE if r2.pop("_overlap_column_absent", False) else note
            r2["interpretation"] = _INTERP.get((r2.get("verdict") or "").strip(), "")
            if r2.get("rule_policy") in ("nonks_position_v1", "class_routed_v1") and r2.get("second_proof_channel") == "INTACT_RELATIVE_POSITION":
                r2["interpretation"] = ("complementary HIGH linkage candidate + position CONSISTENT; adjudication required" if r2.get("verdict") == "TWO_PROOF_RESCUE" else "position veto; retain as contradicted candidate" if r2.get("verdict") == "POSITION_VETO" else "position insufficient; independent proof unresolved")
            if r2.get("rule_policy") == "class_routed_v1" and r2.get("second_proof_channel") == "CORE_COMPLETION":
                r2["interpretation"] = ("complementary HIGH linkage candidate + class core completed across the pieces; adjudication required"
                                        if r2.get("verdict") == "TWO_PROOF_RESCUE" else "veto: duplicated core gene or far-apart complete relative; retain as contradicted candidate"
                                        if r2.get("verdict") == "POSITION_VETO" else "core completion not shown; independent proof unresolved")
            r2.setdefault("rule_policy", "ks_clade_v2")
            r2.setdefault("second_proof_channel", "KS_CLADE" if r2.get("ks_clade_id") else "NONE")
            r2.setdefault("independent_proof_state", "PRESENT" if r2.get("ks_clade_id") else "NOT_OBSERVED")
            r2.setdefault("position_verdict", "NOT_READ")
            r2.setdefault("kcb_role", "SUPPORTING_ONLY; never independent second proof")
            r2.setdefault("core_completion", "")
            for key in ("position_gap_genes", "position_relative_identity_a", "position_relative_identity_b",
                        "position_relative_assembly"):
                r2.setdefault(key, "")
            r2["second_proof_source_dependency"] = SOURCE_DEPENDENCY.get(r2.get("second_proof_channel") or "NONE", "")
            r2["two_proof_logic_version"] = (r2["rule_policy"] if r2.get("rule_policy") in ("nonks_position_v1", "class_routed_v1")
                                             else TWO_PROOF_LOGIC_VERSION)
            w.writerow(r2)
    return out_path


if __name__ == "__main__":  # standalone: python rescue_two_proof.py <_4A.csv> <zip> [strain]
    import sys, json
    from pks_ks_scan import run_pks_ks_scan
    a4, zp = sys.argv[1], sys.argv[2]
    sid = sys.argv[3] if len(sys.argv) > 3 else "?"
    scan = run_pks_ks_scan(zp)
    rows, summary, counts = two_proof_join(a4, scan)
    emit(summary, json.dumps(counts, indent=2), sep="\n")
    for r in rows:
        if r["verdict"] in ("TWO_PROOF_RESCUE", "KS_CLADE_ONLY"):
            emit(r["verdict"], r["contig_a"], r["contig_b"], r["rggmci_confidence"],
                  r["functional_rescue_class"], r["ks_clade_id"])
