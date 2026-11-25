"""package_inspector.py — B4/B6/B7 CLI subcommands for exploring packages without re-running.

Implements:
  inspect  <zip>             B4: identify a saved package or preview antiSMASH input
  explain  <package_dir>     B6: human-readable summary of an existing result package
  list-bgcs <package_dir>    B7: quick BGC inventory extraction, table or JSON

All three operate read-only and never invoke the extraction engine.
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
import shlex
import json
import sys
import warnings
from .exact_identity import ExactLocusIdentityError, exact_locus_from_native_inventory_row
from .manifest_schema import read_manifest_field
import zipfile
from pathlib import Path, PurePosixPath


def _inspect_strain_guess(path: Path) -> str:
    """Return a ChatGPT-safe strain guess from an uploaded antiSMASH ZIP name."""
    import re as _re
    stem = Path(path).stem
    for suffix in ("_genomic", "_antismash", "_results"):
        stem = _re.sub(_re.escape(suffix) + r"$", "", stem, flags=_re.I)
    stem = _re.sub(r"\s*\(\d+\)\s*$", "", stem)
    stem = _re.sub(r"(?i)(?:[ _-]+(?:loose|copy|new))+\s*$", "", stem)
    stem = stem.replace(" ", "_")
    stem = _re.sub(r"[^A-Za-z0-9_.-]+", "_", stem)
    stem = _re.sub(r"_+", "_", stem).strip("_.-")
    # Never reintroduce raw shell syntax or a leading option marker after sanitizing.
    return stem or "ISOLATE"


def _shorten_strain_guess(guess: str, limit: int = 64) -> str:
    """Cut a too-long guess at the last token boundary that fits `limit` characters."""
    import re as _re
    if len(guess) <= limit:
        return guess
    cut = guess[:limit]
    boundary = max(cut.rfind("_"), cut.rfind("-"), cut.rfind("."))
    if boundary >= 8:
        cut = cut[:boundary]
    return _re.sub(r"[._-]+$", "", cut) or "ISOLATE"


def _inspect_strain_name(path: Path) -> tuple[str, str]:
    """A ``--strain`` value that ``run`` accepts, and a note whenever it is not the file name.

    ``run`` refuses a strain over 64 characters, outside the safe path alphabet or holding
    ``..``, and refuses a database accession when the archive names an organism. In order:
      1. the file-name guess (with ``..`` collapsed to ``.``) when ``run`` accepts it and it is
         neither an accession nor accession-prefixed while the archive offers a name;
      2. the archive's own suggestion (the name ``--strain auto`` resolves to), cut to 64
         characters if needed;
      3. a bare accession as given, when the archive names no organism (``run`` accepts it);
      4. the guess cut at a word boundary to fit 64 characters.
    The note says which rule applied, and also when characters a strain name cannot hold were
    removed from the file name.
    """
    import re as _re
    from .strain_identity import (UnsafeStrainId, _from_archive, looks_like_accession,
                                  looks_like_accession_prefixed, validate_strain_id)

    def _valid(value: str | None) -> bool:
        if not value:
            return False
        try:
            validate_strain_id(value)
        except UnsafeStrainId:
            return False
        return True

    raw_stem = Path(path).stem
    guess = _re.sub(r"\.{2,}", ".", _inspect_strain_guess(path))
    removed = bool(_re.search(r"[^A-Za-z0-9_.\- ()]", raw_stem) or ".." in raw_stem
                   or _re.match(r"[-_.]", raw_stem))
    cleaned = (" Characters a strain name cannot hold were removed from the file name."
               if removed else "")
    too_long = len(guess) > 64
    accession = looks_like_accession(guess)
    prefixed = not accession and looks_like_accession_prefixed(_re.sub(r"[^A-Za-z0-9]+", "_", guess))
    suggestion = None
    if not _valid(guess) or accession or prefixed:
        suggestion, _organism = _from_archive(str(path))
    if _valid(guess) and not accession and not (prefixed and suggestion):
        return guess, cleaned.strip()
    why = ("longer than 64 characters" if too_long else
           "a database accession" if accession else
           "built from a database accession" if prefixed else "not a safe strain name")
    if suggestion:
        fitted = _shorten_strain_guess(_re.sub(r"\.{2,}", ".", _re.sub(r"[^A-Za-z0-9_.-]+", "_", suggestion)).strip("_.-"))
        if _valid(fitted) and not looks_like_accession(fitted):
            cut = " cut to fit 64 characters" if fitted != suggestion else ""
            return fitted, (f"The file name gives a strain name that is {why}; this is the name the "
                            f"archive itself suggests (the one --strain auto picks){cut}.")
    if accession:
        # No organism to suggest instead, so run accepts the accession as given.
        return guess, cleaned.strip()
    short = _shorten_strain_guess(guess)
    if not _valid(short):
        return "ISOLATE", (f"The file name gives a strain name that is {why}, and no usable name "
                           "could be made from it; replace ISOLATE with a short name of your own.")
    if short == guess:
        return guess, cleaned.strip()
    return short, (f"The file name gives a strain name that is {why}; it was cut at a word "
                   f"boundary to fit. Change it to a short name of your own if you prefer.{cleaned}")


def classify_antismash_zip(names: list[str]) -> dict[str, object]:
    """Classify common antiSMASH ZIP shapes for ChatGPT-safe intake guidance.

    This is intentionally conservative and read-only. It does not decide whether
    extraction will succeed; it explains the input shape that `inspect` sees.
    """
    import re as _re
    from .parsers import is_macos_cruft

    # v9.7.152: strip macOS AppleDouble/__MACOSX shadows before counting, so a
    # macOS-zipped antiSMASH folder is not double-counted (._*.gbk shadows end in
    # .gbk and contain 'region'). See AUDIT_AS-XXX_macosx_appledouble.
    names = [n for n in names if not is_macos_cruft(n)]

    gbk_regions = [n for n in names if n.endswith(".gbk") and "region" in n.lower()]
    gbk_other = [n for n in names if n.endswith(".gbk") and "region" not in n.lower()]
    json_files = [n for n in names if n.endswith(".json")]
    has_index = any(n.endswith("index.html") or n.endswith("index.htm") for n in names)
    has_regions_js = any(n.endswith("regions.js") for n in names)
    has_knownclusterblast = any("knownclusterblast" in n.lower() for n in names)
    has_clusterblast = any("clusterblast" in n.lower() for n in names)
    accession_like = False
    accession = ""
    for n in gbk_other + gbk_regions + json_files:
        base = Path(n).name
        m = _re.search(r"\b([A-Z]{1,3}_?\d{5,9}\.\d+)\b", base)
        if m:
            accession_like = True
            accession = m.group(1)
            break

    if len(gbk_regions) == 1 and has_index and has_regions_js and json_files and has_clusterblast:
        shape = "single_region_antismash_accession"
        summary = "raw antiSMASH single-region accession run"
    elif len(gbk_regions) > 1:
        shape = "multi_region_antismash_run"
        summary = "raw antiSMASH multi-region run"
    elif gbk_regions:
        shape = "minimal_antismash_region_run"
        summary = "raw antiSMASH region run"
    else:
        shape = "not_antismash_region_zip"
        summary = "not a parseable antiSMASH region ZIP"

    return {
        "shape": shape,
        "summary": summary,
        "region_gbk_count": len(gbk_regions),
        "other_gbk_count": len(gbk_other),
        "json_count": len(json_files),
        "has_index_html": has_index,
        "has_regions_js": has_regions_js,
        "has_clusterblast": has_clusterblast,
        "has_knownclusterblast": has_knownclusterblast,
        "accession_like": accession_like,
        "accession": accession,
    }


# ---------------------------------------------------------------------------
# B4: inspect — preview an antiSMASH ZIP
# ---------------------------------------------------------------------------


def _emit_shared_1(report_lines, *, file=None) -> None:
    """Write one inspector report through the shared terminal emitter."""
    emit(*report_lines, sep='\n', file=file)


def _saved_package_manifest(zf, names):
    """Recognize the native result format without extracting or validating it."""
    members = [name for name in names
               if name == "manifest.json" or name.endswith("/manifest.json")]
    if not members:
        return None
    from .ziputil import duplicate_member_names
    from .antismash_evidence import FULL_MAX_JSON_BYTES
    if set(members).intersection(duplicate_member_names(zf)):
        raise ValueError("PACKAGE_MANIFEST_AMBIGUOUS: duplicate manifest member")
    found = []
    for name in members:
        member_path = PurePosixPath(name)
        if member_path.is_absolute() or ".." in member_path.parts or ":" in member_path.parts[0]:
            raise ValueError(f"PACKAGE_MANIFEST_PATH_UNSAFE: {name!r}")
        if zf.getinfo(name).file_size > FULL_MAX_JSON_BYTES:
            raise ValueError(f"PACKAGE_MANIFEST_TOO_LARGE: {name!r}")
        try:
            with zf.open(name) as handle:
                raw = handle.read(FULL_MAX_JSON_BYTES + 1)
            if len(raw) > FULL_MAX_JSON_BYTES:
                raise ValueError(f"PACKAGE_MANIFEST_TOO_LARGE: {name!r}")
            payload = json.loads(raw)
        except (OSError, UnicodeError, json.JSONDecodeError, zipfile.BadZipFile,
                RuntimeError, NotImplementedError, RecursionError) as exc:
            raise ValueError(f"PACKAGE_MANIFEST_UNREADABLE: {name!r}") from exc
        if (isinstance(payload, dict)
                and isinstance(payload.get("workflow_version"), str)
                and payload["workflow_version"].startswith("Mamey v")
                and isinstance(payload.get("strain_id"), str)
                and payload["strain_id"].strip()
                and isinstance(payload.get("bgcs"), list)
                and isinstance(payload.get("bgc_counts"), dict)):
            found.append((member_path, payload))
    if len(found) > 1:
        raise ValueError("PACKAGE_MANIFEST_AMBIGUOUS: multiple result manifests")
    return found[0] if found else None


def inspect_command(args) -> int:
    """Identify saved result packages or preview an antiSMASH input ZIP.

    Reports: antiSMASH version, number of GBK region files, presence of JSON
    evidence, presence of knownclusterblast TXT files, contig count estimate,
    and a recommended run command.
    """
    zip_path = Path(args.zip).resolve()
    if not zip_path.exists():
        emit(f"ERROR: file not found: {zip_path}", file=sys.stderr)
        return 1
    if not zipfile.is_zipfile(zip_path):
        # v9.7.407 ratchet paydown: one emission for one message. Byte-identical on stderr
        # (same two lines, same stream, same order) -- only the call-site count changes.
        emit(f"ERROR: not a valid ZIP file: {zip_path}\n"
              "  If this is a raw genome assembly (.fna/.fa/.fasta), run antiSMASH on it first.",
              file=sys.stderr)
        return 1

    with zipfile.ZipFile(zip_path) as zf:
        from .ziputil import regular_file_names
        names = regular_file_names(zf)
        try:
            saved = _saved_package_manifest(zf, names)
        except ValueError as exc:
            _emit_shared_1([f"ERROR: {exc}"], file=sys.stderr)
            return 1
        if saved is not None:
            member, payload = saved
            # DREL-047: recognizing the package manifest says nothing about the other members.
            # Run the extractor's own all-members preflight (no writes, against a destination
            # that does not exist) before recommending extraction.
            from .ziputil import safe_extract_all
            import tempfile as _tempfile, uuid as _uuid
            probe = Path(_tempfile.gettempdir()) / f"mamey-inspect-preflight-{_uuid.uuid4().hex}"
            try:
                safe_extract_all(zf, probe, dry_run=True)
            except ValueError as exc:
                _emit_shared_1([f"Sapote-Mamey Complete Package — {zip_path.name}",
                                f"  DO NOT EXTRACT: {exc}"], file=sys.stderr)
                return 1
            report_lines = [f"Sapote-Mamey Complete Package — {zip_path.name}",
                            f"  Strain: {json.dumps(payload['strain_id'], ensure_ascii=False)}"]
            entry = (member.parent / "OPEN_ME_FIRST.html").as_posix()
            if entry in names:
                report_lines.append(f"  Extract the ZIP, then open {entry}")
            else:
                report_lines.append("  Extract the ZIP to review its saved tables.")
            report_lines.append("  Read results: docs/reader/03_READ_RESULTS.md")
            _emit_shared_1(report_lines)
            return 0

    # v9.7.152: strip macOS AppleDouble/__MACOSX shadows before any counting so
    # region GBK / KCB TXT / batch-estimate all reflect real files only.
    from .parsers import is_macos_cruft
    names = [n for n in names if not is_macos_cruft(n)]

    # Categorise contents
    gbk_regions = [n for n in names if n.endswith(".gbk") and "region" in n.lower()]
    gbk_other   = [n for n in names if n.endswith(".gbk") and "region" not in n.lower()]
    json_files  = [n for n in names if n.endswith(".json")]
    # KnownClusterBlast (the MIBiG comparison) is counted on its own. antiSMASH also writes
    # ClusterBlast and SubClusterBlast TXT files; the old count lumped all three together, so a
    # 62-region archive reported 186 "KCB" files, and an archive with only ClusterBlast output
    # reported KCB as available. The predicate matches the evidence parser's KCB test.
    cb_txt      = [n for n in names if "knownclusterblast" in n.lower() and n.lower().endswith(".txt")]
    other_cb_txt = [n for n in names if "clusterblast" in n.lower() and n.lower().endswith(".txt")
                    and "knownclusterblast" not in n.lower()]
    html_files  = [n for n in names if n.endswith(".html") or n.endswith(".htm")]
    input_shape = classify_antismash_zip(names)

    # Detect antiSMASH version from the structured comment without asking
    # ``ZipFile.read`` to materialise the entire region member.  ``inspect`` is
    # the public preflight command, so it must apply the parser-owned GBK size
    # policy before touching attacker-controlled compressed bytes too.
    as_version = None
    refused_members: set[str] = set()
    if gbk_regions:
        try:
            with zipfile.ZipFile(zip_path) as zf:
                member = gbk_regions[0]
                from .parsers import _gbk_size_guard
                refusal = _gbk_size_guard(zf.getinfo(member))
                if refusal:
                    refused_members.add(member)
                    warnings.warn(
                        f"GBK_SIZE_GUARD_REFUSED: {member}: {refusal}",
                        RuntimeWarning,
                        stacklevel=2,
                    )
                else:
                    with zf.open(member) as raw:
                        txt = raw.read(8192).decode("utf-8", errors="ignore")
                    import re
                    m = re.search(r"antiSMASH\s+([\d.]+)", txt)
                    if m:
                        as_version = m.group(1)
        except (OSError, UnicodeError, zipfile.BadZipFile) as exc:
            warnings.warn(
                f"ANTISMASH_VERSION_PROBE_UNAVAILABLE: {exc}",
                RuntimeWarning,
                stacklevel=2,
            )
    # v9.7.235 (H-002 / F-005): if the narrow GBK structured-comment probe misses (some antiSMASH 8
    # variants place the version elsewhere), fall back to the SAME extractor `run` uses, so inspect's
    # preflight can't contradict the run receipt ("not detected" vs "8.0.4").
    if not as_version:
        try:
            from .parsers import extract_antismash_version as _eav
            as_version = _eav(zip_path, refused_members=refused_members) or None
        except (OSError, UnicodeError, zipfile.BadZipFile) as exc:
            warnings.warn(
                f"ANTISMASH_VERSION_FALLBACK_UNAVAILABLE: {exc}",
                RuntimeWarning,
                stacklevel=2,
            )

    # No region GBKs: ask the same question `run` asks. Whole records are admitted only under the
    # parser's whole-record rule (exactly one numbered region feature each); anything else is held.
    whole_records_admitted, whole_records_held = 0, []
    if not gbk_regions:
        try:
            from .parsers import iter_region_core_inputs as _whole_record_intake
            _diagnostics = []
            whole_records_admitted = sum(1 for _ in _whole_record_intake(zip_path, intake_diagnostics=_diagnostics))
            whole_records_held = sorted({d["code"] for d in _diagnostics
                                         if str(d.get("code", "")).endswith("_HELD")})
        except (OSError, ValueError, UnicodeError, zipfile.BadZipFile):
            whole_records_admitted, whole_records_held = 0, []
    if not gbk_regions and not whole_records_admitted:
        emit(f"\n⚠  {zip_path.name} — does NOT look like an antiSMASH output ZIP", f"   Found {len(names)} files but no GBK region files.", "   This may be a raw NCBI/genome download. Run antiSMASH first:", "   https://antismash.secondarymetabolites.org",
             *(["   Whole records were held instead of admitted: " + ", ".join(whole_records_held)] if whole_records_held else []), sep="\n")
        return 1

    report_lines = []
    report_lines.extend([f'\nMamey inspect — {zip_path.name}', f"{'─' * 50}", f"  antiSMASH version : {as_version or 'not detected'}", f'  GBK region files  : {len(gbk_regions)}  ← Mamey will parse one BGC per file', *([f'  Whole records     : {whole_records_admitted} admitted as BGCs (one numbered region feature each)' + (f'; held: {", ".join(whole_records_held)}' if whole_records_held else '')] if not gbk_regions else []), f'  GBK other files   : {len(gbk_other)}', f"  JSON evidence     : {('YES (' + str(len(json_files)) + ' file(s))' if json_files else 'NO — KCB comes from the TXT files; RiQ needs the JSON and will be absent')}", f"  KCB TXT files     : {len(cb_txt)}  ({('available' if cb_txt else 'absent — KCB may be blank')})", *([f"  Other ClusterBlast TXT : {len(other_cb_txt)}  (ClusterBlast and SubClusterBlast; not counted as KCB)"] if other_cb_txt else []), f'  HTML/viz files    : {len(html_files)}', f'  Total ZIP entries : {len(names)}', f"  Input shape       : {input_shape['summary']}"])
    if input_shape.get("accession_like"):
        report_lines.extend([f"  Public accession  : {input_shape.get('accession')}"])

    if input_shape.get("shape") == "single_region_antismash_accession":
        report_lines.extend(['\n  Single-region accession note:', '    This ZIP holds one antiSMASH region file, the usual shape of a run on one public GenBank/INSDC sequence record.', '    One region file does not show how much of the source genome was submitted; check the source record. It is a raw antiSMASH result, not a sealed Mamey package.', '    It is still a valid Mamey intake target if inspect passes.', '    Assembly completeness warnings such as VERY_POOR / 0% interior BGCs can be expected for this input shape.', '    Treat this as reference/control evidence unless the user says it is a discovery strain.'])

    # Derive a ChatGPT-safe suggested strain name from the ZIP filename.
    strain_guess, strain_note = _inspect_strain_name(zip_path)

    report_lines.extend([f'\n  Capped-session run command (gold is the only analysis mode):', f'    python mamey_run.py run \\', f'        --strain {strain_guess} \\', f'        --input-zip {shlex.quote(str(zip_path))} \\', f'        --taxonomy "<Genus species>" \\', f'        --source "<isolation source>" \\', f'        --mode gold \\', f'        --release PRIVATE \\', f'        --capped-session \\', f'        --json-evidence off \\', f'        --brief none', f'    Then validate: python mamey_run.py validate {shlex.quote(str(Path("runs") / strain_guess / "package"))} --workbook-strict'])

    if strain_note:
        report_lines.extend([f"    Strain name: {strain_note}"])
    report_lines.extend(["    Release policy: this suggested command uses PRIVATE. For reviewed public inputs, replace with --release PUBLIC.", "    For an exact public privacy-profile assignment, omit --release and provide --privacy-profile <path>."])

    if not json_files:
        report_lines.extend([f'\n  ⚠  No JSON evidence found. The run command above already uses --json-evidence off.'])
    if len(gbk_regions) > 40:
        import math
        batches = math.ceil(len(gbk_regions) / 20)
        report_lines.extend([f'\n  ⚠  {len(gbk_regions)} BGCs is a large strain (~{batches} judgment batches).', f'     Run gold directly (command above); sequence Mode B authoring across ~{batches} batches after the package validates.'])

    _emit_shared_1(report_lines)
    return 0


# ---------------------------------------------------------------------------
# B6: explain — human-readable summary of an existing package
# ---------------------------------------------------------------------------

def _explain_board_for_leads(pkg, summary, manifest):
    """Admit the same-package native board without deriving strain from a path.

    A board-level ambiguity holds all lead labels. A lead-level conflict holds
    only that lead; other admitted records remain available for explanation.
    """
    strains = [data.get("strain_id") for data in (summary, manifest)
               if "strain_id" in data]
    if (not strains or any(not isinstance(s, str) or not s.strip() for s in strains)
            or len({s.strip() for s in strains}) != 1):
        return None, {}, "package strain missing or conflicting"
    strain = strains[0].strip()
    boards = sorted(pkg.glob("*_4_triage_board.csv"))
    if (len(boards) != 1 or boards[0].name != f"{strain}_4_triage_board.csv"
            or boards[0].is_symlink() or boards[0].resolve().parent != pkg.resolve()):
        return None, {}, "native board missing, ambiguous or unbound"
    try:
        board_strain, rows = _read_bgc_board(boards[0])
    except (OSError, UnicodeError, csv.Error, ExactLocusIdentityError):
        return None, {}, "native board identity not admitted"
    if board_strain != strain:
        return None, {}, "native board strain conflicts with package"
    return strain, {row["BGC_ID"].strip(): row for row in rows}, None


def _explain_lead_label(lead, strain, rows, board_hold):
    """Bind a summary's alias AND full contig to one complete native source row."""
    if board_hold:
        return f"IDENTITY_HOLD ({board_hold})"
    if not isinstance(lead, dict):
        return "IDENTITY_HOLD (malformed lead)"
    row = rows.get(str(lead.get("bgc_id", "")).strip())
    if row is None or str(lead.get("contig", "")).strip() != row["Contig"].strip():
        return "IDENTITY_HOLD (lead alias/full contig not bound to native board)"
    identity_fields = {
        "strain", "strain_id", "Strain", "Strain_ID", "BGC_ID", "bgc_id",
        "bgc_alias", "BGC_alias", "Full_Node_ID", "full_node_or_contig",
        "full_node", "Node_ID", "node_id", "node", "Contig", "contig",
        "antiSMASH_Region", "antismash_region", "region", "Region",
    }
    merged = dict(row)
    for key in identity_fields.intersection(lead):
        value = "" if lead[key] is None else str(lead[key]).strip()
        if (value.lower() in {"", "?", "-", "na", "n/a", "nan", "none", "null", "unknown"}
                or (key in row and value != str(row[key]).strip())):
            return "IDENTITY_HOLD (missing or conflicting lead identity component)"
        merged[key] = value
    try:
        return exact_locus_from_native_inventory_row(strain, merged).exact_locus
    except ExactLocusIdentityError:
        return "IDENTITY_HOLD (lead identity conflicts with native board)"


