# Release review checklist for the current bundle

Use [CUT_PROTOCOL](../CUT_PROTOCOL.md) for the separately authorized cut workflow. This checklist
supports engineering review; it does not grant a version bump, build, disabled-tier override,
release seal, disclosure or publication.

## Bind the intended object and scope

- [ ] Record the actual source path/tree digest, engine/bundle/build identities and requested operation.
- [ ] Distinguish reviewed source, prepared candidate, staged tier, published archive and extracted archive.
- [ ] Retain owner decisions separately from machine status labels and document unresolved holds.
- [ ] Cut the CODE tier only (the full code bundle; see [tier differences](TIER_DIFFERENCES.md) and the [glossary](GLOSSARY.md)). Any retired tier or promotion needs its own explicitly selected scope.
- [ ] Keep original inputs immutable and perform authorized source preparation in a candidate copy.

## Documentation and source contracts

- [ ] Current human landing, AGENTS contract and task router agree on discoverable workflow and permissions.
- [ ] Preserve generator ownership: CLAUDE/AGENTS bootstrap, command/tool catalogs, deliverable menu,
  release manifest, wiki mirrors and source/tier integrity each use their owning generator.
- [ ] Select current Mode B contract and authored-file verifier; legacy section counts are not current gates.
- [ ] Python/source-declared run mode is gold; standard is a deprecated alias and smoke is removed.
- [ ] Copy emitted scan/channel/recovery states from bound receipts; do not use old prompt code lists to relabel them.
- [ ] Bind the actual master workbook schema and operation; legacy schema examples do not prove a current merge passed.
- [ ] Record optional missing capabilities and unrun evidence explicitly instead of filling biological negatives.

## Verify the prepared source

- [ ] Capture version/generator checks, configured test command, environment, exact outcomes and limitations.
- [ ] For release_cut's normal path, distinguish convergence baseline from final successful configured suite.
- [ ] For external validation, bind its exact prepared tree and structured hash-pinned receipt plus log,
  node-ID list and per-node outcomes outside that tree; report freshness and all declared outcome counts.
- [ ] Do not substitute a free-text pass count, source filename or environment bypass for observed run evidence.
- [ ] Required failures block the applicable step; listing them as a “known limitation” is not a blanket waiver.

The external receipt verifier compares artifact/hash/state consistency. It does not run the suite,
authenticate its author, or establish scientific/release acceptance. The low-level tier builder can
technically skip pytest using SKIP_INTIER_PYTEST; the normal release orchestrator also uses this child
bypass after its source testing. Document the real phase and consult CUT_PROTOCOL for the permitted
entry point rather than claiming every staged-tier test ran.

## Optional cut-audit helper scope

`tools/cut_audit.py` has two separate operations. It does not authorize adopting,
sealing or publishing a cut.

```bash
python3 tools/cut_audit.py verify --tree '<reviewed-tree>' --python '<selected-python>' --zip '<archive.zip>' --sha256 '<archive-checksums.txt>'
```

`verify` requires an existing tree directory with readable, nonempty
`SOURCE_CHECKSUMS_SHA256.txt` and `tools/sync_version.py` files. It refuses missing
or invalid required inputs before running checks; the required tree artifacts
must not themselves be symlinks or resolve outside that tree. The checksum check
requires an available `sha256sum` or `shasum`, a successful exit, at least one
checked entry and no reported failure. The version-sync check must also succeed.
This operation executes the selected tree's checker, so select its code and
execution scope deliberately.

ZIP verification is optional. Omit both `--zip` and `--sha256` for a tree-only
check; the ZIP result is then an explicitly optional SKIP, not a failed required
gate. Supply both to select archive verification: a partial pair is refused,
and the archive and checksum file must be readable, nonempty regular files.
The checksum line must use the archive basename, without a directory prefix. If the cut's
list names a path such as `code/archive.zip`, reuse its recorded digest in a separate
one-line review file with the basename. Preserve the original list. Required-input admission and a successful verification do
not grant a version bump, cut, extraction acceptance, seal or publication.

```bash
python3 tools/cut_audit.py rebase-verify --base '<reviewed-tree>' --card '<patch-card>' --tests '<selected-test-path>' --python '<selected-python>' --timeout '<seconds>'
```

This operation makes two whole-tree temporary copies with rsync, applies sorted top-level
`.diff`/`.patch` files, copies top-level `test_*.py` files into both trees and runs
pytest in each. It is an execution/copy operation, not a read-only card review.
Before selecting it, confirm the authorized test scope, scripts/dependencies,
storage estimate and need for full copies. Do not replace a modified-files-only
documentation patch review with this whole-tree harness by default.

Use `--tests` to select scope; without a nonempty selection it runs `tests/`.
`--run-slow` is included automatically. The harness does not add `--run-network`, but this
is not proof that all selected test bodies are offline or free of external writes.
Retain the separately authorized execution scope.

Rebase exit 1 means patch application failed or new parsed FAILED/ERROR node IDs
were found after both runs met the helper's completion screen. Exit 2 prints
`REBASE-VERIFY: INCONCLUSIVE` and marks an inconclusive run. Two cases are caught
before any test runs (`tools/cut_audit.py:78-93,182-195`): a copy that failed or is
incomplete, and a card with no top-level `.diff` or `.patch` file. A copy is
complete only when rsync exits 0 and the copy holds the same paths, kinds and file
sizes as its source; sizes are compared, not hashes. The other exit-2 cases are a
timeout, unsupported pytest exit status, missing passed/failed timing summary,
interruption or internal error. A timeout does
not become an accepted delta merely because no new node IDs were parsed.
Exit 0 means both runs met that screen and no new parsed IDs were found; the
screen does not certify the required node roster or investigate matching
failure causes. Reconcile actual logs, selected nodes and skips independently.
Matching failure IDs in both copies do not validate the base.

