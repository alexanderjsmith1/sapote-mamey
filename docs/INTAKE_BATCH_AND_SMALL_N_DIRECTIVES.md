# Run a batch of antiSMASH ZIPs

Process one or more antiSMASH result ZIPs. Read the registry for their assigned
strain names and the metrics for runtime and completion status. You need the installed program and antiSMASH result ZIPs. For a single strain, use
[Your first run](reader/01_FIRST_RUN.md). The batch run differs from it in two ways. It does not pass
`--capped-session`, and it keeps bounded antiSMASH JSON evidence on. Like the first run, it writes no brief.

Check the input filenames, strain names, taxonomy, source and release settings
before starting. Put only the selected ZIPs in `inputs/EXAMPLE-batch`.

```bash
python3 tools/intake_harness.py --inputs inputs/EXAMPLE-batch \
  --outdir runs/EXAMPLE-batch --registry runs/EXAMPLE-batch-registry.csv \
  --metrics runs/EXAMPLE-batch-metrics.csv
```

`--inputs` accepts ZIP paths or folders. A folder contributes only files matching
`*.zip` directly inside it. Paths to the same ZIP are collected once, including symlink aliases. Distinct
paths with identical contents are still separate inputs. The first occurrence supplies the
filename used to assign the strain name. If no paths are collected, the harness exits 2 with
`NO_BATCH_ZIPS` before creating output.
To set the taxonomy per strain, add `--taxonomy-map taxonomy.json`. The file is a flat
JSON object of strain name to taxonomy, for example
`{"EXAMPLE-1": "Streptomyces sp.", "EXAMPLE-2": "not verified"}`. A blank value or a
bare `sp.` stops the harness.
The other three options choose the output root and the two CSV records.
Defaults are gold mode, PRIVATE release and source `not verified`. For reviewed
public inputs, choose `--release PUBLIC` and provide the verified `--source`.
The release label does not redact files.

## Check what finished

Each completed input has a package under `runs/EXAMPLE-batch/<name>/package/`,
with an `intake_completion_receipt.json` beside it. Names come from the ZIP
filenames, with collisions resolved. Check the assigned names in the registry.

The summary counts inputs attempted on this pass. The harness exits 1 with
`BATCH_INCOMPLETE` if any attempt failed, and exits 0 otherwise. Check the registry,
metrics and completion receipts. Exit 0 can include `NEEDS_ANTISMASH`. The
harness found no region GenBank file and skipped the engine for those inputs.
The metrics CSV records failed attempts. A batch with only failures may have
no registry CSV.

When RG-GMCI reference-guided completion did not run for an input, a line under that input says
`completion <tier>:` and names the fix. A line before the last lines lists every such input. The tiers are
`NO_MIBIG_PROTEINS`, `NO_ALIGNER`, `NO_WHOLE_GENOME_GENBANK` and `OFF`. The input still counts as OK. Its
RG-GMCI pairs are scored, but the completion columns are empty. Set `RGGMCI_MIBIG_DB` to the MIBiG protein
database folder, the one that holds `mibig_proteins.faa`, not to the `.dmnd` file. Put DIAMOND on the
PATH, or set `RGGMCI_DIAMOND`. Then rerun the input into a fresh output folder.

`engine_peak_mb` in the metrics is in MB of 10^6 bytes. The start line
`mem-monitor=` and the report's Performance section name the method:
- `psutil`: the engine child's and its descendants' resident size, sampled while it
  runs. Sampling can miss a short peak.
- `ru_maxrss` (psutil not installed): the largest resident size of any finished child
  of the harness so far, converted per platform (bytes on macOS, KiB on Linux). It is
  not this input's own peak, and a later input can repeat an earlier, larger value.

Neither is an exact peak. Use them as a rough guide, not as a resource limit.
Batches run before this conversion was fixed stored macOS fallback values about
1,000 times too large; do not reuse those numbers.

## Resume the same batch

```bash
python3 tools/intake_harness.py --inputs inputs/EXAMPLE-batch \
  --outdir runs/EXAMPLE-batch --registry runs/EXAMPLE-batch-registry.csv \
  --metrics runs/EXAMPLE-batch-metrics.csv --resume
```

`--resume` skips a completed input only when its bytes, code, options and output
package match the saved receipt. If all inputs are verified and skipped, the
summary shows zero attempts and the CSVs are left as they were. A changed binding
or an unbound existing package
is held; keep it and choose a fresh output root and registry after review.

A slow input needs its phase log checked; Mamey consumes antiSMASH results and
never reruns antiSMASH. Stop repeated retries and keep the available diagnostics.
For an explicit per-engine time limit, choose `--per-input-timeout SECONDS`.
The default has no limit; this option does not guarantee descendant cancellation
and cannot be combined with captured-policy intake.

## Compare or save the results

The harness does not update a master workbook. To assemble a cross-strain table:

```bash
python3 mamey_run.py cohort-assemble --runs-dir runs/EXAMPLE-batch \
  --out runs/EXAMPLE-batch/COHORT_MASTER.csv
```

The command writes one row per inventory region in the primary CSV and two
files beside it:

- `COHORT_MASTER_strain_summary.csv` has one row per admitted strain and its
  saved intake count. A whole number, including a legacy numeric string, must
  agree with the inventory row count. Blank intake counts stay blank, and a
  recorded zero stays zero. Invalid or conflicting counts stop the export.
- `COHORT_MASTER_class_by_strain.csv` counts regions with each recorded product
  label. A label counts once per region, even when it appears twice in the
  saved product text. A region with several labels contributes to several
  columns, so adding those columns can exceed the region count.

All three CSVs are prepared before the command replaces any existing output.
If a replacement fails, it attempts to restore the previous files. If
restoration also fails, the error identifies the recovery directory. Wait for
the command to finish before reading the CSVs together. Run only one export
at a time to the same output paths.

Use [Strain Master](DATA_HOME.md) to submit finished results for storage.
Sample count alone does not disqualify a per-strain deliverable. The unchanged
[small-cohort, interpretation and checker policy](reference/INTAKE_AND_SMALL_COHORT_POLICY_REFERENCE.md)
defines the requested suite, ecology wording and limits of its text-only checker.
