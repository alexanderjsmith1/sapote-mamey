#!/usr/bin/env python3
"""Build a standalone `rggmci` package from a Sapote-Mamey bundle's own source.

One source, two distributions. Nothing here re-implements the scorer: `mamey/rggmci.py`,
`ziputil.py`, `pair_scan_caps.py`, `_gbk_shim.py`, `residue_tiling.py` and `ref_completion.py` are copied byte-for-byte except three import
lines, `rescue_groups.py` is copied unchanged as `groups.py`, and the region-parsing and naming
helpers are lifted out of `parsers.py`, `crosswalk.py` and `antismash_evidence.py` by AST, with the
module-level helpers they need. When these readers use source_context, it is copied and its
standard-library capture reader dependencies are lifted from archive_snapshot.py; the engine-only
parse/publication adapters are not shipped. Only the record type, the zip reader and the CLI are new.
PROVENANCE.json records the build stamp, engine source hashes and the hashes of the package templates
and license consumed in this stage.

Usage:
  python build_rggmci_package.py --bundle <sapote-mamey root> --out <empty dir>
"""
from __future__ import annotations

import argparse, ast, hashlib, json, pathlib, shutil, sys

HERE = pathlib.Path(__file__).resolve().parent
TEMPLATES = HERE / "templates"

VERBATIM = ["rggmci.py", "ziputil.py", "pair_scan_caps.py", "_gbk_shim.py", "csv_safety.py", "residue_tiling.py",
            "ref_completion.py"]
# Copied unchanged under another name. The engine and the package share one implementation of candidate groups.
RENAMED = {"rescue_groups.py": "groups.py"}
IMPORT_REWRITES = {
    "from .parsers import archive_sha256, extract_contig_sequences, iter_region_core_inputs, validate_region_intake_resources, _open_region_core_snapshot, RGGMCI_CORE_RECORD_FIELDS\n":
        "from ._parsers import archive_sha256, extract_contig_sequences, iter_region_core_inputs, validate_region_intake_resources, _open_region_core_snapshot, RGGMCI_CORE_RECORD_FIELDS\n",
    "from .rescue_groups import both_at_contig_ends, candidate_groups\n":
        "from .groups import both_at_contig_ends, candidate_groups\n",
    "from .crosswalk import contig_key\n": "from ._ids import contig_key\n",
    "from .models import BGCRecord\n": "from ._records import BGCRecord\n",
    "from .parsers import extract_cds_features, extract_domain_features\n":
        "from ._parsers import extract_cds_features, extract_domain_features\n",
    "from .gene_context import build_gene_context\n": "from ._gene_context import build_gene_context\n",
    "from .clusterblast_genes import functional_profile_from_gene_context, modular_profile_from_gene_context, rescue_functional_complementarity, modular_continuation\n":
        "from ._functional_profiles import functional_profile_from_gene_context, modular_profile_from_gene_context, rescue_functional_complementarity, modular_continuation\n",
    "from .antismash_evidence import _region_key_from_name  # internal stable-key helper\n":
        "from ._ids import _region_key_from_name  # lifted verbatim from mamey/antismash_evidence.py\n",
}
# The scorer reads antiSMASH's product-family table from class_architecture.py in bundles from v9.7.444. When the
# import is there, it is rewritten and the table is lifted; older bundles build as before.
IMPORT_REWRITES_IF_PRESENT = {
    "from .class_architecture import product_families\n":
        ("from ._families import product_families  # lifted verbatim from mamey/class_architecture.py\n",
         "_families.py", [("class_architecture.py", ["product_families"])]),
}
LIFT = {  # target module -> [(source module, [top-level names])]
    "_ids.py": [("crosswalk.py", ["contig_key"]), ("antismash_evidence.py", ["_region_key_from_name"])],
    "_parsers.py": [("parsers.py", ["_region_orig_bounds_from_zip", "_contig_length_map_from_zip",
                                     "_record_contig_id", "_feature_products", "_edge_status",
                                     "read_genbank_records", "is_macos_cruft", "_replicon_intake_key",
                                     "iter_region_core_inputs", "project_rggmci_records", "archive_sha256",
                                     "extract_contig_sequences", "validate_region_intake_resources", "_open_region_core_snapshot",
                                     "extract_cds_features", "extract_domain_features"])],
    "_feature_records.py": [("models.py", ["CDSFeature", "DomainFeature"])],
    # gene_context.py imports the joined-CDS overlap test from source_scans.py inside a function; lift it too.
    "_gene_context.py": [("gene_context.py", ["build_gene_context"]),
                         ("source_scans.py", ["_bgc_overlap_or_near"])],
    "_functional_profiles.py": [("clusterblast_genes.py", ["functional_profile_from_gene_context",
                                    "modular_profile_from_gene_context", "rescue_functional_complementarity",
                                    "modular_continuation"])],
    # The BLASTp round trip uses the bundle's own FASTA header, NCBI-safe batching and result parsers, so a
    # user's results read the same way here and in the bundle's `blastp-followup`.
    "_blastp_io.py": [("bgc_blastp_panel.py", ["fasta_header", "wrap_fasta", "assign_rounds"]),
                      ("blastp_followup.py", ["HitRecord", "parse_hit_table_csv", "parse_xml2", "merge_hit_xml",
                                              "best_hits_by_query", "parse_query_id", "_cov_str", "CLAIM_SAFETY"])],
}
# Function-local imports of a name lifted into the same module. The name is module-level after the lift.
LOCAL_IMPORT_DROPS = {"_gene_context.py": ["from .source_scans import _bgc_overlap_or_near\n"]}


