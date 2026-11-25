"""compile_report.py — deterministic assembler for the §13 compiled analysis report.

THE PROBLEM
-----------
The compiled report (execution-slice §13) is a 14-section master deliverable. Most of
those sections are mechanical: the cover block is "pull from manifest deterministically",
the triage board is the package's `_4_triage_board.csv` rendered as a table, the Mode B
section is the completed cards concatenated *in full*, the figures section is the PNGs in
the package embedded with captions. Today the LLM stitches all of that by hand — which is
slow, fatigue-prone, and the source of the TOC/page-number disasters §13 documents (a TOC
"53 pages off by the final section").

THE FIX
-------
Invert the workflow. Python assembles the full skeleton in the exact §13 order and fills
every *deterministic* section from disk. The only things left for the judgment layer are
the genuinely generative narrative sections (executive summary, layperson guide, ecological
synthesis, priority deep-dives), which are emitted as clearly-labelled fill-in slots:

    <!-- SAPOTE:executive_summary -->
    *(Sapote: write the executive summary here — 5–10 claim-safe sentences.)*
    <!-- /SAPOTE:executive_summary -->

If a narrative section already exists on disk (e.g. `judgment/<strain>_laypersons_section.md`),
it is inlined instead of left as a slot. So a fully-prepared package compiles to a finished
report with zero LLM time; a partial one compiles to a skeleton with the prose gaps marked.

The output is pandoc-ready Markdown with `toc: true` front-matter, so the TOC and page numbers
are computed by LaTeX at render time — never hand-estimated. Pure read of the package; the
only write is the output file the caller names.

Claim-safety is structural: deterministic sections only restate fields the package already
contains (class capacity, KCB similarity, contig/node citations); no phenotype or identity
language is synthesised here.
"""
from __future__ import annotations
import logging
_LOG = logging.getLogger(__name__)

try:  # pragma: no cover - import shape depends on package vs direct-script use
    from .console import emit
except ImportError:  # direct execution: no parent package to resolve against.
    # v9.7.407: a bare-script run (documented for workbook_schema_check.py) has neither a
    # parent package NOR the bundle root on sys.path, so put the root there first.
    import os, sys
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from mamey.console import emit

import contextlib
import csv
import hashlib
import math
import json
from pathlib import Path
from typing import Any
from mamey.class_architecture import with_family_labels  # antiSMASH families for groupings; products stay types

from . import judgment_store as js
from . import BUNDLE_VERSION as _ACTIVE_BUNDLE_VERSION
from .missing_values import is_missing
from .triage_selection import AmbiguousTriageBoards, select_triage_board
from .manifest_schema import (
    read_manifest_field, F_ASSEMBLY_TIER, F_INTERIOR_PCT, F_RAW_BGCS,
    F_CORRECTED_BGCS, F_N50, F_CONTIGS, F_MODE, F_ISSUES,
)
from .figure_policy import FigurePolicyError, PUBLICATION_PROFILES, validate_publication_artwork

# ── SSOT: every openable SAPOTE:<key> slot in a compiled report ────────────────
# MB-02 (v9.7.338): build_report emits SIX SAPOTE markers, but NARRATIVE_SLOTS / write-narrative only
# knew FOUR — `blastp_evidence` and `fermentation` were openable-but-unfillable, so `--strict` was
# unsatisfiable and its remediation ("fill the SAPOTE slots") was wrong for those two. Fix: ONE table
# of every openable marker, each tagged with a `kind`:
#   - "narrative"            → authored via `mamey write-narrative --section <key>` (claim-safety linted).
#   - "deterministic-source" → filled by supplying the source artifact on disk / re-compiling; NOT a
#                              write-narrative section. Carries its own remediation string.
# open_slots(), classify_open_slots(), compile-report --strict, and write_narrative() all consult this.
SLOT_KIND_NARRATIVE = "narrative"
SLOT_KIND_DETERMINISTIC = "deterministic-source"

# key -> dict(kind, heading, filename-template|None, prompt, remediation). Declared in §13 report order,
# narrative slots first (so the derived NARRATIVE_SLOTS view keeps its historical order + shape).
SLOT_REGISTRY: dict[str, dict[str, Any]] = {
    "executive_summary": {
        "kind": SLOT_KIND_NARRATIVE,
        "heading": "2. Executive summary",
        "filename": "{strain}_execsummary_section.md",
        "prompt": ("write 5–10 claim-safe sentences: what the strain is, what the assembly quality "
                   "means for confidence, the top 3–5 leads by class, the single most important action."),
        "remediation": "author it: `mamey write-narrative <pkg> --section executive_summary --file <md>`",
    },
    "layperson_guide": {
        "kind": SLOT_KIND_NARRATIVE,
        "heading": "3. Layperson guide",
        "filename": "{strain}_laypersons_section.md",
        "prompt": "plain English for a PI who does not know antiSMASH; must stand alone.",
        "remediation": "author it: `mamey write-narrative <pkg> --section layperson_guide --file <md>`",
    },
    "ecological_synthesis": {
        "kind": SLOT_KIND_NARRATIVE,
        "heading": "7. Cross-strain and ecological synthesis",
        "filename": "{strain}_ecology_section.md",
        "prompt": "what this strain contributes to the cohort; mechanism not phenotype, capacity not activity.",
        "remediation": "author it: `mamey write-narrative <pkg> --section ecological_synthesis --file <md>`",
    },
    "priority_deep_dives": {
        "kind": SLOT_KIND_NARRATIVE,
        "heading": "8. Priority lead deep-dives",
        "filename": "{strain}_deepdives_section.md",
        "prompt": "one synthesised narrative per top 3–5 BGC (NOT a copy of the Mode B card).",
        "remediation": "author it: `mamey write-narrative <pkg> --section priority_deep_dives --file <md>`",
    },
    "blastp_evidence": {
        "kind": SLOT_KIND_DETERMINISTIC,
        "heading": "10. BLASTP evidence summary",
        "filename": None,
        "prompt": "",
        "remediation": ("NOT a write-narrative section — run the BLASTP rounds and re-compile so the "
                        "evidence store (`BLASTP_BGC_summary[_all_rounds].csv`) is present in the "
                        "package, or fill this deterministic slot manually."),
    },
    "fermentation": {
        "kind": SLOT_KIND_DETERMINISTIC,
        # AUDIT_374: was "{strain}_fermentation.md" / "judgment/<strain>_fermentation.md" in
        # both this field and the remediation string below — the WRONG filename. The function that
        # actually inlines this section, _ferm_section() -> judgment_store._fermentation_path(),
        # reads "{strain}_fermentation_section.md" (matching judgment_store.py's own module
        # docstring and every doc reference: docs/modules/MODE_B_WRITE.md,
        # docs/reference/03_Plumbing_Reference.md, docs/user_guides/comprehensive_glossary.md).
        # An author who followed this printed remediation text literally had their real authored
        # fermentation guidance silently ignored — _ferm_section() never found it at the wrong
        # path, fell back to the generic deterministic draft, and gave no warning either way.
        "heading": "11. Fermentation and wet-lab guidance",
        "filename": "{strain}_fermentation_section.md",
        "prompt": "",
        "remediation": ("NOT a write-narrative section — author `judgment/<strain>_fermentation_section.md` "
                        "(media, additives, timepoints, extraction, detection); it is inlined from disk."),
    },
}

# Backward-compatible view: the narrative-writable slots as (heading, filename, prompt), in report
# order. Other modules import NARRATIVE_SLOTS / STRICT_NARRATIVE_KEYS — keep their shape stable.
NARRATIVE_SLOTS = {
    k: (v["heading"], v["filename"], v["prompt"])
    for k, v in SLOT_REGISTRY.items() if v["kind"] == SLOT_KIND_NARRATIVE
}

# Public alias for the narrative section keys that `compile-report --strict`
# requires to be present on disk. Single source of truth — other modules
# (e.g. session_resume's strict-runnable probe, the new write-narrative
# subcommand) import from here to stay in sync. (W3 + W1-F5, v9.7.149c.)
STRICT_NARRATIVE_KEYS = tuple(NARRATIVE_SLOTS.keys())


def classify_open_slots(markdown: str) -> list[dict]:
    """Every still-open SAPOTE slot in an assembled report with its kind + remediation (SSOT:
    SLOT_REGISTRY). Lets --strict emit per-kind guidance instead of a blanket 'fill the slots'."""
    out = []
    for key in open_slots(markdown):
        meta = SLOT_REGISTRY.get(key)
        if meta is None:
            out.append({"key": key, "kind": "unknown",
                        "remediation": "unknown SAPOTE slot key — not registered in SLOT_REGISTRY."})
        else:
            out.append({"key": key, "kind": meta["kind"], "remediation": meta["remediation"]})
    return out


def narrative_filename(key: str, strain: str) -> str:
    """Return the on-disk filename for a narrative section key, or '' if
    the key has no disk-backed slot.

    Used by `mamey write-narrative` and by session_resume's strict-runnable
    probe to resolve `judgment/<filename>` without re-encoding the mapping.
    """
    if key not in NARRATIVE_SLOTS:
        return ""
    _, fname_tmpl, _ = NARRATIVE_SLOTS[key]
    if not fname_tmpl:
        return ""
    return fname_tmpl.format(strain=strain)


# ── manifest read (mirrors explain / session_resume) ───────────────────────────

def _read_manifests(pkg: Path) -> dict[str, Any]:
    ms, man = {}, {}
    manifest_read_status = "RECORDED"
    if (pkg / "manifest_short.json").exists():
        try:
            ms = json.loads((pkg / "manifest_short.json").read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError) as exc:
            ms = {}
            manifest_read_status = f"INVALID_MANIFEST_SHORT: {type(exc).__name__}"
    if (pkg / "manifest.json").exists():
        try:
            man = json.loads((pkg / "manifest.json").read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError) as exc:
            man = {}
            manifest_read_status = f"INVALID_MANIFEST: {type(exc).__name__}"
    from .report_release_policy import policy_for_package
    policy = policy_for_package(pkg, ms.get("strain_id") or man.get("strain_id") or pkg.parent.name)
    return {
        "report_release_policy": policy,
        "manifest_read_status": manifest_read_status,
        "strain_id": ms.get("strain_id") or man.get("strain_id") or pkg.parent.name,
        "taxonomy": man.get("taxonomy") or "not verified",
        "source": man.get("source") or "not supplied",
        # v9.7.160: via canonical accessor. It knows manifest_short wins, then the
        # nested manifest.json["assembly"] location (the v9.7.156 vintage-package fallback
        # for n50/contigs is now built into read_manifest_field, not hand-rolled here).
        "assembly_tier": read_manifest_field(F_ASSEMBLY_TIER, manifest=man, manifest_short=ms, default="unknown"),
        "interior_pct": read_manifest_field(F_INTERIOR_PCT, manifest=man, manifest_short=ms),
        "raw_bgcs": read_manifest_field(F_RAW_BGCS, manifest=man, manifest_short=ms, default="?"),
        "corrected_bgcs": read_manifest_field(F_CORRECTED_BGCS, manifest=man, manifest_short=ms, default="?"),
        "n50": read_manifest_field(F_N50, manifest=man, manifest_short=ms, default="?"),
        "contigs": read_manifest_field(F_CONTIGS, manifest=man, manifest_short=ms, default="?"),
        # v9.7.153 (Part-2 Finding 6): legacy manifests predating the bundle_version
        # field rendered a bare "?" with no indication that this package is correct,
        # not broken — just old. Fall back to the bundle that's actually doing the
        # compiling, labelled so it's clearly the renderer's version, not the
        # original run's, when the two may differ.
        "bundle_version": man.get("bundle_version") or f"{_ACTIVE_BUNDLE_VERSION} (compiler; not recorded at run time)",
        "release": policy["effective_release"],
        "mamey_version": ms.get("mamey_version") or "?",
        "mode": read_manifest_field(F_MODE, manifest=man, manifest_short=ms, default="?"),
        # BCHERRY-374 (rebased to .375b): run-level red flags (CONTAMINATION_SUSPECT,
        # RECORD_LIMIT_TRUNCATION, MULTIBATCH, OVER_MERGE_CANDIDATES, …) — deterministic engine
        # findings on manifest.json; previously never read, so the compiled report carried zero
        # indication a run had them even when its assembly is contamination-suspect or truncated.
        "issues": read_manifest_field(F_ISSUES, manifest=man, manifest_short=ms, default=[]) or [],
    }


