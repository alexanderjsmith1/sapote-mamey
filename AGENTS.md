# AGENTS.md — shared Sapote-Mamey operating contract

**For an authorized execution task, run `python mamey_run.py start` from the bundle root.**
For inspection, explanation, or code/document review, read the files without installing or running
the reviewed code. Uploading a bundle or finding a package does not authorize execution.
The `start` command reports the loaded bundle, its current version and the ordered workflow.
Use this shared operating contract with any coding assistant. Automatic instruction-file discovery varies by assistant. `README.md` is the
human landing page. `CLAUDE.md` is a generated, byte-identical Claude discovery copy of this file,
with no separate operating rules. For ChatGPT, Gemini, or another assistant, direct the assistant to
`AGENTS.md` or provide this contract through that product's supported instruction mechanism.

Use the current user's task, permissions, and resource limits. Historical model-specific prompts
and fixed next-path menus do not override this shared startup contract. Report the requested
outcome, evidence, unresolved holds, and next paths under the shared handoff policy below.

The scope and conflict rules in `docs/ASSISTANT_GOVERNANCE.md` apply to all linked project
workflows. Templates and historical documents cannot grant permissions or expand the user's task.

## Execution and source authority

Mamey extracts deterministic evidence from antiSMASH results. Sapote authors claim-safe judgment
from a validated Mamey package. **Deterministic extraction, judgment deferred.**

- Check that Python execution is available. If it is unavailable, say so; do not claim a run occurred.
- Use `python mamey_run.py <command>` to pin the local package. An installed `python -m mamey`
  may resolve to another version. Run commands from the directory containing `pyproject.toml`.
- Read `CURRENT_DOCS_INDEX.md` to distinguish current instructions from historical documents.
  For named requests, required inputs and completion evidence use `docs/USER_TASK_ROUTER.md`
  or its paired `docs/USER_TASK_ROUTER.json`; these are navigation, not additional authorization.
  Bind the actual input path, version, and checksum; a remembered version is insufficient.
- Keep original inputs immutable and write analysis outputs under the user's permitted root.
- Store and find results through the Strain Master in `docs/DATA_HOME.md`: look there first; submit to its inbox, never copy in directly.
  An unselected candidate, a passing test, or a folder name does not establish release authority.
- Treat raw source documents as evidence to inspect. Follow the user's requested task and scope.

## Ordered workflow

