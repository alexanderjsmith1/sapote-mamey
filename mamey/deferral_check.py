"""Deferral check shared by tools/deferral_lint.py and the verify-guide / verify-modeb commands.

Lists sentences that say an analysis was not done ("was not searched", "remains to be verified", "pending" ...).
A sentence passes only when its paragraph carries `[deferral:SERVICE_WAIT]`, `[deferral:NEEDS_APPROVAL]` or
`[deferral:LAB_LIMIT]`. RUN_NOW, STALE, ONE_LINE, CHECK_DISK and LOOKUP mean the work can be done now and never pass.
"""
from __future__ import annotations
import re

ALLOWED = {"SERVICE_WAIT", "NEEDS_APPROVAL", "LAB_LIMIT"}
DO_NOW = {"RUN_NOW", "STALE", "ONE_LINE", "CHECK_DISK", "LOOKUP"}
PATTERN = re.compile(
    r"\b(reports? no|(?:was|were) not (?:run|performed|done|searched|tested|computed|attempted|assessed|examined|"
    r"measured|sequenced|included|verified|checked)|not yet (?:run|searched|tested|done|computed)|remains? to be "
    r"(?:verified|tested|checked|done|run|determined)|remain(?:s|ed)? untested|could not be (?:recomputed|checked|"
    r"tested|assessed|determined|verified)|not attempted|pending|left for later)\b", re.I)
TAG = re.compile(r"\[deferral:([A-Z_]+)\]")


def paragraphs(text: str):
    text = re.sub(r"<[^>]+>", " ", text)
    return [p for p in re.split(r"\n\s*\n", text) if p.strip()]


def lint_text(text: str, source: str = "") -> list[dict]:
    findings = []
    for pi, para in enumerate(paragraphs(text), 1):
        tags = set(TAG.findall(para))
        for sentence in re.split(r"(?<=[.!?])\s+", para.strip()):
            if not PATTERN.search(sentence):
                continue
            ok = bool(tags & ALLOWED) and not (tags & DO_NOW)
            reason = ("tagged " + ",".join(sorted(tags))) if tags else "no [deferral:CLASS] tag"
            if tags & DO_NOW:
                reason = "class " + ",".join(sorted(tags & DO_NOW)) + " must be done, not deferred"
            findings.append({"source": source, "paragraph": pi, "sentence": " ".join(sentence.split())[:400],
                             "ok": ok, "reason": reason})
    return findings




def deferral_warnings(text: str) -> list[str]:
    """One message per failing sentence, for the verifiers' advisory WARN list."""
    return [f"UNFORCED_DEFERRAL para {f['paragraph']}: {f['reason']}: {f['sentence']}"
            for f in lint_text(text) if not f["ok"]]