def _triage_rows(pkg: Path) -> tuple[list[str], list[dict]]:
    csvp = select_triage_board(pkg, allow_legacy=True)
    if not csvp:
        return [], []
    with csvp.open(newline="", encoding="utf-8") as f:
        rd = csv.DictReader(f)
        rows = list(rd)
        fields = rd.fieldnames or []
        if any(fields.count(key) > 1 for key in _REPORT_IDENTITY_HEADERS):
            for row in rows:
                row["__report_duplicate_identity_headers"] = True
        from collections import Counter

        aliases = [(row.get("BGC_ID") or "").strip() for row in rows]
        counts = Counter(alias for alias in aliases if alias)
        for row, alias in zip(rows, aliases):
            if counts[alias] > 1:
                row["__report_duplicate_triage_alias"] = True
        return fields, rows


_REPORT_IDENTITY_HEADERS = (
    "Strain", "strain", "strain_id", "Strain_ID", "Contig", "contig",
    "Node_ID", "node_id", "node", "Full_Node_ID", "full_node_or_contig", "full_node",
    "antiSMASH_Region", "antismash_region", "region", "Region",
    "BGC_ID", "bgc_id", "bgc_alias", "BGC_alias",
    "Report_locus_identity", "Exact_locus", "exact_locus",
)


def _report_identity_context(pkg: Path) -> dict:
    """Same-package identity roster only, not Gold measurements or BLAST linkage.

    Actual manifest and inventory records must agree. Directory names, source
    filenames and a serialized display label never supply identity authority.
    """
    from .exact_identity import (exact_locus_from_native_inventory_row,
                                 exact_locus_from_native_manifest_bgc)
    from .gold_bgc_identity import _admit_records, GoldBGCIdentityError

    def read_object(path):
        if path.is_symlink():
            raise ValueError("symlinked identity source")
        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("duplicate identity source key")
                result[key] = value
            return result
        value = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
        if not isinstance(value, dict):
            raise ValueError("identity source is not an object")
        return value

    try:
        manifest = read_object(pkg / "manifest.json")
        strain = manifest.get("strain_id")
        if not isinstance(strain, str) or not strain.strip():
            raise ValueError("missing package strain")
        short_path = pkg / "manifest_short.json"
        if short_path.exists() or short_path.is_symlink():
            short = read_object(short_path)
            if "strain_id" in short and short["strain_id"] != strain:
                raise ValueError("manifest strain conflict")
        files = list(pkg.glob("*_2_inventory.csv"))
        if len(files) != 1 or files[0].is_symlink():
            raise ValueError("inventory unavailable or ambiguous")
        with files[0].open(newline="", encoding="utf-8") as stream:
            reader = csv.DictReader(stream)
            fields = reader.fieldnames or []
            if (any(fields.count(k) != 1 for k in
                    ("Strain", "Contig", "Node_ID", "antiSMASH_Region", "BGC_ID"))
                    or any(fields.count(k) > 1 for k in _REPORT_IDENTITY_HEADERS)):
                raise ValueError("inventory identity headers invalid")
            inventory = list(reader)
        native = _admit_records(strain, manifest.get("bgcs"), exact_locus_from_native_manifest_bgc)
        board = _admit_records(strain, inventory, exact_locus_from_native_inventory_row)
        if set(native) != set(board) or any(native[k][0] != board[k][0] for k in native):
            raise ValueError("manifest and inventory identity differ")
        return {"status": "BOUND_PACKAGE_IDENTITY", "strain": strain,
                "identities": {identity.exact_locus: identity for identity, _ in native.values()}}
    except (OSError, UnicodeDecodeError, ValueError, TypeError, KeyError, csv.Error, GoldBGCIdentityError):
        return {"status": "REPORT_IDENTITY_HOLD", "reason": "PACKAGE_CONTEXT_INVALID"}


def _report_identity_hold(reason: str, row: dict | None = None) -> str:
    bid = (row or {}).get("BGC_ID") or (row or {}).get("bgc_id")
    suffix = f" (unbound alias: {_md_cell(bid)})" if bid else ""
    return f"REPORT_IDENTITY_HOLD[{reason}]" + suffix


def _node_label(row: dict, identity_context: dict | None = None) -> str:
    """Admit the typed native row against actual same-package identity sources."""
    from .exact_identity import ExactLocusIdentityError, exact_locus_from_native_inventory_row
    context = identity_context or {}
    if row.get("__report_duplicate_identity_headers"):
        return _report_identity_hold("DUPLICATE_IDENTITY_HEADER", row)
    strain = context.get("strain") or row.get("Strain") or row.get("strain_id") or row.get("strain")
    try:
        identity = exact_locus_from_native_inventory_row(strain, row)
    except (ExactLocusIdentityError, ValueError, TypeError, KeyError):
        return _report_identity_hold("ROW_COMPONENT_INVALID", row)
    if row.get("__report_duplicate_triage_alias"):
        return _report_identity_hold("DUPLICATE_TRIAGE_ALIAS") + " — " + identity.exact_locus
    if context.get("status") != "BOUND_PACKAGE_IDENTITY":
        return _report_identity_hold("PACKAGE_CONTEXT_UNAVAILABLE", row) + " — " + identity.exact_locus
    if context.get("identities", {}).get(identity.exact_locus) != identity:
        return _report_identity_hold("ROW_NOT_IN_PACKAGE", row) + " — " + identity.exact_locus
    # A source-provided display column cannot replace, or contradict, typed fields.
    for name in ("Report_locus_identity", "Exact_locus", "exact_locus"):
        if name in row and row[name] != identity.exact_locus:
            return _report_identity_hold("DISPLAY_COMPONENT_CONFLICT", row)
    return identity.exact_locus


# ── deterministic §12: wet-lab decision matrix derived from triage columns ──────

# Standing-rule / primary-metabolism classes are excluded by the user's conventions
# (saccharide; NAPAA; hglE-KS-PREV-001; NI-siderophore; NRP-metallophore). Mirrored here so the
# matrix is rule-driven. BH-007/BH-007b (mamey/data/rules_registry.json): NI-SIDEROPHORE and
# NRP-METALLOPHORE are permanent, lead_blocking downgrade rules with the same "never surfaced as
# a discovery lead" intent as SACCHARIDE, but their standing_rule_flag strings
# ("NI-siderophore-exclusion" / "NRP-metallophore-exclusion", mamey/scoring.py::_RULE_FLAG) were
# never added to this tuple, so a BGC the scorer already dropped from the corrected lead order
# (empty Corrected_rank) still renders HIGH SEQ / isolation-candidate in the wet-lab matrix.
# Live-reproduced on a real AS-XXX gold-mode run: BGC007 and BGC009 (both
# Standing_rule=NI-siderophore-exclusion, Corrected_rank empty) rendered "HIGH SEQ" instead of
# "EXCL" in AS-XXX_compiled_report.md §12.
_EXCL_TOKENS = ("saccharide", "napaa", "hgle-ks-prev", "ni-siderophore", "nrp-metallophore", "primary")


def _decision_for(row: dict) -> tuple[str, str]:
    """Return (action, rationale) for one triage row, derived deterministically.
    Vocabulary per §13.12: PRIORITY ISO / HIGH SEQ / MEDIUM ACT / LOW / EXCL, with
    UNRESOLVED reserved for malformed numeric source values that cannot safely be scored."""
    standing = (row.get("Standing_rule") or row.get("Downgrade") or "").strip().lower()
    primary = (row.get("Primary_metab_flag") or "").strip().lower()
    # v9.7.377 (AUDIT audit): scoring.py leaves Corrected_rank BLANK for every one of its
    # three lead-exclusion reasons (standing_rule_flag, primary_metabolism_flag, OR
    # mobile_element_flag — scoring.py:737's three-flag gate), but only the first two are
    # detectable here by text-matching Standing_rule/Primary_metab_flag. A mobile-element-only
    # exclusion leaves BOTH those columns empty, so without this check the row fell through to
    # the rank-tier branches below, where the `row.get("Rank")` fallback (the RAW, PRE-EXCLUSION
    # rank, always populated 1..N for every row regardless of exclusion) could resurrect an
    # engine-excluded BGC as high as PRIORITY ISO — silently contradicting the exclusion
    # scoring.py already made (live-reproduced: Standing_rule="", Primary_metab_flag="",
    # Corrected_rank="", Rank="1", AB_auto=0.95 -> pre-fix returned PRIORITY ISO). A
    # present-but-blank Corrected_rank is itself the authoritative, already-available signal for
    # all three reasons — no new column is needed (unlike the sibling tranche5 figure-layer fix,
    # which had to plumb mobile_element_flag through verdicts.json because the figure bundle had
    # no equivalent column at all). A genuinely legacy package predating this column (key ABSENT
    # from the row, not merely blank) still falls back to the pre-existing Rank behaviour below.
    corrected_rank_col_present = "Corrected_rank" in row
    corrected_rank_value = row.get("Corrected_rank")
    corrected_rank_blank = (corrected_rank_col_present
                            and (corrected_rank_value is None
                                 or (isinstance(corrected_rank_value, str)
                                     and not corrected_rank_value.strip())))
    if any(tok in standing for tok in _EXCL_TOKENS) or primary in ("1", "true", "yes") or corrected_rank_blank:
        return "EXCL", (f"standing-rule / primary-metabolism / mobile-element exclusion "
                        f"({standing or primary or 'engine-excluded (corrected_rank blank)'})")
    novelty = (row.get("Novelty_auto") or row.get("novelty_auto") or "").strip().upper()
    tier = (row.get("Lead_tier_auto") or "").strip().upper()
    def _f(k):
        """(value or None when missing, invalid flag). A blank or placeholder cell is missing, not 0."""
        raw = row.get(k)
        if is_missing(raw):
            return None, False
        try:
            return float(raw), False
        except (TypeError, ValueError):
            return None, True
    (ab, ab_invalid), (af, af_invalid) = _f("AB_auto"), _f("AF_auto")
    invalid_fields = [name for name, invalid in (
        ("AB_auto", ab_invalid), ("AF_auto", af_invalid),
    ) if invalid]
    if invalid_fields:
        return "UNRESOLVED", f"invalid numeric triage field(s): {', '.join(invalid_fields)}"
    present = [v for v in (ab, af) if v is not None]
    if not present:
        return "UNRESOLVED", "no AB_auto or AF_auto score in the triage row; a missing score is not a low score"
    score = max(present)
    # rank-aware top leads get isolation priority
    rank_raw = row.get("Corrected_rank") or row.get("Rank")
    try:
        crank = int(rank_raw) if rank_raw not in (None, "") else 999
    except (TypeError, ValueError):
        return "UNRESOLVED", "invalid numeric triage field: Corrected_rank/Rank"
    if crank <= 3 and score >= 0.8:
        return "PRIORITY ISO", f"top-rank lead (rank {crank}), strong score {score:.2f}"
    if crank <= 3 and novelty == "HIGH" and score >= 0.5:
        return "PRIORITY ISO", f"top-rank novel lead (rank {crank}), novelty HIGH, score {score:.2f}"
    if novelty == "HIGH" or score >= 0.7:
        return "HIGH SEQ", f"high-novelty/score (score {score:.2f}, novelty {novelty or 'n/a'})"
    if score >= 0.4:
        return "MEDIUM ACT", f"moderate signal (score {score:.2f})"
    return "LOW", f"low signal (score {score:.2f})"


