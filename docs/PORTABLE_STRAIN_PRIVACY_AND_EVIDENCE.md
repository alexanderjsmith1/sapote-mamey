# Set strain access and track assay records

A privacy profile says which strains are public and which are private. An evidence
registry lists your materials (extracts and fractions) and the assays run on them.
You need your strain names, your access decisions and a source record for each
material or assay.

The two files below are separate. `run` takes the profile. The registry is only
checked and kept for your records.

## Privacy profile

Run this from your project directory. Set `bundle` to the absolute path of the
installed Sapote–Mamey folder so your working copies stay with your project.

```bash
bundle="/ABS/sapote-mamey"
mkdir -p privacy evidence
test -e privacy/strain_privacy_profile.json ||
  cp -n "$bundle/examples/privacy/strain_privacy_profile.example.json" privacy/strain_privacy_profile.json
test -e evidence/strain_evidence_registry.tsv ||
  cp -n "$bundle/examples/privacy/strain_evidence_registry.example.tsv" evidence/strain_evidence_registry.tsv
```

Existing folders are fine. The copy commands leave any existing profile or registry
in place. Rerun this step to copy an example for a missing file.

Open `privacy/strain_privacy_profile.json` and replace the example strain names and
tier names with yours. A tier with `"public_export": true` is `PUBLIC`. Every other
tier is `PRIVATE`. The default tier must be non-public, so a strain you do not list
stays private. The registry in the next section uses the same strain and tier names:
each row's `strain_id` and `privacy_tier` must match the profile, or the check fails
with `privacy_tier does not match exact/default profile tier`. A strain the profile does
not list takes the default tier.

Add the profile to your `run` command from the [first run](reader/01_FIRST_RUN.md):

```bash
python3 "$bundle/mamey_run.py" run --strain EXAMPLE --input-zip ~/Downloads/EXAMPLE.zip \
  --privacy-profile privacy/strain_privacy_profile.json
```

The profile decides the release label. The `--strain` value must equal a profile
`strain_id` to take that strain's tier. If you add `--release PUBLIC` to a private tier,
the override is refused. The run prints `[release] PUBLIC override refused by the supplied privacy
authority; tagged PRIVATE.`, records the reason `public_override_refused_by_profile`
in the `release_decision` block of `manifest.json` when it writes the package. The
analysis continues with the private label. `--release PRIVATE` always wins. The label does not remove anything from the files.

## Evidence registry

Edit `evidence/strain_evidence_registry.tsv`. Replace the example `strain_id` and `privacy_tier` values with the strain and tier names from your profile.

- A material row names an extract or fraction. Set `material_level` to
  `crude_extract`, `flash_fraction` or `hplc_fraction`.
- `parent_material_id` links a material to the one it came from. A fraction needs a
  parent that is not the root.
- An assay row names the panel and target tested on one material. The material must
  belong to the same strain. Set `replicate_state` to what actually happened.
- `RESULTS_BOUND` records your assertion that a result exists at `source_locator`.
  The check does not open the locator, so a missing file or a wrong row still passes.
  Open the source and match it to the row before you rely on it; until then treat the
  result as unverified. The check's JSON says `source_locator_check: NOT_OPENED` and
  counts these rows in `results_bound_record_count`.

Check both files:

```bash
python3 "$bundle/tools/validate_portfolio_registry.py" \
  --privacy-profile privacy/strain_privacy_profile.json \
  --evidence-registry evidence/strain_evidence_registry.tsv
```

With the example files, it exits `0` and prints JSON with top-level `status: PASS`
and `evidence.status: PASS`. Under `evidence`, it reports seven records, four
materials and two assays. A validation failure prints the failing check to
standard error and exits `2`.

The check covers required fields, unique IDs, allowed state words, parent links,
profile tiers, and material-to-strain agreement. It rejects parent cycles and
parents from another strain. It does not open each `source_locator`, and it does not
check the words used in `replicate_state`. Check both yourself before you rely on a
recorded result.

## A project registry is a different file

`run` also has `--project-registry`, for a `sapote_project_registry_v1` file. `run`
records it in the manifest but it does not set the release label. Giving both
`--project-registry` and `--privacy-profile` stops with `PRIVACY_AUTHORITY_CONFLICT`.
Pick one. To archive a project registry, see the
[project catalog](PROJECT_CATALOG.md).

## Before you publish

The profile sets the package's access label. Publishing still needs the release
checks in the [public release guide](PUBLIC_RELEASE_GUIDE.md) and your own decision.
The registry does not load measurements into a genome run.

The profile and the release guide do not check a workbook for leaked private data. For a public workbook, run the separate [workbook disclosure audit](CUSTOM_PRIVACY_TIERS.md#public-workbook-audit-limits) and review what it does not read, such as formulas, comments and document properties, by hand.
