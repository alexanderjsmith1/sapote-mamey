"""Refuse governance prose in a figure caption.

A figure caption is publication text: what was done, and what the reader is looking at. Agent
governance language ("judgment deferred", "class-level", "no compound, structure or potency claim is
implied") is written for the operator, not the reader. Baked into a rendered figure it reads as
hedging, and it has to be deleted by hand before submission.

Claim-safety is preserved where it actually operates: the analysis documents, the reply to the
operator, and the fact that the figure reports calls and deposited metadata rather than conclusions.

Usage:
    python tools/caption_guard.py <caption.md> [...]
    from caption_guard import check_caption, CaptionGovernanceError
    check_caption(text)                      # raises on a violation
    check_caption(text, raises=False)        # returns the list of findings
"""
from __future__ import annotations

import argparse
from html import unescape
import re
import sys
from pathlib import Path

__all__ = ["BLOCKED", "CaptionGovernanceError", "CaptionUnreadableError", "check_caption", "scan_paths"]


class CaptionGovernanceError(ValueError):
    """Raised when a caption carries operator-governance prose."""


class CaptionUnreadableError(OSError):
    """Raised when a caption file cannot be read, so it could not be checked."""


# Phrase -> why it does not belong in a caption. One list for every figure surface: the figure
# save path (mamey/figure_save.py) refuses the same phrases, so a figure cannot pass one check
# and fail the other. Edit the list in mamey/figure_policy.py, not here.
# "class-level" follows the same shared rule: refused as a hedge, allowed before a noun.
_BUNDLE_ROOT = str(Path(__file__).resolve().parents[1])
if _BUNDLE_ROOT not in sys.path:
    sys.path.insert(0, _BUNDLE_ROOT)
from mamey.figure_policy import (  # noqa: E402
    CLASS_LEVEL_REASON, FIGURE_BANNED_PHRASES, class_level_hedge,
)

BLOCKED: dict[str, str] = dict(FIGURE_BANNED_PHRASES)

_WS = re.compile(r"\s+")


def _normalise(text: str) -> str:
    return _WS.sub(" ", unescape(text or "")).lower()


def check_caption(text: str, *, raises: bool = True) -> list[tuple[str, str]]:
    """Return [(phrase, reason)] found in `text`. Raise when `raises` and any are found."""
    flat = _normalise(text)
    found = [(p, why) for p, why in BLOCKED.items() if p in flat]
    if class_level_hedge(flat):
        found.append(("class-level", CLASS_LEVEL_REASON))
    # A phrase implied by a longer one is reported once, by the longest match.
    found = [(p, w) for p, w in found if not any(p != q and p in q for q, _ in found)]
    if found and raises:
        detail = "; ".join(f"{p!r} ({w})" for p, w in found)
        raise CaptionGovernanceError(f"CAPTION_GOVERNANCE_PROSE: {detail}")
    return found


def flatten_md(md: str) -> list[str]:
    """Markdown to plain band lines: keeps the words, drops heading marks, bold, italic, code and links."""
    out: list[str] = []
    for line in md.splitlines():
        s = line.strip()
        if not s:
            if out and out[-1] != "":
                out.append("")
            continue
        if s.startswith("#"):
            s = s.lstrip("#").strip()
        s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
        s = re.sub(r"(?<![*\w])\*(?=\S)(.+?)(?<=\S)\*(?![*\w])", r"\1", s)   # *italic* (species names); a leading "* item" is left for the list rule
        s = re.sub(r"`(.+?)`", r"\1", s)
        s = re.sub(r"\[(.+?)\]\((.+?)\)", r"\1", s)
        if s[:1] in "-*":
            s = s[1:].strip()
        out.append(s)
    return [s for s in out if s] or ["(caption)"]


