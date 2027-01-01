"""Commit and PR attribution in this repository (CLAUDE.md, rule 8).

whatifnse is the co-author: a Claude co-author trailer is replaced by whatifnse's, and a
line that only says a change was generated with Claude Code is removed.

    tst attribution fix FILE      rewrite a commit message in place (.githooks/commit-msg)
    tst attribution check --base REF [--body-env NAME]
                                  list commits in REF..HEAD, and the PR description, that break it
    tst attribution install       point this clone's core.hooksPath at .githooks
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from tst import paths

CO_AUTHOR = "Co-Authored-By: whatifnse <333514281+whatifnse@users.noreply.github.com>"
HOOKS_DIR = ".githooks"

# Any co-author trailer naming Claude or an anthropic.com address.
_CLAUDE_TRAILER = re.compile(r"^\s*co-authored-by:.*\b(claude|anthropic\.com)\b", re.I)
# A line that is only the attribution, e.g. "🤖 Generated with [Claude Code](https://...)".
# Prose that mentions the phrase is left alone.
_GENERATED = re.compile(r"^\W*generated (with|by) \[?claude code\]?(\([^)]*\))?\W*$", re.I)


def problems(text: str) -> list[str]:
    """What in a commit message or PR description breaks the rule, one entry a line."""
    out = []
    for line in text.splitlines():
        if _CLAUDE_TRAILER.match(line):
            out.append(f"Claude co-author trailer: {line.strip()}")
        elif _GENERATED.match(line):
            out.append(f"Claude Code attribution line: {line.strip()}")
    return out


def fix(text: str) -> str:
    """The message with whatifnse as co-author, no attribution line and no trailing blanks."""
    lines: list[str] = []
    seen = False
    for line in text.splitlines():
        if _GENERATED.match(line):
            continue
        if _CLAUDE_TRAILER.match(line):
            line = CO_AUTHOR
        if line.strip() == CO_AUTHOR:
            if seen:
                continue
            seen = True
        lines.append(line)
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines) + "\n" if lines else ""


def fix_file(path: Path) -> bool:
    """Rewrite a commit message file; True when it changed."""
    text = path.read_text(encoding="utf-8")
    new = fix(text)
    if new == text:
        return False
    path.write_text(new, encoding="utf-8")
    return True


def check(base: str, head: str = "HEAD", body: str | None = None) -> list[str]:
    """Problems in every commit of base..head and, if given, the PR description."""
    out = []
    log = paths.git("log", "--format=%H%x00%B%x01", f"{base}..{head}")
    for entry in log.split("\x01"):
        sha, _, msg = entry.strip("\n").partition("\x00")
        out += [f"{sha[:12]}: {p}" for p in problems(msg)] if sha else []
    if body:
        out += [f"PR description: {p}" for p in problems(body)]
    return out


def install() -> str:
    """Enable .githooks for this clone; refuses to replace another hooks path."""
    if not (paths.root() / HOOKS_DIR / "commit-msg").exists():
        raise FileNotFoundError(f"{HOOKS_DIR}/commit-msg is missing")
    current = paths.git("config", "--get", "core.hooksPath", check=False).strip()
    if current and current != HOOKS_DIR:
        raise RuntimeError(f"core.hooksPath is already {current!r}; add {HOOKS_DIR}/commit-msg "
                           "to that hooks folder instead")
    paths.git("config", "core.hooksPath", HOOKS_DIR)
    return f"core.hooksPath = {HOOKS_DIR}: commit messages now name whatifnse as co-author"


def main(action: str, file: str | None = None, base: str = "origin/main",
         head: str = "HEAD", body_env: str | None = None) -> int:
    if action == "fix":
        if not file:
            print("tst attribution fix needs the commit message FILE", file=sys.stderr)
            return 2
        if fix_file(Path(file)):
            print("commit-msg: co-author set to whatifnse (CLAUDE.md rule 8)", file=sys.stderr)
        return 0
    if action == "install":
        try:
            print(install())
        except (FileNotFoundError, RuntimeError) as e:
            print(e, file=sys.stderr)
            return 1
        return 0
    found = check(base, head, os.environ.get(body_env, "") if body_env else None)
    for p in found:
        print(p)
    if found:
        print(f"\nCLAUDE.md rule 8: the co-author is `{CO_AUTHOR}` and no line says the change "
              "was generated with Claude Code. Fix the PR description, and reword the commits "
              "(the .githooks/commit-msg hook does it for new ones).", file=sys.stderr)
        return 1
    print("attribution: ok")
    return 0
