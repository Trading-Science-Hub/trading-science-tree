"""Where things are: the repo root, groups, projects, and glob matching for gate rules."""

from __future__ import annotations

import os
import re
import subprocess
from functools import lru_cache
from pathlib import Path

import yaml

ROOT_MARKER = "gate.yaml"


@lru_cache(maxsize=1)
def root() -> Path:
    """The repository root: `TST_ROOT`, else the nearest parent holding gate.yaml."""
    env = os.environ.get("TST_ROOT")
    if env:
        return Path(env).resolve()
    here = Path.cwd().resolve()
    for p in (here, *here.parents):
        if (p / ROOT_MARKER).exists():
            return p
    # Fall back to the toolkit's own checkout (installed editable in the workspace).
    for p in Path(__file__).resolve().parents:
        if (p / ROOT_MARKER).exists():
            return p
    raise FileNotFoundError(f"no {ROOT_MARKER} above {here}; run inside the repository or set TST_ROOT")


def load_yaml(path: Path) -> dict:
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def groups() -> list[str]:
    g = root() / "groups"
    return sorted(p.name for p in g.iterdir() if (p / "group.yaml").exists()) if g.exists() else []


def projects(group: str) -> list[str]:
    d = root() / "groups" / group / "projects"
    return sorted(p.name for p in d.iterdir() if (p / "pyproject.toml").exists()) if d.exists() else []


def group_dir(group: str) -> Path:
    return root() / "groups" / group


def project_dir(group: str, project: str) -> Path:
    return group_dir(group) / "projects" / project


def rel(path: Path) -> str:
    return path.resolve().relative_to(root()).as_posix()


# ------------------------------------------------------------------ globs ----
@lru_cache(maxsize=512)
def _glob_re(pattern: str) -> re.Pattern:
    """gitignore-style glob: `**` spans directories, `*` and `?` do not."""
    out, i = [], 0
    while i < len(pattern):
        c = pattern[i]
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif c == "*":
            out.append("[^/]*")
            i += 1
        elif c == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(c))
            i += 1
    return re.compile("^" + "".join(out) + "$")


def matches(path: str, pattern: str) -> bool:
    path = path.removeprefix("./")   # a prefix, never lstrip: ".env" must stay ".env"
    if "/" not in pattern:  # a bare name matches at any depth, like .gitignore
        return bool(_glob_re(pattern).match(path.rsplit("/", 1)[-1]))
    return bool(_glob_re(pattern).match(path))


def first_match(path: str, patterns: list[str]) -> str | None:
    return next((p for p in patterns if matches(path, p)), None)


# -------------------------------------------------------------------- git ----
def git(*args: str, check: bool = True) -> str:
    res = subprocess.run(["git", *args], cwd=root(), capture_output=True, text=True)
    if check and res.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {res.stderr.strip()}")
    return res.stdout


def show(ref: str, path: str) -> str | None:
    """A file's content at `ref`, or None when it did not exist there."""
    res = subprocess.run(["git", "show", f"{ref}:{path}"], cwd=root(),
                         capture_output=True, text=True)
    return res.stdout if res.returncode == 0 else None


def changed_files(base: str, head: str = "HEAD") -> list[tuple[str, str]]:
    """(status, path) for every file that differs between merge-base(base, head) and head.

    Renames are reported as a delete of the old path and an add of the new one, so
    a rule on either path sees the change. With head == "WORKTREE" the working tree
    (staged, unstaged and untracked) is compared instead of a commit.
    """
    if head == "WORKTREE":
        out = git("diff", "--name-status", "--no-renames", base)
        untracked = git("ls-files", "--others", "--exclude-standard").splitlines()
        rows = [tuple(line.split("\t", 1)) for line in out.splitlines() if line.strip()]
        rows += [("A", p) for p in untracked]
    else:
        out = git("diff", "--name-status", "--no-renames", f"{base}...{head}")
        rows = [tuple(line.split("\t", 1)) for line in out.splitlines() if line.strip()]
    return sorted({(s[0], p) for s, p in rows})
