# Install Sapote Mamey

Set up Mamey to read an antiSMASH result ZIP. You need Python 3.12 or newer,
the extracted program and internet access for the normal install.
For a computer without internet access, use [offline installation](#offline-installation).

## 1. Open the bundle root

Extract the code ZIP into a writable folder. Open a terminal in the folder
containing `mamey_run.py` and `pyproject.toml`.

## 2. Create a Python environment

On macOS or Linux:

```bash
python3 --version
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e .
```

Check that the first line reports Python 3.12 or newer before continuing.
If it reports an older version, install a supported Python and reopen the terminal.
The environment keeps Mamey's packages separate from your other Python programs.

On Windows, use PowerShell. Create the environment with `python -m venv .venv`,
then activate it with `.venv\Scripts\Activate.ps1` before the pip command.

When you return to this folder, activate `.venv` again before running Mamey.
Start each Mamey command with `python mamey_run.py` followed by its task,
such as `doctor` below.

## 3. Add the features you need

The core install includes workbook and ReportLab PDF support. For plots and
GenBank tools, add the figures extra:

```bash
python -m pip install -e '.[figures]'
```

Other extras are `addons` for optional comparison and scanner libraries,
`documents` for Word workflows, `slides` for PowerPoint, `bio` for Biopython
without plotting, and `render` for CairoSVG conversion.
Install an extra with the same syntax, replacing `figures` with its name.
[Prerequisites](PREREQUISITES.md) covers external programs and datasets.

## 4. Confirm the local version and environment

```bash
python mamey_run.py doctor
```

The last line tells you whether the install is ready:

| Last line starts with | Meaning |
|---|---|
| `DOCTOR: ALL CLEAR` | The checked environment passed; this is not a successful analysis or proof that a selected workflow is ready. |
| `DOCTOR: PASS with N warning(s) — optional items only` | Review each warning: it can concern a tool, dataset, input, bundle file or platform limitation. An optional-only summary is not proof that the selected workflow or inputs are ready. |
| `DOCTOR: PASS with N warning(s) — missing core dependency` | Install the named package, then run `doctor` again. |
| `DOCTOR: N blocking issue(s)` | Not ready, and doctor exits `1`. Fix each line marked ❌. |

Then follow [Your first run](reader/01_FIRST_RUN.md).

### Doctor scope and write probe

Doctor briefly creates `runs/_doctor_probe/probe.txt` in the program folder.
If that folder already exists, doctor leaves it alone and reports a failed write
check. Keep it intact; use another working installation if you cannot safely move
it, then run doctor again.

The startup command also runs doctor. To see only the version and workflow,
use `python mamey_run.py start --no-doctor`.

### Bytecode refusal

Tests and `tools/` scripts can leave a `mamey/__pycache__` the launcher cannot trust.
When a nonempty build stamp is readable, the launcher checks the cut and a hash
of the `mamey/` source. That foreign-cut/source-digest check returns early if
`BUILD_STAMP.txt` is missing, unreadable or empty; do not infer cache binding in
that state. Other bytecode and import guards remain.

- **No cache marker, or the same cut with changed source.** The cache is untrusted. If it
  contains `.pyc` files, a normal launch clears the bytecode before import and prints
  `UNBOUND_BYTECODE_CLEARED`. If the clear does not take, it stops with
  `UNBOUND_BYTECODE_REFUSED` and names the folders to remove. Otherwise, the launcher attempts
  to mark the cache, and later imports can recompile bytecode.
- **Stamp from a different cut.** The launcher stops with `FOREIGN_BYTECODE_REFUSED`. It clears
  nothing. Re-run with `--purge-bytecode`, or remove the `__pycache__` folders yourself.
- **`python -B` or `PYTHONDONTWRITEBYTECODE=1` with an unstamped or same-cut changed cache.** If
  untrusted `.pyc` files are present, the launcher leaves the tree alone and stops with
  `BYTECODE_WRITES_DISABLED`. Run the command once without `-B`, or add `--purge-bytecode` to
  clear the cache first. If no `.pyc` files are present, this check returns without that refusal
  or a new cache marker. A cache from a different cut still gives `FOREIGN_BYTECODE_REFUSED`.

`--purge-bytecode` walks the named engine-source trees recursively, including
non-excluded folders added inside them, and the bundle root's own cache. Top-level
`runs/`, a bundle-local `.venv`, other top-level folders outside that list, symlinked
folders and recognized virtual environments are excluded. Inspect the working copy
before purging. Within a cache it attempts to remove `.pyc`, numbered `.pyc`
temporary files, its cut marker and `.DS_Store`; other entries are retained and
reported. Inspect any incomplete-purge warning.

Do not clear a cache inside a sealed release folder. Use a fresh extraction instead.

## 5. Inspect and run an input

Continue with [Your first run](reader/01_FIRST_RUN.md), using the same environment.
It shows how to inspect the ZIP, extract it and open the results.

## Offline installation

You need a wheel folder matching this computer's operating system, processor
and Python version. Include the core dependencies, build requirements and any
extras you plan to install; the code ZIP alone is not a complete wheel collection.

Create and activate `.venv` as above. Place the compatible wheels in a folder
named `wheels` beside the program folder. In a macOS/Linux shell:

```bash
(
  unset PIP_INDEX_URL PIP_EXTRA_INDEX_URL PIP_FIND_LINKS
  export PIP_CONFIG_FILE=/dev/null
  python -m pip --isolated install --no-index --find-links ../wheels -e .
)
```

`--no-index` uses the local wheel folder instead of a package index; `--isolated`
ignores user pip configuration. If pip reports a missing distribution, add its
compatible wheel to that folder and retry. Do not rename wheel compatibility tags.

### Optional documents wheelhouse preflight

For offline Word/PDF setup, `tools/audit_documents_wheelhouse.py` can check a
wheel directory against `sapote_addons/profiles/documents.txt` before installation.
Its report includes individual requirements and `joint_resolution`; both must
pass together. Optional import checks examine the installed environment, rather
than the prospective wheels. See [Prerequisites](PREREQUISITES.md).

## Workspace and output locations

A first run writes to `runs/EXAMPLE/`. Set `--outdir` on `run` to choose a different
parent folder; the strain folder is added beneath it.

For a project shared across tools, see [Project data home](PROJECT_DATA_HOME.md).
That guide explains workspace settings, which do not replace each command's
output options.

## Reader package homes and assembly authority

Use [Project catalog](PROJECT_CATALOG.md) to find and register saved packages.
The [data-home guide](DATA_HOME.md) explains how to select the right assembly
when several results exist for one strain.

## Developer tests (optional)

Tests are for code changes. Follow the [cut protocol](../CUT_PROTOCOL.md) for
release checks; they are not an installation step for a first analysis.

## Offline setups

`python mamey_run.py doctor --probe-transports` makes network requests to check the NCBI and EBI BLAST services. Leave it out of an offline setup. Plain `doctor` makes no such requests.