def scan_paths(paths, *, strict: bool = True) -> dict[str, list[tuple[str, str]]]:
    """Map path -> findings for every caption file that violates the rule.

    A caption that cannot be read has NOT been checked, so it is never reported as clean.
    With `strict` (the default) an unreadable path raises; otherwise it is returned under the
    reserved key "__unreadable__" so the caller still sees it. A guard that silently skips its
    input fails open, which is the failure this checker exists to prevent.
    """
    out: dict[str, list[tuple[str, str]]] = {}
    unreadable: list[tuple[str, str]] = []
    for p in paths:
        try:
            with open(p, encoding="utf-8") as fh:
                text = fh.read()
        except (OSError, UnicodeError) as exc:
            if strict:
                raise CaptionUnreadableError(f"CAPTION_UNREADABLE: {p}: {exc}") from exc
            unreadable.append((str(p), f"unreadable, not checked: {exc}"))
            continue
        hits = check_caption(" ".join(flatten_md(text)), raises=False)
        if hits:
            out[str(p)] = hits
    if unreadable:
        out["__unreadable__"] = unreadable
    return out



def lint_caption_style(text: str, *, max_words: int = 250, panel_count_limit: int = 2) -> list[dict]:
    """Advisory editing hints, separate from the existing governance refusal.

    Hard wraps and long captions can be intentional. These hints neither edit text nor
    verify its numerical claims. Thresholds are explicit, configurable review defaults.
    """
    if max_words < 1 or panel_count_limit < 0:
        raise ValueError('style thresholds must be nonnegative, with max_words at least one')
    findings = []
    words = len(re.findall(r'\S+', ' '.join(flatten_md(text))))
    if words > max_words:
        findings.append({'code': 'CAPTION_LONG', 'words': words, 'limit': max_words})
    lines = text.splitlines()
    for index, line in enumerate(lines):
        stripped = line.strip()
        if re.match(r'^[-*]\s+\S', stripped):
            findings.append({'code': 'CAPTION_TYPED_LIST', 'line': index + 1})
        if index + 1 < len(lines):
            following = lines[index+1].strip()
            if (stripped and following and not re.match(r'^[#|>*-]', stripped)
                    and not re.match(r'^[#|>*-]|^\d+[.)]\s', following)
                    and not re.search(r'[.!?:;][\)\]"\u201d]*$', stripped)
                    and re.match(r'^[a-z]', following)):
                findings.append({'code': 'CAPTION_MID_SENTENCE_WRAP', 'line': index + 1})
    panels = list(re.finditer(r'(?:\([a-z]\)|\bpanel\s+[a-z]\b)[^.;\n]{0,120}?\bn\s*=\s*\d+', text, re.I))
    if len(panels) > panel_count_limit:
        findings.append({'code': 'CAPTION_REPEATED_PANEL_COUNTS', 'panel_counts': len(panels),
                         'limit': panel_count_limit})
    return findings


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("captions", type=Path, nargs="+")
    parser.add_argument('--lint-style', action='store_true', help='emit advisory style hints; does not change governance exit status')
    parser.add_argument('--style-max-words', type=int, default=250)
    parser.add_argument('--style-panel-count-limit', type=int, default=2)
    args = parser.parse_args(argv)
    if args.style_max_words < 1 or args.style_panel_count_limit < 0:
        parser.error('invalid style thresholds')
    findings = scan_paths((path.absolute() for path in args.captions), strict=False)
    if args.lint_style:
        for path in args.captions:
            try:
                text = path.read_text(encoding='utf-8')
            except (OSError, UnicodeError):
                continue  # scan_paths already reports these as unreadable, never clean
            for hint in lint_caption_style(text, max_words=args.style_max_words,
                                           panel_count_limit=args.style_panel_count_limit):
                sys.stderr.write(f'CAPTION_STYLE_ADVISORY: {path}: {hint}\n')
    for path, hits in findings.items():
        if path == "__unreadable__":
            for unreadable, message in hits:
                sys.stderr.write(f"CAPTION_UNREADABLE: {unreadable}: {message}\n")
            continue
        for phrase, reason in hits:
            sys.stderr.write(f"CAPTION_GOVERNANCE_PROSE: {path}: {phrase!r} ({reason})\n")
    if findings:
        return 2
    sys.stdout.write(f"checked {len(args.captions)} caption file(s)\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
