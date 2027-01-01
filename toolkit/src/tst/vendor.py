"""Pinned upstreams: fetch them at their locked commit, and report drift.

Upstream code is data to this repo: it is read (strategy cards, charters, skill
text), never imported or executed by the pipeline. That is why a pin moves only
in a reviewed PR — a new upstream commit is new untrusted content.

Two ways to materialise `vendor/<name>`:

- **submodules** (`tst vendor fetch --submodules`): `git submodule add` + checkout of
  the pin. Needs the superproject and the upstream to share an object format; a
  SHA-256 repository cannot record a SHA-1 submodule (git refuses), so this only
  works once the repository is SHA-1. See docs/upstreams.md.
- **pinned clones** (default): a blobless clone checked out at the pin, gitignored.
  Works with any object format; `vendor.lock.json` is the record of truth.

An upstream lives at its `path`: most at `vendor/<name>`, those a project's
data-science module reads under that module's `data-science/vendor/`. An entry with
`sparse` checks out only those paths (git's non-cone patterns), and the blobless
clone never fetches the rest, so an upstream's demo videos stay on GitHub.

An upstream that is an MCP server may carry a `serve` block. `tst vendor serve
NAME` then runs it for an agent's MCP client, at the locked commit, and never
from `vendor/`: uv builds the package from the upstream's git URL at the pin into
an isolated, throwaway environment; the process starts in an empty directory (so
the upstream cannot read this repository's `.env`), with Python's isolated mode,
and with an environment of PATH, HOME, uv's settings and only the secrets the
block names. Nothing in the pipeline, the toolkit or CI calls it.

The upstream that carries an `engine` block is the platform this group is built for.
`tst platform` runs its CLI at the pin in a throwaway workspace (ADR-0012, tst.platform).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from tst import paths

LOCK = "vendor.lock.json"


@dataclass
class Upstream:
    name: str
    url: str
    path: str
    commit: str
    branch: str = "main"
    adopted: list[str] = field(default_factory=list)
    license: str = ""
    attribution: str = ""
    role: str = ""
    serve: dict | None = None
    engine: dict | None = None            # the platform `tst platform` runs (ADR-0012)
    sparse: list[str] = field(default_factory=list)   # check out only these paths


@dataclass
class Drift:
    name: str
    locked: str
    current: str | None
    behind: int | None
    adopted_changed: list[str]
    present: bool
    error: str = ""

    @property
    def drifted(self) -> bool:
        return bool(self.current and self.current != self.locked)


def load(text: str | None = None) -> list[Upstream]:
    raw = json.loads(text) if text is not None else json.loads(
        (paths.root() / LOCK).read_text(encoding="utf-8"))
    keys = Upstream.__dataclass_fields__
    return [Upstream(**{k: v for k, v in u.items() if k in keys}) for u in raw["upstreams"]]


def _run(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(list(args), cwd=cwd, capture_output=True, text=True)


def _is_repo(p: Path) -> bool:
    return (p / ".git").exists()


def fetch(submodules: bool = False, names: list[str] | None = None) -> list[str]:
    root = paths.root()
    log = []
    for u in load():
        if names and u.name not in names:
            continue
        dst = root / u.path
        if submodules:
            if not (root / ".gitmodules").exists() or u.path not in (root / ".gitmodules").read_text():
                r = _run("git", "submodule", "add", "-b", u.branch, u.url, u.path, cwd=root)
                if r.returncode != 0:
                    log.append(f"{u.name}: submodule add failed: {r.stderr.strip()}")
                    continue
            _run("git", "submodule", "update", "--init", u.path, cwd=root)
            _run("git", "-C", u.path, "checkout", "--quiet", u.commit, cwd=root)
            log.append(f"{u.name}: submodule at {u.commit[:12]}")
            continue
        if not _is_repo(dst):
            dst.parent.mkdir(parents=True, exist_ok=True)
            r = _run("git", "clone", "--quiet", "--filter=blob:none", "--no-checkout", u.url, str(dst))
            if r.returncode != 0:
                log.append(f"{u.name}: clone failed: {r.stderr.strip()}")
                continue
        _sparse(dst, u.sparse)
        r = _run("git", "-C", str(dst), "checkout", "--quiet", "--detach", u.commit)
        if r.returncode != 0:
            _run("git", "-C", str(dst), "fetch", "--quiet", "origin", u.commit)
            r = _run("git", "-C", str(dst), "checkout", "--quiet", "--detach", u.commit)
        log.append(f"{u.name}: {'at' if r.returncode == 0 else 'checkout failed for'} {u.commit[:12]}"
                   + ("" if r.returncode == 0 else f" ({r.stderr.strip()})"))
    return log


def _sparse(dst: Path, patterns: list[str]) -> None:
    """Narrow the clone to `patterns`, or widen it again when the lock drops them."""
    if patterns:
        _run("git", "-C", str(dst), "sparse-checkout", "set", "--no-cone", *patterns)
    elif _run("git", "-C", str(dst), "config", "--get", "core.sparseCheckout").stdout.strip() == "true":
        _run("git", "-C", str(dst), "sparse-checkout", "disable")


def status(online: bool = True) -> list[Drift]:
    root = paths.root()
    out = []
    for u in load():
        dst = root / u.path
        present = _is_repo(dst)
        current, behind, changed, err = None, None, [], ""
        if online:
            r = _run("git", "ls-remote", u.url, f"refs/heads/{u.branch}")
            if r.returncode == 0 and r.stdout.strip():
                current = r.stdout.split()[0]
            else:
                err = (r.stderr.strip() or "branch not found")[:200]
        if present and current and current != u.commit:
            _run("git", "-C", str(dst), "fetch", "--quiet", "origin", u.branch)
            c = _run("git", "-C", str(dst), "rev-list", "--count", f"{u.commit}..{current}")
            behind = int(c.stdout.strip()) if c.returncode == 0 and c.stdout.strip().isdigit() else None
            if u.adopted:
                d = _run("git", "-C", str(dst), "diff", "--name-only", u.commit, current, "--", *u.adopted)
                changed = [ln for ln in d.stdout.splitlines() if ln.strip()]
        out.append(Drift(u.name, u.commit, current, behind, changed, present, err))
    return out


def lock(names: list[str] | None = None) -> list[str]:
    """Move pins to each checkout's HEAD. A maintainer action (the gate hook refuses agents)."""
    root = paths.root()
    raw = json.loads((root / LOCK).read_text(encoding="utf-8"))
    moved = []
    for u in raw["upstreams"]:
        if names and u["name"] not in names:
            continue
        r = _run("git", "-C", str(root / u["path"]), "rev-parse", "HEAD")
        if r.returncode == 0 and r.stdout.strip() != u["commit"]:
            moved.append(f"{u['name']}: {u['commit'][:12]} -> {r.stdout.strip()[:12]}")
            u["commit"] = r.stdout.strip()
    (root / LOCK).write_text(json.dumps(raw, indent=2) + "\n", encoding="utf-8")
    return moved