Capture full subprocess logs, actual codes, admitted node roster/skips and
before/after source bindings separately. The helper emits summaries, not a saved
structured validation receipt. Temporary copies are removed by default; `--keep`
retains them. Its delta report does not replace the hash-pinned external validation
receipt or other required release gates below.

## Duplicate dictionary-key gate scope

For an explicitly selected source review, request the **duplicate dictionary-key
gate** and bind its exact Python source roots:

```bash
python3 tools/check_duplicate_dict_keys.py --root '<source-directory>' --strict --json
```

Default roots are `mamey`, `tools` and `tests` relative to the current directory.
Directory discovery selects case-sensitive `.py` filenames and prunes
`__pycache__`, `_vendor`, `.git`, `node_modules`, `build` and `dist` by directory
name. Explicit regular-file roots are parsed regardless of suffix. Prefer
nonoverlapping roots and retain selected/excluded paths and source hashes;
`files_scanned` counts parsed files, not necessarily distinct files.

Exit 1 reports detected unallowlisted collisions; exit 2 covers missing roots,
zero encountered files or directory-walk failures. Individual file-read failures
can instead raise exceptions. A file that cannot be parsed makes the run exit 2
and names the file, so PASS means every encountered file was parsed. JSON output
reports collisions and file count, not a saved source-bound completion receipt.

The checker compares hashable literal keys using Python equality, including
collisions such as `1`/`True`/`1.0`. Computed keys and dictionary expansions are
outside its detection scope. Literal `None` is a real key and is checked like the
others (`tools/check_duplicate_dict_keys.py:88`). Reported entry counts concern tracked literal keys, not every literal entry or
runtime construction. PASS does not establish absence of all overwrites,
valid execution or data integrity. The current source allowlist is empty;
`--strict` ignores any future configured allowlist. The historical three-site
allowlist narrative in the helper's introduction is not current acceptance
scope or disclosure authority.

## Module-inventory gate and manifest ownership

```bash
python3 tools/check_module_accretion.py --json
```

The gate uses the bundle containing the script. It compares the `mamey/**/*.py` files it finds with the paths listed in `SOURCE_CHECKSUMS_SHA256.txt`; the editable `MODULE_MANIFEST.txt` is not its baseline. It exits 1 for an unjustified new module, an unreadable path, a missing or empty module tree, or a baseline parse error, and 0 otherwise (`tools/check_module_accretion.py:216`). JSON goes to stdout; no receipt is saved.

A new module counts as justified when its basename appears on a `Consolidates:` or `Accretion-justified:` line in the first recognized top-level version entry of the changelog, or in its first 4,000 characters when no version header is recognized.

What exit 0 does not show:
- The checksum reader checks digest format and duplicate paths. It does not compare actual source bytes with the listed hashes or check full path containment.
- `__pycache__` is skipped.
- Removed modules are reported but do not fail the gate.
- A read or parse error while taking a docstring becomes `(no docstring)`, and the module stays counted.
- One basename can justify same-named modules in different folders, and the entry's version is not checked against the cut.

`--write` overwrites `MODULE_MANIFEST.txt`; it is not a check. It refuses an empty module inventory and does not update `SOURCE_CHECKSUMS_SHA256.txt`, so regenerating the manifest does not clear a checksum-baseline addition. Run it only inside the authorized cut procedure. Record the command, inputs and their hashes, full output and exit status in a fresh receipt.

## Verify the tier and archive

- [ ] Record exact selected tier, derivation/content/governance/version/strict-membership gates and their scope.
- [ ] Verify final staged bytes and the actual archive transaction result; do not assume source success proves archive success.
- [ ] Bind archive hash, extract to a clean review location and run the separately required complete artifact checks.
- [ ] Inspect differences in node outcomes and skips, not only aggregate pass counts; unexplained failures remain holds.
- [ ] Record child in-tier tests as RAN, SKIPPED or NOT VERIFIED using actual cut logs.
- [ ] Verify checksum membership/completeness as well as every listed digest; a partial listed-file check is insufficient.
- [ ] Keep source, stage and extracted-archive receipts separately identifiable; preserve failed/superseded evidence.

## Human handoff and owner decision

- [ ] Lead with candidate behavior, review scope, changed files, verification and unresolved holds.
- [ ] State what is implemented, generated, tested, inspected and accepted as separate claims.
- [ ] Report whether an archive was published, refused or retained under recovery hold; none implies release seal.
- [ ] Document scientific claim ceilings, exact locus identities, denominator/source boundaries and privacy scope.
- [ ] Retain independent owner authorization for sealing, PUBLIC_RELEASE promotion and distribution.

Use the actual manifest/logs for counts and states. No historical test total, layout, DOI placeholder,
promotional label or signed-looking metadata substitutes for this evidence.

## Version reference

*Sapote-Mamey Bundle v9.7.467 | Active controller: current user task, AGENTS.md and docs/USER_TASK_ROUTER.md; the [rules reference](SAPOTE_MAMEY_BUNDLE_MONOLITH.md) (the monolith) is a design/history reference.*
