"""Resolve a package's triage-board file before a consumer reads it."""
from pathlib import Path


class AmbiguousTriageBoards(ValueError):
    """More than one eligible triage-board file is present."""


def select_triage_board(package: Path, *, allow_legacy: bool = False) -> Path | None:
    """Select one canonical board, with an optional fallback for older reports."""
    candidates = sorted(package.glob("*_4_triage_board.csv"))
    if not candidates and allow_legacy:
        candidates = sorted(package.glob("*triage_board.csv"))
    if len(candidates) > 1:
        names = ", ".join(path.name for path in candidates)
        raise AmbiguousTriageBoards(f"AMBIGUOUS_TRIAGE_BOARDS: {names} — keep exactly one board in the package")
    return candidates[0] if candidates else None
