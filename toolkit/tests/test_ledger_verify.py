"""The attacks `tst ledger verify` must catch: edit a record, re-seal it, drop one, touch the hold-out.

A verifier whose tamper detection is broken reports a clean ledger for ever after, so
each attack is run against a real chain in a throwaway repository.
"""

import hashlib
import json
import subprocess

import pytest
from tst import ledger

R = "groups/g/projects/p/research/synthetic"


def _git(root, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                           "-c", "commit.gpgsign=false", *args],
                          cwd=root, check=True, capture_output=True, text=True).stdout.strip()


def _seal(records: list[dict]) -> str:
    """A chain written the way Ledger.append writes one."""
    prev, out = ledger.GENESIS, []
    for i, rec in enumerate(records, start=1):
        rec = {**rec, "seq": i, "prev": prev}
        body = json.dumps(rec, sort_keys=True, separators=(",", ":"), default=str)
        rec["hash"] = prev = hashlib.sha256(body.encode()).hexdigest()
        out.append(json.dumps(rec, sort_keys=True))
    return "\n".join(out) + "\n"


TRIALS = [{"kind": "trial", "strategy_id": s, "stage": "V1", "metrics": {"sharpe": x}}
          for s, x in (("a", 0.4), ("b", 0.9), ("c", -0.1))]


@pytest.fixture()
def desk(mini_repo):
    research = mini_repo / R
    research.mkdir(parents=True)
    (research / "ledger.jsonl").write_text(_seal(TRIALS))
    (research / "holdout.yaml").write_text("holdout_start: '2024-10-15'\n")
    _git(mini_repo, "add", "-A")
    _git(mini_repo, "commit", "-qm", "base")
    _git(mini_repo, "branch", "base")
    return research


def test_an_intact_ledger_with_a_new_record_passes(desk):
    (desk / "ledger.jsonl").write_text(_seal([*TRIALS, {"kind": "verdict", "strategy_id": "b"}]))
    assert ledger.verify("base") == []
    assert ledger.main("base") == 0


def test_an_edited_record_breaks_the_chain(desk):
    lines = (desk / "ledger.jsonl").read_text().splitlines()
    rec = json.loads(lines[1])
    rec["metrics"]["sharpe"] = 2.5
    lines[1] = json.dumps(rec, sort_keys=True)
    (desk / "ledger.jsonl").write_text("\n".join(lines) + "\n")
    assert any("line 2: content does not match its hash" in p for p in ledger.verify())


def test_a_resealed_history_is_caught_against_the_base(desk):
    flattered = [TRIALS[0], {**TRIALS[1], "metrics": {"sharpe": 2.5}}, TRIALS[2]]
    (desk / "ledger.jsonl").write_text(_seal(flattered))
    assert ledger.verify() == [], "a re-sealed chain is self-consistent"
    assert any("append-only" in p for p in ledger.verify("base"))


def test_a_dropped_failure_is_caught(desk):
    (desk / "ledger.jsonl").write_text(_seal(TRIALS[:2]))
    assert any("append-only" in p for p in ledger.verify("base"))
    (desk / "ledger.jsonl").unlink()
    assert any("deleted" in p for p in ledger.verify("base"))


def test_the_holdout_is_sealed(desk):
    (desk / "holdout.yaml").write_text("holdout_start: '2025-06-01'\n")
    assert any("hold-out is sealed" in p for p in ledger.verify("base"))
    assert ledger.main("base") == 1


def test_the_independent_reading_agrees_with_the_desk():
    from trading_india.loop.ledger import Ledger  # noqa: PLC0415
    good = _seal(TRIALS)
    bad = good.replace('"sharpe": 0.9', '"sharpe": 1.9')
    for text in (good, bad):
        assert ledger.independent(text) == Ledger.verify(_Text(text))


class _Text:
    """Just enough of a Ledger for its verify() to read the given text."""

    def __init__(self, text: str):
        self._recs = [json.loads(ln) for ln in text.splitlines() if ln.strip()]

    def records(self):
        return self._recs
