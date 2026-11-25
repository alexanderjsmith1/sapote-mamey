"""literature_lookup.py — retrieve full PubMed abstracts (and search them) from the in-bundle corpus.

The reader accepts a locally provisioned JSONL corpus, with one record per PMID.
Some records include abstract text. The per-genus/`_families/*.md` KB files are a curated INDEX (PMID-cited bullets)
into this corpus. This module is the reader side: pull a full abstract by PMID for a Mode B card or
the ecological synthesis, or keyword-search the corpus.

Stdlib only; no SQLite dependency (linear scan over a few thousand records is instant). If the corpus
is absent (e.g. purged for a public release) every function degrades cleanly to empty results.

CLAIM CEILING: abstracts are class-level literature CONTEXT — similarity not identity, capacity not
production, bioactivity extract/strain-level, no structure/novelty claim; judgment deferred. This
module only STORES and RETRIEVES literature; it makes no claim.
"""
from __future__ import annotations

try:  # pragma: no cover - import shape depends on package vs direct-script use
    from .console import emit
except ImportError:  # direct execution: no parent package to resolve against.
    # v9.7.407: a bare-script run (documented for workbook_schema_check.py) has neither a
    # parent package NOR the bundle root on sys.path, so put the root there first.
    import os, sys
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from mamey.console import emit
import json
import re
import sys
from functools import lru_cache
from pathlib import Path

_CORPUS_REL = "data/literature/_corpus/literature_corpus.jsonl"


def corpus_path() -> Path:
    """Resolve the literature corpus JSONL.

    v9.7.371 fix: was hardcoded to the legacy in-tree path only, bypassing external_data.py's
    registered "literature" dataset (env_var MAMEY_LITERATURE_CORPUS -> $MAMEY_DATA_ROOT/literature
    -> legacy in-tree path, in that order). external_data.py's own docstring warns that a caller
    which cannot find its dataset "must then render NOT MEASURED, never an empty result that reads
    like a measured zero" -- but this module silently returned an empty corpus regardless of
    whether an operator had correctly re-provisioned it via MAMEY_LITERATURE_CORPUS/MAMEY_DATA_ROOT
    (e.g. after purging the in-tree copy for a public release, since PubMed abstracts are not
    redistributable per external_data.py's own licence note). Falls back to the legacy in-tree path
    if external_data resolution fails for any reason, preserving prior behavior exactly when no
    dataset is provisioned at all.
    """
    try:
        from .external_data import resolve
    except ImportError:
        resolve = None
    if resolve is not None:
        try:
            p = resolve("literature")
            if p is not None:
                return p / "literature_corpus.jsonl"
        except Exception as exc:
            sys.stderr.write(
                f"literature_lookup: external corpus resolution failed; using the legacy "
                f"in-tree path ({type(exc).__name__}: {exc})\n"
            )
    return Path(__file__).resolve().parent / _CORPUS_REL


class _Corpus(dict[str, dict]):
    """PMID records and the read status for the same cached corpus."""

    def __init__(self, path: Path):
        super().__init__()
        self.path = path
        self.state = "MISSING"
        self.skipped_rows = 0


@lru_cache(maxsize=1)
def load_corpus(path: str | None = None) -> _Corpus:
    """Return cached PMID records and count unusable JSONL rows."""
    p = Path(path) if path else corpus_path()
    corpus = _Corpus(p)
    try:
        with p.open("rb") as stream:
            for line in stream:
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                except (json.JSONDecodeError, UnicodeDecodeError):
                    corpus.skipped_rows += 1
                    continue
                if not isinstance(record, dict):
                    corpus.skipped_rows += 1
                    continue
                pmid = record.get("pmid")
                queries = record.get("queries", [])
                if (type(pmid) not in (str, int) or not str(pmid).strip()
                        or not all(isinstance(record.get(field, ""), str) for field in ("title", "abstract"))
                        or not isinstance(queries, list) or not all(isinstance(term, str) for term in queries)):
                    corpus.skipped_rows += 1
                    continue
                corpus[str(pmid)] = record
    except FileNotFoundError:
        return corpus
    except OSError:
        corpus.clear()
        corpus.state = "UNREADABLE"
        return corpus
    if corpus.skipped_rows:
        corpus.state = "PARTIAL" if corpus else "NO_USABLE_ROWS"
    else:
        corpus.state = "READY" if corpus else "EMPTY"
    return corpus


