#!/usr/bin/env python3
"""Count BLASTp search states per protein from the lanes' per-protein ledgers.

Each lane written by tools/blastp_crawl/nr_rid_runner.py keeps <lane>/_protein_ledger.csv: one row per protein
each time its search changes state (sent, fetched_hits, fetched_no_hits, failed), keyed by the SHA-256 of the
protein's residues. This tool takes the latest row per protein across the chosen lanes and reports:
  with_hits    the latest search returned hits
  no_hits      the latest search returned no hit
  waiting      sent, no result yet
  failed       parked, expired, unbound or held unreadable (see the note column)
  never_sent   (only with --proteins) the protein appears in no ledger
Only lanes that ran with a per-protein ledger are counted; older searches have none.

Usage:
  blastp_protein_ledger.py --root "Blastp RESULTS" [--lanes '_SIDAS_*'] [--proteins genes.faa] [--out states.tsv]
"""
from __future__ import annotations

import argparse
import csv
import fnmatch
import hashlib
import re
import sys
from collections import Counter
from pathlib import Path

sys.dont_write_bytecode = True
_BUNDLE = Path(__file__).resolve().parents[1]
if str(_BUNDLE) not in sys.path:
    sys.path.insert(0, str(_BUNDLE))
from mamey.csv_safety import SafeDictWriter  # noqa: E402

STATE_OF = {"sent": "waiting", "fetched_hits": "with_hits", "fetched_no_hits": "no_hits", "failed": "failed"}
ORDER = ("with_hits", "no_hits", "waiting", "failed", "never_sent")


def protein_sha(seq: str) -> str:
    return hashlib.sha256(re.sub(r"[^A-Za-z]", "", seq).upper().encode()).hexdigest()


def read_fasta(path: Path) -> list[tuple[str, str]]:
    recs, head, seq = [], None, []
    for line in path.read_text(errors="replace").splitlines():
        if line.startswith(">"):
            if head is not None:
                recs.append((head, "".join(seq)))
            head, seq = line[1:].strip(), []
        elif head is not None:
            seq.append(line.strip())
    if head is not None:
        recs.append((head, "".join(seq)))
    return recs


def latest_states(root: Path, lanes: str = "*") -> dict[str, dict]:
    """protein_sha256 -> latest ledger row (by time, then file order) across lanes matching `lanes`."""
    latest: dict[str, dict] = {}
    for led in sorted(root.glob("*/_protein_ledger.csv")):
        lane = led.parent.name
        if not fnmatch.fnmatch(lane, lanes):
            continue
        with open(led, newline="") as fh:
            for row in csv.DictReader(fh):
                if row.get("state") not in STATE_OF:
                    raise ValueError(f"{led}: unknown state {row.get('state')!r}")
                row["lane"] = lane
                old = latest.get(row["protein_sha256"])
                if old is None or row["time"] >= old["time"]:
                    latest[row["protein_sha256"]] = row
    return latest


def classify(latest: dict[str, dict], proteins: list[tuple[str, str]] | None) -> list[dict]:
    if proteins is None:
        return [dict(protein_sha256=k, title=v["query_title"], state=STATE_OF[v["state"]], lane=v["lane"],
                     rid=v["rid"], time=v["time"], note=v["note"]) for k, v in sorted(latest.items())]
    out = []
    for head, seq in proteins:
        k = protein_sha(seq); v = latest.get(k)
        out.append(dict(protein_sha256=k, title=head, state=STATE_OF[v["state"]] if v else "never_sent",
                        lane=v["lane"] if v else "", rid=v["rid"] if v else "", time=v["time"] if v else "",
                        note=v["note"] if v else ""))
    return out


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="blastp_protein_ledger.py", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--root", type=Path, required=True, help="the folder that holds the lane folders (Blastp RESULTS)")
    p.add_argument("--lanes", default="*", help="fnmatch on lane folder names (default: all)")
    p.add_argument("--proteins", type=Path, help="FASTA of proteins to classify, including never sent")
    p.add_argument("--out", type=Path, help="per-protein TSV to write (must not exist)")
    a = p.parse_args(argv)
    if not a.root.is_dir():
        p.error(f"--root is not a folder: {a.root}")
    if a.proteins is not None and not a.proteins.is_file():
        p.error(f"--proteins not found: {a.proteins}")
    if a.out is not None and a.out.exists():
        p.error(f"--out exists, not overwritten: {a.out}")
    try:
        rows = classify(latest_states(a.root, a.lanes), read_fasta(a.proteins) if a.proteins else None)
    except ValueError as exc:
        p.error(str(exc))
    if a.out is not None:
        with open(a.out, "w", newline="") as fh:
            w = SafeDictWriter(fh, fieldnames=["protein_sha256", "title", "state", "lane", "rid", "time", "note"],
                               delimiter="\t")
            w.writeheader(); w.writerows(rows)
    n = Counter(r["state"] for r in rows)
    sys.stdout.write("\t".join(f"{s}={n.get(s, 0)}" for s in ORDER) + f"\ttotal={len(rows)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
