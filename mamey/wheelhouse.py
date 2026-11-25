"""wheelhouse.py — CLI for the Wheelhouse/ lab-data store (strains, scanners, validations).

The Wheelhouse is DATA, not pipeline code: a round-trippable folder of lab-specific knowledge
(strain registry, scanner registry, validation answer-keys, the pyHMMER scanner engine, reports).
It lives at bundle root and is excluded from the test suite. This module gives it light
lifecycle commands:

  mamey wheelhouse list                 — summarize strains + scanners + validations
  mamey wheelhouse clean [--apply]      — prune superseded scanner-registry versions + dup records
                                          (dry-run by default; --apply writes)
  mamey wheelhouse add-strain <json>    — merge a strain record into strains/strain_registry.json

Scanner semantics (from the pyHMMER scanner work): a raw HMM domain hit is NOT a scanner hit.
Each scanner carries a cluster-level GATE (per-region domain count / co-occurrence) that must
fire for the scanner to count. The engine (engine/pyhmmer_scanner_engine.py) builds the HMMs;
the gate rules live in the scanner registry. This module only manages the data, it does not
run scans (that needs the addon stack: pyhmmer + pyfamsa).
"""

from __future__ import annotations

from .logging_setup import get_logger

_log = get_logger(__name__)

import json
import os
from pathlib import Path


def _wh_root(bundle_root: Path) -> Path:
    return Path(bundle_root) / "Wheelhouse"


def _load_json(path: Path):
    with open(path) as fh:
        return json.load(fh)


_HMM_FILENAMES = (("scanner_pfam_150.hmm", 148), ("scanner_pfam.hmm", 35))


def _default_bundle_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _hmm_in_dir(dirpath: str | os.PathLike) -> tuple[str, int] | None:
    """First scanner HMM file found in an operator-provisioned directory (148 preferred), or None."""
    d = Path(dirpath).expanduser()
    for name, n in _HMM_FILENAMES:
        p = d / name
        if p.is_file():
            return str(p.resolve()), n
    return None