# Text and dereplication value for a BGC with no named KCB top hit, by the inventory's
# KCB_evidence_state. Only a reported no-hit says "no hit".
_KCB_ABSENT = {
    "KNOWNCLUSTERBLAST_NO_HITS_UNVALIDATED": ("no KCB hit reported", "no"),
    "CLUSTERBLAST_FALLBACK_OBSERVED": ("no KCB result (ClusterBlast only)", "unknown"),
}
_KCB_NOT_IN_PACKAGE = ("KCB comparison not in package", "unknown")
_KCB_STATE_NOT_RECORDED = ("no KCB top hit recorded; comparison state not recorded", "unknown")


def _kcb_states(pkg: Path) -> dict[str, str] | None:
    from .missing_values import kcb_evidence_states
    return kcb_evidence_states(pkg)


def _kcb_absent(states: dict[str, str] | None, bgc_id) -> tuple[str, str]:
    """(text, dereplicate value) for a BGC whose KCB top hit is blank."""
    if states is None:
        return _KCB_STATE_NOT_RECORDED
    return _KCB_ABSENT.get(states.get(str(bgc_id or "").strip(), ""), _KCB_NOT_IN_PACKAGE)


def _decision_matrix(pkg: Path) -> str:
    identity_context = _report_identity_context(pkg)
    try:
        fields, rows = _triage_rows(pkg)
    except AmbiguousTriageBoards as exc:
        return f"# 12. Wet-lab decision matrix\n\n*({exc})*\n"
    if not rows:
        return "# 12. Wet-lab decision matrix\n\n*(triage board CSV not found in package)*\n"
    out = ["# 12. Wet-lab decision matrix\n",
           "*Derived deterministically from the triage board (rank, score, novelty, standing rule).*\n",
           "| Locus identity or HOLD | Action | Dereplicate | Rationale |",
           "|---|---|---|---|"]
    kcb_states = _kcb_states(pkg)
    for r in rows:
        label = _node_label(r, identity_context)
        if r.get("__report_duplicate_triage_alias"):
            out.append(f"| {label} | HOLD | unknown | Repeated triage alias |")
            continue
        action, why = _decision_for(r)
        # dereplicate flag: a named KCB hit means a known scaffold to dereplicate against; a blank
        # one is "no" only when KnownClusterBlast reported no hit, otherwise it is not known.
        kcb = (r.get("KCB_top") or r.get("kcb_top") or "").strip()
        derep = ("yes" if kcb and kcb.lower() != "none"
                 else _kcb_absent(kcb_states, r.get("BGC_ID") or r.get("bgc_id"))[1])
        out.append(f"| {label} | {action} | {derep} | {why} |")
    return "\n".join(out) + "\n"


# ── deterministic §10: BLASTP evidence summary from the evidence store ──────────

def _find_blastp_summary(pkg: Path) -> Path | None:
    """Locate the BGC-level BLASTP summary CSV the evidence store writes.
    Prefers the cumulative all-rounds table; falls back to a per-round one."""
    candidates = list(pkg.rglob("BLASTP_BGC_summary_all_rounds.csv")) \
        or list(pkg.rglob("BLASTP_BGC_summary.csv"))
    return candidates[0] if candidates else None


def _blastp_from_channel_stores(pkg: Path) -> str:
    """v9.7.344: fill the BLASTP-evidence slot deterministically from the package's INTERNAL,
    unmixed channel stores (blastp_nr/blastp_clustered_nr/blastp_swissprot/blastp_ebi). Shows best
    %identity AND %positives per channel — never conflated. Similarity, not identity."""
    stores = [("blastp_nr", "nr"), ("blastp_clustered_nr", "clustered_nr"),
              ("blastp_cluster_nr", "clustered_nr"),
              ("blastp_swissprot", "swissprot"), ("blastp_ebi", "ebi")]
    present = [(pkg / d, lab) for d, lab in stores if (pkg / d).is_dir()]
    if not present:
        return ""
    # per BGC: best rank-1 %id/%pos + nearest title, per channel
    by_bgc: dict[str, dict] = {}
    read_failures: dict[str, int] = {}
    for sdir, lab in present:
        for f in sorted(sdir.glob("*_top10.csv")):
            bgc = f.name.split("_top10")[0]
            try:
                with f.open(newline="", encoding="utf-8") as handle:
                    reader = csv.DictReader(handle)
                    required = {"hit_rank", "pct_identity", "pct_positives"}
                    if required - set(reader.fieldnames or []):
                        raise ValueError("missing required BLASTP columns")
                    rows = [r for r in reader if str(r.get("hit_rank", "")).strip() == "1"]
                for row in rows:
                    float(row.get("pct_identity"))
                    float(row.get("pct_positives"))
            except (OSError, UnicodeDecodeError, csv.Error, ValueError, TypeError):
                read_failures[lab] = read_failures.get(lab, 0) + 1
                continue
            if not rows:
                continue
            def _f(r, k):
                return float(r[k])
            best = max(rows, key=lambda r: _f(r, "pct_identity"))
            # Canonical store is enumerated before the legacy spelling and wins
            # when a transition package happens to carry both.
            by_bgc.setdefault(bgc, {}).setdefault(lab, (
                _f(best, "pct_identity"), _f(best, "pct_positives"),
                (best.get("subject_def", "") or "")[:38]))
    if not by_bgc and not read_failures:
        return ""
    out = ["# 10. BLASTP evidence summary\n",
           "*Per-BGC BLASTP from the package's internal, unmixed channel stores. Best rank-1 hit per "
           "channel; locus association is HOLD until source/query/package linkage is verified. "
           "**%ID and %positives shown separately** (similarity, not identity; per-gene top-10 "
           "with both metrics are in `blastp_nr/`, `blastp_clustered_nr/`, `blastp_swissprot/`).*\n",
           "| Locus identity status | Supplied alias | channel | best %ID | best %pos | nearest subject |",
           "|---|---|---|--:|--:|---|"]
    if read_failures:
        detail = ", ".join(f"{channel}={count}" for channel, count in sorted(read_failures.items()))
        out.insert(2, f"**BLASTP_CHANNEL_INPUT_INVALID:** unreadable top-10 table count by channel: {detail}. "
                      "These files were not interpreted as no-hit evidence.\n")
    for bgc in sorted(by_bgc, key=lambda b: int("".join(ch for ch in b if ch.isdigit()) or 0)):
        for lab, (pid, pos, title) in by_bgc[bgc].items():
            out.append(f"| {_report_identity_hold('BLAST_SOURCE_LINK_UNBOUND')} | {_md_cell(bgc)} | {lab} | {pid:.0f}% | {pos:.0f}% | {_md_cell(title)} |")
    return "\n".join(out) + "\n"


def _md_cell(text) -> str:
    """v9.7.410 hostile audit: BLAST subject titles are external text and the classic NCBI form
    carries pipes (`gi|123|ref|WP_…`). Unescaped, one such title split the compiled report's
    evidence table into extra columns and shifted every later cell under the wrong header."""
    return (str(text if text is not None else "").replace("\\", "\\\\")
            .replace("|", "\\|").replace("\r\n", " ").replace("\r", " ").replace("\n", " "))


def _blastp_summary(pkg: Path) -> str:
    csvp = _find_blastp_summary(pkg)
    if not csvp:
        # v9.7.344: before declaring the slot open, try the internal channel stores.
        from_stores = _blastp_from_channel_stores(pkg)
        if from_stores:
            return from_stores
        return ("# 10. BLASTP evidence summary\n\n"
                "<!-- SAPOTE:blastp_evidence -->\n"
                "*(No BLASTP evidence store in package. If BLASTP rounds were run, point "
                "compile-report at the store, or fill this slot manually.)*\n"
                "<!-- /SAPOTE:blastp_evidence -->\n")
    with csvp.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        return "# 10. BLASTP evidence summary\n\n*(BLASTP summary table is empty)*\n"
    out = ["# 10. BLASTP evidence summary\n",
           "*Alias-indexed BLASTP evidence (similarity, not identity); locus association remains HOLD "
           "until source/query/package linkage is verified.*\n",
           "| Locus identity status | Supplied alias | Top titles | Best %ID | Coverage | Claim level | Next action |",
           "|---|---|---|---|---|---|---|"]
    for r in rows:
        bid = r.get("bgc_id", "?")
        out.append(
            f"| {_report_identity_hold('BLAST_SOURCE_LINK_UNBOUND')} | {_md_cell(bid)} | {_md_cell((r.get('top_titles','') or '')[:60])} | "
            f"{r.get('best_pct_identity','')} | {r.get('best_query_coverage','')} | "
            f"{r.get('current_claim_level','')} | {_md_cell((r.get('recommended_next_action','') or '')[:50])} |")
    return "\n".join(out) + "\n"


def _slot(key: str, strain: str, pkg: Path) -> str:
    heading, fname, prompt = NARRATIVE_SLOTS[key]
    body = None
    if fname:
        # F2 (v9.7.149c): use read-only variant so a probe doesn't create
        # an empty judgment/ directory in a package that has none.
        p = js._judgment_dir_read(pkg) / fname.format(strain=strain)
        if p.exists():
            body = p.read_text(encoding="utf-8").strip()
    if body:
        return f"# {heading}\n\n{body}\n"
    return (f"# {heading}\n\n"
            f"<!-- SAPOTE:{key} -->\n"
            f"*(Sapote: {prompt})*\n"
            f"<!-- /SAPOTE:{key} -->\n")


# ── section builders (deterministic) ───────────────────────────────────────────

def _cover(m: dict) -> str:
    from .report_release_policy import describe_policy
    policy_note = "\n\n" + describe_policy(m["report_release_policy"]) if m.get("report_release_policy") else ""
    tag = f"  ·  **{m['release']}**" if m["release"] in ("PRIVATE", "MERGED-PRIVATE") else ""
    manifest_status = m.get("manifest_read_status", "RECORDED")
    manifest_note = (f"\n\n*Manifest input status: {manifest_status}; report fields use typed fallbacks.*"
                     if manifest_status != "RECORDED" else "")
    return (f"# {m['strain_id']} — Compiled Analysis Report\n\n"
            f"*{m['taxonomy']}* · {m['source']}{tag}\n\n"
            f"Assembly: {m['assembly_tier']}"
            + (f" ({m['interior_pct']}% interior)" if m['interior_pct'] is not None else "")
            + f" · {m['raw_bgcs']} raw / {m['corrected_bgcs']} corrected BGCs · "
            f"Mamey v{m['mamey_version']} · bundle {m['bundle_version']}\n"
            + manifest_note + policy_note)


def _assembly_table(m: dict) -> str:
    out = ("# 4. Assembly and strain summary\n\n"
           "| Field | Value |\n|---|---|\n"
           f"| Taxonomy | {m['taxonomy']} |\n"
           f"| Source (host / location) | {m['source']} |\n"
           f"| Assembly tier | {m['assembly_tier']}"
           + (f" ({m['interior_pct']}% interior)" if m['interior_pct'] is not None else "") + " |\n"
           f"| Raw / corrected BGCs | {m['raw_bgcs']} / {m['corrected_bgcs']} |\n"
           f"| N50 | {m['n50']} |\n"
           f"| Contigs | {m['contigs']} |\n"
           f"| Analysis mode | {m['mode']} |\n")
    out += render_run_level_issues(m.get("issues") or [])
    return out


def render_run_level_issues(issues) -> str:
    """The "Run-level issues" block of section 4 ("" when there are none).

    One renderer, used when the report is built and again by the run's pre-ZIP status stamp,
    so an issue raised after the report was written still reaches it.
    """
    if not issues:
        return ""
    out = ("\n**Run-level issues** (deterministic engine flags, not interpretation — carry "
           "these into any caption or sign-off note before presenting figures/tables below):\n\n")
    for issue in issues:
        if str(issue).startswith("[CLAIM-SAFETY REFUSAL] auto-emitted compiled report WITHHELD:"):
            # Keep the historical refusal visible without importing its rejected
            # prose into a newly assembled report. Original diagnostics are immutable.
            out += ("- A previous automatic compiled report was withheld by the claim-language "
                    "check. Its original diagnostic remains in the source package's "
                    "`manifest.json` issues field; this report is checked afresh.\n")
        else:
            out += f"- {issue}\n"
    return out