def source_text(raw: bytes) -> str:
    return raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")


def lift(src_name: str, src: str, names: list[str]) -> tuple[str, list[str], set[str]]:
    """Return (code, import lines, lifted names) for `names` plus the module-level helpers they use."""
    tree = ast.parse(src)
    top: dict[str, ast.AST] = {}
    for n in tree.body:
        if isinstance(n, (ast.FunctionDef, ast.ClassDef)):
            top[n.name] = n
        elif isinstance(n, (ast.Assign, ast.AnnAssign)):
            targets = n.targets if isinstance(n, ast.Assign) else [n.target]
            for t in targets:
                if isinstance(t, ast.Name):
                    top[t.id] = n
    need: set[str] = set()
    todo = list(names)
    while todo:
        name = todo.pop()
        if name in need or name not in top:
            if name not in top:
                raise SystemExit(f"LIFT_FAILED: {name} is not a top-level name in {src_name}")
            continue
        need.add(name)
        for x in ast.walk(top[name]):
            if isinstance(x, ast.Name) and x.id in top and x.id not in need:
                todo.append(x.id)
    nodes = sorted({id(top[n]): top[n] for n in need}.values(), key=lambda n: n.lineno)
    lines = src.splitlines()

    def segment(n: ast.AST) -> str:   # keep decorators (e.g. @dataclass), which get_source_segment drops
        first = min([d.lineno for d in getattr(n, "decorator_list", [])] + [n.lineno])
        return "\n".join(lines[first - 1:n.end_lineno])
    code = "\n\n".join(segment(n) for n in nodes)
    used = {x.id for n in nodes for x in ast.walk(n) if isinstance(x, ast.Name)}
    imports = []
    for n in tree.body:   # keep only the module-level imports the lifted code actually uses
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            bound = {(a.asname or a.name).split(".")[0] for a in n.names}
            if getattr(n, "module", None) == "__future__" or bound & used:
                imports.append(ast.get_source_segment(src, n))
    return code, imports, need


