#!/usr/bin/env python3
"""outgroup_registry.py — the "outgroup generator": genus -> a decided, reproducible outgroup.

the Developer or User's ask: "an outgroup generator that hosts the sequences of the outgroups, where you enter a genus
and you get a specific outgroup sequence to use for your tree. For genomes it could be accession numbers
and then automatically download the ones needed."

This tool is the lookup + sequence-cache layer on TOP of the already-curated
`OFFICIAL_DATA/OUTGROUP_REGISTRY.tsv` (the decided taxon->outgroup table with REAL accessions). It does
NOT modify that TSV — it reads it, and it caches the actual 16S sequence for each registered outgroup so
that any tree (any time an Actinomadura / Nocardia / Streptomyces / ... is in Sapote-Mamey) can pull its
correct, consistent outgroup with one call.

Two molecule tracks, matching the registry's two row kinds:
  * 16S track   — extract the outgroup species' 16S rRNA from the local ncbi_16S_RefSeq BLAST DB (offline),
                  cache it, and hand it back as FASTA. This is what feeds a 16S placement tree.
  * genome track — hand back the GC[AF]_ assembly accession, and (only on explicit request) write a fetch
                  script (NCBI datasets/efetch) for genome-level trees. Downloads are NOT auto-run
                  (download = a permissioned action); the tool emits the command for the user to run.

Subcommands:
  lookup   <genus> [--scope genus|family]     -> the registry row (outgroup genus + species + accession)
  get-16s  <genus> [--scope ...] [--out F]    -> cached 16S FASTA for the outgroup (extracts if not cached)
  genome   <genus> [--scope ...] [--fetch]    -> GC[AF]_ accession; --fetch writes a datasets fetch script
  cache-16s [--all|--genus G ...]             -> pre-populate the 16S cache for registered outgroups
  list     [--scope ...]                      -> every registered taxon->outgroup pair

The 16S track needs the `blast` conda env (blastdbcmd) + the local ncbi_16S_RefSeq DB. Nothing here is
engine-wired; it is a Tools/ asset used by phylo_place.py / phylo_refset.py and available standalone.
"""
import argparse, os, re, shlex, subprocess, sys
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # bundle root for `import mamey` (v9.7.367 A10)
from mamey.workspace_root import workspace_root

ROOT = str(workspace_root())


from mamey.outgroup_registry_path import (
    outgroup_registry_path, shipped_registry_path, registry_binding, RegistryAuthorityError,
)
from mamey.path_safety import OutputInsideBundle, assert_output_outside_bundle


def _shipped_registry_path():
    return str(shipped_registry_path())


def _registry_default():
    return str(outgroup_registry_path())


def __getattr__(name):
    # The registry is located on first use, not at import: importing this tool reads no workspace data.
    if name == "REGISTRY":
        return _registry_default()
    raise AttributeError(name)
CACHE = os.environ.get("OUTGROUP_CACHE", f"{ROOT}/OFFICIAL_DATA/outgroup_cache")
DB16S = None  # resolved per call by the shared lookup (_shared_16s_db); see docs/LOCAL_16S_DATABASE.md
BLAST_BIN = os.environ.get("BLAST_BIN", f"{ROOT}/miniconda3/envs/blast/bin")

def _cache_dir(sub):
    """Create and return CACHE/<sub>, refusing a cache inside this tool's own code bundle.

    CACHE defaults to workspace_root(), which falls back to the current directory. Run from the
    bundle root with no SAPOTE_WORKSPACE_ROOT or OUTGROUP_CACHE, it would land in the sealed bundle.
    The refusal is a RegistryAuthorityError so the CLI and every caller already report it cleanly.
    """
    d = os.path.join(CACHE, sub)
    try:
        assert_output_outside_bundle(d, __file__, kind="outgroup cache")
    except OutputInsideBundle as e:
        raise RegistryAuthorityError(
            f"{e}\n  The cache is OUTGROUP_CACHE, else SAPOTE_WORKSPACE_ROOT/OFFICIAL_DATA/outgroup_cache."
        ) from e
    os.makedirs(d, exist_ok=True)
    return d