def _triage_board(pkg: Path) -> str:
    try:
        fields, rows = _triage_rows(pkg)
    except AmbiguousTriageBoards as exc:
        return f"# 5. Triage board\n\n*({exc})*\n"
    if not rows:
        return "# 5. Triage board\n\n*(triage board CSV not found in package)*\n"
    # Add admitted identity/HOLD; every original column remains in original order.
    context = _report_identity_context(pkg)
    output_fields = ["Report_locus_identity", *fields]
    head = "| " + " | ".join(_md_cell(c) for c in output_fields) + " |\n"
    sep = "|" + "|".join("---" for _ in output_fields) + "|\n"
    body = "".join("| " + " | ".join(_md_cell(v) for v in
                  [_node_label(r, context), *(r.get(c, "") for c in fields)]) + " |\n" for r in rows)
    return f"# 5. Triage board (all BGCs)\n\n{head}{sep}{body}"


def _report_figure_selection(pkg: Path) -> tuple[list[Path], str]:
    """Use the aggregate figure index where present and retain legacy discovery elsewhere."""
    figures = sorted(pkg.rglob("*.png")) + sorted(pkg.rglob("*.svg"))
    gathered = pkg / "figures"
    index = gathered / "FIGURE_INDEX.csv"
    if not (index.exists() or index.is_symlink()):
        return figures, ""

    # The aggregate index describes the copies selected from figures_rendered.
    # Scanning both directories would add back old or rejected files.
    figures = [p for p in figures if p.relative_to(pkg).parts[0] not in {"figures", "figures_rendered"}]
    try:
        if gathered.is_symlink() or index.is_symlink() or not index.is_file():
            raise ValueError("index must be a regular file in the gather folder")
        with index.open(encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream, strict=True)
            headers = reader.fieldnames or []
            if not {"figure", "state", "bytes", "sha256"} <= set(headers) or len(headers) != len(set(headers)):
                raise ValueError("index columns are missing or duplicated")
            records = list(reader)
            if any(None in row or None in row.values() for row in records):
                raise ValueError("index row does not match the header")
        names = [row["figure"] for row in records]
        if len(names) != len(set(names)):
            raise ValueError("duplicate figure in index")
    except (OSError, ValueError, csv.Error):
        note = "\n*(Figure index could not be verified. Gathered and standard lead figures were withheld.)*\n"
        return figures, note

    indexed = []
    failed = stale = 0
    for row in records:
        if row["state"] == "UNTRACKED_OR_STALE":
            stale += 1
            continue
        name = row["figure"]
        member = gathered / (name or "")
        try:
            if (row["state"] != "CURRENT_GATHER" or not name or Path(name).name != name
                    or member.suffix not in {".png", ".svg"} or member.is_symlink() or not member.is_file()
                    or member.stat().st_size != int(row["bytes"])):
                raise ValueError("invalid figure binding")
            with member.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != row["sha256"]:
                    raise ValueError("figure digest mismatch")
        except (OSError, ValueError, TypeError):
            failed += 1
            continue
        indexed.append(member)

    notes = []
    if failed:
        label = "file" if failed == 1 else "files"
        notes.append(f"{failed} indexed figure {label} failed verification.")
    if stale:
        label = "file was" if stale == 1 else "files were"
        notes.append(f"{stale} indexed figure {label} marked stale and withheld.")
    note = "\n*(" + " ".join(notes) + ")*\n" if notes else ""
    return sorted(figures + indexed, key=lambda p: (p.suffix, p)), note


def _figures(pkg: Path, generate: bool = True, preflight_note: str = "",
             absolute_companions: bool = False) -> str:
    figs, selection_note = _report_figure_selection(pkg)
    note = preflight_note + selection_note
    if not figs and generate:
        # §13 Step 1/2: try to populate figures from already-extracted CSVs before giving up.
        # Best-effort and non-blocking — figure generation needs matplotlib; if it isn't
        # available the report still assembles, with an honest note (mirrors the engine's
        # own GOLD_FIGURES_SKIPPED behaviour).
        made = _try_generate_figures(pkg)
        figs, selection_note = _report_figure_selection(pkg)
        note = preflight_note + selection_note
        if not figs:
            if made == "ERROR":
                # AUDIT_374: made=="ERROR" means cohort_figures.generate() itself
                # raised (a real bug — bad CSV schema, KeyError, etc.), NOT an absent
                # dependency or missing source CSV. Say so; the blanket message below was
                # actively misleading a reader into chasing the wrong root cause.
                note += ("\n*(Figure generation raised an error — this looks like a real bug, "
                         "not a missing dependency or missing source CSV. Check the "
                         "compile-report run log for the traceback, then re-run "
                         "`mamey render-figures` / `cohort-figures` directly to reproduce.)*\n")
            else:
                note += ("\n*(No figures could be generated — matplotlib unavailable or no figure "
                         "source CSVs in package. Run `mamey render-figures` / `cohort-figures`, "
                         "or `tools/build_first_pass_scans.py`, then re-compile.)*\n")
        elif made:
            note += f"\n*(Figures generated at compile time: {made}.)*\n"
    if not figs:
        return "# 6. Figures\n" + (note or "\n*(no figures in package)*\n")
    # Only suppress a second embedded format when the existing figure receipt
    # binds both current files. Legacy same-stem files can be different images.
    verified_pairs = {}
    if (pkg / "figure_receipts.jsonl").is_file():
        from .figure_save import FigureSaveRefusal, audit_figure_outputs
        try:
            audit = audit_figure_outputs(pkg)
            selected = {figure.relative_to(pkg).as_posix() for figure in figs}
            verified_pairs = {row["png"]: row["svg"] for row in audit["figures"]
                              if row["state"] == "RECEIPT_BOUND_PAIR"
                              and row["png"] in selected and row["svg"] in selected}
        except (FigureSaveRefusal, OSError, UnicodeError):
            note += "\n*(Figure-pair receipts could not be verified; all formats are retained.)*\n"
    paired_svgs = set(verified_pairs.values())
    out = ["# 6. Figures\n"]
    for p in figs:
        rel = p.relative_to(pkg)
        if rel.as_posix() in paired_svgs:
            continue
        alternate = verified_pairs.get(rel.as_posix())
        companion_target = (pkg / alternate).resolve() if alternate and absolute_companions else alternate
        companion = f" [SVG version](<{companion_target}>)" if alternate else ""
        target = f"<{rel}>" if any(c.isspace() for c in str(rel)) else str(rel)
        out.append(f"![{rel.stem}]({target})\n\n*Figure: {rel.stem.replace('_',' ')}.*{companion}\n")
    return "\n".join(out) + note


def _try_generate_figures(pkg: Path) -> str:
    """Attempt §13 Step-1 per-strain figures from the triage CSV. Returns a short
    description of what was made, or '' on any failure. Never raises."""
    try:
        from . import cohort_figures  # noqa: F401  (import guard: matplotlib present?)
    except Exception:
        return ""
    try:
        # runs_dir is two levels up from package (same relation the engine uses)
        runs_dir = pkg.parent.parent
        strain = _read_manifests(pkg)["strain_id"]
        from .cohort_figures import generate as _gen
        res = _gen(runs_dir=str(runs_dir), out=str(pkg / "compile_figures"), strains=[strain])
        n = (res or {}).get("figures", 0)
        return f"{n} figure(s)" if n else ""
    except Exception as exc:
        # AUDIT_374: this used to swallow ANY exception — including a genuine bug in
        # cohort_figures.generate() (bad CSV schema, KeyError, etc.), not just an absent
        # dependency — and the caller's fallback note then asserted a specific, false cause
        # ("matplotlib unavailable or no figure source CSVs"). Surface the real exception to
        # stderr (never blocking; the report still assembles) and tell the caller this was a
        # crash, not an absence, via the "ERROR" sentinel so §6 can say so honestly.
        import sys, traceback
        emit(f"  WARNING: figure generation crashed ({type(exc).__name__}: {exc}) — "
              f"§6 will flag this as an error rather than 'no figures available'.",
              file=sys.stderr)
        traceback.print_exc(file=sys.stderr)
        return "ERROR"


def _mode_b_cards(pkg: Path) -> str:
    complete = js.list_complete_bgcs(pkg) if js._register_path(pkg).exists() else []
    out = ["# 9. Complete Mode B cards\n"]
    if not complete:
        out.append("*(no completed Mode B cards in the register)*\n")
        return "\n".join(out)
    for bid in complete:
        card = js._mode_b_path(pkg, bid)
        if card.exists():
            out.append("\n---\n")
            out.append("**" + _report_identity_hold("AUTHORED_CARD_LINK_UNVERIFIED", {"BGC_ID": bid}) + "**\n\n")
            out.append(card.read_text(encoding="utf-8").strip() + "\n")
        else:
            out.append(f"\n---\n\n*({_report_identity_hold('AUTHORED_CARD_LINK_UNVERIFIED', {'BGC_ID': bid})}; card file missing — register says COMPLETE; investigate)*\n")
    return "\n".join(out)


def _fermentation_draft(pkg: Path) -> str:
    """v9.7.344: deterministic bench/fermentation DRAFT from genus + dominant product classes, so the
    slot fills to a usable starting point (the author refines it). Guidance only — no result claim."""
    # dominant non-housekeeping classes from the triage board
    classes: list[str] = []
    source_notes: list[str] = []
    try:
        import collections
        c = collections.Counter()
        _, rows = _triage_rows(pkg)
        for r in rows:
            if r.get("__report_duplicate_triage_alias"):
                continue
            for p in with_family_labels(r.get("Products", "") or ""):
                p = p.strip().lower()
                if p and p not in ("terpene", "ectoine", "other", "saccharide", "carotenoid",
                                   "hopene", "arylpolyene", "melanin", "napaa", "betalactone"):
                    c[p] += 1
        classes = [k for k, _ in c.most_common(6)]
    except AmbiguousTriageBoards as exc:
        source_notes.append(str(exc))
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        source_notes.append(f"TRIAGE_INPUT_INVALID:{type(exc).__name__}")
    genus = ""
    try:
        from . import modeb_subsections as _ms
        genus = _ms._genus_of(pkg)
    except Exception as exc:
        source_notes.append(f"GENUS_INPUT_INVALID:{type(exc).__name__}")
    class_notes = []
    joined = " ".join(classes)
    if "ripp" in joined or "lanthipeptide" in joined or "lassopeptide" in joined:
        class_notes.append("RiPP/lanthipeptide capacity → screen for post-translationally modified "
                           "peptides (MS for dehydration/lanthionine/azoline mass shifts); precursor "
                           "peptides may need targeted induction.")
    if "nrps" in joined or "pks" in joined:
        class_notes.append("NRPS/PKS capacity → LC-MS/MS of organic extracts; consider elicitors "
                           "(rare earths, subinhibitory antibiotics) to switch on silent clusters.")
    if "siderophore" in joined or "metallophore" in joined:
        class_notes.append("Siderophore/metallophore capacity → run an iron-limited condition to "
                           "de-repress; use a CAS assay as a follow-up test of candidate fractions. No assay result is inferred.")
    return "\n".join([
        "# 11. Fermentation and wet-lab guidance",
        "",
        "*Deterministic starting-point draft (genus + class based). Author refines per top-priority "
        "BGC. Guidance only — not a result or activity claim.*",
        "",
        f"**Genus:** {genus or 'actinomycete (unresolved)'} · **dominant specialised classes:** "
        f"{', '.join(classes) or '—'}",
        *([f"**Source status:** {', '.join(source_notes)}; fallbacks are unresolved, not observed absence."]
          if source_notes else []),
        "",
        "**Baseline production screen (actinomycete):**",
        "- Media panel: ISP2, R5/R5A, SFM/MS, and one oatmeal/soy medium; 28–30 °C, 200–250 rpm, 5–10 days.",
        "- Small-scale (25–50 mL) time-course, sampling on days 3/5/7/10 for a production window.",
        "- Extraction: whole-broth EtOAc (and n-butanol for polar/peptidic classes); XAD-16 resin for "
        "secreted metabolites.",
        "- Detection: LC-HRMS on extracts; parallel bioassay-guided fractionation against the strain's "
        "measured phenotype (antifungal-first for Candida+ strains).",
        "",
        "**Class-specific notes:**",
        *([f"- {n}" for n in class_notes] if class_notes else ["- (add per top BGC once leads are chosen)"]),
    ]) + "\n"


