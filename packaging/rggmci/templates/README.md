# rggmci

rggmci reads an antiSMASH result for a fragmented genome assembly. It finds regions on different contigs that may belong to one biosynthetic pathway. It uses the ClusterBlast and KnownClusterBlast results antiSMASH already wrote.

It does not join contigs. Each pair it reports is a candidate to check at gene level.

## Install

```bash
pip install "git+https://github.com/alexanderjsmith1/rggmci"
```

Needs Python 3.12 or newer. Biopython is installed with it.

## Run it

```bash
rggmci my_genome.antismash.zip --out result.json --pairs pairs.tsv
rggmci antismash_zips/ --out-dir rggmci_results/
```

The first line scores one genome. The second scores every ZIP in a folder. Output paths must be new files or a new or empty folder.

| Exit code | Meaning |
|---|---|
| `0` | Every genome was scored. |
| `1` | At least one genome failed. The console names it, and with `--out-dir` its `SUMMARY.tsv` row gives the error. |
| `2` | The command was refused, or a file could not be written. |

## The input it needs

An antiSMASH result ZIP with its region GenBank files and its `knownclusterblast/` or `clusterblast/` results. On the antiSMASH web server, turn on ClusterBlast; it is off by default. On the command line, add `--cb-general --cb-knownclusters`.

## What it reports

Each pair gets one of three labels: `HIGH_RG_GMCI_RESCUE`, `MODERATE_RG_GMCI_CANDIDATE` or `LOW_SHARED_REFERENCE_SIGNAL`. These are rule-based categories, not probabilities. A pair is HIGH when the two regions sit at contig ends on different contigs, match neighboring or overlapping parts of the same reference clusters, and pass every gate. `acceptance_gate` names the gate that acted.

HIGH pairs that share a region form a candidate group. That is how a pathway spread over three or more contigs shows up.

To cite one region, copy `identity_a` or `identity_b`: strain / full contig name / region / BGC alias. Never use the alias alone; it can change between runs.

Zero pairs means none scored in this run, not that the genome has no split pathway.

[docs/OUTPUT_GUIDE.md](docs/OUTPUT_GUIDE.md) explains every file, column and gate. [docs/WORKED_EXAMPLES.md](docs/WORKED_EXAMPLES.md) walks through four pairs from public genomes.

## Optional: reference-guided completion

Completion searches every protein of a region's best MIBiG reference against the whole genome. It finds missing genes on contigs antiSMASH did not flag, and genes cut in two at contig ends. It runs when it finds a MIBiG protein database and DIAMOND or BLAST+:

```bash
rggmci build-mibig-db mibig_gbk/ mibig_proteins/        # once
rggmci my_genome.antismash.zip --out-dir results/ --mibig-db mibig_proteins/
```

Every row says which tier ran. Any tier other than `FULL` means the search did not run. Completion never changes a score.

## Optional: a BLASTp layer

```bash
rggmci fasta my_genome.antismash.zip --out-dir queries/     # then BLASTp each file on NCBI
rggmci blastp-layer --manifest queries/blastp_manifest.json --hits Hit_Table.csv --xml2 results.xml --out-dir layer/
```

Download both the Hit Table (CSV) and the XML2 from NCBI. Check `NOT_IN_RESULTS` before treating the layer as complete. The layer never changes a confidence.

## What it does not do

It does not join contigs or show that two fragments are adjacent. It does not name a compound: ClusterBlast similarity is not identity.

## Cite

Cite rggmci with `CITATION.cff`, and antiSMASH 8.0 (doi:10.1093/nar/gkaf334). Reference clusters come from MIBiG 4.0 (doi:10.1093/nar/gkae1115).

rggmci is built from the Sapote-Mamey pipeline, which runs the same scorer. In
`src/rggmci/PROVENANCE.json`, `source_sha256` identifies the engine files used by
the package builder. `package_input_sha256` identifies the templates, license
and build stamp used in the same stage. The repository builder adds the example
and repository-only files afterward.

See [CONTRIBUTING.md](CONTRIBUTING.md) to send a fix. MIT license.