COLS = ["tree_scope", "ingroup_taxon", "family", "outgroup_genus",
        "outgroup_species_strain", "assembly_accession", "status", "rationale"]


def _blastdbcmd():
    p = os.path.join(BLAST_BIN, "blastdbcmd")
    return p if os.path.exists(p) else (__import__("shutil").which("blastdbcmd") or "")


def load_registry(path=None):
    """Return list of dict rows (skips comment/blank/header lines)."""
    path = _registry_default() if path is None else path
    rows = []
    if not os.path.exists(path):
        sys.exit(f"registry not found: {path}")
    for ln in open(path, encoding="utf-8"):
        if not ln.strip() or ln.lstrip().startswith("#"):
            continue
        c = ln.rstrip("\n").split("\t")
        if c[0] == "tree_scope":            # header
            continue
        if len(c) < len(COLS):
            c += [""] * (len(COLS) - len(c))
        rows.append(dict(zip(COLS, c)))
    return rows


def is_rejected(row):
    """True for a row whose status records the owner's rejection (for example REJECTED_BY_ALEX_2026-09-28)."""
    return row.get("status", "").strip().upper().startswith("REJECTED")


def find_row(genus, scope="genus", path=None):
    r"""Match on ingroup_taxon == genus for the requested scope; genus scope falls back to any match.

    v9.7.374 fix: the registry format legitimately allows MORE THAN ONE exact-scope row for the
    same ingroup taxon -- a LOCKED primary plus a CONFIRM "alternate sister genus" (e.g.
    Micromonospora carries both an Actinoplanes LOCKED row and a Dactylosporangium CONFIRM row;
    OFFICIAL_DATA/OUTGROUP_REGISTRY.tsv itself documents this with the "alternate sister genus"
    rationale text). This previously returned exact[0] -- whichever row happened to come FIRST in
    the TSV -- with no preference for status and no warning. Live-reproduced: against the real
    registry (LOCKED row listed first) this correctly returns Actinoplanes/LOCKED; against a
    reordered scratch copy (CONFIRM row moved first, content otherwise identical) it silently
    flips to Dactylosporangium/CONFIRM. Nothing enforces the ordering that makes the real registry
    currently return the right answer -- a future edit that adds a new alternate row above the
    LOCKED one, for any reason, would silently change which outgroup this "decided, reproducible"
    lookup (this file's own docstring) hands back, with zero error or warning. Given the project's
    own CLAUDE.md sign-off gate treats outgroup correctness as consequential enough to require
    explicit human review, a silent file-order-dependent flip is a real fragility. Now explicitly
    prefers a LOCKED row among exact ties, and prints a stderr warning whenever ambiguity had to be
    resolved so it is visible instead of silent.
    """
    path = _registry_default() if path is None else path
    binding = registry_binding(path)
    if binding["authority"] == "BUNDLED_REFERENCE_ONLY":
        raise RegistryAuthorityError("OUTGROUP_AUTHORITY_UNBOUND: select a governed external registry; bundled rows are reference only")
    rows = load_registry(path)
    for row in rows:
        row["registry_provenance"] = binding
    g = genus.strip().lower()
    # A row the owner rejected is kept in the registry as a record and is never selected.
    named = [r for r in rows if r["ingroup_taxon"].lower() == g]
    rows = [r for r in rows if not is_rejected(r)]
    if named and not any(r["ingroup_taxon"].lower() == g for r in rows):
        raise RegistryAuthorityError(
            f"OUTGROUP_REGISTRY_REJECTED: every registry row for '{genus}' is rejected "
            f"({', '.join(r['status'] for r in named)}); choose another outgroup")
    exact = [r for r in rows if r["ingroup_taxon"].lower() == g and r["tree_scope"] == scope]
    if exact:
        if len(exact) > 1:
            locked = [r for r in exact if r["status"] == "LOCKED"]
            if locked:
                identities = {(r["outgroup_genus"], r["outgroup_species_strain"], r["assembly_accession"]) for r in locked}
                if len(identities) > 1:
                    raise RegistryAuthorityError("OUTGROUP_REGISTRY_CONFLICT: multiple incompatible LOCKED rows")
                return locked[0]
            sys.stderr.write((f"WARNING: outgroup_registry: {len(exact)} candidate rows for '{genus}' "
                  f"(scope={scope}), none LOCKED; using the first by file order "
                  f"({exact[0]['outgroup_genus']}, status={exact[0]['status']}) -- verify this is "
                  f"the intended outgroup") + "\n")
        return exact[0]
    anyscope = [r for r in rows if r["ingroup_taxon"].lower() == g]
    if anyscope:
        return anyscope[0]
    return None