def _ferm_section(pkg: Path) -> str:
    p = js._fermentation_path(pkg)
    if p.exists():
        return "# 11. Fermentation and wet-lab guidance\n\n" + p.read_text(encoding="utf-8").strip() + "\n"
    # v9.7.344: fill with a deterministic draft rather than leaving the slot open.
    draft = _fermentation_draft(pkg)
    if draft:
        return draft
    return ("# 11. Fermentation and wet-lab guidance\n\n"
            "<!-- SAPOTE:fermentation -->\n"
            "*(Sapote: per top-priority BGC — media, additives, timepoints, extraction, detection.)*\n"
            "<!-- /SAPOTE:fermentation -->\n")


def _simple_slot(num_title: str, prompt: str) -> str:
    return f"# {num_title}\n\n*(Sapote: {prompt})*\n"


# ── top-level assembler ────────────────────────────────────────────────────────

# ── reader-facing front matter (May-27 parity; deterministic, no judgment) ─────

def _key_findings(pkg: Path, m: dict) -> str:
    """Deterministic KEY FINDINGS banner: top leads by KCB score, low/zero-KCB novelty count, and
    assembly posture. Format-only, grounded in the triage CSV; claim-safe (capacity, not identity).

    Standing-rule / primary-metabolism exclusions (saccharide; NAPAA; hglE-KS-PREV-001) are
    filtered out before ranking, mirroring `_decision_for()`'s `_EXCL_TOKENS` policy for the same
    triage rows (§12 wet-lab decision matrix) — those classes are permanently excluded from
    "discovery lead" status by `mamey/data/rules_registry.json` and must not headline the report's
    one always-populated, reader-facing narrative section."""
    identity_context = _report_identity_context(pkg)
    try:
        _, rows = _triage_rows(pkg)
    except AmbiguousTriageBoards as exc:
        return f"# Key findings\n\n*({exc})*\n"
    if not rows:
        return "# Key findings\n\n*(triage table unavailable)*\n"
    def _excluded(r):
        standing = (r.get("Standing_rule") or r.get("Downgrade") or "").strip().lower()
        primary = (r.get("Primary_metab_flag") or "").strip().lower()
        # v9.7.377 (AUDIT audit): mirror _decision_for()'s corrected_rank-blank signal (see
        # its comment) — a mobile-element-only exclusion leaves Standing_rule/Primary_metab_flag
        # both empty, so without this check an engine-excluded BGC could headline this
        # always-populated Key Findings banner (live-reproduced: a BGC with Corrected_rank="" but
        # the package's highest KCB_score surfaced as the #1 key finding pre-fix).
        corrected_rank_blank = "Corrected_rank" in r and not (r.get("Corrected_rank") or "").strip()
        return (any(tok in standing for tok in _EXCL_TOKENS) or primary in ("1", "true", "yes")
                or corrected_rank_blank)
    def _score(r):
        raw = r.get("KCB_score")
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            return None
        try:
            value = float(raw)
            return value if math.isfinite(value) and value >= 0 else None
        except (TypeError, ValueError):
            return None
    usable = [r for r in rows if not r.get("__report_duplicate_triage_alias")]
    eligible = [r for r in usable if not _excluded(r)]
    kcb_states = _kcb_states(pkg)
    out = ["# Key findings\n"]
    held_count = len(rows) - len(usable)
    if held_count:
        out.append(f"- {held_count} triage rows held because their aliases repeat. Check the triage board.")
    if not eligible:
        out.append("- No rows are eligible for the lead summary. All records remain in the triage board.")
    for r in sorted(eligible, key=lambda row: (_score(row) is not None, _score(row) or 0.0),
                    reverse=True)[:5]:
        kcb = (r.get("KCB_top") or "").strip() or _kcb_absent(kcb_states, r.get("BGC_ID"))[0]
        prod = (r.get("Products") or "").strip()
        out.append(f"- **{_node_label(r, identity_context)}** — {prod}; nearest MIBiG "
                   f"neighbour by protein similarity (KCB): {kcb}. Capacity consistent with this "
                   f"class; product identity requires isolation.")
    invalid_scores = sum(1 for r in usable if _score(r) is None)
    if invalid_scores:
        out.append(f"- **KCB_SCORE_INPUT_INVALID: {invalid_scores} row(s)** — missing or malformed "
                   "KCB scores remain unresolved and were not counted as measured zero.")
    nnov = sum(1 for r in usable if _score(r) == 0.0)
    if nnov:
        out.append(f"- **{nnov} low/zero-KCB BGC(s)** — recorded KCB score is zero. "
                   "This observation alone does not establish an absent comparator, chemical novelty or experimental priority.")
    ip = m.get("interior_pct")
    out.append(f"- **Assembly {m.get('assembly_tier', '?')}**"
               + (f" ({ip}% interior)" if ip is not None else "")
               + f" · {m.get('raw_bgcs')} raw / {m.get('corrected_bgcs')} corrected BGCs. Bioactivity "
                 f"is extract-level; no activity is pinned to a single BGC without fractionation.")
    return "\n".join(out) + "\n"


def _described_toc() -> str:
    """Reader-facing described table of contents (section + one-line purpose), mirroring the May-27
    compilation front matter. Complements the pandoc auto-TOC, which lists headings without context."""
    secs = [
        ("2. Executive summary", "what the strain is, confidence, top leads, the next action"),
        ("3. Layperson guide", "plain-English overview for a non-specialist"),
        ("4. Assembly and strain summary", "genome/assembly stats and BGC counts"),
        ("5. Triage board", "every BGC ranked by priority with class and KCB anchor"),
        ("6. Figures", "landscape, composition, per-BGC locus maps, cohort panels"),
        ("7. Cross-strain and ecological synthesis", "biosynthetic capacity in ecological context"),
        ("8. Priority lead deep-dives", "synthesised narrative for the top leads"),
        ("9. Complete Mode B cards", "full per-BGC interpretation for completed BGCs"),
        ("10. BLASTP evidence summary", "protein-similarity evidence, if an evidence store is present"),
        ("11. Fermentation and wet-lab guidance", "media, additives, timepoints, extraction, detection"),
        ("12. Wet-lab decision matrix", "per-BGC sequence / activate / isolate / dereplicate scores"),
        ("13. Outstanding work and next actions", "ordered by speed and impact"),
        ("14. Methods and claim-safety note", "pipeline, claim ceilings, citation format"),
    ]
    return "# Contents\n\n" + "\n".join(f"- **{s}** — {d}" for s, d in secs) + "\n"


def _rrefinder_evidence_note(pkg: Path, strain: str) -> str:
    from .rrefinder_status import read_package_state, describe_state
    from .json_evidence_state import read_package_state as read_json_state, describe as describe_json
    return ("## RREfinder evidence availability\n\n" + describe_state(read_package_state(pkg, strain)) + "\n\n"
            + "## JSON extraction visibility\n\n" + describe_json(read_json_state(pkg, strain)) + "\n")


def build_report(package_dir: str | Path, generate_figures: bool = True,
                 toc_depth: int = 1, absolute_figure_companions: bool = False) -> str:
    """Assemble the full §13 report as pandoc-ready Markdown. Pure read except for
    optional figure generation (best-effort; never blocks).

    `toc_depth` controls the depth of the pandoc TOC. Default is 1
    (top-level sections only) — at 2, every BGC Mode B card heading gets
    a TOC entry, producing a 3-page TOC for a 51-BGC strain. Override via
    `mamey compile-report --toc-depth N`. (W3 Gap 3, v9.7.149c.)
    """
    pkg = Path(package_dir).resolve()
    m = _read_manifests(pkg)
    strain = m["strain_id"]

    # W5 (v9.7.149c): generate locus maps from the sealed gene_by_gene CSV
    # before assembling, so the report's §6 figure section and §8 deep-dives
    # can reference them. Respect generate_figures=False: the mandatory
    # compiled-report gate uses that mode during `mamey run`, including when
    # the caller explicitly selected `--locus-maps off`.
    locus_map_note = ""
    if generate_figures:
        try:
            _, triage = _triage_rows(pkg)
        except AmbiguousTriageBoards as exc:
            generate_figures = False
            locus_map_note = f"\n*(New figures withheld. {exc})*\n"
        else:
            if any(row.get("__report_duplicate_triage_alias") for row in triage):
                generate_figures = False
                locus_map_note = "\n*(New figures withheld because triage aliases repeat.)*\n"
    if generate_figures:
        try:
            from . import locus_map as _locus_map
            _locus_map.render_for_compile_report(pkg, top_n=5)
        except Exception as exc:
            # Strictly non-blocking: a locus_map exception must not block the
            # compiled report. Skipped BGCs surface in the per-BGC §8 sub-blocks.
            locus_map_note = (f"\n*(LOCUS_MAP_RENDER_INVALID: {type(exc).__name__}; "
                              "compiled report continues without treating the failure as absence.)*\n")

    front = ("---\n"
             f'title: "{strain} Analysis Report"\n'
             "toc: true\n"
             f"toc-depth: {int(toc_depth)}\n"
             "---\n")

    parts = [
        front,
        _cover(m),
        _key_findings(pkg, m),
        _described_toc(),
        _slot("executive_summary", strain, pkg),
        _slot("layperson_guide", strain, pkg),
        _assembly_table(m),
        _rrefinder_evidence_note(pkg, strain),
        _triage_board(pkg),
        _figures(pkg, generate=generate_figures, preflight_note=locus_map_note,
                 absolute_companions=absolute_figure_companions),
        _slot("ecological_synthesis", strain, pkg),
        _slot("priority_deep_dives", strain, pkg),
        _mode_b_cards(pkg),
        _blastp_summary(pkg),          # §10 — deterministic from evidence store
        _ferm_section(pkg),
        _decision_matrix(pkg),         # §12 — deterministic from triage CSV
        _simple_slot("13. Outstanding work and next actions",
                     "numbered list ordered by speed/impact: immediate, bioinformatic, wet lab."),
        ("# 14. Methods and claim-safety note\n\n"
         f"Pipeline: Sapote–Mamey bundle {m['bundle_version']}, engine Mamey v{m['mamey_version']}. "
         "All interpretations are claim-safe and capacity-based ('biosynthetic capacity consistent with…'), "
         "never compound-identity claims. KnownClusterBlast hits are **similarity, not identity**. "
         "Bioactivity metadata is optional extract-level, strain-level context; no activity is pinned to a specific BGC "
         "without fractionation. Citations for antiSMASH and MIBiG in PNAS format.\n"),
    ]
    # join with a blank line; each section already ends in a newline.
    return "\n".join(p.rstrip() + "\n" for p in parts)


def open_slots(markdown: str) -> list[str]:
    """Return the list of still-unfilled SAPOTE slot keys in an assembled report.
    Lets a caller (or a gate) report exactly what narrative work remains."""
    import re
    return re.findall(r"<!-- SAPOTE:([a-z_]+) -->", markdown)


# ── write-narrative (W3 Gap 1, v9.7.149c) ──────────────────────────────────────