def _emit_shared_2(pkg) -> None:
    """Same line emitted at 2 call sites in this file; one emission site."""
    emit(f'ERROR: not a directory: {pkg}', file=sys.stderr)


def _read_json_or_warn(path: Path) -> dict:
    """The JSON object in `path`, or {} with a warning when it is present but unreadable."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001 - reported; the caller falls back to the next source
        emit(f"[WARN] could not read {path.name}: {e}", file=sys.stderr)
        return {}
    return data if isinstance(data, dict) else {}


def _final_package_status(pkg: Path, man: dict, ms: dict, *, receipt: dict | None = None) -> tuple[str, str]:
    """(status to show, pre-seal status when it disagrees, else "").

    manifest_short.json is checksummed, so its status is the one written before the final
    re-validation and can never be updated. package_status.json and manifest.json are refreshed
    with the final terminal status, so they are read first.
    """
    if receipt is None:
        receipt = _read_json_or_warn(pkg / "package_status.json")
    final = str(receipt.get("terminal_status") or "")
    if not final:
        final = str(man.get("terminal_status") or "")
    early = str(ms.get("status") or "")
    if not final:
        return (early or "unknown"), ""
    return final, (early if early and early != final else "")


def explain_command(args) -> int:
    """Print a plain-language summary of an existing Mamey result package.

    Reads manifest_short.json (fast path) or manifest.json (fallback).
    Never re-runs extraction.
    """
    pkg = Path(args.package_dir).resolve()
    if not pkg.is_dir():
        _emit_shared_2(pkg)
        return 1

    # Load manifest_short (preferred) or fall back to manifest.json
    ms_path  = pkg / "manifest_short.json"
    man_path = pkg / "manifest.json"
    ms:  dict = {}
    man: dict = {}

    ms = _read_json_or_warn(ms_path)
    man = _read_json_or_warn(man_path)

    if not ms and not man:
        emit(f"ERROR: no manifest.json or manifest_short.json found in {pkg}", file=sys.stderr)
        return 1

    strain_id  = ms.get("strain_id") or man.get("strain_id") or pkg.parent.name
    mamey_ver  = ms.get("mamey_version") or man.get("version") or "?"
    status_receipt = _read_json_or_warn(pkg / "package_status.json")
    status, early_status = _final_package_status(pkg, man, ms, receipt=status_receipt)
    saved_validation = status_receipt.get("validator_status") or "not recorded"
    saved_recovery = status_receipt.get("package_status") or "not recorded"
    asm_tier   = read_manifest_field("assembly_tier", manifest=man, manifest_short=ms, default="unknown")
    raw_bgcs   = read_manifest_field("raw_bgcs", manifest=man, manifest_short=ms, default="?")
    corrected  = read_manifest_field("corrected_bgcs", manifest=man, manifest_short=ms, default="?")
    int_pct    = read_manifest_field("interior_pct", manifest=man, manifest_short=ms)
    tax        = man.get("taxonomy") or "not verified"
    source     = man.get("source") or "not supplied"
    # E2E-01 (v9.7.338): the sealed manifest records the run mode at top-level `mode` ("gold"),
    # not under a `context.analysis_mode` key (which no writer emits) — so `explain` always printed
    # "Mode : ?". Resolve from the real manifest field, keeping the legacy keys as fallbacks.
    mode       = ((man.get("context") or {}).get("analysis_mode")
                  or man.get("mode") or ms.get("mode")
                  or (man.get("run_context") or {}).get("mode") or "?")

    from .report_release_policy import policy_for_package, guidance
    policy = policy_for_package(pkg, strain_id)

    top_ab = ms.get("top_3_ab") or []
    top_af = ms.get("top_3_af") or []
    lead_strain, lead_rows, lead_hold = _explain_board_for_leads(pkg, ms, man)

    # Read issues from issue_log.md
    issues = []
    issue_log = next(pkg.glob("issue_log.md"), None)
    if issue_log and issue_log.exists():
        txt = issue_log.read_text(encoding="utf-8", errors="ignore")
        issues = [line.lstrip("- ").strip() for line in txt.splitlines()
                  if line.strip().startswith("-") and "No blocking" not in line]

    report_lines = [
        f"\nMamey explain — {strain_id}",
        "─" * 55,
        f"  Status        : {status}",
    ]
    if early_status:
        report_lines.append(
            f"  Pre-seal status: {early_status} (manifest_short.json, before the final check; superseded)"
        )
    report_lines.extend([
        f"  Saved validation: {saved_validation}",
        f"  Saved recovery state: {saved_recovery}",
        "  No validation was run by explain.",
    ])
    saved_command = status_receipt.get("validation_command")
    if isinstance(saved_command, dict):
        workbook_mode = ("strict" if saved_command.get("workbook_strict") is True else
                "advisory" if saved_command.get("workbook_strict") is False else "mode not recorded")
        report_lines.append(
            f"  Saved validate command: exit {saved_command.get('exit_code', '?')}, "
            f"workbook {saved_command.get('workbook_status', 'not recorded')} ({workbook_mode})"
        )
        if saved_command.get("workbook_bgc_id_authority"):
            report_lines.append(f'  Saved workbook ID authority: {saved_command["workbook_bgc_id_authority"]}')
    report_lines.extend([
        f"  Taxonomy      : {tax}",
        f"  Source        : {source}",
        f"  Mode          : {mode}   Mamey v{mamey_ver}",
        f"  Assembly tier : {asm_tier}" + (f"  ({int_pct}% interior)" if int_pct is not None else ""),
        f"  Raw BGCs      : {raw_bgcs}",
        f"  Corrected BGCs: {corrected}",
    ])

    from .rrefinder_status import read_package_state, describe_state
    report_lines.append("  " + describe_state(read_package_state(pkg, strain_id)))
    from .json_evidence_state import read_package_state as read_json_state, describe as describe_json
    report_lines.append("  " + describe_json(read_json_state(pkg, strain_id)))

    if top_ab:
        report_lines.extend([f'\n  Top antibacterial leads:'])
        for i, lead in enumerate(top_ab, 1):
            label = _explain_lead_label(lead, lead_strain, lead_rows, lead_hold)
            score = lead.get('ab_score', '?') if isinstance(lead, dict) else '?'
            report_lines.append(f"    {i}. {label}  AB={score}")
    if top_af:
        report_lines.extend([f'\n  Top antifungal leads:'])
        for i, lead in enumerate(top_af, 1):
            label = _explain_lead_label(lead, lead_strain, lead_rows, lead_hold)
            score = lead.get('af_score', '?') if isinstance(lead, dict) else '?'
            report_lines.append(f"    {i}. {label}  AF={score}")

    if issues:
        report_lines.extend([f'\n  Issues ({len(issues)}):'])
        for issue in issues[:5]:
            report_lines.extend([f'    · {issue}'])
        if len(issues) > 5:
            report_lines.extend([f'    · … and {len(issues) - 5} more (see issue_log.md)'])

    # Key files present
    key_files = {
        "OPEN_ME_FIRST.html": "collaborator entry point",
        "manifest_short.json": "machine-readable summary",
        "manifest.json": "full handoff object",
    }
    present = [f"{f} ({desc})" for f, desc in key_files.items() if (pkg / f).exists()]
    missing = [f for f in key_files if not (pkg / f).exists()]
    if present:
        report_lines.extend([f"\n  Key files: {', '.join(present)}"])
    if missing:
        report_lines.extend([f"  Missing  : {', '.join(missing)}"])

    report_lines.append("\n  " + guidance(policy, strain_id))

    _emit_shared_1(report_lines)
    return 0


# ---------------------------------------------------------------------------
# B7: list-bgcs — quick BGC inventory extraction
# ---------------------------------------------------------------------------

def _cohort_locator(r) -> str:
    """Canonical cohort join key: {full contig} {regionNNN} (engine-1.9.110-scoped). Matches the
    precompute architecture tables' Assembly_Locator exactly so tally<->architecture join on it."""
    from .crosswalk import region_label
    contig = str(r.get("Contig", "") or "").strip()
    reg = str(r.get("antiSMASH_Region", "") or r.get("Region", "") or "").strip()
    if reg:
        raw = reg[6:] if reg.lower().startswith("region") else reg
        try:
            number = float(raw)
            if not number.is_integer() or number <= 0:
                raise ValueError
            reg = region_label(int(number))
        except (TypeError, ValueError, OverflowError) as exc:
            raise ExactLocusIdentityError(f"invalid cohort region {reg!r}") from exc
    return f"{contig} {reg}".strip()