def _shared_16s_db(explicit=None):
    """The 16S RefSeq BLAST database prefix, from the one shared lookup (docs/LOCAL_16S_DATABASE.md)."""
    _here = os.path.dirname(os.path.abspath(__file__))
    if _here not in sys.path:
        sys.path.insert(0, _here)
    import _phylo16s
    return _phylo16s.refseq_16s_blastdb(explicit)

# ---------------------------------------------------------------- 16S extraction
def _title_index(db=DB16S):
    """Map accession -> title for every 16S DB entry (one blastdbcmd pass)."""
    db = _shared_16s_db(db)
    bdc = _blastdbcmd()
    if not bdc:
        sys.exit("blastdbcmd not found; set BLAST_BIN or install the 'blast' env")
    out = subprocess.run([bdc, "-db", db, "-entry", "all", "-outfmt", "%a@@@%t"],
                         capture_output=True, text=True)
    if out.returncode != 0:
        sys.exit(f"blastdbcmd failed on {db}:\n{out.stderr[:400]}")
    idx = {}
    for ln in out.stdout.splitlines():
        if "@@@" in ln:
            acc, title = ln.split("@@@", 1)
            idx[acc.strip()] = title.strip()
    return idx


def _pick_accession(idx, out_genus, species_strain):
    """Choose the best 16S accession for the outgroup: match genus+species, prefer the exact strain token,
    prefer RefSeq NR_/NG_ type-strain records, prefer 'strain'/'type' titles."""
    parts = species_strain.split()
    sp = parts[1].lower() if len(parts) > 1 else ""
    strain_tokens = [re.sub(r"[^A-Za-z0-9]", "", t).lower() for t in parts[2:]] if len(parts) > 2 else []
    cands = []
    for acc, title in idx.items():
        tl = title.lower()
        if out_genus.lower() not in tl:
            continue
        if sp and sp not in tl:
            continue
        score = 0
        if acc.startswith(("NR_", "NG_")):
            score += 3
        tnorm = re.sub(r"[^A-Za-z0-9]", "", tl)
        if strain_tokens and any(st and st in tnorm for st in strain_tokens):
            score += 5
        if "type strain" in tl or "(t)" in tl:
            score += 2
        score += min(len(title), 120) / 1000.0        # tie-break: richer title
        cands.append((score, acc, title))
    if not cands:
        return None
    cands.sort(reverse=True)
    return cands[0]


_RULED_ACCESSION = re.compile(r"\(?\b((?:NR|NG|NZ|NC)_\d+(?:\.\d+)?)\)?")


def split_ruled_accession(species_strain):
    """Return (species/strain text without any accession token, ruled accession or '').

    TREES_432: registry rows may name the accession the owner ruled on inside `outgroup_species_strain`
    (e.g. `Gordonia bronchialis DSM 43247 (NR_074529.1)`). That token must not leak into the cache
    filename or the header a second time, and when present it is what the build fetches."""
    m = _RULED_ACCESSION.search(species_strain or "")
    acc = m.group(1) if m else ""
    name = re.sub(r"\s+", " ", _RULED_ACCESSION.sub("", species_strain or "")).strip()
    return name, acc