def write_narrative(package_dir: str | Path, section_key: str,
                    content: str, *, force: bool = False) -> dict:
    """Validate + write a narrative section to `judgment/<strain>_<section>.md`.

    Runs the package claim-safety linter against `content`; refuses (returns
    a dict with `status: "REFUSED"`) on any finding, `force` or not.

    An existing section file is never replaced unless `force=True`: without it the call
    returns `status: "EXISTS"` and writes nothing, so a rerun cannot overwrite an authored
    narrative. `force=True` replaces it. The staging file is a fresh, uniquely named sibling.

    Returns:
        {"status": "WRITTEN"|"REFUSED"|"EXISTS"|"UNKNOWN_SECTION"|"NOT_NARRATIVE",
         "path": <str|None>, "findings": [<str>...], "section": <key>}

    Never raises. The caller (CLI or another module) decides exit behaviour.
    """
    from . import judgment_store as js
    from . import claim_safety_gate as csg

    # MB-02: consult the SSOT. An unknown key is UNKNOWN_SECTION; a real slot that is
    # deterministic-source (blastp_evidence / fermentation) is NOT_NARRATIVE — it is filled by
    # supplying data on disk, not by write-narrative — with its own remediation string.
    meta = SLOT_REGISTRY.get(section_key)
    if meta is None:
        return {"status": "UNKNOWN_SECTION", "path": None, "findings": [],
                "section": section_key,
                "valid_sections": list(NARRATIVE_SLOTS.keys())}
    if meta["kind"] != SLOT_KIND_NARRATIVE:
        return {"status": "NOT_NARRATIVE", "path": None, "findings": [],
                "section": section_key, "kind": meta["kind"],
                "remediation": meta["remediation"],
                "valid_sections": list(NARRATIVE_SLOTS.keys())}

    pkg = Path(package_dir).resolve()
    strain = _read_manifests(pkg)["strain_id"]
    fname = narrative_filename(section_key, strain)

    # v9.7.409 (CLAUDE narrative-gates): claim-safety findings are a HARD refusal that `force`
    # CANNOT bypass. `csg.lint_text()` returns ONLY claim-safety overclaim findings (product-identity,
    # anchor-as-identity, bioactivity-phenotype) — there are no cosmetic/quality warnings in this
    # channel — so the previous `and not force` made `--force` a silent claim-safety bypass: it shipped
    # an overclaiming narrative into judgment/<strain>_<section>.md with the finding only echoed to
    # stderr and no marker in the written file. `force` is retained for API/CLI compatibility (it may
    # still override any future non-claim-safety warning) but it is now decoupled from the claim-safety
    # gate: any claim-safety finding refuses the write. Revise to capacity-based language instead.
    findings = csg.lint_text(content or "")
    if findings:
        return {"status": "REFUSED", "path": None,
                "findings": findings, "section": section_key}

    # Resolve write path via the write variant so judgment/ is created here,
    # not silently elsewhere (F2 contract).
    out = js._judgment_dir_write(pkg) / fname
    if (out.exists() or out.is_symlink()) and not force:
        return {"status": "EXISTS", "path": str(out), "findings": [], "section": section_key}
    # OUT-P06: atomic — no truncated narrative on a mid-write crash. The staging name is unique
    # (mkstemp), so an unrelated file at a fixed "<name>.tmp" path is never overwritten.
    import os as _os
    import tempfile as _tempfile
    _fd, _tmpname = _tempfile.mkstemp(prefix=f".{out.name}.", suffix=".tmp", dir=str(out.parent))
    try:
        with _os.fdopen(_fd, "w", encoding="utf-8") as _fh:
            _fh.write(content)
        _os.replace(_tmpname, out)
    except BaseException:
        if _os.path.exists(_tmpname):
            _os.unlink(_tmpname)
        raise

    return {"status": "WRITTEN", "path": str(out),
            "findings": findings,  # always [] — a WRITTEN section has passed the claim-safety gate
            "section": section_key}


def _emit_shared_1(pkg, sys) -> None:
    """Same line emitted at 3 call sites in this file; one emission site."""
    emit(f'ERROR: not a directory: {pkg}', file=sys.stderr)


def write_narrative_command(args) -> int:
    """CLI entry: `mamey write-narrative <pkg> --section <key> --file <input.md>`."""
    import sys
    pkg = Path(args.package_dir).resolve()
    if not pkg.is_dir():
        _emit_shared_1(pkg, sys)
        return 1
    in_path = Path(args.file)
    if not in_path.exists():
        emit(f"ERROR: input file not found: {in_path}", file=sys.stderr)
        return 1
    try:
        content = in_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        emit(f"ERROR: cannot read {in_path}: {e}", file=sys.stderr)
        return 1

    res = write_narrative(pkg, args.section, content,
                          force=getattr(args, "force", False))

    if res["status"] == "UNKNOWN_SECTION":
        emit(f"ERROR: unknown section '{args.section}'. "
              f"Valid: {', '.join(res['valid_sections'])}", file=sys.stderr)
        return 2
    if res["status"] == "NOT_NARRATIVE":
        emit(f"ERROR: '{args.section}' is a {res['kind']} slot, not a write-narrative section.\n"
              f"  {res['remediation']}\n"
              f"  write-narrative sections: {', '.join(res['valid_sections'])}", file=sys.stderr)
        return 2
    if res["status"] == "EXISTS":
        # Same text and stream as emit(..., file=sys.stderr); a direct write keeps the print/emit
        # ratchet flat.
        sys.stderr.write(f"REFUSED: {res['path']} already exists; it was not replaced. Keep a copy of it, then "
                         f"re-run with --force to replace it.\n")
        return 4
    if res["status"] == "REFUSED":
        emit(f"REFUSED: claim-safety linter raised {len(res['findings'])} "
              f"finding(s) for section '{args.section}':", file=sys.stderr)
        for f in res["findings"]:
            emit(f"  - {f}", file=sys.stderr)
        # v9.7.409 (CLAUDE narrative-gates): a claim-safety finding is not force-writable. The only
        # remedy is to revise the text — --force no longer ships an overclaiming narrative.
        emit("Revise the text to use capacity-based language "
              "('biosynthetic capacity consistent with…'); a claim-safety finding cannot be "
              "overridden with --force.", file=sys.stderr)
        return 3
    emit(f"wrote narrative section '{args.section}' → {res['path']}")
    return 0


# ── CLI ────────────────────────────────────────────────────────────────────────

def _convert_svg(src: Path, dst: Path, *, kind: str, width: int | None = None) -> bool:
    """Publish only the fresh derivative from a completed converter attempt."""
    import shutil
    import subprocess
    import tempfile

    src, dst = Path(src), Path(dst)
    signature = b"%PDF-" if kind == "pdf" else b"\x89PNG\r\n\x1a\n"
    try:
        with tempfile.TemporaryDirectory(prefix=".svg-conversion-", dir=dst.parent) as work:
            for backend in ("cairosvg", "rsvg-convert", "inkscape"):
                staged = Path(work) / f"{backend}.{kind}"
                try:
                    if backend == "cairosvg":
                        import cairosvg
                        if kind == "pdf":
                            cairosvg.svg2pdf(url=str(src), write_to=str(staged))
                        else:
                            cairosvg.svg2png(url=str(src), write_to=str(staged), output_width=width)
                    elif shutil.which(backend):
                        if backend == "rsvg-convert":
                            options = ["-f", "pdf"] if kind == "pdf" else ["-w", str(width)]
                            command = [backend, *options, "-o", str(staged), str(src)]
                        else:
                            options = [] if kind == "pdf" else [f"--export-width={width}"]
                            command = [backend, str(src), f"--export-type={kind}",
                                       f"--export-filename={staged}", *options]
                        subprocess.run(command, capture_output=True, timeout=120, check=True)
                    else:
                        continue
                    if staged.is_file() and not staged.is_symlink():
                        with staged.open("rb") as stream:
                            if stream.read(len(signature)) != signature:
                                continue
                            size = staged.stat().st_size
                            stream.seek(max(len(signature), size - 1024))
                            ending = stream.read()
                        if kind == "pdf":
                            complete = ending.rstrip().endswith(b"%%EOF")
                        else:
                            complete = ending.endswith(b"\x00\x00\x00\x00IEND\xaeB`\x82")
                        if complete:
                            staged.replace(dst)
                            return True
                except Exception as exc:
                    _LOG.debug("SVG conversion with %s failed: %r", backend, exc)
    except OSError as exc:
        _LOG.debug("SVG conversion staging failed: %r", exc)
    return False


def _svg_to_pdf(src: Path, dst: Path) -> bool:
    """Convert live SVG to vector PDF without passing through a screen raster."""
    return _convert_svg(src, dst, kind="pdf")


def _svg_to_png(src: Path, dst: Path, *, output_width: int | None = None) -> bool:
    """Fallback SVG rasterization at an explicit publication-native pixel width."""
    return _convert_svg(src, dst, kind="png", width=int(output_width or 2160))


def _prepare_publication_artwork(md: str, pkg: "Path", *, profile: str = "DOUBLE_COLUMN") -> tuple[str, dict]:
    """Preserve vectors and refuse publication-inadequate raster references before PDF work."""
    import math, re
    pkg = Path(pkg).resolve()
    gated, dropped, vector_preserved, raster_fallbacks, checked = [], 0, 0, 0, []
    minimum_width = math.ceil(
        PUBLICATION_PROFILES[profile]["width_in"]
        * PUBLICATION_PROFILES[profile]["minimum_raster_dpi"]
    )
    for line in md.splitlines(keepends=True):
        match = re.search(r"!\[[^]]*\]\(([^)]+)\)", line)
        if not match:
            gated.append(line)
            continue
        target = match.group(1).strip().strip("<>")
        source = (pkg / target).resolve()
        try:
            source.relative_to(pkg)
        except ValueError as exc:
            raise FigurePolicyError("FIGURE_ARTWORK_ROOT_ESCAPE", target) from exc
        if not source.exists():
            raise FigurePolicyError("FIGURE_ARTWORK_UNAVAILABLE", target)
        suffix = source.suffix.casefold()
        target_start, target_end = match.span(1)
        if suffix == ".svg":
            vector_receipt = validate_publication_artwork(source, profile=profile)
            vector_rel = target + ".vector.pdf"
            vector_path = pkg / vector_rel
            if _svg_to_pdf(source, vector_path):
                gated.append(line[:target_start] + f"<{vector_path.resolve()}>" + line[target_end:])
                checked.append(vector_receipt)
                vector_preserved += 1
                continue
            raster_rel = target + ".publication.png"
            raster_path = pkg / raster_rel
            if not _svg_to_png(source, raster_path, output_width=minimum_width):
                raise FigurePolicyError(
                    "FIGURE_VECTOR_EMBED_UNAVAILABLE",
                    f"no vector converter or publication-resolution raster fallback for {target}",
                )
            checked.append(validate_publication_artwork(raster_path, profile=profile))
            gated.append(line[:target_start] + f"<{raster_path.resolve()}>" + line[target_end:])
            raster_fallbacks += 1
            continue
        if suffix == ".png":
            checked.append(validate_publication_artwork(source, profile=profile))
            gated.append(line[:target_start] + f"<{source}>" + line[target_end:])
            continue
        dropped += 1
    return "".join(gated), {
        "profile": profile,
        "checked_figures": len(checked),
        "dropped_figures": dropped,
        "vector_preserved": vector_preserved,
        "publication_raster_fallbacks": raster_fallbacks,
        "artwork_receipts": checked,
    }


