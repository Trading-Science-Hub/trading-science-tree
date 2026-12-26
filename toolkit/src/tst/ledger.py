"""`tst ledger verify`: the research ledger holds together (CLAUDE.md rule 2).

data-platform's `Provenance chain` check proves the record of what its agents did. This
desk's record is the research ledger: every trial, passed or failed, is a line carrying
the SHA-256 of the line before it, and the Deflated Sharpe counts its trials. Unlike
data-platform's chain, it is committed, so CI has real evidence to verify. Four questions
are asked of every `research/<mode>/` directory:

1. Does the chain hold? Sequence, previous hash and content hash on every line.
2. Does an independent reading agree? The same rule, written again here from the
   record format alone, beside the desk's own `Ledger.verify`. If the two disagree,
   neither vouches for the ledger.
3. With a base, is it append-only? Every line at the merge base is still there, in
   order and unchanged, and no ledger was deleted.
4. With a base, is the hold-out sealed? `holdout.yaml` is byte for byte what it was.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from tst import paths

GENESIS = "0" * 64
LEDGERS = "groups/*/projects/*/research/*/ledger.jsonl"
HOLDOUTS = "groups/*/projects/*/research/*/holdout.yaml"


def independent(text: str) -> list[str]:
    """Every break in a ledger's chain, read from the record format alone."""
    problems, prev = [], GENESIS
    lines = [ln for ln in text.splitlines() if ln.strip()]
    for i, line in enumerate(lines, start=1):
        try:
            rec = json.loads(line)
        except ValueError:
            problems.append(f"line {i}: not a JSON record")
            prev = ""
            continue
        body = {k: v for k, v in rec.items() if k != "hash"}
        canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)
        if rec.get("seq") != i:
            problems.append(f"line {i}: seq {rec.get('seq')} out of order")
        if rec.get("prev") != prev:
            problems.append(f"line {i}: prev hash does not match line {i - 1}")
        if hashlib.sha256(canonical.encode()).hexdigest() != rec.get("hash"):
            problems.append(f"line {i}: content does not match its hash (edited?)")
        prev = rec.get("hash", "")
    return problems


def _desk(path: Path) -> list[str] | None:
    """The desk's own verifier, or None where the project package is not installed."""
    try:
        from trading_india.loop.ledger import Ledger  # noqa: PLC0415
    except Exception:  # noqa: BLE001
        return None
    return Ledger(path=path).verify()


def _at(ref: str, pattern: str) -> list[str]:
    return [p for p in paths.git("ls-tree", "-r", "--name-only", ref).splitlines() if paths.matches(p, pattern)]


def verify(base: str | None = None) -> list[str]:
    """Every problem with every committed ledger and hold-out; empty means intact."""
    root, out = paths.root(), []
    for led in sorted(root.glob(LEDGERS)):
        rel = paths.rel(led)
        mine = independent(led.read_text(encoding="utf-8"))
        out += [f"{rel}: {m}" for m in mine]
        desk = _desk(led)
        if desk is not None and desk != mine:
            out.append(f"{rel}: the desk's verifier and the independent one disagree "
                       f"({len(desk)} against {len(mine)} problems)")
    if not base:
        return out
    since = paths.git("merge-base", base, "HEAD").strip()
    for rel in _at(since, LEDGERS):
        now = root / rel
        if not now.exists():
            out.append(f"{rel}: deleted since {since[:12]}; the ledger is append-only")
            continue
        before = (paths.show(since, rel) or "").splitlines()
        if now.read_text(encoding="utf-8").splitlines()[:len(before)] != before:
            out.append(f"{rel}: lines that exist at {since[:12]} were changed or removed; the ledger is append-only")
    for rel in _at(since, HOLDOUTS):
        now = root / rel
        if not now.exists() or now.read_text(encoding="utf-8") != paths.show(since, rel):
            out.append(f"{rel}: changed since {since[:12]}; the hold-out is sealed once")
    return out


def summary() -> list[str]:
    """One line per ledger: its records and head, for a step summary."""
    rows = []
    for led in sorted(paths.root().glob(LEDGERS)):
        lines = [ln for ln in led.read_text(encoding="utf-8").splitlines() if ln.strip()]
        head = json.loads(lines[-1]).get("hash", "")[:12] if lines else GENESIS[:12]
        rows.append(f"{paths.rel(led)}: {len(lines)} records, head {head}")
    return rows


def main(base: str | None = None) -> int:
    for row in summary():
        print(row)
    problems = verify(base)
    for p in problems:
        print(f"  ✗ {p}")
    if problems:
        print(f"{len(problems)} problem(s): rule 2 is broken")
        return 1
    print("ledger intact" + (f", append-only since {base}, hold-out sealed" if base else ""))
    return 0