def _bgc_score(r, col):
    try:
        return float(r.get(col) or 0)
    except (ValueError, TypeError):
        return 0.0


def _bgc_json_row(r, strain) -> dict:
    """Map one triage-board row to the canonical list-bgcs --json record.

    Single source of truth for the --json schema, so the tally fallback in
    tools/build_cohort_precompute.py cannot drift from `mamey list-bgcs --json`.
    """
    identity = exact_locus_from_native_inventory_row(strain, r)
    return {
        "strain": identity.strain,
        "region": identity.region,
        "exact_locus": identity.exact_locus,
        "bgc_id":      r.get("BGC_ID", ""),
        "contig":      r.get("Contig", ""),
        "node_id":     r.get("Node_ID", ""),
        # v9.7.224 (Part B / QA join-key fix): canonical cohort join key = {full contig} {region},
        # engine-1.9.110-scoped. Matches the precompute architecture tables' Assembly_Locator
        # exactly (full contig with .cov, region label, NO bgc_id parenthetical) — distinct from the
        # boss-facing crosswalk.assembly_locator() label, which truncates to node_id. This is the
        # machine join key so tally<->architecture join at read time (was 0 matches on node_id).
        "assembly_locator": _cohort_locator(r),
        "products":    r.get("Products", ""),
        "boundary":    r.get("Boundary", ""),
        "ab_score":    _bgc_score(r, "AB_auto"),
        "af_score":    _bgc_score(r, "AF_auto"),
        "novelty_auto": _bgc_score(r, "Novelty_auto"),
        "cctt_triggers": r.get("CCTT_triggers", ""),
        "lead_tier":   r.get("Lead_tier_auto", ""),
        "kcb_top":     r.get("KCB_top", ""),
        "depth_floor": r.get("Depth_floor", ""),
        "standing_rule": r.get("Standing_rule", ""),
        "primary_metab": r.get("Primary_metab_flag", ""),
    }