def lookup(pmid: str | int, path: str | None = None) -> dict | None:
    """Full record for a PMID (title, year, doi, abstract, queries, source_files) or None."""
    return load_corpus(path).get(str(pmid))


def abstract_for(pmid: str | int, path: str | None = None) -> str:
    """The full abstract text for a PMID, or '' if unknown / no abstract in the export."""
    r = lookup(pmid, path)
    return r.get("abstract", "") if r else ""


def _terms(query: str) -> tuple[list[str], bool]:
    """Parse a simple query: 'a AND b' (all), 'a OR b' (any), or bare terms (all). Returns (terms, all_)."""
    q = query.strip()
    if re.search(r"\bOR\b", q, re.I):
        return ([t.lower() for t in re.split(r"\bOR\b", q, flags=re.I) if t.strip()], False)
    parts = re.split(r"\bAND\b", q, flags=re.I) if re.search(r"\bAND\b", q, re.I) else q.split()
    return ([t.strip().lower() for t in parts if t.strip()], True)


def search(query: str, limit: int = 20, path: str | None = None) -> list[dict]:
    """Keyword search over title+abstract+queries. 'AND'/'OR' supported (default AND). Ranked by
    match count then recency. Returns lightweight hits: {pmid, year, title, snippet}."""
    terms, all_ = _terms(query)
    if not terms:
        return []
    hits = []
    for r in load_corpus(path).values():
        blob = (r.get("title", "") + " " + r.get("abstract", "") + " " + " ".join(r.get("queries", []))).lower()
        present = [t for t in terms if t in blob]
        ok = (len(present) == len(terms)) if all_ else bool(present)
        if not ok:
            continue
        year = str(r.get("year", ""))
        yr = int(year) if re.fullmatch(r"[0-9]{4}", year) else 0
        hits.append((len(present), yr, r))
    hits.sort(key=lambda x: (-x[0], -x[1]))
    out = []
    for _, _, r in hits[:limit]:
        ab = r.get("abstract", "")
        out.append({"pmid": r["pmid"], "year": r.get("year", ""), "title": r.get("title", ""),
                    "snippet": (ab[:240] + " …") if len(ab) > 240 else ab})
    return out


def stats(path: str | None = None) -> dict:
    c = load_corpus(path)
    return {"records": len(c), "with_abstract": sum(1 for r in c.values() if r.get("abstract")),
            "corpus_present": bool(c), "path": str(c.path),
            "corpus_state": c.state, "skipped_rows": c.skipped_rows}


def literature_command(args) -> int:
    sub = getattr(args, "lit_cmd", None)
    s = stats()
    if sub in ("lookup", "search") and not s["corpus_present"]:
        sys.stdout.write(f"NOT_MEASURED: literature corpus {s['corpus_state']} -> {s['path']}\n")
        return 1 if sub == "lookup" else 0
    if sub in ("lookup", "search") and s["corpus_state"] == "PARTIAL":
        sys.stdout.write(f"PARTIAL: skipped {s['skipped_rows']} unusable literature row(s)\n")
    if sub == "lookup":
        r = lookup(args.pmid)
        if not r:
            emit(f"PMID {args.pmid}: not in corpus"); return 1
        emit(f"PMID {r['pmid']} · {r.get('year','')} · {r.get('doi','')}", r.get("title", ""), "", r.get("abstract", "") or "(no abstract in this export entry)", sep="\n")
        return 0
    if sub == "search":
        rows = search(args.query, limit=getattr(args, "limit", 20))
        emit(f"{len(rows)} hit(s) for {args.query!r}:")
        for h in rows:
            emit(f"  {h['year']}  PMID {h['pmid']}  {h['title'][:80]}")
        return 0
    emit(f"literature corpus: {s['records']} records, {s['with_abstract']} with abstract "
         f"(present={s['corpus_present']}, {s['corpus_state']}, skipped={s['skipped_rows']}) -> {s['path']}")
    return 0