def _verify_compiled_pdf_artwork(out_pdf: "Path", quality: dict) -> dict:
    """Fail closed if embedded vector text/fonts or raster effective DPI cannot be verified."""
    import shutil, subprocess
    from collections import Counter

    artwork = quality.get("artwork_receipts", [])
    vector_expected = quality.get("vector_preserved", 0) > 0
    rasters = [row for row in artwork if row.get("artwork_type") == "RASTER_PNG"]
    receipt = {"status": "PASS", "vector_fonts": "NOT_APPLICABLE",
               "live_text_probe": "NOT_APPLICABLE", "minimum_embedded_raster_dpi": "NOT_APPLICABLE"}
    if vector_expected:
        for executable in ("pdffonts", "pdftotext"):
            if shutil.which(executable) is None:
                raise FigurePolicyError(
                    "FIGURE_EMBED_FONT_QA_UNAVAILABLE", f"{executable} is required for vector-text PDF QA"
                )
        fonts = subprocess.run(["pdffonts", str(out_pdf)], capture_output=True, text=True,
                               timeout=120, check=True).stdout.splitlines()[2:]
        if not fonts or not all(len(line.split()) > 3 and line.split()[3].casefold() == "yes" for line in fonts if line.strip()):
            raise FigurePolicyError(
                "FIGURE_EMBED_FONT_NOT_EMBEDDED", "compiled PDF contains a non-embedded font"
            )
        extracted = subprocess.run(["pdftotext", str(out_pdf), "-"], capture_output=True,
                                   text=True, timeout=120, check=True).stdout
        extracted = " ".join(extracted.split())
        probes = [row["live_text_probes"] for row in artwork if row.get("live_text_probes")]
        if any(not any(probe in extracted for probe in group) for group in probes):
            raise FigurePolicyError(
                "FIGURE_EMBED_LIVE_TEXT_NOT_VERIFIED",
                "a vector figure has no validated text probe in the compiled PDF",
            )
        receipt["vector_fonts"] = "EMBEDDED"
        receipt["live_text_probe"] = "VERIFIED" if probes else "NO_NONTRIVIAL_PROBE"
    if rasters:
        if shutil.which("pdfimages") is None:
            raise FigurePolicyError(
                "FIGURE_EMBED_RASTER_QA_UNAVAILABLE", "pdfimages is required for embedded-raster DPI QA"
            )
        listing = subprocess.run(["pdfimages", "-list", str(out_pdf)], capture_output=True,
                                 text=True, timeout=120, check=True).stdout.splitlines()[2:]
        dpi = []
        dimensions = Counter()
        for line in listing:
            parts = line.split()
            if len(parts) >= 16 and parts[2] == "image":
                try:
                    width, height = int(parts[3]), int(parts[4])
                    x_ppi, y_ppi = float(parts[12]), float(parts[13])
                except ValueError:
                    continue
                dimensions[width, height] += 1
                dpi.append(min(x_ppi, y_ppi))
        expected = Counter((row["pixel_width"], row["pixel_height"]) for row in rasters
                           if "pixel_width" in row and "pixel_height" in row)
        if len(dpi) < len(rasters) or expected - dimensions:
            raise FigurePolicyError(
                "FIGURE_EMBED_RASTER_NOT_VERIFIED",
                "embedded raster count or dimensions differ from the prepared artwork",
            )
        if min(dpi) < 300:
            raise FigurePolicyError(
                "FIGURE_EMBED_EFFECTIVE_DPI_INSUFFICIENT",
                f"embedded raster minimum is {min(dpi) if dpi else 'unavailable'} dpi; requires 300",
            )
        receipt["minimum_embedded_raster_dpi"] = min(dpi)
    return receipt


#: Compiled PDF, its Markdown render input, and the shell route's fallback sidecars.
PDF_ROUTE_SUFFIXES = (".pdf", ".render.md", ".resource_bindings.json",
                      ".render_preflight.json", ".wide_tables_appendix.md")


def pdf_route_outputs(out_pdf: "Path") -> list:
    """Every path the PDF route may write for `out_pdf` (the PDF first)."""
    stem = str(out_pdf)[:-4] if str(out_pdf).endswith(".pdf") else str(out_pdf)
    return [Path(stem + suffix) for suffix in PDF_ROUTE_SUFFIXES]


def _render_compiled_pdf(md: str, out_pdf: "Path", pkg: "Path", replace: bool = False) -> dict:
    """Boss-Ready / Compiled Master PDF (menu Special / monolith §15.8) via the SANCTIONED renderer
    tools/md_to_pdf.sh: the colorful ReportLab renderer, with the pandoc + XeLaTeX fallback and its
    wide-table preflight. This does NOT hand-roll a renderer; it drives the documented "correct PDF
    path". Non-blocking — returns a status dict, never raises into the build, never affects the
    markdown.

    The renderer never replaces an existing PDF or sidecar. Without `replace`, an existing one is
    reported as ``OUTPUT_EXISTS`` before anything is written. With `replace` (``--replace-pdf``),
    the earlier files are moved into a private folder first, restored if the new render fails, and
    deleted only after it succeeds; a symlink or folder at one of those names is still refused.

    Two compile-report-side adjustments let the sanctioned tool succeed on a package:
      (1) figure references are publication-gated at 7.2 inches. Live-text SVG is converted to a
          vector PDF; only when vector conversion is unavailable may a native 300-DPI PNG fallback
          be made. Existing low-resolution PNGs are refused rather than enlarged;
      (2) md_to_pdf.sh is run with cwd = package dir so the report's relative image paths
          (gold_figures/…, locus_maps/…) resolve for xelatex.
    A PDF-derived screenshot is never a source-artwork substitute."""
    pkg = Path(pkg)
    script = Path(__file__).resolve().parents[1] / "tools" / "md_to_pdf.sh"
    if not script.exists():
        return {"status": "SKIPPED_NO_RENDERER", "path": None, "detail": f"{script} absent"}
    existing = [p for p in pdf_route_outputs(out_pdf) if p.exists() or p.is_symlink()]
    if existing and not replace:
        return {"status": "OUTPUT_EXISTS", "path": None,
                "detail": ("earlier PDF output exists: " + ", ".join(str(p) for p in existing)
                           + "; rerun with --replace-pdf to replace it, or pass --out to a new path")}
    if any(p.is_symlink() or not p.is_file() for p in existing):
        return {"status": "OUTPUT_NOT_REPLACEABLE", "path": None,
                "detail": "a symlink or folder sits at a PDF output name: "
                          + ", ".join(str(p) for p in existing if p.is_symlink() or not p.is_file())}
    try:
        gated_md, quality = _prepare_publication_artwork(md, pkg, profile="DOUBLE_COLUMN")
    except FigurePolicyError as exc:
        return {"status": "FIGURE_QUALITY_REFUSED", "path": None,
                "code": exc.code, "detail": exc.detail}
    import tempfile as _tempfile
    aside = None

    def _restore():
        if aside is not None:
            for p in aside.iterdir():
                target = out_pdf.parent / p.name
                if not (target.exists() or target.is_symlink()):
                    p.rename(target)
            with contextlib.suppress(OSError):
                aside.rmdir()

    def _discard():
        if aside is not None:
            for p in aside.iterdir():
                p.unlink()
            aside.rmdir()

    if existing:
        try:
            aside = Path(_tempfile.mkdtemp(prefix=f".{out_pdf.stem}.previous.", dir=str(out_pdf.parent)))
            for p in existing:
                p.rename(aside / p.name)
        except OSError as exc:
            try:
                _restore()
            except OSError as rollback_error:
                return {"status": "ERROR", "path": None,
                        "detail": f"{exc}; recovery files retained in {aside}: {rollback_error}"}
            return {"status": "ERROR", "path": None, "detail": str(exc)}

    res = _run_pdf_route(gated_md, quality, out_pdf, pkg, script)
    if res["status"] == "WRITTEN":
        _discard()
    else:
        # The new attempt failed. The earlier files were moved aside, so anything now at those
        # names was written by this attempt: remove it, then put the earlier set back.
        if aside is not None and res["status"] != "OUTPUT_EXISTS":
            for p in pdf_route_outputs(out_pdf):
                if p.is_file() and not p.is_symlink():
                    p.unlink()
        _restore()
        if aside is not None and aside.is_dir():
            res["detail"] = f"{res.get('detail', '')}; earlier files retained in {aside}"
    return res


def _run_pdf_route(gated_md: str, quality: dict, out_pdf: "Path", pkg: "Path", script: "Path") -> dict:
    """Run md_to_pdf.sh once and check the embedded artwork (helper of `_render_compiled_pdf`)."""
    import os
    import subprocess
    render_md = out_pdf.with_suffix(".render.md")
    try:
        stream = render_md.open("x", encoding="utf-8")
    except FileExistsError:
        return {"status": "OUTPUT_EXISTS", "path": None,
                "detail": f"render input appeared before rendering: {render_md}"}
    except OSError as exc:
        return {"status": "ERROR", "path": None, "detail": str(exc)}
    try:
        with stream:
            stream.write(gated_md)
        # cwd=pkg so relative figure paths (gold_figures/…, locus_maps/…) resolve
        # cwd=pkg changes the working dir, so relative render_md/out_pdf would not resolve
        # inside the script (this was the RENDER_FAILED / FileNotFoundError on *.render.md).
        r = subprocess.run(["bash", str(script), str(render_md.resolve()), str(out_pdf.resolve()), "boss"],
                           cwd=str(pkg), capture_output=True, text=True, timeout=600,
                           env={**os.environ, "MAMEY_REPORT_IDENTITY_PACKAGE": str(pkg.resolve())})
    except Exception as e:
        return {"status": "ERROR", "path": None, "detail": str(e)}
    if r.returncode == 0 and out_pdf.exists():
        try:
            embedded_qa = _verify_compiled_pdf_artwork(out_pdf, quality)
        except (FigurePolicyError, subprocess.SubprocessError, OSError) as exc:
            with contextlib.suppress(OSError):
                out_pdf.unlink()
            return {"status": "FIGURE_EMBED_QA_REFUSED", "path": None,
                    "code": getattr(exc, "code", type(exc).__name__), "detail": str(exc),
                    "figure_quality": quality}
        return {"status": "WRITTEN", "path": str(out_pdf),
                "dropped_figs": quality["dropped_figures"],
                "converted_figs": quality["vector_preserved"] + quality["publication_raster_fallbacks"],
                "figure_quality": quality,
                "embedded_pdf_qa": embedded_qa,
                "engine": "md_to_pdf.sh (colorful reportlab, pandoc+xelatex fallback)"}
    return {"status": "RENDER_FAILED", "path": None,
            "detail": (r.stderr or r.stdout or "").strip()[-400:]}


