#!/usr/bin/env python3
"""Generate a ready-to-publish `rggmci` repository from a Sapote-Mamey bundle.

The repository is a build target, not a second source. Everything comes from the bundle:
  1. build_rggmci_package.py writes the package (scorer copied, helpers lifted, templates added);
  2. repo_extras/ adds the repository-only files (CI, citation, changelog, contributing, .gitignore);
  3. examples/ gets the public test fixture from the bundle and the ENGINE's own result for it;
  4. tests/test_example_matches_engine.py makes the package reproduce that result exactly, so the standalone
     repository catches drift even without the bundle.

Publishing (creating the GitHub repository, pushing, uploading to PyPI) is the owner's step, not this script's.

Usage:
  python make_repo_candidate.py --bundle <sapote-mamey root> --out <empty or new dir>
"""
from __future__ import annotations

import argparse, json, os, pathlib, shutil, subprocess, sys, tempfile, zipfile

HERE = pathlib.Path(__file__).resolve().parent
FIXTURE = "rggmci_public_VWPH00000000.1_subset.zip"
EXAMPLE = "VWPH00000000.1_subset.antismash.zip"
# The repository example leaves out one region of the bundle fixture to keep the repository small. That region
# (a 610 KB GenBank file) is in no scored pair; the example keeps the scored pair and two related loci.
EXAMPLE_DROP_CONTIGS = ("VWPH01000010.1",)
FIELDS = ("bgc_id", "contig", "region_number", "contig_length", "products", "edge_status")

ENGINE_PROBE = """
import json, sys
from mamey import parsers, rggmci
z = sys.argv[1]
b = parsers.parse_bgcs_from_zip(z, json_mode="off")
print(json.dumps({"records": [[getattr(x, f) for f in %r] for x in b], "result": rggmci.run_rggmci(z, b)},
                 sort_keys=True, default=str))
""" % (FIELDS,)

def write_example(fixture: pathlib.Path, dst: pathlib.Path) -> None:
    """Copy the fixture without the regions of EXAMPLE_DROP_CONTIGS, keeping member order and metadata."""
    def dropped(name: str) -> bool:
        base = name.rsplit("/", 1)[-1]
        return any(base.startswith(c + ".region") or base.startswith(c + "_c") for c in EXAMPLE_DROP_CONTIGS)
    with zipfile.ZipFile(fixture) as src, zipfile.ZipFile(dst, "x") as out:
        kept = 0
        for info in src.infolist():
            if dropped(info.filename):
                continue
            out.writestr(info, src.read(info), compress_type=info.compress_type, compresslevel=9)
            kept += 1
        if kept == len(src.infolist()):
            raise SystemExit(f"EXAMPLE_DROP_FAILED: no member of {fixture.name} matched {EXAMPLE_DROP_CONTIGS}")


def example_count_sentence(result: dict) -> str:
    """The example README's count sentence, with the plural that matches the count."""
    n = result["pairs_total"]
    return f"{n} scored pair{'' if n == 1 else 's'}, {result['high_pairs']} of them HIGH."


SNAPSHOT_TEST = '''"""The package must reproduce the Sapote-Mamey engine's own result on the public example, byte for byte.

`examples/%(expected)s` was written by the engine (see its "engine" key) when this repository was generated.
If this test fails, the package and the engine disagree: regenerate the repository from Sapote-Mamey rather
than editing either side here.
"""
import json
from pathlib import Path

import rggmci
from rggmci.reader import read_regions

ROOT = Path(__file__).resolve().parents[1]
FIELDS = %(fields)r


def test_example_matches_engine():
    z = ROOT / "examples" / "%(example)s"
    expected = json.loads((ROOT / "examples" / "%(expected)s").read_text())
    b = read_regions(z)
    got = json.loads(json.dumps({"records": [[getattr(x, f) for f in FIELDS] for x in b],
                                 "result": rggmci.run_rggmci(z, b)}, sort_keys=True, default=str))
    assert got["result"]["ranked_pairs"], "the example must score pairs, or this compares nothing"
    assert got["records"] == expected["records"]
    assert got["result"] == expected["result"]
'''


def checkout_is_clean(out: pathlib.Path) -> bool:
    env = {key: value for key, value in os.environ.items()
           if key not in {"GIT_INDEX_FILE", "GIT_COMMON_DIR"}}
    try:
        status = subprocess.run(
            ["git", "-C", str(out), "--no-optional-locks", "--git-dir=.git", "--work-tree=.",
             "status", "--porcelain=v1", "--untracked-files=all", "--ignored",
             "--ignore-submodules=none"],
            env=env, capture_output=True, text=True,
        )
    except OSError as exc:
        print(f"cannot check checkout status: {exc}", file=sys.stderr)
        return False
    if status.returncode or status.stdout:
        print(f"refusing to replace checkout {out}: Git status is unavailable or the checkout "
              "contains changed, untracked or ignored files.", file=sys.stderr)
        print(status.stderr or status.stdout, file=sys.stderr, end="")
        return False
    return True


