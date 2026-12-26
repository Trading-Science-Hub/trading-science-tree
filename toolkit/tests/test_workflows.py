"""Every checkout in .github/workflows can read this repository, whose objects are SHA-256 (ADR-0009).

actions/checkout before v6.0.3 makes a SHA-1 clone and stops at the first fetch with
"couldn't find remote ref <id>", so every job using one fails before its first step.
The failure looks like a GitHub outage, not a version, which is why it is checked here.
"""

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CHECKOUT = re.compile(r"uses:\s*actions/checkout@([^\s#]+)")
FIXED = (6, 0, 3)   # "Fix checkout init for SHA-256 repositories", actions/checkout#2439


def reads_sha256(ref: str) -> bool:
    m = re.fullmatch(r"v(\d+)(?:\.(\d+))?(?:\.(\d+))?", ref)
    if not m:
        return False   # a branch or a commit pin says nothing checkable about the version
    major, minor, patch = m.groups()
    if minor is None:
        return int(major) >= FIXED[0]   # a moving major tag resolves to its newest release
    return (int(major), int(minor), int(patch or 0)) >= FIXED


def test_the_version_rule():
    assert reads_sha256("v7") and reads_sha256("v6") and reads_sha256("v6.0.3") and reads_sha256("v7.0.1")
    assert not reads_sha256("v4") and not reads_sha256("v5") and not reads_sha256("v6.0.2")
    assert not reads_sha256("main")


def test_every_checkout_reads_a_sha256_repository():
    found = []
    for wf in sorted((REPO / ".github" / "workflows").glob("*.y*ml")):
        for ref in CHECKOUT.findall(wf.read_text(encoding="utf-8")):
            found.append(ref)
            assert reads_sha256(ref), (f"{wf.name}: actions/checkout@{ref} cannot check out a SHA-256 "
                                       f"repository; use v7 (docs/CI.md, 'checkout')")
    assert found, "no workflow checks out the repository"