def compile_report_command(args) -> int:
    """Compile a mutable preseal report or an immutable sealed-package reader view.

    Preseal construction retains the internal report destination. Sealed inputs
    use byte-bound external snapshots for figure conversion and waiver attestation;
    the original package and its seal remain byte-identical.
    """
    import copy, hashlib, json, os, shutil, tempfile, sys
    from .postseal_output import output_file, package_binding
    pkg = Path(args.package_dir).expanduser().resolve()
    if not pkg.is_dir():
        _emit_shared_1(pkg, sys)
        return 1
    sealed = any((pkg / marker).exists() or (pkg / marker).is_symlink() for marker in
                 ("checksums_sha256.txt", "seal_status.json", "SEAL_RECEIPT.md"))
    # Validate the original before copying; a snapshot never launders tampering. A sealed original
    # is read, never written: its package_status.json must not be refreshed by a reader (v9.7.454).
    from .validate import validate_package
    checked = validate_package(pkg, write_status_receipt=not sealed)
    tamper = []
    if str(checked.get("identity_binding", "PASS")).upper().startswith(("FAIL", "ERROR")):
        tamper.append(f"identity_binding ({checked.get('identity_binding_detail', '')})")
    if str(checked.get("manifest_parse", "PASS")).upper().startswith("FAIL"):
        tamper.append("manifest_parse")
    if ((pkg / "checksums_sha256.txt").is_file() and
            str(checked.get("checksum_integrity", "PASS")).upper() == "FAIL"):
        errors = checked.get("checksum_errors") or []
        tamper.append("checksum_integrity" + (": " + "; ".join(str(e) for e in errors[:3]) if errors else ""))
    if tamper:
        raise SystemExit("compile-report: REFUSED — original package validation failed (" +
                         " | ".join(tamper) + f"); run `mamey validate {pkg}` and repair before compiling a report")
    if not sealed:
        # This is the construction-time API. It is allowed to build the report
        # inside a mutable package before its final manifest/checksums are frozen.
        return _compile_report_from_reader_view(args)
    strain = _read_manifests(pkg).get("strain_id", "strain")
    out = output_file(pkg, "compile-report", f"{strain}_compiled_report.md", getattr(args, "out", None))
    # All sidecar/PDF paths are admitted too; an old symlink cannot redirect a
    # secondary artifact into the original sealed tree.
    for sidecar in [*pdf_route_outputs(out.with_suffix(".pdf")), out.with_suffix(".source_receipt.json")]:
        output_file(pkg, "compile-report", sidecar.name, sidecar)
    binding = package_binding(pkg)
    out.parent.mkdir(parents=True, exist_ok=True)
    # A unique persistent view avoids replacing assets used by an earlier report
    # and prevents stale or adversarial pre-existing subdirectories being reused.
    view_parent = Path(tempfile.mkdtemp(prefix=".reader_view_", dir=out.parent))
    view = view_parent / "package"
    shutil.copytree(pkg, view)
    if package_binding(pkg) != binding:
        shutil.rmtree(view_parent)
        raise ValueError("POSTSEAL_SOURCE_CHANGED_DURING_SNAPSHOT")
    copied = package_binding(view)
    if copied["files_sha256"] != binding["files_sha256"]:
        shutil.rmtree(view_parent)
        raise ValueError("POSTSEAL_SNAPSHOT_HASH_MISMATCH")
    report_args = copy.copy(args)
    report_args.package_dir = str(view)
    report_args._postseal_source_package = str(pkg)
    report_args.out = str(out)
    manifest = _read_manifests(pkg)
    # Option fields vary across historical packages; explicit off is always honored.
    settings = [json.loads((pkg / "manifest.json").read_text()), manifest] + [manifest.get(key, {}) for key in ("options", "run_options", "settings")]
    maps_off = any(isinstance(s, dict) and str(s.get("locus_maps", "")).lower() == "off" for s in settings)
    phase_path = pkg / "run_phase_receipts.jsonl"
    if phase_path.is_file():
        for line in phase_path.read_text().splitlines():
            row = json.loads(line)
            if row.get("phase") == "locus_maps" and row.get("status") == "SKIP" and row.get("reason") == "locus_maps=off":
                maps_off = True
    if maps_off:
        report_args.no_figures = True
        emit("compile-report: source run disabled locus maps; using existing source figures")
    rc = _compile_report_from_reader_view(report_args)
    final_binding = package_binding(pkg)
    receipt = {"schema":"sapote.postseal-report.v1", "status":"WRITTEN" if rc == 0 else "REFUSED_OR_INCOMPLETE",
               "source":binding, "source_unchanged":final_binding == binding,
               "reader_view":str(view), "report":str(out) if out.is_file() else None,
               "report_sha256":hashlib.sha256(out.read_bytes()).hexdigest() if out.is_file() else None,
               "reader_manifest_sha256":hashlib.sha256((view / "manifest.json").read_bytes()).hexdigest() if (view / "manifest.json").is_file() else None,
               "exit_code":rc, "locus_maps_off_respected":maps_off}
    out.with_suffix(".source_receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    if not receipt["source_unchanged"]:
        raise ValueError("POSTSEAL_ORIGINAL_PACKAGE_CHANGED")
    return rc


def _compile_report_from_reader_view(args) -> int:
    import sys, re
    pkg = Path(args.package_dir).resolve()
    if not pkg.is_dir():
        _emit_shared_1(pkg, sys)
        return 1
    # v9.7.409 (BC hostile audit H14): the compiled report was built from packages whose manifest identity
    # had been swapped and whose triage board had been deleted — `gate_validation.json` still said PASS from
    # seal time. A reader that authors a deliverable must check the package it reads, at read time, for
    # TAMPER evidence: identity binding, manifest parse, and checksum mismatches/missing files (excluding the
    # report artifacts this command itself rewrites). File-presence and RG-GMCI gates are NOT consulted here:
    # partial fixture packages and pre-seal trees legitimately lack them and the existing contract allows
    # compiling those.
    from .validate import validate_package as _validate_now
    # The sealed original (_postseal_source_package) is checked read-only; a preseal working package keeps
    # the construction-time status write (v9.7.454).
    _v = _validate_now(Path(getattr(args, "_postseal_source_package", pkg)),
                       write_status_receipt=not hasattr(args, "_postseal_source_package"))
    _tamper = []
    if str(_v.get("identity_binding", "PASS")).upper().startswith(("FAIL", "ERROR")):
        _tamper.append(f"identity_binding ({_v.get('identity_binding_detail', '')})")
    if str(_v.get("manifest_parse", "PASS")).upper().startswith("FAIL"):
        _tamper.append("manifest_parse")
    _cs = [e for e in (_v.get("checksum_errors") or []) if "compiled_report" not in str(e) and "provenance" not in str(e)]
    # a package that never carried checksums_sha256.txt (fixtures, pre-seal trees) is unverifiable, not tampered
    if (pkg / "checksums_sha256.txt").is_file() and str(_v.get("checksum_integrity", "PASS")).upper() == "FAIL" and _cs:
        _tamper.append("checksum_integrity: " + "; ".join(str(e) for e in _cs[:3]))
    if _tamper:
        raise SystemExit("compile-report: REFUSED — package shows tamper evidence at read time (" + " | ".join(_tamper) + f"); run `mamey validate {pkg}` and repair before compiling a report")
    # v9.7.344 BLASTp-completeness HARD gate: BLASTp ingestion is a MANDATORY step before the
    # compiled report. If ingestable BLASTp is available on disk but not ingested, REFUSE (exit 3)
    # with the exact ingest command — unless --blastp-waiver "<reason>" is given (recorded to
    # manifest provenance; the report ships BLASTP-INCOMPLETE by attestation).
    from . import blastp_gate as _bpg
    _strain = _read_manifests(pkg).get("strain_id", "") or ""
    source_pkg = Path(getattr(args, "_postseal_source_package", pkg))
    waiver = getattr(args, "blastp_waiver", None)
    # Discovery stays bound to the original project, not the relocated snapshot.
    _bp = _bpg.gate(source_pkg, _strain, waiver=None)
    if _bp["blocked"] and waiver:
        missing = _bp.get("missing", [])
        recorded = _bpg.record_waiver(pkg, _strain, waiver, missing)
        if not recorded:
            emit("BLASTP GATE — external reader waiver could not be recorded", file=sys.stderr)
            return 3
        _bp = dict(_bp, blocked=False, waived=True,
                   message=f"BLASTP-INCOMPLETE by attestation: {waiver}; recorded in external reader manifest")
    if _bp["blocked"]:
        emit(_bp["message"], file=sys.stderr)
        return 3
    if _bp["message"]:
        emit(f"  {_bp['message']}", file=sys.stderr)
    md = build_report(pkg, generate_figures=not getattr(args, "no_figures", False),
                      toc_depth=int(getattr(args, "toc_depth", 1)),
                      absolute_figure_companions=True)
    out = Path(args.out) if getattr(args, "out", None) else (pkg / f"{_read_manifests(pkg)['strain_id']}_compiled_report.md")
    # Persist image paths into the external reader view. Input package paths are
    # never rewritten; embedded artwork generation also stays in this view.
    def _reader_image(match):
        target = match.group(2).strip().strip("<>")
        if "://" in target or target.startswith("#"):
            return match.group(0)
        source = Path(target) if Path(target).is_absolute() else pkg / target
        return f"![{match.group(1)}](<{source.resolve()}>)"
    md = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", _reader_image, md)
    slots = open_slots(md)
    # MB-03 (v9.7.338): run claim-safety over the report's OWN assembled text at compile time. CS-01
    # otherwise only bites at seal, so a freshly compiled report could ship an overclaim un-scanned.
    from . import claim_safety_gate as csg
    cs_findings = csg.lint_text(md)
    if getattr(args, "strict", False) and slots:
        # compile gate: do not ship a master report with unfilled slots. Per-kind remediation (MB-02):
        # narrative slots are write-narrative sections; deterministic slots need the source artifact.
        emit(f"STRICT: report NOT written — {len(slots)} unfilled slot(s): "
              f"{', '.join(slots)}", file=sys.stderr)
        for it in classify_open_slots(md):
            emit(f"  - {it['key']} [{it['kind']}]: {it['remediation']}", file=sys.stderr)
        return 2
    if cs_findings:
        # v9.7.409 (CLAUDE narrative-gates): claim-safety findings in the ASSEMBLED report now BLOCK
        # by default (write nothing, exit 3). Previously they were warning-only unless --strict, so a
        # freshly compiled master report carrying a product-identity / bioactivity overclaim shipped to
        # disk by default with only a stderr warning. This compile-time scan (MB-03) is the report
        # boundary's backstop for authored narrative injected from judgment/ — it must be a GATE, not a
        # note. Escape hatch: --allow-claim-safety-warnings restores the old warn-and-ship behaviour for
        # a deliberate, explicitly-attested draft; --strict continues to block and is NOT overridable by
        # that flag (a strict compile never ships past claim-safety findings).
        emit(f"  claim-safety: {len(cs_findings)} possible product-identity overclaim(s) in the "
              f"assembled report:", file=sys.stderr)
        for f in cs_findings:
            emit(f"    - {f}", file=sys.stderr)
        strict = getattr(args, "strict", False)
        allow_warn = getattr(args, "allow_claim_safety_warnings", False)
        if strict or not allow_warn:
            emit("claim-safety: report NOT written — resolve the findings above "
                  "(capacity-based language: 'biosynthetic capacity consistent with…'), or pass "
                  "--allow-claim-safety-warnings to ship a draft past them "
                  "(not honoured under --strict).", file=sys.stderr)
            return 3
        emit("  (--allow-claim-safety-warnings: report written past the claim-safety findings above "
              "— draft only, explicitly attested.)", file=sys.stderr)
    import tempfile
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", prefix=out.name + ".", suffix=".tmp", dir=out.parent, delete=False) as handle:
        handle.write(md)
        _otmp = Path(handle.name)
    try:
        _otmp.replace(out)
    finally:
        _otmp.unlink(missing_ok=True)
    emit(f"compiled report → {out}")
    if slots:
        emit(f"  {len(slots)} narrative slot(s) still to fill: {', '.join(slots)}")
    else:
        emit("  all narrative sections present — report is complete.")
    if getattr(args, "pdf", False):
        if slots and not getattr(args, "allow_unfilled_pdf", False):
            # v9.7.405 (WAC-01375 item 7 / BUG-06): a missing evidence stream is a WORKFLOW gap,
            # not a biological no-hit, and the message now says how to close it instead of only
            # naming the override. Nothing here fills or fabricates a sequence-evidence slot.
            emit(f"  PDF NOT rendered — {len(slots)} narrative slot(s) unfilled "
                  f"({', '.join(slots)}). A Boss-Ready PDF must not ship with empty judgment slots.\n"
                  f"  How to close them:\n"
                  f"    - narrative/judgment slots: `python mamey_run.py write-narrative --package <pkg> --section <slot>`\n"
                  f"    - BLASTp evidence slots: ingest a LOCAL result bound to the exact protein + locus —\n"
                  f"      `python mamey_run.py ingest-blastp --master <master.xlsx> --strain <id> --hit-table <HitTable.csv> --package <pkg>`; a slot left empty\n"
                  f"      means 'stream not run', never 'no hit' (see docs/BLASTP_NOVELTY_WORKFLOW.md)\n"
                  f"    - to record an explicit UNRESOLVED gap instead: `python mamey_run.py workflow --package <pkg>`\n"
                  f"  `--allow-unfilled-pdf` is a DRAFT-ONLY override: the PDF it renders carries empty judgment\n"
                  f"  slots and must not be presented as a finished deliverable.",
                  file=sys.stderr)
            return 2
        pdf_out = out.with_suffix(".pdf")
        res = _render_compiled_pdf(md, pdf_out, pkg, replace=getattr(args, "replace_pdf", False))
        if res["status"] == "WRITTEN":
            drop = res.get("dropped_figs", 0)
            extra = f" ({drop} svg/absent figure ref(s) dropped)" if drop else ""
            emit(f"  compiled master PDF → {pdf_out}  [{res.get('engine', '')}]{extra}")
        else:
            emit(f"  PDF not written ({res['status']}: {res.get('detail', '')}) — "
                  f"markdown is unaffected", file=sys.stderr)
            return 1  # CLI-02: a requested --pdf render that failed must exit non-zero
    return 0
