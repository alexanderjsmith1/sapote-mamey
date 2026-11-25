"""Portable catalog and private-handoff utilities for multi-strain projects.

The catalog records package locations as logical paths below an explicitly
selected project root.  It does not scan personal directories, infer privacy,
or turn a package into a scientific conclusion.  The optional archive helper
is intentionally a private, byte-verified handoff rather than a public export
or redaction system.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Iterable


CATALOG_SCHEMA = "mamey_portable_project_catalog_v1"
HANDOFF_SCHEMA = "mamey_private_project_handoff_v1"
CATALOG_FILENAME = "project_catalog.json"
PRIVATE_HANDOFF_CLASS = "PRIVATE_PROJECT_HANDOFF_ONLY"
_ABSOLUTE_LOCATOR = re.compile(r"^(?:/|\\\\|[A-Za-z]:[\\/]|~[\\/])")


def _stream_sha256(handle) -> str:
    handle.seek(0)
    digest = hashlib.sha256()
    for block in iter(lambda: handle.read(1024 * 1024), b""):
        digest.update(block)
    return digest.hexdigest()


def _sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return _stream_sha256(handle)


def _canonical(payload: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _project_root(value: str | Path) -> Path:
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ValueError("an explicit project root is required")
    root = Path(value).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    if not root.is_dir():
        raise ValueError("project root is not a directory")
    return root


def _relative(root: Path, path: Path) -> str:
    try:
        relative = path.resolve().relative_to(root)
    except ValueError as exc:
        raise ValueError("catalog entry must remain below the explicit project root") from exc
    if not relative.parts:
        raise ValueError("project root itself cannot be a catalog package")
    return relative.as_posix()


def _safe_member(name: str) -> PurePosixPath:
    member = PurePosixPath(name)
    if not name or member.is_absolute() or ".." in member.parts or member.parts[0] in {"", "."}:
        raise ValueError(f"unsafe archive member path: {name!r}")
    return member


def _read_manifest(package: Path) -> dict[str, Any]:
    manifest_path = package / "manifest.json"
    if not package.is_dir() or not manifest_path.is_file():
        raise ValueError(f"not a package directory with manifest.json: {package}")
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("package manifest must be a JSON object")
    return payload


def _first_absolute_locator(value: Any, field: str = "manifest") -> tuple[str, str] | None:
    """Find a legacy absolute locator without changing sealed package evidence."""
    if isinstance(value, dict):
        for key, item in value.items():
            found = _first_absolute_locator(item, f"{field}.{key}")
            if found:
                return found
    elif isinstance(value, list):
        for index, item in enumerate(value):
            found = _first_absolute_locator(item, f"{field}[{index}]")
            if found:
                return found
    elif isinstance(value, str) and _ABSOLUTE_LOCATOR.match(value.strip()):
        return field, value
    return None


@dataclass(frozen=True)
class CatalogEntry:
    package_relative_path: str
    manifest_sha256: str
    strain_id: str
    bundle_version: str
    workflow_version: str
    privacy_tier: str
    privacy_assignment_state: str
    # Binary release is the only safe predicate for a PUBLIC interface.  A
    # named privacy tier can be user-defined and therefore cannot be guessed to
    # mean public.  Older catalogs omit this field and remain private by
    # default when decoded.
    release: str = "PRIVATE"

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


class ProjectCatalog:
    """A small hash-bound, relative-path package catalog.

    Catalog membership is an availability/provenance fact only.  It is not a
    cohort denominator, scientific acceptance, release decision, or a privacy
    reclassification.
    """

    def __init__(self, project_root: str | Path):
        self.project_root = _project_root(project_root)
        from .portfolio_config import project_output_dir
        self.path = project_output_dir(self.project_root) / CATALOG_FILENAME
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self._write({"schema": CATALOG_SCHEMA, "entries": [], "claim_ceiling": self.claim_ceiling})

    @property
    def claim_ceiling(self) -> str:
        return (
            "Catalog membership is package availability and provenance only. It does not establish "
            "scientific acceptance, biological identity, activity, production, causality, release, or publication readiness."
        )

    def _read(self) -> dict[str, Any]:
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        if payload.get("schema") != CATALOG_SCHEMA or not isinstance(payload.get("entries"), list):
            raise ValueError("project catalog is malformed or uses an unsupported schema")
        return payload

    def _write(self, payload: dict[str, Any]) -> None:
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        temporary.replace(self.path)

    def _entry_for_package(self, package: str | Path) -> CatalogEntry:
        resolved = Path(package).expanduser().resolve()
        relative = _relative(self.project_root, resolved)
        manifest = _read_manifest(resolved)
        strain = str(manifest.get("strain_id") or manifest.get("display_name") or "").strip()
        if not strain:
            raise ValueError("package manifest has no strain identifier")
        privacy_tier = str(manifest.get("privacy_tier") or manifest.get("release") or "NOT_RECORDED")
        assignment = str(manifest.get("privacy_assignment_state") or "LEGACY_OR_NOT_RECORDED")
        release = str(manifest.get("release") or "PRIVATE").strip().upper()
        if release not in {"PUBLIC", "PRIVATE"}:
            release = "PRIVATE"
        return CatalogEntry(
            package_relative_path=relative,
            manifest_sha256=_sha256(resolved / "manifest.json"),
            strain_id=strain,
            bundle_version=str(manifest.get("bundle_version") or "NOT_RECORDED"),
            workflow_version=str(manifest.get("workflow_version") or "NOT_RECORDED"),
            privacy_tier=privacy_tier,
            privacy_assignment_state=assignment,
            release=release,
        )

    def register_package(self, package: str | Path) -> CatalogEntry:
        """Register or rebind one local package after exact manifest hashing."""
        entry = self._entry_for_package(package)
        payload = self._read()
        entries = [item for item in payload["entries"] if item.get("package_relative_path") != entry.package_relative_path]
        entries.append(entry.as_dict())
        payload["entries"] = sorted(entries, key=lambda item: str(item["package_relative_path"]))
        self._write(payload)
        return entry

    def entries(self) -> tuple[CatalogEntry, ...]:
        return tuple(CatalogEntry(**item) for item in self._read()["entries"])

    def listed_entries(self, visibility: str = "PRIVATE_PROJECT") -> tuple[CatalogEntry, ...]:
        """Return hash-current entries for one explicitly named interface view.

        PUBLIC is deliberately an allowlist: only a manifest that explicitly
        recorded binary ``release=PUBLIC`` reaches the returned rows.  Filtering
        happens before callers build labels, tables, or widget options, so a
        private strain identifier cannot leak through presentation formatting.
        """
        view = str(visibility or "").strip().upper()
        if view not in {"PUBLIC", "PRIVATE_PROJECT"}:
            raise ValueError("catalog visibility must be PUBLIC or PRIVATE_PROJECT")
        verified: list[CatalogEntry] = []
        for entry in self.entries():
            # Privacy filtering must precede every operation that could echo a
            # private logical path in an error shown by the PUBLIC interface.
            if view == "PUBLIC" and entry.release != "PUBLIC":
                continue
            member = _safe_member(entry.package_relative_path)
            package = (self.project_root / Path(*member.parts)).resolve()
            _relative(self.project_root, package)
            _read_manifest(package)
            if _sha256(package / "manifest.json") != entry.manifest_sha256:
                raise ValueError(f"catalog manifest hash is stale for {entry.package_relative_path}")
            verified.append(entry)
        return tuple(verified)

    def listing_rows(self, visibility: str = "PRIVATE_PROJECT") -> tuple[dict[str, str], ...]:
        """Build presentation-safe rows only after privacy filtering and hash checks."""
        return tuple(entry.as_dict() for entry in self.listed_entries(visibility))

    def verified_packages(self, visibility: str = "PRIVATE_PROJECT") -> tuple[Path, ...]:
        """Return visible entries only when every locator and manifest hash is current."""
        verified: list[Path] = []
        for entry in self.listed_entries(visibility):
            member = _safe_member(entry.package_relative_path)
            package = (self.project_root / Path(*member.parts)).resolve()
            verified.append(package)
        return tuple(verified)

    def verification_report(self) -> dict[str, Any]:
        packages = self.verified_packages()
        return {
            "schema": CATALOG_SCHEMA,
            "catalog_sha256": _sha256(self.path),
            "entry_count": len(packages),
            "packages": [str(path.relative_to(self.project_root)) for path in packages],
            "claim_ceiling": self.claim_ceiling,
        }


def _iter_package_files(root: Path, packages: Iterable[Path]) -> list[Path]:
    files: list[Path] = []
    for package in packages:
        for path in sorted(package.rglob("*")):
            if path.is_symlink():
                raise ValueError(f"project handoff refuses symbolic links: {path}")
            if path.is_file():
                _relative(root, path)
                files.append(path)
    return sorted(set(files), key=lambda item: _relative(root, item))


def _portfolio_files(root: Path) -> tuple[list[Path], dict[str, Any] | None]:
    """Return an optional current portfolio binding and its source files.

    The import is local so projects that do not use an evidence portfolio keep
    the catalog lightweight. A stale binding is refused: copying it would
    detach the recipient's typed availability summary from its policy inputs.

    B8/v9.7.405 rebase note: adapted from CODEX_391_PORTFOLIO_AWARE_PRIVATE_HANDOFF_2026-08-29,
    which travelled a separate profile_sha256 + evidence_registry_sha256 pair (the superseded
    privacy_profile.py/evidence_registry.py shape). This module's mamey/portfolio_config.py
    already consolidates both into one registry_sha256 (mamey/project_registry.py), so only that
    single hash needs to travel with the handoff.
    """
    from .portfolio_config import project_output_dir
    binding_path = project_output_dir(root) / "portfolio_binding.json"
    if not binding_path.is_file():
        return [], None
    from .portfolio_config import PORTFOLIO_BINDING_SCHEMA, load_portfolio_binding

    payload = json.loads(binding_path.read_text(encoding="utf-8"))
    if payload.get("schema") != PORTFOLIO_BINDING_SCHEMA:
        raise ValueError("portfolio binding has an unsupported schema")
    current = load_portfolio_binding(root, str(payload.get("config_relative_path") or ""))
    for key in ("config_sha256", "registry_sha256"):
        if payload.get(key) != getattr(current, key):
            raise ValueError(f"portfolio binding is stale: {key}")
    config = root / Path(*_safe_member(current.config_relative_path).parts)
    registry = root / Path(*_safe_member(current.registry_relative_path).parts)
    return [binding_path, config, registry], {
        "binding_sha256": _sha256(binding_path),
        "config_sha256": current.config_sha256,
        "registry_sha256": current.registry_sha256,
    }


def export_private_project_handoff(project_root: str | Path, output_zip: str | Path) -> Path:
    """Write a deterministic, non-public archive of catalogued package files.

    This helper deliberately has no "public" mode and performs no redaction.
    A project that needs a public release must pass through its separately
    governed public-tier process.
    """
    root = _project_root(project_root)
    catalog = ProjectCatalog(root)
    packages = catalog.verified_packages()
    for package in packages:
        absolute = _first_absolute_locator(_read_manifest(package))
        if absolute:
            field, _ = absolute
            raise ValueError(
                f"private handoff refuses package {package.name}: {field} contains an absolute locator. "
                "Preserve the sealed package and create a governed relocation record before export."
            )
    output = Path(output_zip).expanduser().resolve()
    if output.exists() and output.is_dir():
        raise ValueError("handoff output must be a file path")
    if output.exists():
        raise ValueError(f"handoff output already exists; choose a new path: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.is_relative_to(root):
        raise ValueError("handoff archive must be written outside the project root to avoid self-inclusion")
    portfolio_files, portfolio = _portfolio_files(root)
    files = [catalog.path, *portfolio_files, *_iter_package_files(root, packages)]
    records = [
        {"path": _relative(root, path), "sha256": _sha256(path), "bytes": path.stat().st_size}
        for path in files
    ]
    manifest = {
        "schema": HANDOFF_SCHEMA,
        "handoff_class": PRIVATE_HANDOFF_CLASS,
        "catalog_sha256": records[0]["sha256"],
        "files": records,
        "claim_ceiling": catalog.claim_ceiling,
    }
    if portfolio is not None:
        manifest["portfolio"] = portfolio
    # Stage a complete sibling archive, then publish without replacing another writer's file.
    fd, tmp_name = tempfile.mkstemp(prefix=f".{output.name}.", suffix=".partial", dir=output.parent)
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path, record in zip(files, records):
                member = record["path"]
                data = path.read_bytes()
                if len(data) != record["bytes"] or hashlib.sha256(data).hexdigest() != record["sha256"]:
                    raise ValueError(f"private handoff source changed while exporting: {member}")
                info = zipfile.ZipInfo(member, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, data)
            info = zipfile.ZipInfo("handoff_manifest.json", date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, json.dumps(manifest, indent=2, sort_keys=True) + "\n")
        try:
            # A sibling hard link publishes complete bytes atomically and refuses an occupied name.
            os.link(tmp, output)
        except FileExistsError as exc:
            raise ValueError(f"handoff output already exists; choose a new path: {output}") from exc
    finally:
        if tmp.exists():
            tmp.unlink()
    return output


def import_private_project_handoff(
    input_zip: str | Path, project_root: str | Path, *, expected_sha256: str | None = None,
) -> dict[str, Any]:
    """Import a private handoff only after path and hash verification.

    Import requires an empty destination.  This prevents accidental merging of
    unrelated projects and makes the imported project root portable by design.
    """
    source = Path(input_zip).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    if project_root is None or (isinstance(project_root, str) and not project_root.strip()):
        raise ValueError("an explicit project root is required")
    # Check the destination without creating it: a refused import must leave
    # an absent destination absent.
    root = Path(project_root).expanduser().resolve()
    if root.is_symlink() or (root.exists() and not root.is_dir()):
        raise ValueError("project root is not a directory")
    if root.exists() and any(root.iterdir()):
        raise ValueError("private handoff import requires an empty destination project root")
    created_parents: list[Path] = []
    with source.open("rb") as transfer, zipfile.ZipFile(transfer) as archive:
        received_sha256 = _stream_sha256(transfer)
        if expected_sha256 is not None and received_sha256 != expected_sha256.lower():
            raise ValueError("private handoff archive SHA-256 does not match the expected digest")
        if archive.testzip() is not None:
            raise ValueError("private handoff archive fails its CRC check")
        names = archive.namelist()
        for name in names:
            _safe_member(name)
        if "handoff_manifest.json" not in names:
            raise ValueError("private handoff lacks handoff_manifest.json")
        manifest = json.loads(archive.read("handoff_manifest.json"))
        if manifest.get("schema") != HANDOFF_SCHEMA or manifest.get("handoff_class") != PRIVATE_HANDOFF_CLASS:
            raise ValueError("archive is not a supported private project handoff")
        records = manifest.get("files")
        if not isinstance(records, list) or not records:
            raise ValueError("private handoff manifest has no file inventory")
        declared = {str(item.get("path") or ""): item for item in records}
        # a repeated member or manifest path would leave one copy unchecked by the set comparison below
        if len(names) != len(set(names)):
            raise ValueError("private handoff archive repeats a member name")
        if len(declared) != len(records):
            raise ValueError("private handoff manifest lists a path more than once")
        if set(names) != set(declared) | {"handoff_manifest.json"}:
            raise ValueError("private handoff member set does not match its manifest")
        parent = root.parent
        while not parent.exists():
            created_parents.append(parent)
            parent = parent.parent
        for folder in reversed(created_parents):
            folder.mkdir()
        staging = Path(tempfile.mkdtemp(prefix="mamey_project_import_", dir=root.parent))
        published = False
        try:
            for name, item in sorted(declared.items()):
                member = _safe_member(name)
                data = archive.read(name)
                if len(data) != int(item.get("bytes", -1)) or hashlib.sha256(data).hexdigest() != item.get("sha256"):
                    raise ValueError(f"private handoff hash mismatch: {name}")
                target = staging.joinpath(*member.parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            from .portfolio_config import project_output_dir
            catalog_path = project_output_dir(staging) / CATALOG_FILENAME
            if not catalog_path.is_file() or _sha256(catalog_path) != manifest.get("catalog_sha256"):
                raise ValueError("private handoff catalog is absent or hash-mismatched")
            # every refusal happens here, on the staged tree, before anything reaches the destination
            ProjectCatalog(staging).verification_report()
            if manifest.get("portfolio") is not None:
                from .portfolio_config import load_portfolio_binding
                binding_path = project_output_dir(staging) / "portfolio_binding.json"
                payload = json.loads(binding_path.read_text(encoding="utf-8"))
                current = load_portfolio_binding(staging, str(payload.get("config_relative_path") or ""))
                for key in ("config_sha256", "registry_sha256"):
                    if manifest["portfolio"].get(key) != getattr(current, key):
                        raise ValueError(f"imported portfolio binding hash mismatch: {key}")
            if _stream_sha256(transfer) != received_sha256:
                raise ValueError("private handoff archive changed during import")
            # Publish the whole verified tree in one rename. rename() refuses a
            # destination that is no longer empty, so nothing is merged into or
            # overwritten in a folder another writer filled meanwhile.
            umask = os.umask(0)
            os.umask(umask)
            os.chmod(staging, 0o777 & ~umask)  # mkdtemp is 0700; match a plain mkdir
            try:
                os.rename(staging, root)
            except OSError as exc:
                raise ValueError(
                    "private handoff import destination is no longer empty or absent; "
                    f"nothing was copied into it: {root}") from exc
            published = True
        finally:
            if not published:
                # staging was made by this call with mkdtemp; nothing else lives in it.
                shutil.rmtree(staging, ignore_errors=True)
                for folder in created_parents:
                    try:
                        folder.rmdir()
                    except OSError:
                        break
    report = ProjectCatalog(root).verification_report()
    report.update({"handoff_sha256": received_sha256, "handoff_class": PRIVATE_HANDOFF_CLASS})
    return report