def _fetch_entry(bdc, acc):
    """(accession, title, ungapped sequence) for one 16S DB entry, or None when absent.

    Title comes from `%t` (one line per defline), so a multi-defline BLAST entry never leaks a
    second `>` into the header this module writes."""
    db = _shared_16s_db(DB16S)
    meta = subprocess.run([bdc, "-db", db, "-entry", acc, "-outfmt", "%a@@@%t"],
                          capture_output=True, text=True)
    if meta.returncode != 0 or "@@@" not in meta.stdout:
        return None
    lines = [ln for ln in meta.stdout.splitlines() if "@@@" in ln]
    chosen = next((ln for ln in lines if ln.split("@@@", 1)[0].strip().split(".")[0] == acc.split(".")[0]),
                  lines[0])
    got_acc, title = (x.strip() for x in chosen.split("@@@", 1))
    seq = subprocess.run([bdc, "-db", db, "-entry", acc], capture_output=True, text=True)
    if seq.returncode != 0 or not seq.stdout.strip():
        return None
    body = "".join(l.strip() for l in seq.stdout.splitlines() if not l.startswith(">"))
    return got_acc, title, body


def header_admissible(fasta_path):
    """(ok, reason) — does every header in `fasta_path` pass phylo_place's 16S admission screen?

    The registry writer is held to the same gate as the references it is appended to, so a cache
    file can never again fail the tool that asked for it. Falls back to the structural part of the
    screen (one '>' per header line) if phylo_place cannot be imported."""
    try:
        from tools.phylo_place import screen_reference_definitions
    except Exception:
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            from phylo_place import screen_reference_definitions
        except Exception:
            screen_reference_definitions = None
    if screen_reference_definitions is None:
        bad = [ln.strip() for ln in open(fasta_path, encoding="utf-8", errors="replace")
               if ln.startswith(">") and ln.count(">") != 1]
        return (not bad, "MULTIPLE_FASTA_DEFINITIONS_OR_ACCESSIONS" if bad else "")
    rejected = screen_reference_definitions(fasta_path)
    return (not rejected, rejected[0][1] if rejected else "")


def get_16s(genus, scope="genus", out=None, force=False, quiet=False):
    row = find_row(genus, scope)
    if not row:
        sys.exit(f"no registry row for '{genus}' (scope={scope}); add it to {_registry_default()} first")
    og_genus = row["outgroup_genus"]
    species_strain, ruled_acc = split_ruled_accession(row["outgroup_species_strain"])
    safe = re.sub(r"[^A-Za-z0-9]+", "_", f"{og_genus}_{species_strain}").strip("_")
    cache_fa = os.path.join(_cache_dir("16S"), f"{safe}.fasta")
    cache_ok = False
    if os.path.exists(cache_fa) and os.path.getsize(cache_fa) and not force:
        cache_ok, why = header_admissible(cache_fa)
        if cache_ok:
            if not quiet:
                sys.stdout.write((f"[cache-hit] {cache_fa}") + "\n")
        else:
            sys.stderr.write(f"WARNING: outgroup_registry: cached {os.path.basename(cache_fa)} fails the "
                             f"16S admission screen ({why}); re-extracting\n")
    if not cache_ok:
        bdc = _blastdbcmd()
        if not bdc:
            sys.exit("blastdbcmd not found; set BLAST_BIN or install the 'blast' env")
        hit = _fetch_entry(bdc, ruled_acc) if ruled_acc else None
        if ruled_acc and hit is None:
            sys.stderr.write(f"NOTE: outgroup_registry: ruled accession {ruled_acc} is not in the local 16S "
                             f"DB; falling back to a name-based pick for '{og_genus} {species_strain}'\n")
        if hit is None:
            idx = _title_index()
            pick = _pick_accession(idx, og_genus, species_strain)
            if not pick:
                sys.exit(f"no 16S record found in ncbi_16S_RefSeq for '{og_genus} {species_strain}'. "
                         "16S DBs are type-strain-sparse — either the species isn't represented, or add its "
                         "NR_ accession by hand. (Genome track is unaffected.)")
            _score, acc, _title = pick
            hit = _fetch_entry(bdc, acc)
            if hit is None:
                sys.exit(f"blastdbcmd could not fetch {acc}")
        acc, title, body = hit
        # Registry rule (OUTGROUP_REGISTRY.tsv, 2026-09-07): write the tip name from the RECORD, not
        # from the request; refuse on a genus mismatch.
        if (title.split() or [""])[0].lower() != og_genus.lower():
            raise RegistryAuthorityError(
                f"OUTGROUP_ACCESSION_GENUS_MISMATCH: registry row for '{row['ingroup_taxon']}' names "
                f"outgroup genus '{og_genus}' but DB record {acc} is titled '{title[:80]}'")
        # One accession, DB title verbatim, bounded 'outgroup' token for tree_sanity_check.
        header = f">{acc} {title} [outgroup for {row['ingroup_taxon']}]"
        # The new record is written to a fresh file this call creates and is checked there. An existing
        # cache file is never opened for writing and never removed: a failing candidate is deleted (it
        # is ours), and a passing one replaces the cache only after the old file is kept aside.
        import tempfile
        fd, candidate = tempfile.mkstemp(prefix=f".{safe}.", suffix=".candidate.fasta", dir=os.path.dirname(cache_fa))
        with os.fdopen(fd, "w") as fh:
            fh.write(header + "\n")
            for i in range(0, len(body), 80):
                fh.write(body[i:i + 80] + "\n")
        ok, why = header_admissible(candidate)
        if not ok:
            os.remove(candidate)
            raise RegistryAuthorityError(f"OUTGROUP_HEADER_INADMISSIBLE: {why}: {header[:100]}")
        if os.path.exists(cache_fa):
            import time
            kept = f"{cache_fa}.replaced-{time.strftime('%Y%m%dT%H%M%S')}-{os.getpid()}"
            try:
                os.link(cache_fa, kept)
            except OSError:
                __import__("shutil").copy2(cache_fa, kept)
            sys.stderr.write(f"NOTE: outgroup_registry: previous cache file kept as {kept}\n")
        os.replace(candidate, cache_fa)
        if not quiet:
            sys.stdout.write((f"[cached] {og_genus} {species_strain} -> {acc}\n         {cache_fa}") + "\n")
    if out:
        if os.path.lexists(out):
            raise RegistryAuthorityError(f"OUTPUT_EXISTS: {out} already exists; choose a new --out path")
        __import__("shutil").copy(cache_fa, out)
        if not quiet:
            sys.stdout.write((f"[wrote] {out}") + "\n")
    return cache_fa