def _read_bgc_board(board_path):
    """Validate native identities before filtering; never hide a malformed row."""
    board_path = Path(board_path)
    suffix = "_4_triage_board.csv"
    if not board_path.name.endswith(suffix):
        raise ExactLocusIdentityError("expected a strain-bound triage-board filename")
    strain = board_path.name[:-len(suffix)]
    if not strain:
        raise ExactLocusIdentityError("missing strain in triage-board filename")
    with board_path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        headers = reader.fieldnames or []
        required = {"Strain", "BGC_ID", "Contig", "Node_ID", "antiSMASH_Region"}
        if not required.issubset(headers) or len(headers) != len(set(headers)):
            raise ExactLocusIdentityError("missing or duplicate native identity columns")
        rows = list(reader)
    aliases = set()
    for ordinal, row in enumerate(rows, 1):
        if None in row or any(value is None for value in row.values()):
            raise ExactLocusIdentityError(f"malformed CSV row {ordinal}")
        if not row["Strain"].strip():
            raise ExactLocusIdentityError(f"missing native strain at row {ordinal}")
        try:
            identity = exact_locus_from_native_inventory_row(strain, row)
        except ExactLocusIdentityError as exc:
            raise ExactLocusIdentityError(f"triage row {ordinal}: {exc}") from exc
        if identity.bgc_alias in aliases:
            raise ExactLocusIdentityError(f"duplicate BGC alias at triage row {ordinal}")
        aliases.add(identity.bgc_alias)
    return strain, rows