def resolve_hmm_database(bundle_root: Path | None = None) -> dict:
    """Locate the best available Pfam HMM database. Returns {path, n_models_hint, tier, reason};
    `tier == "none"` (path None) when nothing is found. The engine degrades gracefully to
    whatever is present. Prefers the larger 148-family set over the 35-family core within a tier.

    Precedence (first hit wins; v9.7.432 added the two directory env vars so this resolver and
    `mamey doctor` — which reports the `hmm` dataset via external_data.resolve("hmm"), itself a
    thin wrapper over this function — can never disagree about provisioning):
      1. SM_HMM_DB          — explicit FILE path (wins over everything when set and present)
      2. MAMEY_HMM_DIR      — operator DIRECTORY holding scanner_pfam_150.hmm or scanner_pfam.hmm
      3. $MAMEY_DATA_ROOT/hmm — the one-root convention, same filenames
      4. bundle-local Wheelhouse/hmm/scanner_pfam_150.hmm (a bundle carrying its own 148 set)
      5. addon sapote_addons/hmm/scanner_pfam_150.hmm (documented side-by-side layout)
      6. bundle-local Wheelhouse/hmm/scanner_pfam.hmm — 35-model core (not shipped in the public tier)
    """
    if bundle_root is None:
        bundle_root = _default_bundle_root()
    here = Path(bundle_root).resolve()
    # 1. An explicit file override wins (set when the addon lives somewhere non-standard).
    env = os.environ.get("SM_HMM_DB")
    if env and os.path.exists(env) and not os.path.isfile(env):
        # The override names a FILE. A directory (or other non-file) is refused, not searched, and
        # does not fall through to a different model the operator did not choose.
        return {"path": None, "n_models_hint": 0, "tier": "none",
                "reason": f"SM_HMM_DB={env} is not a regular file; set it to the .hmm file itself"}
    if env and os.path.isfile(env):
        n = 148 if "150" in os.path.basename(env) else 35
        return {"path": env, "n_models_hint": n, "tier": "env-override", "reason": f"SM_HMM_DB={env}"}
    # 2./3. Operator-provisioned directories (the external_data.py contract for the `hmm` dataset).
    env_dir = os.environ.get("MAMEY_HMM_DIR")
    if env_dir:
        hit = _hmm_in_dir(env_dir)
        if hit:
            return {"path": hit[0], "n_models_hint": hit[1], "tier": "env-dir",
                    "reason": f"MAMEY_HMM_DIR={env_dir}"}
    data_root = os.environ.get("MAMEY_DATA_ROOT")
    if data_root:
        hit = _hmm_in_dir(Path(data_root) / "hmm")
        if hit:
            return {"path": hit[0], "n_models_hint": hit[1], "tier": "env-dir",
                    "reason": f"MAMEY_DATA_ROOT={data_root} (hmm/ subdir)"}
    # 4.-6. In-tree tiers (predictable, self-contained-bundle-first).
    p = here / "Wheelhouse" / "hmm" / "scanner_pfam_150.hmm"
    if p.is_file():
        return {"path": str(p.resolve()), "n_models_hint": 148, "tier": "wheelhouse-148",
                "reason": "using bundle-local 148-family HMM database"}
    # v9.7.187: the addon was renamed gemini_stack* -> sapote_addons*. Discover the HMM data by
    # globbing for any addon dir carrying hmm/scanner_pfam_150.hmm, so the fixed name doesn't matter
    # (mirrors the npatlas_resolver discovery). Old gemini_stack names still resolve for back-compat.
    _roots = (here.parent, here, here.parent.parent)
    for root in _roots:
        for sub in ("sapote_addons/hmm", "sm_addons/sapote_addons/hmm",
                    "gemini_stack/hmm", "sm_addons/gemini_stack/hmm"):
            p = root / sub / "scanner_pfam_150.hmm"
            if p.is_file():
                return {"path": str(p.resolve()), "n_models_hint": 148, "tier": "addon-148",
                        "reason": "using addon-148 HMM database"}
    for root in _roots:
        try:
            for cand in list(root.glob("*addons*/hmm/scanner_pfam_150.hmm")) + \
                        list(root.glob("*stack*/hmm/scanner_pfam_150.hmm")) + \
                        list(root.glob("*/hmm/scanner_pfam_150.hmm")):
                if cand.is_file():
                    return {"path": str(cand.resolve()), "n_models_hint": 148, "tier": "addon-148",
                            "reason": "using addon-148 HMM database"}
        except Exception:
            continue
    p = here / "Wheelhouse" / "hmm" / "scanner_pfam.hmm"
    if p.is_file():
        return {"path": str(p.resolve()), "n_models_hint": 35, "tier": "wheelhouse-35",
                "reason": "using wheelhouse-35 core HMM database"}
    return {"path": None, "n_models_hint": 0, "tier": "none",
            "reason": "no Pfam HMM database found (set SM_HMM_DB or MAMEY_HMM_DIR, attach the addon, "
                      "or check Wheelhouse/hmm/)"}


def wheelhouse_command(args) -> int:
    bundle_root = Path(__file__).resolve().parent.parent  # mamey/ -> bundle root
    wh = _wh_root(bundle_root)
    if not wh.exists():
        _log.warning(f"[wheelhouse] not found at {wh} — the Wheelhouse data store is missing from this bundle")
        return 1

    action = getattr(args, "wh_action", None)
    if action == "list":
        return _cmd_list(wh)
    if action == "clean":
        return _cmd_clean(wh, apply=getattr(args, "apply", False))
    if action == "add-strain":
        return _cmd_add_strain(wh, getattr(args, "strain_json", None))
    _log.warning("[wheelhouse] specify an action: list | clean | add-strain")
    return 1