# ---------------------------------------------------------------- subcommands
def cmd_lookup(a):
    row = find_row(a.genus, a.scope)
    if not row:
        sys.exit(f"no registry row for '{a.genus}' (scope={a.scope})")
    sys.stdout.write(("\n".join(f"{k:24s} {row[k]}" for k in COLS)) + "\n")
    if row["status"] == "CONFIRM":
        sys.stdout.write(("\nNOTE: status=CONFIRM — accession is real but verify the type-strain representative before use.") + "\n")
    return 0


def cmd_get16s(a):
    fa = get_16s(a.genus, a.scope, out=a.out, force=a.force)
    if not a.out:
        nxt = (f"phylo_refset.py add-outgroup REFS.fasta --genus {shlex.quote(a.genus)} "
               f"--scope {shlex.quote(a.scope)} --out REFS_FINAL.fasta")
        sys.stdout.write((f"\n# 16S FASTA ready: {fa}\n# append to your reference set, or use {nxt}") + "\n")
    return 0


def cmd_genome(a):
    row = find_row(a.genus, a.scope)
    if not row:
        sys.exit(f"no registry row for '{a.genus}' (scope={a.scope})")
    acc = row["assembly_accession"]
    sys.stdout.write((f"{row['outgroup_genus']} {row['outgroup_species_strain']}\t{acc}\t(status={row['status']})") + "\n")
    if a.fetch:
        sh = os.path.join(_cache_dir("genomes"), f"fetch_{re.sub(r'[^A-Za-z0-9]+','_',acc)}.sh")
        text = ("#!/bin/bash\n# Outgroup genome fetch (run with network; download is a permissioned action).\n"
                "set -euo pipefail\n"
                f'ACC="{acc}"\n'
                'datasets download genome accession "$ACC" --include genome '
                f'--filename "{CACHE}/genomes/${{ACC}}.zip" || \\\n'
                '  echo "datasets not found — use NCBI web or efetch for $ACC"\n')
        if os.path.lexists(sh):
            with open(sh, encoding="utf-8", errors="replace") as fh:
                same = fh.read() == text
            if not same:
                raise RegistryAuthorityError(f"FETCH_SCRIPT_EXISTS: {sh} exists with different content; "
                                             "it was left unchanged. Move it aside and re-run.")
            sys.stdout.write(f"[fetch-script] reused unchanged {sh}\n")
        else:
            with open(sh, "x") as fh:
                fh.write(text)
            os.chmod(sh, 0o755)
        sys.stdout.write((f"[fetch-script] {sh}\n  (NOT auto-run: downloading is a permissioned action — run it yourself)") + "\n")
    return 0