def _select_bgc_rows(rows, axis="rank", top_n=None, include_dropped=False):
    if not include_dropped:
        from .scoring import is_lead_excluded
        rows = [r for r in rows if not is_lead_excluded(r)]
    if axis == "ab":
        rows = sorted(rows, key=lambda r: _bgc_score(r, "AB_auto"), reverse=True)
    elif axis == "af":
        rows = sorted(rows, key=lambda r: _bgc_score(r, "AF_auto"), reverse=True)
    if top_n:
        rows = rows[:top_n]
    return rows


def bgc_json_list_from_board(board_path, axis="rank", top_n=None, include_dropped=False) -> list:
    """Build identity-validated CLI JSON records for CLI and cohort consumers.

    The board filename binds the strain; any supplied row strain must agree.
    Missing/conflicting identity raises ExactLocusIdentityError before any rows
    are returned, including when a filter would otherwise hide the invalid row.
    """
    strain, rows = _read_bgc_board(board_path)
    rows = _select_bgc_rows(rows, axis, top_n, include_dropped)
    return [_bgc_json_row(r, strain) for r in rows]


def list_bgcs_command(args) -> int:
    """Print a quick BGC inventory from a sealed package.

    Reads the triage board CSV and prints a table (default) or JSON (--json).
    Supports --top N to limit output and --axis ab|af to sort by a specific axis.
    Never re-runs extraction.
    """
    pkg = Path(args.package_dir).resolve()
    if not pkg.is_dir():
        _emit_shared_2(pkg)
        return 1

    boards = sorted(pkg.glob("*_4_triage_board.csv"))
    if len(boards) != 1:
        emit("ERROR: expected exactly one *_4_triage_board.csv in package", file=sys.stderr)
        return 1
    axis = getattr(args, "axis", "rank")
    try:
        out = bgc_json_list_from_board(
            boards[0], axis, getattr(args, "top_n", None),
            getattr(args, "include_dropped", False),
        )
    except (ExactLocusIdentityError, OSError, csv.Error) as exc:
        emit(f"IDENTITY_HOLD: {exc}", file=sys.stderr)
        return 1

    if getattr(args, "json", False):
        emit(json.dumps(out, indent=2))
        return 0

    report_lines = []
    report_lines.extend([f'\nMamey list-bgcs — {len(out)} BGC(s)'])
    for row in out:
        # Identity is the first line, unabridged; scores are routing priors.
        report_lines.extend([row['exact_locus'], f"  Products: {row['products']} | Boundary: {row['boundary']} | AB: {row['ab_score']:.0f} | AF: {row['af_score']:.0f} | Lead tier: {row['lead_tier']}"])
    report_lines.extend(['\n  Tip: --axis ab|af sorts by score | --json for machine-readable output | --top N to limit'])
    _emit_shared_1(report_lines)
    return 0