def publish_checkout(out: pathlib.Path, stage: pathlib.Path, backup: pathlib.Path) -> int:
    moves = []
    try:
        sources = ((out, backup), (stage, out))
        for source, target in sources:
            for child in list(source.iterdir()):
                if child.name == ".git":
                    continue
                dest = target / child.name
                if dest.exists() or dest.is_symlink():
                    raise FileExistsError(dest)
                child.rename(dest)
                moves.append((child, dest))
    except OSError as exc:
        print(f"checkout replacement failed: {exc}", file=sys.stderr)
        for original, moved in reversed(moves):
            try:
                if original.exists() or original.is_symlink():
                    raise FileExistsError(original)
                moved.rename(original)
            except OSError as rollback_error:
                print(f"could not restore {original}: {rollback_error}", file=sys.stderr)
        print(f"Inspect checkout {out}, staging {stage} and backup {backup} before retrying.",
              file=sys.stderr)
        return 1
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--bundle", required=True, type=pathlib.Path)
    ap.add_argument("--out", required=True, type=pathlib.Path)
    ap.add_argument("--python", default=sys.executable, help="interpreter with the bundle's dependencies (for the engine run)")
    a = ap.parse_args(argv)
    if a.out.is_symlink():
        print(f"refusing to write through a symlink: {a.out}", file=sys.stderr)
        return 2
    if a.out.exists() and any(a.out.iterdir()):
        git_dir = a.out / ".git"
        if git_dir.is_symlink() or not git_dir.is_dir():
            print(f"refusing to write into a non-empty directory without its own .git directory: {a.out}",
                  file=sys.stderr)
            return 2
        if not checkout_is_clean(a.out):
            return 2
        stage = a.out.parent / (a.out.name + ".regen_tmp")
        try:
            stage.mkdir()
        except FileExistsError:
            print(f"refusing: {stage} exists. Inspect the earlier regeneration before retrying.",
                  file=sys.stderr)
            return 2
        rc = main([*(argv if argv is not None else sys.argv[1:]), "--out", str(stage)])
        if rc:
            shutil.rmtree(stage)
            return rc
        if not checkout_is_clean(a.out):
            shutil.rmtree(stage)
            return 2
        backup = pathlib.Path(tempfile.mkdtemp(prefix=f"{a.out.name}.regen_previous.", dir=a.out.parent))
        rc = publish_checkout(a.out, stage, backup)
        if rc:
            return rc
        stage.rmdir()
        print(f"synced into git repository {a.out}; previous worktree retained at {backup}. "
              "Review with git status / git diff.")
        return 0
    build = HERE / "build_rggmci_package.py"
    r = subprocess.run([sys.executable, str(build), "--bundle", str(a.bundle), "--out", str(a.out)], text=True)
    if r.returncode:
        return r.returncode
    version = json.loads((a.out / "src" / "rggmci" / "PROVENANCE.json").read_text())["package_version"]
    extras = HERE / "repo_extras"
    for p in extras.rglob("*"):
        if p.is_file():
            dst = a.out / p.relative_to(extras)
            dst.parent.mkdir(parents=True, exist_ok=True)
            if p.name in ("CITATION.cff", "CHANGELOG.md"):   # one version, from pyproject.toml
                dst.write_text(p.read_text().replace("{version}", version))
            else:
                shutil.copy2(p, dst)
    fixture = a.bundle / "tests" / "fixtures" / FIXTURE
    if not fixture.is_file():
        fixture = HERE / "bundle_integration" / FIXTURE
    ex = a.out / "examples"
    ex.mkdir(exist_ok=True)
    write_example(fixture, ex / EXAMPLE)
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONSTARTUP")}
    env["PYTHONPATH"] = str(a.bundle)
    env["PYTHONHASHSEED"] = "0"
    probe = subprocess.run([a.python, "-c", ENGINE_PROBE, str(ex / EXAMPLE)], env=env, capture_output=True, text=True)
    if probe.returncode:
        print(probe.stderr[-2000:], file=sys.stderr)
        return 1
    engine = json.loads(probe.stdout)
    prov = json.loads((a.out / "src" / "rggmci" / "PROVENANCE.json").read_text())
    engine["engine"] = {"sapote_mamey": prov.get("built_from_bundle"), "engine": prov.get("engine"), "build": prov.get("build")}
    expected = EXAMPLE.replace(".antismash.zip", "_expected_engine.json")
    (ex / expected).write_text(json.dumps(engine, indent=1, sort_keys=True) + "\n")
    (ex / "README.md").write_text(
        f"# Example\n\n`{EXAMPLE}` holds {len(engine['records'])} regions, with their ClusterBlast files, cut from the public "
        f"antiSMASH result for NCBI WGS VWPH00000000.1 (*Saccharopolyspora*). It gives {example_count_sentence(engine['result'])}\n\n"
        f"```bash\nrggmci examples/{EXAMPLE} --out result.json --pairs pairs.tsv\n```\n\n"
        f"`{expected}` is the Sapote-Mamey engine's own result on this file; `tests/test_example_matches_engine.py` "
        "checks that the package reproduces it exactly.\n")
    (a.out / "tests" / "test_example_matches_engine.py").write_text(
        SNAPSHOT_TEST % {"expected": expected, "example": EXAMPLE, "fields": FIELDS})
    print(f"repository candidate -> {a.out} (built from Sapote-Mamey {prov.get('built_from_bundle')}, engine {prov.get('engine')})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