def table(drifts: list[Drift]) -> str:
    rows = ["| upstream | locked → current | behind | adopted paths changed |",
            "|---|---|---:|---|"]
    for d in drifts:
        cur = d.current[:8] if d.current else ("?" if d.error else "—")
        arrow = f"`{d.locked[:8]}` → `{cur}`" if d.drifted else f"`{d.locked[:8]}` (current)"
        if not d.current:
            arrow = f"`{d.locked[:8]}` → {cur}"
        changed = ", ".join(f"`{c}`" for c in d.adopted_changed[:5]) or "—"
        if len(d.adopted_changed) > 5:
            changed += f" (+{len(d.adopted_changed) - 5})"
        rows.append(f"| {d.name} | {arrow} | {d.behind if d.behind is not None else '—'} | {changed} |")
    return "\n".join(rows)


# ---------------------------------------------------------------- serve ----
PASS_ENV = ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "SSL_CERT_FILE", "SSL_CERT_DIR",
            "SYSTEMROOT", "USERPROFILE", "APPDATA", "LOCALAPPDATA")


def _dotenv(keys: list[str], path: Path) -> dict[str, str]:
    """Only the named keys from a .env file; every other line is ignored, never read into the env."""
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.removeprefix("export ").strip()
        if k in keys:
            out[k] = v.strip().strip("'\"")
    return out


def serve_plan(name: str, environ: dict[str, str] | None = None,
               dotenv: Path | None = None) -> tuple[list[str], dict[str, str], list[str]]:
    """(command, environment, missing secrets) for `tst vendor serve NAME`."""
    environ = dict(os.environ if environ is None else environ)
    match = [u for u in load() if u.name == name]
    if not match:
        raise KeyError(f"{name}: not in {LOCK}")
    u = match[0]
    if not u.serve:
        raise KeyError(f"{name}: has no `serve` block in {LOCK}; it is not an MCP server this repo runs")
    sv = u.serve
    secrets = list(sv.get("secrets") or [])
    found = {k: environ[k] for k in secrets if environ.get(k)}
    found.update({k: v for k, v in _dotenv(secrets, dotenv or paths.root() / ".env").items()
                  if k not in found and v})
    env = {k: environ[k] for k in PASS_ENV if k in environ}
    env.update({k: v for k, v in environ.items() if k.startswith("UV_")})
    env.update({k: str(v) for k, v in (sv.get("env") or {}).items()})
    env.update(found)
    spec = f"{sv['package']} @ git+{u.url}@{u.commit}"
    cmd = ["uv", "run", "--no-project", "--isolated", "--quiet",
           "--python", str(sv.get("python", "3.12")), "--with", spec,
           "python", "-I", "-m", sv["module"]]
    return cmd, env, [k for k in secrets if k not in found]


def serve(name: str, dry_run: bool = False, warm: bool = False) -> int:
    """Run an upstream MCP server over stdio for an agent's client (see the module docstring)."""
    try:
        cmd, env, missing = serve_plan(name)
    except KeyError as e:
        print(e.args[0], file=sys.stderr)
        return 2
    if dry_run:
        print(" ".join(cmd))
        print("env: " + ", ".join(sorted(env)) + (f"  (missing: {', '.join(missing)})" if missing else ""))
        return 0
    cwd = tempfile.mkdtemp(prefix="tst-serve-")
    if warm:
        root_pkg = cmd[-1].split(".")[0]
        r = subprocess.run([*cmd[:-3], "python", "-I", "-c", f"import {root_pkg}"], cwd=cwd, env=env)
        print(f"{name}: environment {'ready' if r.returncode == 0 else 'failed'}", file=sys.stderr)
        return r.returncode
    if missing:
        print(f"{name}: {', '.join(missing)} is not set. Put it in .env (gitignored) or the "
              "environment; see docs/live-nse-bse.md.", file=sys.stderr)
        return 2
    os.chdir(cwd)
    os.execvpe(cmd[0], cmd, env)
    return 0  # not reached