def _cmd_list(wh: Path) -> int:
    strains = wh / "strains" / "strain_registry.json"
    scanners = sorted((wh / "scanners").glob("scanner_registry_v*.json"))
    vals = list((wh / "validations").glob("*.json"))
    if strains.exists():
        s = _load_json(strains)
        srec = s.get("strains", s)
        _log.info(f"[wheelhouse] strains: {len(srec)}")
    for sc in scanners:
        try:
            r = _load_json(sc)
            _log.info(f"[wheelhouse] {sc.name}: {r.get('n_scanners', '?')} scanners "
                  f"(registry {r.get('registry_version', '?')})")
        except Exception:
            _log.info(f"[wheelhouse] {sc.name}: (unreadable)")
    _log.info(f"[wheelhouse] validations: {len(vals)} ({', '.join(v.stem for v in vals)})")
    engine = wh / "engine" / "pyhmmer_scanner_engine.py"
    _log.info(f"[wheelhouse] scanner engine: {'present' if engine.exists() else 'MISSING'} "
          "(needs pyhmmer + pyfamsa from the gemini-stack addon to run)")
    hmm = wh / "hmm" / "scanner_pfam.hmm"
    if hmm.exists():
        sz = hmm.stat().st_size // 1024
        _log.info(f"[wheelhouse] Pfam HMM database (bundle): present ({sz} KB, 35 curated models with gathering cutoffs)")
    resolved = resolve_hmm_database(wh.parent)
    _log.info(f"[wheelhouse] active HMM tier: {resolved['tier']} "
          f"(~{resolved['n_models_hint']} models) — {resolved['reason']}")
    return 0


def _cmd_clean(wh: Path, apply: bool = False) -> int:
    """Prune superseded scanner-registry versions: keep the highest vN, flag older ones.
    Dry-run unless --apply. 'Clean the Wheelhouse' = drop stale/superseded records."""
    scanners = sorted((wh / "scanners").glob("scanner_registry_v*.json"))
    if len(scanners) <= 1:
        _log.info("[wheelhouse] nothing to prune (0-1 scanner registries)")
        return 0

    def _ver(p: Path) -> tuple:
        import re
        m = re.search(r"v(\d+)\.(\d+)", p.name)
        return (int(m.group(1)), int(m.group(2))) if m else (0, 0)

    latest = max(scanners, key=_ver)
    superseded = [p for p in scanners if p != latest]
    _log.info(f"[wheelhouse] latest scanner registry: {latest.name} (kept)")
    for p in superseded:
        _log.info(f"[wheelhouse] superseded: {p.name}" + ("  → removing" if apply else "  (dry-run; --apply to remove)"))
        if apply:
            p.unlink()
    if not apply and superseded:
        _log.info("[wheelhouse] dry-run only — re-run with --apply to prune")
    return 0


def _cmd_add_strain(wh: Path, strain_json: str | None) -> int:
    if not strain_json or not os.path.exists(strain_json):
        _log.warning(f"[wheelhouse] provide a valid strain JSON file (got: {strain_json})")
        return 1
    reg_path = wh / "strains" / "strain_registry.json"
    reg = _load_json(reg_path) if reg_path.exists() else {"strains": {}}
    new = _load_json(Path(strain_json))
    container = reg.get("strains", reg)
    # new record may be a single strain dict keyed by id, or {id: {...}}
    added = []
    if isinstance(new, dict) and "id" in new:
        container[new["id"]] = new
        added.append(new["id"])
    elif isinstance(new, dict):
        for k, v in new.items():
            container[k] = v
            added.append(k)
    if "strains" in reg:
        reg["strains"] = container
    else:
        reg = container
    with open(reg_path, "w") as fh:
        json.dump(reg, fh, indent=2)
    _log.info(f"[wheelhouse] added/updated strain(s): {', '.join(added)} → {reg_path}")
    return 0
