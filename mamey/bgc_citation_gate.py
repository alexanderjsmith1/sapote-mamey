"""Supplemental locating-token check for ordered locus citations.

Each alias in a multi-locus line needs its own preceding locating span. A single
citation retains compatibility with trailing locating fields. This narrow check
does not verify full strain / node-or-contig / region / alias identity, resolve
source mappings, or establish scientific acceptance.

Why this guard exists: per-strain display aliases are not stable cross-source join keys.
A citation that omits its locating fields can conflate distinct loci or borrow a
neighbouring citation's location. Every individual locus must display the complete
strain / full node-or-contig / region / BGC alias identity. This supplemental token
check helps detect omissions; a passing line does not verify the identity mapping.
"""
import re

# strain identifiers that key a per-strain BGC label
_STRAIN_RE = re.compile(r"\b(?:AS|AJS|SID|PENDING)-?\d+\b", re.I)
# a specific BGC label (BGC012) — NOT the bare word "BGCs". Case-insensitive: `bgc016`/`Bgc016`
# are the same citation as `BGC016` and must not silently bypass the gate.
_BGC_RE = re.compile(r"\bBGC(?!0\d{5,})\d+\b", re.I)
# any token that ties the label back to the assembly.
# v9.7.401: the last alternative was a bare `\bcontig\b` -- matched the generic NOUN
# "contig" with no accompanying number, so a decoy sentence that merely mentions the word
# ("BGC016 is on a contig, exact node still needs to be checked") satisfied this check and the
# line was never reported. That is the exact WAC-01375 defect class this gate exists to catch --
# a strain+BGC citation with no actual locating value -- wearing a disguise. Reproduced live
# against the real pristine function: the decoy sentence above returned zero findings. Checked
# the full shipped corpus (every tracked .md file) for lines that currently rely on the BARE
# contig-word alternative to stay unflagged: zero found, so tightening this introduces no known
# regression against real content. Requires "contig" to be paired with a number (contig12,
# contig_12, contig-12, contig 12) to count as an actual locating token, matching how ctg\d+_\d+
# and region\d{1,3} already require a number, not just the bare noun.
_NODE_RE = re.compile(r"NODE_\d+|\bctg\d+_\d+\b|\bregion\d{1,3}\b|\bcontig[\s_-]?\d+\b", re.I)


def find_nodeless_bgc_citations(text: str) -> list[tuple[int, str]]:
    """Return [(line_no, line)] for every line that cites a strain+BGC with no node/region/contig."""
    out: list[tuple[int, str]] = []
    for i, line in enumerate((text or "").splitlines(), 1):
        if not _STRAIN_RE.search(line):
            continue
        bgcs = list(_BGC_RE.finditer(line))
        if len(bgcs) == 1:
            missing = not _NODE_RE.search(line)
        else:
            # Ordered citations place locating fields before each alias. Separate
            # spans prevent a neighbour's node or region from satisfying this check.
            missing = any(not _NODE_RE.search(line[bgcs[n-1].end() if n else 0:m.start()])
                          for n, m in enumerate(bgcs))
        if missing:
            out.append((i, line.strip()))
    return out


def gate_text(text: str) -> list[str]:
    """Claim-safety-style findings list (empty = clean)."""
    return [
        f"node-less BGC citation (line {ln}): {txt[:120]!r} — cite by node·region "
        f"(NODE_n_length_L_cov_C / regionNNN), never by bare BGC number"
        for ln, txt in find_nodeless_bgc_citations(text)
    ]


def check_bound_mentions(text: str, identities: list[str], *, passage_strain: str | None = None) -> list[dict]:
    """Check exact source-index identities at each alias occurrence.

    The caller supplies complete, source-bound identities; this function does not resolve
    aliases or infer a full contig. By default each mention must be complete. An explicitly
    declared one-strain passage may use an unambiguous alias after its complete first mention.
    The declaration applies to this text only, not later files or passages.
    """
    by_alias, identity_keys = {}, {}
    for identity in identities:
        parts = identity.split(' / ') if isinstance(identity, str) else []
        if (len(parts) != 4 or any(not p.strip() or p.strip() != p or p.lower() in {'unknown', 'none', 'na', 'n/a', '-'} for p in parts)
                or not re.fullmatch(r'region\d+', parts[2]) or not _BGC_RE.fullmatch(parts[3])):
            raise ValueError('IDENTITY_INDEX_HOLD: expected strain / full contig / region / BGC alias')
        # Validate the supplied display through the shared owner; never repair it.
        from .exact_identity import ExactLocusIdentityError, exact_locus_display
        try:
            checked_identity = exact_locus_display(*parts)
        except ExactLocusIdentityError as exc:
            raise ValueError(f'IDENTITY_INDEX_HOLD: {exc}') from exc
        if checked_identity != identity:
            raise ValueError('IDENTITY_INDEX_HOLD: supplied identity requires normalization')
        by_alias.setdefault(parts[3].upper(), set()).add(identity)
        identity_keys[identity] = tuple(parts[:3] + [parts[3].upper()])
    if not by_alias:
        raise ValueError('IDENTITY_INDEX_HOLD: empty identity index')
    if passage_strain is not None and any(identity.split(' / ')[0] != passage_strain
                                         for values in by_alias.values() for identity in values):
        raise ValueError('PASSAGE_HOLD: one-strain passage conflicts with supplied identity index')
    # Index complete spans by their alias's end offset. A nearby full identity cannot
    # satisfy a different citation, or a short citation that appears before it.
    full_at_end = {}
    for values in by_alias.values():
        for identity in sorted(values):
            parts = identity.split(' / ')
            pattern = (r'(?<![\w.-])' + r'\s*/\s*'.join(re.escape(p) for p in parts[:3])
                       + r'\s*/\s*(?i:' + re.escape(parts[3]) + r')\b')
            for match in re.finditer(pattern, text):
                full_at_end[match.end()] = identity_keys[identity]
    mentions = [(m.start(), m.end(), m.group()) for m in _BGC_RE.finditer(text)]
    # Underscore emphasis has word characters at its edges. Recognize a leading
    # delimiter only at a token boundary, preserving embedded filename tokens.
    marked_alias = r'(?<!\w)_+(BGC(?!0\d{5,})\d+)(?=_*(?:\W|$))'
    mentions.extend((m.start(1), m.end(1), m.group(1)) for m in re.finditer(marked_alias, text, re.I))
    seen, findings = set(), []
    for start, end, alias_text in sorted(set(mentions)):
        alias = alias_text.upper()
        candidates = by_alias.get(alias, set())
        candidate_keys = {identity_keys[identity] for identity in candidates}
        full = full_at_end.get(end)
        if full:
            seen.add(full)
            continue
        explicit_location = bool(re.search(r"""/\s*(?:[\(\[\{'"*_`]\s*)*$""", text[:start]))
        if not explicit_location and passage_strain is not None and len(candidate_keys) == 1 and next(iter(candidate_keys)) in seen:
            continue
        reason = ('UNKNOWN_ALIAS' if not candidates else 'FULL_IDENTITY_MISMATCH' if explicit_location else 'AMBIGUOUS_ALIAS' if len(candidate_keys) > 1
                  else 'FULL_IDENTITY_REQUIRED')
        findings.append({'line': text.count('\n', 0, start) + 1, 'offset': start,
                         'alias': alias_text, 'reason': reason, 'expected': sorted(candidates)})
    return findings