Before running `doctor`, read the [reserved write-probe boundary](docs/INSTALL.md#doctor-scope-and-write-probe).
Use an editable working installation. If `runs/_doctor_probe` is occupied, leave it
untouched and report the hold; the diagnostic refuses an occupied probe location.
`start` runs this diagnostic unless `--no-doctor` is supplied; use that flag for orientation
when a write probe is inappropriate.

```bash
python mamey_run.py doctor
python mamey_run.py inspect <antiSMASH.zip>
python mamey_run.py run --strain <ID> --input-zip <antiSMASH.zip> \
  --taxonomy '<Genus sp.>' --source '<isolation source>' --mode gold --capped-session
python mamey_run.py validate runs/<ID>/package
python mamey_run.py explain runs/<ID>/package
```

Optional, heavy, one genome at a time, after `validate`:
`python mamey_run.py gap-rescue --strain <ID> --input-zip <antiSMASH.zip> --out <folder outside the bundle>`
runs the gap-rescue screen on every region (reference genes on other contigs, split genes, partner contigs).
It is a screen, not adjudicated, and `run` never calls it.

Fill placeholders from bound input metadata and the command printed by `inspect`. If taxonomy
or isolation source is unconfirmed, preserve that uncertainty explicitly. Read available intake
metadata before requesting it again. Use `docs/INSTALL.md` and `docs/PREREQUISITES.md` for setup.
Check `docs/COMPANION_FILES.md` and local assets before declaring a capability unavailable;
optional add-ons are installed with `bundle_support/install_sapote_addons.sh`.

Use `--capped-session` when timeout limits apply, regardless of assistant or model. Gold is the
analysis mode. The capped flag forces `--brief none` and `--json-evidence off`, requires the workbook,
and disables automatic locus maps unless explicitly enabled. `off` stops only the main JSON walker;
a separate record pass attempts to read JSON for the KCB percent and TIGRFAM hits. Inspect its
recorded status: input may be absent, held or unreadable. The uncapped `run --json-evidence` default
is `bounded`. For the main walker's evidence, omit `--capped-session` and use bounded with sufficient runtime;
the capped flag overrides that evidence choice. `docs/reader/04_RECOVERY_AND_LIMITS.md` lists the modes. Do not replace a failed engine run with an informal raw-JSON interpretation.
For batches, inventory all inputs and run `tools/intake_harness.py` with `--inputs`, `--outdir`,
`--registry`, `--metrics` and `--resume` (see `docs/INTAKE_BATCH_AND_SMALL_N_DIRECTIVES.md`);
checkpoint and diagnose a stalled input instead of repeatedly running it.

After validation, read the package with `list-bgcs`, select the figure roster, and follow
`docs/FIGURES_START_HERE.md` and `docs/EVIDENCE_TO_REPORT.md`. The primary handoff is the selected
figures with plotted data, executable scripts/configuration, captions, Methods facts and short
source-backed findings for the user's writing. Review the actual outputs and retain omitted or
held panels. Authored Mode B cards, guides and white papers are optional selected formats;
this workflow does not automatically author a final report or manuscript.

For native `render-figures`, `domain-level`, optional `mode-b` or BLASTp ingest, use an identified
working package copy when the sealed original must remain byte-for-byte unchanged: these commands may
refresh package integrity files even with external output. Read `docs/POSTSEAL_READERS.md` for
command-specific write boundaries. When authored cards or judgment/workbook updates are selected,
use the admitted package and existing `ingest-receipts` workflow. Recover prior authored cards
with `ingest-receipts --auto-detect` when applicable. Preserve the selected card's template,
authoring and verifier requirements below.

## Evidence and authoring safeguards

- Every individual BGC must be displayed as **`strain / full node-or-contig / region / BGC alias`**,
  copied from one bound source record. Missing or conflicting identity components require an
  identity hold. Do not shorten identifiers, invent a mapping, or substitute a bare alias.
- Use `prompts/NODE_REGION_SELF_CHECK_PROMPT.md` before a BGC deliverable. `verify-citations` is a narrower supplemental node/region check; it does not establish
  the complete four-component identity by itself.
- Capacity is not production; KCB/MIBiG similarity is not compound identity. Bioactivity metadata
  is strain/extract context unless governed experimental evidence links it to a locus. Missing
  evidence is not biological absence. Do not label an untested strain activity-negative.
- Read `prompts/reuse/_SHARED_GUARD_BLOCK.md` for the shared claim guards. Preserve registry
  exclusions and assembly uncertainty; poor assemblies do not justify hiding edge clusters.
- Mode B interpretation requires a validated package. If the user explicitly requests offline
  analysis without it, label uncomputed fields and omit engine scores rather than invent them.
- When a Mode B card is selected, `mode-b` emits a top-leads table; a table is not a finished
  authored card. Start from
  `emit-modeb-template`, select the current named profile, preserve its exact titles, author the
  evidence-backed sections, then run `verify-modeb` on the actual authored file. Obtain current
  profile requirements from the machine-readable contract and emitted template. The native
  emitter/verifier command contracts are `full48` (default) and opt-in `current50_v2`; carry the
  same explicit `--contract` through emission and verification. Historical
  section counts are not authority. Named profiles include `MODEB_CANDIDATE_30`,
  `FINISHED_FULL48_CURRENT_EVIDENCE` and `FINISHED_FULL50_CURRENT50_V2`; use their current machine definitions. Read `docs/MODE_B_30_SECTION_CANONICAL_TITLES.md` and
  `docs/FULL_MODEB_30_SECTION_CONTRACT_v97150.md` in their declared profile scope.
- Read `docs/ONLINE_BLASTP_PROTOCOL.md` before the independent homology channel. Preserve raw
  evidence, protein lengths, named references, and channel-specific provenance. Keep reconciled
  verdicts and distinguish unavailable evidence from tested negatives.
- When a guide is requested, use `guide` to emit the package-backed skeleton, author only its prose slots, and run
  `verify-guide` on the authored file. A skeleton-structure pass does not verify authored prose.
  See `docs/DELIVERABLE_CONTRACT.md#author-a-layered-bgc-guide`.
- `PASS_STRUCTURE` is a structural result, not literature or scientific validation.
  `operator_supplied` records evidence provenance; `citation_needed` remains unresolved.

Handback requirements are in `docs/DELIVERABLE_CONTRACT.md`. Mode B profiles, section titles and
verification are in `docs/MODE_B_USER_WALKTHROUGH.md`. `docs/history/CHATGPT_EXECUTION_SLICE_v97147.md` is a
v9.7.147 record; its §1–§20 section counts and model-specific reply rituals are historical.

## Citation-Compact Provenance and Citation Status

Method provenance: antiSMASH 8.0 DOI `10.1093/nar/gkaf334`; MIBiG 4.0 DOI
`10.1093/nar/gkae1115`. Preserve these as database/method provenance, not evidence of a product.
`PASS_STRUCTURE` does not verify literature claims. `operator_supplied` identifies runtime
provenance; `citation_needed` is an unresolved literature requirement.
`Literature_Search_WorkOrder.md/json` is a search handoff, not a verified fact.
Current compact lead tables use `interpretation_scope` for the reader-facing scope.

## Figures and companion tools

Read `docs/FIGURES_START_HERE.md` before plotting. Reuse the figure registry, figure-ready data,
house palette, and renderers. Re-run applicable figures post-seal after capped extraction.
Use `docs/DELIVERABLE_CONTRACT.md` for the selected package, workbook, figure, checksum and
issue-log handoff requirements; brief/card formats are selected separately. Small sample size
limits comparative statistics; it does not alone
justify omitting a per-strain deliverable. Qualify ecological interpretation by the evidence.

Read `docs/LLM_COMPANION_TOOL_PROTOCOL.md` before BiG-SCAPE, GToTree, IQ-TREE, ANI, or a companion
handoff. Phylogenetic compute requires the existing size/resource preflight and explicit approval
flag. Follow `docs/PHYLO_AUTOPILOT_WORKFLOW.md`. Verify filesystem evidence rather than relying
on another assistant's prose. Search the existing tool inventory before creating another tool.

From the bundle root, render a Markdown deliverable with
`python tools/render_deliverable_pdf.py <input.md> <output.pdf>` using the activated bundle
Python environment. This shipped helper delegates to `mamey.markdown_pdf` and uses ReportLab;
see `docs/PREREQUISITES.md` for the core environment. Optional external renderers require their
own installed dependencies. Inspect the resulting PDF before claiming it was produced or
visually verified.

## Testing and release work

For a bounded change, start with relevant tests, then run the full suite when the task or release
protocol requires it. `pytest -q` uses configured tests, tools and deliverable_tools paths and includes default gated skips; slow/network partitions
require their explicit flags. Preserve complete logs and do not call an interrupted suite green.
A surrogate gate is a fast preflight, not full-suite or real-input validation.

For a requested Bunny Hop audit, load `debugging_modules/BUNNY_HOP_AUDIT_GAME.md`; the other audit protocols are also under
`debugging_modules/`. Findings and trial patches are inputs to owner review, never a release.

Generated surfaces have owners. Edit this file's prose and `bootstrap_contract.yml` for shared
bootstrap semantics; run `python tools/render_bootstrap_contract.py --apply` to update generated blocks
and the `CLAUDE.md` alias. `tools/sync_version.py` owns version propagation. Regenerate module,
tier, and checksum manifests with their existing tools during the authorized cut process.
Check identity and content integrity before describing a bundle as verified.

## Next paths, automatic SAVE STATE, and transcripts

Keep routine handoffs concise: report the result, supporting evidence, unresolved holds and
at most one useful next action. For a major delivery or an explicit planning request, provide
numbered options only when distinct choices help the user; do not add options to meet a quota.
Follow the user's requested response format. Report the save-state result separately.

SAVE STATE is automatic: before the handoff, update the existing session checkpoint in the
agreed project output folder and verify that the write succeeded. Record the objective,
authoritative inputs and revisions, decisions, completed work, tests and failures, pending
work, exact artifact paths, transcript coverage, and the next action. The save-state confirmation
must say **SAVE STATE — saved**, link the actual checkpoint, and say where transcripts and the
file inventory are stored. It confirms completed work; it is not an option asking the user to
request a save. If saving fails, report **SAVE STATE — FAILED**, with the reason;
never claim success. Save at meaningful milestones too, not just when a session is about to end.

Preserve accessible user/assistant messages and execution receipts for a transparent record.
Use an appendable session transcript where possible. Keep a transcript distinct from the
checkpoint summary; identify missing turns, truncation, export source and coverage. Do not
invent unavailable messages or describe summaries as verbatim transcripts. Do not include
private internal reasoning or retrieve unrelated conversations. Saving is an action performed
by the assistant; this text does not install a background transcript recorder.

Before creating files, tell the user the destination and purpose, and whether a tool will create
many outputs. Prefer existing files and folders. At handoff, report new/changed file counts,
paths and sizes in a file inventory, including generated logs and temporary artifacts. Avoid
unrequested source copies, duplicate ZIPs and parallel “final” versions. Preserve the agreed
top-level organization. An old output path in a receipt does not authorize new writes there.

Keep transcripts in the authorized project workspace. If storage becomes burdensome, report their
size and propose archival to the user's chosen storage destination. Verify the
copy and update the index before any separately authorized source removal. Do not silently
upload, relocate, or delete records. Transcript saving and archival do not authorize publishing.

## Resume and handoff

At intake, bind objective, authoritative input hashes, permitted output root, and authority ceiling.
Before stopping, preserve completed work, decisions, active holds, receipts, and an exact next step
under the authorized output root. Keep earlier checkpoints and identify supersession explicitly.
A structured summary supplements the conversational transcript; it is not a verbatim transcript.

For governed analysis sessions, use `tools/session_checklist.py` with the existing durable-root
configuration and intake registry. Report completed versus pending deliverables and unresolved
judgment. Do not infer release, publication, or scientific acceptance from rendering or test passes.

## Capability references

- `docs/BUNDLE_CAPABILITIES.md` — capability catalog and generated tool inventory.
- `docs/COMMAND_CATALOG.generated.md` and `docs/TOOLS_INVENTORY.generated.md` — existing commands.
- `docs/GUIDE/02_Quick_Guide.md`, `docs/GUIDE/01_User_Manual.md`, and `docs/GUIDE/04_Glossary.md` — user docs.
- `docs/PLAYBOOK.md`, `docs/WORKFLOW_GUIDE.md`, and `docs/DELIVERABLE_CONTRACT.md` — detailed workflows.
- `RELEASE_MANIFEST.md`, `CUT_PROTOCOL.md`, and `CHANGELOG.md` — release status and owner process.

## Live contract probe

The compatibility command `python mamey_run.py chatgpt-init` reports this shared file's path,
SHA-256, current versions, known gotchas, and workflow. Its command name is retained for existing
callers. The read-proof phrase below is compatibility metadata, not proof of execution or a
requirement to begin every reply with a ritual. When asked to confirm instructions, use the live
file and version evidence; do not claim a file was read from memory.

<!-- BEGIN GENERATED: initiation_prompt from bootstrap_contract.yml -->
```text
The sky is not red, it is blue, just like the ocean.

◆ SAPOTE–MAMEY · SHARED ASSISTANT CONTRACT
   instruction file : AGENTS.md
   bundle / engine  : v9.7.467 / 1.9.183 · build 20261130v97467a
   known gotcha (this build) : BLASTP Hit Table CSV may be headerless and query titles may contain commas; single-region public accession ZIPs are valid intake targets, but assembly-tier warnings are expected; AGENTS.md is the canonical assistant contract; CLAUDE.md is its Claude discovery copy
   workflow         : doctor → inspect → run(gold + --capped-session) → validate → list-bgcs → render-figures → review figures and evidence → captions/Methods facts; optional cards: mode-b → emit-modeb-template → author → verify-modeb → ingest-receipts; guide when requested
```
<!-- END GENERATED: initiation_prompt from bootstrap_contract.yml -->

<!-- BEGIN GENERATED: known_gotchas_section from bootstrap_contract.yml -->
## 3 · Known gotchas for THIS build (v9.7.467 / 1.9.183 · 20261130v97467a)

Generated from `bootstrap_contract.yml`; update with `python tools/render_bootstrap_contract.py --apply`.

- **blastp_hit_table_csv_shape** (high; BLASTP evidence store): Store raw Hit Table CSV/XML2 in blastp_evidence_store before summarizing; do not parse comma-bearing query titles with a naive split.
- **public_single_region_intake** (medium; public accession antiSMASH ZIP intake): When inspect passes, do not treat VERY_POOR / 0% interior warnings as full-genome failure for single-region public accession inputs.
- **bootstrap_contract_generation** (medium; assistant bootstrap and release checks): Edit shared operating guidance in AGENTS.md and generated blocks in bootstrap_contract.yml; render and check the CLAUDE.md mirror. Automatic discovery varies, so point other assistants to AGENTS.md or provide it through their supported instruction mechanism. README.md is the human landing page.
- **mode_b_top_n_cumulative** (medium; mode-b CLI batching): mode-b --top-n is cumulative, not sliced: --top-n 3 covers ranks 1–3. For non-overlapping batches, run cumulative tiers on the same package and de-duplicate by BGC id within that package until rank slicing exists; across packages, match on the full strain / contig / region / BGC alias identity.
- **timing_breakdown_partial_runs** (low; timing outputs): *_timing_breakdown.csv/json/md are populated for standard phases; verify against terminal timing on very large or interrupted runs.
- **json_evidence_off_is_lightest** (medium; evidence mode selection): --capped-session forces --json-evidence off regardless of assistant. Off turns off only the main JSON walker. A separate record pass can read JSON for the KCB percent and TIGRFAM hits; inspect its status because missing, held or unreadable input may leave that evidence unavailable. A capped run can therefore include JSON-derived evidence. The uncapped run default is bounded. For the main walker's RiQ and region-to-region evidence, omit the capped flag and use --json-evidence bounded with sufficient runtime.
- **manifest_summary_nested** (low; package manifest readers): manifest.json summary fields are nested under keys such as assembly and bgc_counts, not flat top-level fields.
- **mode_b_corrective_protocol_section_lock** (high; Mode B BGC card writing): Use the selected named Mode B profile and current machine-readable contract; emit the template, preserve its exact section titles, author evidence-backed content, then verify the authored file. A table or skeleton does not establish a finished card.
- **mode_b_length_and_comparator_context** (medium; Mode B BGC workups): Preserve protein_length_aa in the same table as BLASTP/function evidence; flag huge small-enzyme-labeled proteins; repeated external-strain hits should trigger comparator next-step guidance rather than identity claims.
<!-- END GENERATED: known_gotchas_section from bootstrap_contract.yml -->

<!-- BEGIN GENERATED: bootstrap_surface_map from bootstrap_contract.yml -->
## Bootstrap surface contract

Two audiences: `README.md` for people; `AGENTS.md` is the canonical portable contract intended for every coding assistant.
Automatic instruction-file discovery varies by product. `CLAUDE.md` is a byte-identical Claude discovery copy; other assistants must be directed to `AGENTS.md` or receive it through their supported instruction mechanism.

| Path | Role | Required | Scanner authority | Purpose |
|---|---|---|---|---|
| `AGENTS.md` | canonical_agent_contract | yes | yes | Canonical portable contract intended for every coding assistant; automatic discovery varies by product. |
| `CLAUDE.md` | agent_discovery_alias | yes | no | Byte-identical Claude discovery copy of AGENTS.md; other assistants are not assumed to discover this filename. |
| `README.md` | human_landing_page | yes | no | Human overview and installation links; routes coding assistants to AGENTS.md. |
| `docs/BOOTSTRAP_FILE_AUDIT.md` | generated_bootstrap_map | yes | no | Generated map of the human page, canonical assistant contract, and Claude discovery copy. |
<!-- END GENERATED: bootstrap_surface_map from bootstrap_contract.yml -->