def cmd_cache16s(a):
    rows = [r for r in load_registry() if not is_rejected(r)]
    if a.genus:
        want = {g.lower() for g in a.genus}
        rows = [r for r in rows if r["ingroup_taxon"].lower() in want]
    elif not a.all:
        sys.exit("cache-16s: pass --all or --genus <G> [<G> ...]")
    idx = _title_index()          # one pass, reused
    done, miss = [], []
    seen = set()
    for r in rows:
        key = (r["outgroup_genus"], r["outgroup_species_strain"])
        if key in seen:
            continue
        seen.add(key)
        species_name, ruled_acc = split_ruled_accession(r["outgroup_species_strain"])
        pick = (None, ruled_acc, "") if ruled_acc else _pick_accession(idx, r["outgroup_genus"], species_name)
        if not pick:
            miss.append(f"{r['ingroup_taxon']} -> {r['outgroup_genus']} {r['outgroup_species_strain']} (no 16S in RefSeq)")
            continue
        try:
            fa = get_16s(r["ingroup_taxon"], r["tree_scope"], force=a.force, quiet=True)
            done.append(f"{r['ingroup_taxon']:22s} -> {os.path.basename(fa)}  ({pick[1]})")
        except SystemExit as e:
            miss.append(f"{r['ingroup_taxon']}: {e}")
    sys.stdout.write((f"== cached {len(done)} outgroup 16S sequences into {CACHE}/16S ==") + "\n")
    for d in done:
        sys.stdout.write(("  " + d) + "\n")
    if miss:
        sys.stdout.write((f"\n== {len(miss)} not in the 16S RefSeq DB (genome track still fine; add NR_ by hand if needed) ==") + "\n")
        for m in miss:
            sys.stdout.write(("  - " + m) + "\n")
    return 0


def cmd_list(a):
    for r in load_registry():
        if a.scope and r["tree_scope"] != a.scope:
            continue
        sys.stdout.write((f"{r['tree_scope']:7s} {r['ingroup_taxon']:20s} -> {r['outgroup_genus']:18s} "
              f"{r['outgroup_species_strain']:34s} {r['assembly_accession']:18s} [{r['status']}]") + "\n")
    return 0


def main():
    ap = argparse.ArgumentParser(description="Outgroup generator: genus -> decided outgroup 16S/genome.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    lk = sub.add_parser("lookup"); lk.add_argument("genus"); lk.add_argument("--scope", default="genus")
    lk.set_defaults(func=cmd_lookup)

    g16 = sub.add_parser("get-16s"); g16.add_argument("genus"); g16.add_argument("--scope", default="genus")
    g16.add_argument("--out"); g16.add_argument("--force", action="store_true")
    g16.set_defaults(func=cmd_get16s)

    gn = sub.add_parser("genome"); gn.add_argument("genus"); gn.add_argument("--scope", default="genus")
    gn.add_argument("--fetch", action="store_true", help="write a datasets fetch script (does NOT download)")
    gn.set_defaults(func=cmd_genome)

    c16 = sub.add_parser("cache-16s"); c16.add_argument("--all", action="store_true")
    c16.add_argument("--genus", nargs="*"); c16.add_argument("--force", action="store_true")
    c16.set_defaults(func=cmd_cache16s)

    ls = sub.add_parser("list"); ls.add_argument("--scope", default="")
    ls.set_defaults(func=cmd_list)

    a = ap.parse_args()
    try:
        return a.func(a)
    except RegistryAuthorityError as e:
        sys.exit(str(e))


if __name__ == "__main__":
    sys.exit(main())
