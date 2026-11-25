# From a validated package to a table, figure and caption

Follow these steps to turn a validated package into one table, one figure and a caption you can review. You need a finished run (see [first run](reader/01_FIRST_RUN.md)). A **Mode B card** is a written interpretation of one locus, built from its gene list and supporting sources. It is optional here. Without one, use the inventory and triage tables. Terms are in the [glossary](GLOSSARY.md).

Replace `EXAMPLE` with your run label. Run commands from the program folder.

## 1. Copy the package, then check the copy

`validate` refreshes `package_status.json` in the folder it is given, so copy first and keep the original untouched. Some figure and report commands also write into the package ([which ones](POSTSEAL_READERS.md)).

```bash
mkdir ../EXAMPLE-review && cp -R runs/EXAMPLE/package/. ../EXAMPLE-review/
shasum -a 256 runs/EXAMPLE/EXAMPLE_*_Complete_Package.zip
python mamey_run.py validate ../EXAMPLE-review --workbook-strict
```

Use a fresh destination: `mkdir` refuses an existing folder. If copying fails, stop and inspect the partial folder before retrying elsewhere. Save the checksum with your notes; it identifies the ZIP, not the bytes of the separate working copy. A good validation exits 0, with status `MAMEY_COMPLETE` or a status that starts with `PASS` (see [first run](reader/01_FIRST_RUN.md#4-check-that-the-run-worked)). Check the individual results too: if `package_status_receipt_write` reports `FAILED`, fix the write and validate again even if the main status passes. Then read `issue_log.md` in the package; [Read your results](READING_YOUR_RESULTS.md) explains both. Stop if validation fails.

## 2. Write the question and pick the table

Write one sentence saying what you want to learn. Name the table that answers it, such as `EXAMPLE_2_inventory.csv` (one row per region) or `EXAMPLE_4_triage_board.csv` (ranked triage rows, including rows flagged as excluded from leads). Compare full locus identities against the inventory and investigate any missing or extra rows before claiming that the board covers every region. Check the scoring-coverage receipt and issue log; a warning is not proof of complete coverage. Say what one row means.

Identify each locus as **strain / full node-or-contig / region / BGC alias**, copied from one source row. Keep a missing measurement separate from a zero.

## 3. Draw the figure

The standard renderer and seal check require a single matching triage board to use its rows. A compiled report holds triage-dependent sections when several boards match. Choose a fresh output folder for each run. The renderer can leave earlier output files in a reused folder.

```bash
python mamey_run.py render-figures --package ../EXAMPLE-review \
  --outdir reviews/EXAMPLE/standard
```

Read the current `FIGURE_QA.md` and the rows in `figure_manifest.csv`. Confirm every selected image is present and has an `OK` manifest row from this run. The standard charts are `top_antibacterial_leads.png` and `top_antifungal_leads.png`. Their bars show the `AB_auto` and `AF_auto` routing priors. Use the board named in the manifest's `source_table` field. Lead exclusions are applied before ranking. The manifest records the SHA-256 of the board bytes read and of each chart's PNG and SVG. When you run `render-all-figures`, it gathers the current standard lead files after checking their hashes. Other figure sets are in the [figure guide](FIGURES_START_HERE.md).

An exit code of 0 can accompany a header-only figure manifest and `NO_FIGURES_RENDERED.md` when no rows qualify. A missing triage board returns exit 1 and writes a QA failure and the no-figure note. On that route the renderer leaves any old manifest in place. Skip image QA when the current run produced no images and record the reason in the index.

Check the images:

```bash
python tools/figure_render_qc.py reviews/EXAMPLE/standard \
  --out reviews/EXAMPLE/standard-qa --ocr require --print-width-in 6
```

Set the width to your layout. `--ocr require` makes the run fail when text cannot be checked; it reads SVG text or macOS OCR. Choose a separate `--out` folder without earlier QA reports. Read `RENDER_QC.md` and `RENDER_QC.tsv` in the output folder, then look at every image yourself for clipped labels, wrong units and the rows you meant to show.

## 4. Write the caption

State a value with its unit, source row and field, calculation and the figure it appears in. Write the caption from the plotted data, not from memory. Say what is plotted, the unit, how many rows, which rows were excluded and why, and the threshold. Put no interpretation on the figure itself, and keep work logs out of the caption. Say whether the figure covers all regions, a subset or one representative per group. A tree or family analysis can be plotted only after its own analysis has finished. Caption rules are in rule 2 of the [house rules](FIGURE_HOUSE_RULES.md); write the caption first as a Markdown file, then run `python tools/caption_band.py <plot.png> <caption.md> --outdir <folder>`. It writes `<name>_with_caption.png` and `.pdf` with the caption under a crop line, and a `<name>_CAPTION.md` copy beside them.

Add two to four plain sentences per finding: what was measured, how, the result, and what is unresolved. Keep every count traceable to its source rows. If two evidence channels disagree, say so before explaining it.

For Methods, use the saved commands, versions and settings of this run. If a detail is missing, mark it for recovery. Do not fill it with the current tool version.

## 5. Record the figure

Keep one index with a row for each figure:

| Field | Example |
|---|---|
| Figure | F1 |
| Question | Which regions rank highest? |
| Source table | `EXAMPLE_4_triage_board.csv` (`figure_manifest.csv` lists the figures made, not the plotted data) |
| Plotted rows | the triage-board rows you plotted, copied or filtered into your own file |
| Calculation and rows used | top 10 by score after exclusions; 10 of 31 |
| Script or settings | the `render-figures` command above, with the working source table's SHA-256 |
| Image and formats | `top_antibacterial_leads.png` (omitted: PDF, with reason) |
| Caption file and Methods text | `<image name>_CAPTION.md` |
| Checks passed | `FIGURE_QA.md` clean; `RENDER_QC.md` read; images viewed |
| SHA-256 | `<hash>` for each file |

If a script redraws saved tables, say so. Name any outside analysis and its environment separately.

Hash each file with `shasum -a 256 <file>`. Note which checks passed and what is still missing. List any omitted figure with the reason.

## 6. Hand it over

See the [preflight manual](../wiki/Figure-Factory-Preflight-and-Methods-Manual.md), the [deliverable contract](DELIVERABLE_CONTRACT.md) for the files to include and [portable evidence roots](PORTABLE_EVIDENCE_WORKSPACE.md) for linking a larger project. To keep the package in a checked store, see [Keep results in a Strain Master](DATA_HOME.md).

Run the deliverable gate for links and structure. Send a SHA-256 list with paths relative to the handoff folder. From the received folder, run `shasum -a 256 -c SHA256SUMS.txt` if that is the list's filename. For a renderer that emits a completed `render_receipt.json`, run render QA with `--render-receipt-sha256` set to the receipt hash recorded by the sender. The standard lead renderer supplies a figure manifest and QA note. Record the file hashes yourself for that route.

Before sharing an archive, open it and look for private data, comments and local paths. Check public accessions and any type-material label against their deposited records.

Example request to an assistant: "Use the validated package at runs/EXAMPLE/package. Give me the selected figures with their source tables and checksums, a short finding for each, the commands and versions used, and the open questions."