def _rewrite_optional_guard_import(text: str) -> str:
    """Carry the shared resource guard when present, preserving older core imports."""
    old = "from .parsers import GbkSizeGuardRefusal, _safe_read_text\n"
    new = "from ._parsers import GbkSizeGuardRefusal, _safe_read_text\n"
    if text.count(old) > 1:
        raise SystemExit("IMPORT_REWRITE_FAILED: shared parser guard import found more than once")
    return text.replace(old, new)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--bundle", required=True, type=pathlib.Path)
    ap.add_argument("--out", required=True, type=pathlib.Path)
    a = ap.parse_args(argv)
    m = a.bundle / "mamey"
    if not (m / "rggmci.py").is_file():
        print(f"not a Sapote-Mamey bundle root: {a.bundle}", file=sys.stderr)
        return 2
    if a.out.exists() and any(a.out.iterdir()):
        print(f"refusing to write into a non-empty directory: {a.out}", file=sys.stderr)
        return 2
    engine_inputs: dict[str, bytes] = {}

    def engine_source(name: str) -> str:
        if name not in engine_inputs:
            engine_inputs[name] = (m / name).read_bytes()
        return source_text(engine_inputs[name])

    templates = {}
    for path in sorted(TEMPLATES.rglob("*")):
        relative = path.relative_to(TEMPLATES)
        if path.is_file() and "__pycache__" not in relative.parts and path.suffix not in {".pyc", ".pyo"}:
            templates[relative] = path.read_bytes()
    module_templates = {
        path: raw for path, raw in templates.items()
        if path.parent.as_posix() == "src/rggmci" and path.suffix == ".py"
    }

    verbatim = list(VERBATIM)
    lift_extra = {}
    intake_sources = set(VERBATIM) | {src for specs in LIFT.values() for src, _ in specs}
    capture_readers = any(isinstance(node, ast.ImportFrom) and node.level == 1
                          and node.module in {"source_context", "archive_snapshot"}
                          for name in intake_sources for node in ast.walk(ast.parse(engine_source(name))))
    if capture_readers:
        for name in ("source_context.py", "archive_snapshot.py"):
            if not (m / name).is_file():
                raise SystemExit(f"CAPTURE_READER_DEPENDENCY_MISSING: mamey/{name}")
        verbatim.append("source_context.py")
        lift_extra["archive_snapshot.py"] = [("archive_snapshot.py", [
            "ArchiveSnapshot", "ArchiveSnapshotPolicy", "ArchiveSnapshotRefused",
            "validate_captured", "captured_zip", "archive_label_path"])]
    pkg = a.out / "src" / "rggmci"
    pkg.mkdir(parents=True)
    used: dict[str, str] = {}

    for f in verbatim:
        text = engine_source(f)
        if f == "rggmci.py":
            text = _rewrite_optional_guard_import(text)
            for old, new in IMPORT_REWRITES.items():
                if text.count(old) != 1:
                    raise SystemExit(f"IMPORT_REWRITE_FAILED: {old.strip()!r} not found exactly once")
                text = text.replace(old, new)
            for old, (new, target, specs) in IMPORT_REWRITES_IF_PRESENT.items():
                n = text.count(old)
                if n > 1:
                    raise SystemExit(f"IMPORT_REWRITE_FAILED: {old.strip()!r} found {n} times")
                if n == 1:
                    text = text.replace(old, new)
                    lift_extra[target] = specs
        (pkg / ("core.py" if f == "rggmci.py" else f)).write_text(text)
        used[f"mamey/{f}"] = hashlib.sha256(engine_inputs[f]).hexdigest()

    for f, target in RENAMED.items():
        text = engine_source(f)
        shipped = {m.removesuffix(".py") for m in verbatim}
        for line in text.splitlines():   # relative imports only of modules the package also ships
            if line.startswith("from .") and line.split()[1].lstrip(".") not in shipped:
                raise SystemExit(f"RENAMED_MODULE_NOT_STANDALONE: mamey/{f} imports from the engine: {line}")
        (pkg / target).write_text(text)
        used[f"mamey/{f}"] = hashlib.sha256(engine_inputs[f]).hexdigest()

    for target, specs in {**LIFT, **lift_extra}.items():
        parts, header = [], ['"""Lifted by build_rggmci_package.py from Sapote-Mamey source. Do not edit here."""',
                             "from __future__ import annotations"]
        for src_name, names in specs:
            code, imports, got = lift(src_name, engine_source(src_name), names)
            used[f"mamey/{src_name}"] = hashlib.sha256(engine_inputs[src_name]).hexdigest()
            parts.append(f"# --- from mamey/{src_name}: {', '.join(sorted(got))}\n{code}")
            for imp in imports:
                if imp.startswith("from __future__"):
                    continue
                if imp.startswith("from ."):
                    if "ziputil" in imp:
                        header.append(imp)
                    elif src_name == "parsers.py" and "models" in imp:
                        header.append("from ._feature_records import CDSFeature, DomainFeature")
                        header.append("from ._records import BGCRecord")
                    elif src_name == "parsers.py" and any(name in imp for name in ("source_context", "archive_snapshot")):
                        header.append(imp)
                    continue
                header.append(imp)
        body = "\n".join(dict.fromkeys(header)) + "\n\n\n" + "\n\n\n".join(parts) + "\n"
        defined = [n.name for n in ast.parse(body).body if isinstance(n, (ast.FunctionDef, ast.ClassDef))]
        dup = sorted({d for d in defined if defined.count(d) > 1})
        if dup:   # two source modules lifted the same name: one would silently shadow the other
            raise SystemExit(f"LIFT_NAME_CLASH in {target}: {dup}")
        for drop in LOCAL_IMPORT_DROPS.get(target, []):
            if body.count(drop) != 1:
                raise SystemExit(f"LOCAL_IMPORT_DROP_FAILED in {target}: {drop.strip()!r} not found exactly once")
            body = body.replace(drop, "")
        (pkg / target).write_text(body)

    # Guard: every relative import in the package, including one inside a function, names a module it ships.
    modules = {path.relative_to(a.out): path.read_bytes() for path in sorted(pkg.glob("*.py"))}
    duplicate_modules = modules.keys() & module_templates.keys()
    if duplicate_modules:
        raise SystemExit(f"STANDALONE_TEMPLATE_COLLISION: {min(duplicate_modules)}")
    modules.update(module_templates)
    shipped_modules = {path.stem for path in modules}
    for q, raw in modules.items():
        for node in ast.walk(ast.parse(source_text(raw))):
            if isinstance(node, ast.ImportFrom) and node.level == 1 and node.module \
                    and node.module.split(".")[0] not in shipped_modules:
                raise SystemExit(f"STANDALONE_IMPORT_UNRESOLVED: {q.name}:{node.lineno} imports .{node.module}, "
                                 "which the package does not ship")

    # Guard: every engine BGCRecord field the scorer touches must exist on the standalone record.
    eng_fields = [s.target.id for n in ast.parse(engine_source("models.py")).body
                  if isinstance(n, ast.ClassDef) and n.name == "BGCRecord"
                  for s in n.body if isinstance(s, ast.AnnAssign)]
    core_src = engine_source("rggmci.py")
    touched = {x.attr for x in ast.walk(ast.parse(core_src)) if isinstance(x, ast.Attribute)}
    touched |= set(__import__("re").findall(r'getattr\(\s*\w+\s*,\s*"(\w+)"', core_src))
    needed = {f for f in eng_fields if f in touched}
    records_text = source_text(templates[pathlib.Path("src/rggmci/_records.py")])
    have = {s.target.id for n in ast.parse(records_text).body
            if isinstance(n, ast.ClassDef) for s in n.body if isinstance(s, ast.AnnAssign)}
    if needed - have:
        raise SystemExit(f"RECORD_FIELDS_MISSING: the scorer reads {sorted(needed - have)} but _records.BGCRecord lacks them")

    package_inputs: dict[str, str] = {}
    for relative, raw in templates.items():
        dst = a.out / relative
        if dst.exists() or dst in {pkg / "PROVENANCE.json", a.out / "LICENSE"}:
            raise SystemExit(f"STANDALONE_TEMPLATE_COLLISION: {relative}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(raw)
        shutil.copystat(TEMPLATES / relative, dst)
        package_inputs[f"packaging/rggmci/templates/{relative.as_posix()}"] = hashlib.sha256(raw).hexdigest()
    license_path = a.bundle / "LICENSE"
    license_bytes = license_path.read_bytes()
    (a.out / "LICENSE").write_bytes(license_bytes)
    shutil.copystat(license_path, a.out / "LICENSE")
    package_inputs["LICENSE"] = hashlib.sha256(license_bytes).hexdigest()
    stamp_bytes = (a.bundle / "BUILD_STAMP.txt").read_bytes()
    package_inputs["BUILD_STAMP.txt"] = hashlib.sha256(stamp_bytes).hexdigest()

    stamp = {}
    for line in source_text(stamp_bytes).splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            stamp[k.strip()] = v.strip()
    import tomllib
    pkg_version = tomllib.loads(source_text(templates[pathlib.Path("pyproject.toml")]))["project"]["version"]
    prov = {"package_version": pkg_version,
            "built_from_bundle": stamp.get("version"), "engine": stamp.get("engine"), "build": stamp.get("build"),
            "source_sha256": used, "package_input_sha256": package_inputs}
    (pkg / "PROVENANCE.json").write_text(json.dumps(prov, indent=1) + "\n")
    print(f"built rggmci {pkg_version} from Sapote-Mamey {stamp.get('version')} (engine {stamp.get('engine')}) -> {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
