<!-- Mirror of docs/PREREQUISITES.md, made by tools/sync_wiki_mirrors.py. Edit the source, then run: python3 tools/sync_wiki_mirrors.py --apply -->
# Prerequisites

Choose what you want to do before installing anything. Reading a saved package
needs only a browser and spreadsheet reader. Running Mamey needs Python 3.12 or
newer and the [core installation](../docs/INSTALL.md).

## Python environment

The core package installs `openpyxl`, `ijson`, `reportlab` and `PyYAML`.
Use the same environment for installation and the bundle launcher.

## Select Python extras by workflow

- `figures`: plots, gene diagrams and their GenBank parsing, including Biopython.
- `bio`: Biopython when you do not need plotting.
- `documents`: Word, PDF and image support for document workflows.
- `slides`: PowerPoint and plotting support for [strain slides](../docs/STRAIN_SLIDES.md).
- `render`: CairoSVG; install the native Cairo library too.
- `addons`: optional comparison and scanner bindings.
- `all`: the figure, document, slide, bio and render extras together; excludes
  `addons`, `test`, external programs and reference datasets.

[Install](../docs/INSTALL.md#3-add-the-features-you-need) shows the extra-selection syntax.

## External tools and data

A first extraction reads results that antiSMASH already made. It does not need
a local antiSMASH installation. Comparisons, protein searches and trees have
additional requirements listed in their guides:

- [Companion tools](../docs/COMPANION_TOOL_GUIDE.md) for programs and what each adds.
- [External assets](../docs/EXTERNAL_ASSETS_GUIDE.md) for databases.
- [BiG-SCAPE](../docs/BIGSCAPE_GCF_WORKFLOW.md) for gene-cluster families.
- [Phylogeny](../docs/PHYLO_AUTOPILOT_WORKFLOW.md) for tree inputs and software.
- [NP Atlas](../docs/NPATLAS_PROVISIONING.md) for structure data and optional RDKit.

The core PDF renderer uses ReportLab. Other rendering routes may need Cairo,
fonts or system tools; check the selected guide before installing them.

## Local collection map dependencies

Shapefile maps need `pyshp`, included in `figures`, and matching `.shp`, `.shx`,
`.dbf` and `.prj` files. The collection-site map expects geographic WGS84
coordinates and does not reproject them. Use that tool's input instructions
before supplying a basemap.

## R figure stack

The [R figure workflows](../docs/R_FIGURE_WORKFLOWS.md) need R >= 4.3 and the packages below.
CI tests R 4.5.3.
The R version pinned in `.github/workflows/ci.yml` must meet this minimum.
Check what is installed first:

```bash
Rscript bundle_support/install_r_figure_packages.R --check
```

`--check` installs nothing. It prints one line per package: its group, its name, then
the installed version, `MISSING` for a required group or `not installed (optional)` for
the others. Exit 0 means the required namespaces loaded. Exit 2 means one or more
required packages are unavailable. Add `--require trees,bioassay` to check those groups
along with `core`, or `--require all` to require every group. Invalid options or group
names exit 1 before any installation can start. The check inventories namespaces.
Use the table below to find the packages for the renderer, then verify its output.
`doctor` reports namespace availability in the selected Rscript environment.
Check the renderer's own input, package and graphics-device requirements before running it.

<details>
<summary>Packages by figure group</summary>

| Group | Packages | What it adds | Required? |
|---|---|---|---|
| `core` | `ggplot2`, `ggtext`, `jsonlite`, `scales`, `dplyr`, `patchwork`, `ggrepel`, `svglite`, `systemfonts`, `xml2` | Default required group for the R figure stack. Some renderers use the shared minimum-text check (`svglite`, `systemfonts`, `xml2`); inspect the selected renderer's requirements and output. | Yes |
| `trees` | `ape`, `ggtree`, `treeio`, `aplot`, `phangorn` | Phylogenetic tree figures (`phangorn`: midpoint rooting in the genome-tree renderer). `ggtree` and `treeio` come from Bioconductor and need system libraries (cairo, libuv), so this is the slowest group to install. | No |
| `bioassay` | `tidyr`, `png` | Bioassay panels. | No |
| `extras` | `ragg`, `ggchicklet`, `readxl` | PNG output for the genus-composition figures (`ragg`), and rounded bars in the BGC class-group chart (`ggchicklet`), and the readxl-based non-Streptomyces count figure (`readxl`). Without `ggchicklet`, that chart draws plain square bars with the same data, labels and colors. | No |

</details>

To install the missing packages, run the same script without `--check`:

```bash
Rscript bundle_support/install_r_figure_packages.R
```

The installer tries the missing packages in every group.
`--require trees` changes which missing packages fail the check; it does not
limit installation to tree packages. For offline setup, its `--from` option
uses the supplied package archives. Include any missing dependencies among the
archives. Offline installation does not fetch them. Use `--help` to list the options.

## Offline and architecture-specific installation

Use the [offline install steps](../docs/INSTALL.md#offline-installation) with wheels for
this operating system, processor and Python version. Include build requirements
and the dependencies of your chosen extras. Do not copy a virtual environment
between different architectures.

For documents, the [wheelhouse preflight](../docs/INSTALL.md#optional-documents-wheelhouse-preflight)
checks whether the selected requirements resolve together. Check the actual
Word/PDF workflow after installation.

## Verify the capabilities you will use

`doctor` writes a reserved probe under the bundle's `runs/` folder, so run it from a writable working copy.

```bash
python -m pip check
python mamey_run.py doctor
```

`pip check` finds incompatible installed dependencies. Doctor lists core checks
and missing optional features. Its [write test](../docs/INSTALL.md#doctor-scope-and-write-probe)
uses the program's `runs/` folder. Then try the small example in your chosen
guide before starting a large batch.

## Optional Barrnap

[Barrnap](../docs/BARRNAP.md) is an external rRNA annotation option. Its guide covers
setup; a first Mamey extraction does not require it.
