"""Keep this group and data-platform's copy of it in step, both ways, without a loop (ADR-0013).

The group lives in two repositories. This one is where it is written. In
Atomz-org/data-platform, `groups/trading/` runs beside the platform's other groups. The two
cannot share history: this repository's objects are SHA-256 (ADR-0009) and data-platform's
are SHA-1, so neither a submodule nor a subtree can link them. The link is a copy that
names the commit it was built from.

**Down: `tst platform publish --target <data-platform checkout>`.**
1. Rebuilds data-platform's copy of the group with pf at the pin (ADR-0012): the export, then
   what data-platform itself regenerates (dbt parse, `pf bootstrap`, `pf context refresh`)
   until the group stops changing. data-platform's own graph and map checks then run on it.
2. Copies only the paths this sync owns onto the checkout, re-locks `uv.lock` and stages the
   result.
3. The `platform-publish` workflow commits it and opens one pull request there.

**Up: `tst platform follow`.** Reads data-platform's main. When the platform itself has moved
past the pin, it says so. With `--write` it moves the pin in `vendor.lock.json`, for a pull
request that a maintainer merges (rule 5).

Why the two cannot chase each other:
1. **Each direction writes what the other never writes.** Down writes data-platform's copy of
   the group (`owned`). Up writes this repository's pin.
2. **Down settles.** Its output depends only on this repository's group and the pin. It runs
   data-platform's regeneration until the group stops changing. Running it again on its own
   result changes nothing (pf's per-run stamps aside),
   so after a merge the next run finds nothing to do.
3. **Down waits while the pin is behind data-platform's engine.** Two pf versions then never
   take turns rewriting the same files.
4. **Up ignores what came from down.** A data-platform commit that carries this sync's
   `Sync-Origin` trailer, or merges its branch, is not an engine change.
5. **Every change lands as a pull request a person merges.** Even a bug cannot spin unattended.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path

from tst import paths, platform

SOURCE = "Trading-Science-Hub/trading-science-tree"
TARGET = "Atomz-org/data-platform"
BRANCH = "sync/trading-science-tree"          # data-platform branches of this sync start with it
GROUP = platform.GROUP
LOCK = "uv.lock"
ORIGIN = f"groups/{GROUP}/sync.json"
TRAILER = "Sync-Origin"
MAX_FILES = 12        # data-platform's gate.yaml `maxFiles`: what one commit may touch unexempted
PASSES = 4            # bootstrap settles on its second pass; the third confirms it
CO_AUTHOR = "Co-Authored-By: whatifnse <333514281+whatifnse@users.noreply.github.com>"


# ---------------------------------------------------------------- which paths and commits are whose

def workflows(projects: list[str]) -> set[str]:
    """The per-project workflows `pf bootstrap` writes for this group, and a group roll-up."""
    return {f".github/workflows/{p}.yml" for p in projects} | {f".github/workflows/{GROUP}-rollup.yml"}


def owned(path: str, projects: list[str]) -> bool:
    """A data-platform path this sync writes, and nothing else writes there."""
    return path.startswith(f"groups/{GROUP}/") or path in workflows(projects)


def engine_path(path: str, group_files: frozenset[str] = frozenset()) -> bool:
    """A data-platform path outside every group: the platform's own code, policy and tooling.
    Another group's files, the workflows pf writes for a group (`group_files`) and the shared
    lock move without the engine moving."""
    return not (path.startswith("groups/") or path == LOCK or path in group_files)


def group_workflows(repo: Path, ref: str) -> frozenset[str]:
    """The workflows `pf bootstrap` writes for every group at `ref`: one per project and a
    roll-up per group. They live under .github/ but belong to their group, not the engine."""
    def dirs(path: str) -> list[str]:
        out = subprocess.run(["git", "ls-tree", "-d", "--name-only", ref, path], cwd=repo,
                             capture_output=True, text=True).stdout.split()
        return [d.rsplit("/", 1)[-1] for d in out]
    names = set()
    for g in dirs("groups/"):
        names.add(f".github/workflows/{g}-rollup.yml")
        names |= {f".github/workflows/{p}.yml" for p in dirs(f"groups/{g}/projects/")}
    return frozenset(names)


def ours(message: str) -> bool:
    """A data-platform commit that came from this sync: its own commit, or a merge of its branch."""
    return (f"{TRAILER}: {SOURCE}@" in message
            or re.search(rf"\bfrom [\w.-]+/{re.escape(BRANCH)}\b", message) is not None)


@dataclass
class Commit:
    sha: str
    subject: str
    files: list[str]
    message: str = field(default="", repr=False)

    def brief(self) -> dict:
        return {"sha": self.sha, "subject": self.subject, "files": len(self.files)}


def _git(repo: Path, *args: str, check: bool = True) -> str:
    r = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)
    if check and r.returncode:
        raise RuntimeError(f"git {' '.join(args[:3])} in {repo}: {r.stderr.strip()}")
    return r.stdout


def commits(repo: Path, since: str, until: str = "HEAD") -> list[Commit]:
    """First-parent commits in since..until, oldest first, each with the files it changed
    against its first parent: a merge counts as what it brought in."""
    out = []
    for sha in reversed(_git(repo, "rev-list", "--first-parent", f"{since}..{until}").split()):
        msg = _git(repo, "log", "-1", "--format=%B", sha)
        files = [f for f in _git(repo, "diff", "--name-only", "--no-renames", f"{sha}^1", sha).splitlines() if f]
        out.append(Commit(sha, msg.split("\n", 1)[0], files, msg))
    return out


def engine_commits(repo: Path, pin: str, head: str = "HEAD") -> list[Commit]:
    """The commits since the pin that moved data-platform's engine, leaving out this sync's own."""
    if subprocess.run(["git", "merge-base", "--is-ancestor", pin, head], cwd=repo, capture_output=True).returncode:
        raise SystemExit(f"platform sync: the pin {pin[:12]} is not in {head}'s history; "
                         "a checkout with full history is needed")
    exempt = group_workflows(repo, head)
    return [c for c in commits(repo, pin, head)
            if not ours(c.message) and any(engine_path(f, exempt) for f in c.files)]


# ---------------------------------------------------------------- down: build, then copy onto the target

@dataclass
class Built:
    """The owned files of a settled workspace: path -> (mode, blob id) in the workspace's repository."""
    workspace: Path
    files: dict[str, tuple[str, str]]
    passes: int = 0
    gates: list[dict] = field(default_factory=list)   # data-platform's own checks, run on the build


def built_from(workspace: Path, tree: str, projects: list[str]) -> Built:
    files = {}
    for line in _git(workspace, "ls-tree", "-r", "-z", tree).split("\0"):
        if not line:
            continue
        meta, path = line.split("\t", 1)
        mode, kind, blob = meta.split()
        if kind == "blob" and owned(path, projects):
            files[path] = (mode, blob)
    return Built(workspace, files)


REGISTRY = "import json, pf.tools as t; print(json.dumps(sorted(t.all_tools())))"


def registered_tools(ws: Path) -> set[str]:
    """The tools pf at the pin registers: its own and every installed `pf.tools` entry point."""
    r = platform._run(["uv", "run", "--no-sync", "python", "-c", REGISTRY], ws)
    if r.returncode:
        raise SystemExit(f"publish: could not read pf's tool registry:\n{r.stderr.strip()[-2000:]}")
    return set(json.loads(r.stdout.strip().splitlines()[-1]))


def tools_for_platform(path: Path, registered: set[str]) -> list[str]:
    """Turn off, in data-platform's copy of `tools.yaml`, each enabled tool data-platform does not
    register. Those run here through tst (an MCP server, the semantic layer); enabled there they
    fail `pf bootstrap` as "enabled but not registered". Lines are edited in place, so the file's
    comments survive. Returns the tools turned off."""
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8")
    off = []
    for m in re.finditer(r"^  ([a-z0-9][a-z0-9-]*):\n    enabled: true\b", text, re.M):
        if m.group(1) not in registered:
            off.append(m.group(1))
    for name in off:
        why = (f"Runs in {SOURCE} through tst; data-platform registers no `{name}` tool, "
               "so its copy of the group leaves it off.")
        block = re.compile(rf"^(  {re.escape(name)}:\n    enabled: )true([^\n]*\n)((?:    reason: [^\n]*\n)?)", re.M)
        text = block.sub(lambda m, why=why: f"{m.group(1)}false{m.group(2)}    reason: {json.dumps(why)}\n", text, count=1)
    path.write_text(text, encoding="utf-8")
    return off


# What data-platform's agent-context job checks out before `pf context refresh`: without it the
# OKF bundle is left as the export wrote it, and data-platform's CI rewrites it on the PR.
CI_SUBMODULES = ("vendor/okf-weaver",)

# The checks data-platform's pull-request CI runs on the group that a build can run too, each
# against the settled workspace: they say before the PR is open what its checks will say.
GATES = (("kg-current", ["kg", "check", GROUP, "{p}", "--strict"]),
         ("architecture", ["arch", GROUP, "{p}", "--check"]))


def gates(w) -> list[dict]:
    out = []
    for p in w.projects:
        for name, args in GATES:
            r = platform.pf(w, [a.format(p=p) for a in args])
            tail = "\n".join((r.stdout + r.stderr).strip().splitlines()[-4:])
            out.append({"check": f"{name} {p}", "ok": r.returncode == 0, "detail": tail})
    return out


def build() -> Built:
    """data-platform's copy of the group as pf at the pin makes it: exported, its tools fitted to
    pf's registry, then regenerated until a pass changes none of the owned files. A pass is what
    data-platform itself would regenerate: dbt parses afresh, `pf bootstrap` runs, then `pf
    context refresh` as its agent-context job does on every pull request. The fresh parse
    matters: bootstrap writes models (the Evidence pages' exposures) that the graph, the map and
    the OKF bundle are built from. The workspace is `tst platform`'s (ADR-0012)."""
    w = platform.prepare()
    bad = [s for s in w.steps if not s.ok]
    if bad:
        raise SystemExit("publish: the platform workspace did not build:\n" + "\n".join(
            f"  {s.name}: {s.detail}" for s in bad))
    tools_for_platform(w.path / "groups" / GROUP / "tools.yaml", registered_tools(w.path))
    for sub in CI_SUBMODULES:           # at data-platform's own gitlink: no pin moves
        r = subprocess.run(["git", "submodule", "update", "--init", "--quiet", "--", sub],
                           cwd=w.path, capture_output=True, text=True)
        if r.returncode:
            raise SystemExit(f"publish: {sub} would not check out, so the rebuild can't match data-platform's "
                             f"CI:\n{r.stderr.strip()[-1500:]}")
    prev: Built | None = None
    for n in range(1, PASSES + 1):
        if n > 1:      # prepare() parsed for the first pass
            bad = [s for s in (platform._parse(w.path, p) for p in w.projects) if not s.ok]
            if bad:
                raise SystemExit("publish: dbt parse failed:\n" + "\n".join(f"  {s.name}: {s.detail}" for s in bad))
        for step in [["bootstrap", GROUP, p] for p in w.projects] + [["context", "refresh"]]:
            r = platform.pf(w, step)
            if r.returncode:
                raise SystemExit(f"publish: pf {' '.join(step)} failed:\n{(r.stdout + r.stderr)[-3000:]}")
        platform._git(w.path, "add", "-A")
        b = built_from(w.path, platform._git(w.path, "write-tree").strip(), w.projects)
        if prev is not None and b.files == prev.files:
            b.passes = n
            b.gates = gates(w)
            return b
        prev = b
    raise SystemExit(f"publish: the rebuild still changed the group after {PASSES} passes; "
                     "a sync that does not settle would reopen its pull request on every run")


@dataclass
class Plan:
    status: str                      # changed | unchanged | pin-behind
    source: str                      # this repository's commit
    engine: str                      # the pin pf ran at
    base: str                        # the data-platform commit the change applies to
    files: list[list[str]] = field(default_factory=list)      # [status, path] staged in the target
    behind: list[dict] = field(default_factory=list)          # engine commits past the pin
    foreign: list[dict] = field(default_factory=list)         # owned-path edits made in data-platform
    passes: int = 0
    gates: list[dict] = field(default_factory=list)            # data-platform's own checks on the build
    carried: str = ""                # an open sync branch that already holds this build


def _origin(source: str, engine: str) -> str:
    return json.dumps({
        "source": SOURCE, "commit": source, "engine": TARGET, "engine_commit": engine,
        "written_by": "tst platform publish (ADR-0013)",
        "note": f"Generated. Edit the group in {SOURCE}; a change made here is replaced by the next sync.",
    }, indent=2) + "\n"


def foreign_edits(target: Path, projects: list[str]) -> list[Commit]:
    """Commits on the target that edited owned paths since the last sync and did not come from it."""
    last = _git(target, "log", "-1", "--format=%H", "--", ORIGIN).strip()
    rng = [f"{last}..HEAD"] if last else ["HEAD"]
    shas = _git(target, "rev-list", "--first-parent", *rng, "--", f"groups/{GROUP}", *sorted(workflows(projects)))
    out = []
    for sha in reversed(shas.split()):
        msg = _git(target, "log", "-1", "--format=%B", sha)
        if ours(msg):
            continue
        parent = [f"{sha}^1"] if _git(target, "rev-list", "--parents", "-n1", sha).split()[1:] else ["--root"]
        files = [f for f in _git(target, "diff-tree", "-r", "--name-only", "--no-commit-id", *parent, sha).splitlines()
                 if owned(f, projects)]
        if files:
            out.append(Commit(sha, msg.split("\n", 1)[0], files, msg))
    return out


# What pf writes afresh on every bootstrap without the group changing. otop stamps the throwaway
# workspace's commit and the clock on each record; dbt's .user.yml is a random id made once.
STAMPS = {"commit", "created_at", "observed_at", "verified_at"}


def _unstamped(o):
    if isinstance(o, dict):
        return {k: _unstamped(v) for k, v in o.items() if k not in STAMPS}
    if isinstance(o, list):
        return [_unstamped(v) for v in o]
    return o


def settled(path: str, old: bytes, new: bytes) -> bool:
    """True when the target's copy already says what the rebuilt one says, stamps aside, so a
    rebuild of an unchanged group leaves the target as it is and opens nothing."""
    if path.endswith("/transform/.user.yml"):
        return True
    if path.endswith("/governance/otop.json"):
        try:
            return _unstamped(json.loads(old)) == _unstamped(json.loads(new))
        except ValueError:
            return False
    return False


def transplant(target: Path, built: Built, source: str, engine: str, projects: list[str],
               relock: bool = True) -> Plan:
    """Make the target's owned paths exactly the built ones, re-lock, and stage. Writes the
    origin record only when something else changed, so an unchanged group stays unchanged."""
    base = _git(target, "rev-parse", "HEAD").strip()
    plan = Plan("unchanged", source, engine, base, foreign=[c.brief() for c in foreign_edits(target, projects)])
    tracked = [p for p in _git(target, "ls-files", "-z").split("\0") if p and owned(p, projects)]
    for p in tracked:
        if p not in built.files and p != ORIGIN:
            (target / p).unlink(missing_ok=True)
    for p, (mode, blob) in built.files.items():
        dst = target / p
        dst.parent.mkdir(parents=True, exist_ok=True)
        data = subprocess.run(["git", "cat-file", "blob", blob], cwd=built.workspace,
                              capture_output=True, check=True).stdout
        old = dst.read_bytes() if dst.exists() else None
        if old != data and (old is None or not settled(p, old, data)):
            dst.write_bytes(data)
        dst.chmod(0o755 if mode == "100755" else 0o644)
    if relock and (target / LOCK).exists():
        r = subprocess.run(["uv", "lock", "--quiet"], cwd=target, env=platform.env(), capture_output=True, text=True)
        if r.returncode:
            raise SystemExit(f"publish: uv lock failed in {target}:\n{r.stderr.strip()[-2000:]}")
    specs = [f"groups/{GROUP}"] + [w for w in sorted(workflows(projects)) if (target / w).exists() or w in tracked]
    if (target / LOCK).exists():
        specs.append(LOCK)
    _git(target, "add", "-A", "--", *specs)
    staged = [ln.split("\t", 1) for ln in _git(target, "diff", "--cached", "--name-status", "--no-renames").splitlines() if ln]
    # The lock moves with the group, never alone: a lock-only difference is the target's own
    # drift (another project's dependency, a newer uv) and not this group's to publish.
    if not [s for s in staged if s[1] not in (ORIGIN, LOCK)]:
        _git(target, "reset", "-q", "--", *specs)
        _git(target, "checkout", "-q", "--", *[s for s in specs if (target / s).exists()])
        return plan
    (target / ORIGIN).write_text(_origin(source, engine), encoding="utf-8")
    _git(target, "add", "--", ORIGIN)
    plan.status = "changed"
    plan.files = [ln.split("\t", 1) for ln in _git(target, "diff", "--cached", "--name-status", "--no-renames").splitlines() if ln]
    return plan


def carries(target: Path, ref: str, projects: list[str]) -> bool:
    """True when `ref` already holds the staged group and its workflow, pf's stamps and the origin
    record aside. The pull request on it then carries this build, and a rebuild opens nothing new."""
    diff = _git(target, "diff", "--cached", "--name-only", "--no-renames", "-z", ref, "--",
                f"groups/{GROUP}", *sorted(workflows(projects)))
    for p in filter(None, diff.split("\0")):
        if p == ORIGIN:
            continue
        old = subprocess.run(["git", "cat-file", "blob", f"{ref}:{p}"], cwd=target, capture_output=True)
        new = subprocess.run(["git", "cat-file", "blob", f":{p}"], cwd=target, capture_output=True)
        if old.returncode or new.returncode or not settled(p, old.stdout, new.stdout):
            return False
    return True


def publish(target: Path, source: str | None = None, carried_by: list[str] | None = None) -> Plan:
    u = platform.upstream()
    source = source or paths.git("rev-parse", "HEAD").strip()
    projects = paths.projects(GROUP)
    behind = engine_commits(target, u.commit)
    if behind:
        return Plan("pin-behind", source, u.commit, _git(target, "rev-parse", "HEAD").strip(),
                    behind=[c.brief() for c in behind])
    built = build()
    plan = transplant(target, built, source, u.commit, projects)
    plan.passes = built.passes
    plan.gates = built.gates
    if plan.status == "changed":
        plan.carried = next((r for r in carried_by or [] if carries(target, r, projects)), "")
    return plan


def message(plan: Plan) -> str:
    """The data-platform commit: what it is, where it came from, and the trailers both gates read."""
    n = len(plan.files)
    lines = [
        f"sync({GROUP}): groups/{GROUP} from trading-science-tree@{plan.source[:12]}",
        "",
        f"Rebuilt from {SOURCE}@{plan.source}",
        f"with pf at {plan.engine[:12]}: the export, then dbt parse, pf bootstrap and pf context",
        f"refresh until a pass changed nothing ({plan.passes or '?'} passes). {n} file(s) under",
        f"groups/{GROUP}, its workflow and uv.lock. Generated: edit the group in the source",
        "repository (ADR-0013 there).",
        "",
        f"{TRAILER}: {SOURCE}@{plan.source}",
    ]
    if n > MAX_FILES:
        lines.append(f"Gate-Exempt: a rebuild of groups/{GROUP} from {SOURCE}, {n} files written by the "
                     "export and pf bootstrap; reviewed there PR by PR, and split it would land HARNESS "
                     "maps apart from their scopes")
    lines.append(CO_AUTHOR)
    return "\n".join(lines) + "\n"


def body(plan: Plan, source_url: str = "") -> str:
    """The data-platform pull request's description."""
    src = source_url or f"https://github.com/{SOURCE}/commit/{plan.source}"
    tops: dict[str, int] = {}
    for _, p in plan.files:
        key = "/".join(p.split("/")[:4]) if p.startswith(f"groups/{GROUP}/projects/") else "/".join(p.split("/")[:2])
        tops[key] = tops.get(key, 0) + 1
    rows = "\n".join(f"| `{k}` | {v} |" for k, v in sorted(tops.items()))
    out = [
        f"## groups/{GROUP}, from [{SOURCE}@{plan.source[:12]}]({src})",
        "",
        f"This is the `{GROUP}` group, written in [{SOURCE}](https://github.com/{SOURCE}) and rebuilt "
        f"here by `tst platform publish`. It ran pf at `{plan.engine[:12]}` and the export, then "
        f"regenerated it as data-platform does (dbt parse, `pf bootstrap`, `pf context refresh`) until "
        f"a pass changed nothing. The change touches only `groups/{GROUP}/`, the "
        "project's generated workflow and `uv.lock`.",
        "",
        "| path | files |", "|---|---:|", rows,
        "",
        "### How the two repositories stay in step",
        "",
        "- **Edit the group there, not here.** The next sync replaces any edit made here, and lists "
        "it below first.",
        "- **When the platform moves**, the source repository opens a pull request that moves its "
        "pin. Once a maintainer merges it, the next sync rebuilds the group with the new pf.",
        "- **There is no loop.** This sync writes only this group. The other direction writes only "
        "the source repository's pin. Each sync's output is a fixed point of data-platform's own "
        "regeneration, so "
        "merging this changes nothing that would start another sync.",
        "- **This sync never merges itself.** One open pull request carries it, and a newer sync "
        "supersedes and closes the old one.",
    ]
    if plan.gates:
        out += ["", "### data-platform's own checks, run on this build", "",
                "| check | result |", "|---|---|"]
        out += [f"| `{g['check']}` | " + ("pass" if g["ok"] else "**fail**: " + " ".join(
            g["detail"].split())[:300].replace("|", "\\|")) + " |" for g in plan.gates]
    if plan.foreign:
        out += ["", "### Edits made in data-platform that this sync replaces", "",
                "Make these in the source repository, or they stay lost:", ""]
        out += [f"- `{c['sha'][:12]}` {c['subject']} ({c['files']} file(s))" for c in plan.foreign]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- up: has the engine moved past the pin?

@dataclass
class Follow:
    pin: str
    head: str
    bump: bool
    engine: list[dict] = field(default_factory=list)
    adopted: list[str] = field(default_factory=list)
    latest: str = ""                 # the newest engine commit: names the proposal, so main moving
                                     # elsewhere (another group, this sync) doesn't reopen it


def _mirror(u) -> Path:
    """A bare, blobless clone of data-platform for reading history, refreshed to its main."""
    d = platform.workspace_dir(u).parent / "follow" / f"{u.name}.git"
    if not d.exists():
        d.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", "--quiet", "--bare", "--filter=blob:none", u.url, str(d)], check=True)
    _git(d, "fetch", "--quiet", "origin", f"+refs/heads/{u.branch or 'main'}:refs/heads/{u.branch or 'main'}")
    return d


def follow(target: Path | None = None, ref: str = "") -> Follow:
    u = platform.upstream()
    repo = target or _mirror(u)
    head = _git(repo, "rev-parse", ref or (u.branch or "main")).strip()
    eng = engine_commits(repo, u.commit, head)
    adopted = [f for f in _git(repo, "diff", "--name-only", u.commit, head, "--", *u.adopted).splitlines() if f] \
        if u.adopted else []
    return Follow(u.commit, head, bool(eng), [c.brief() for c in eng], adopted, eng[-1].sha if eng else "")


def write_pin(f: Follow, lock: Path | None = None) -> None:
    """Move the engine's pin in vendor.lock.json to data-platform's main, for a maintainer to merge."""
    p = lock or paths.root() / "vendor.lock.json"
    text = p.read_text(encoding="utf-8")
    if text.count(f'"{f.pin}"') != 1:
        raise SystemExit(f"follow: expected the pin {f.pin[:12]} exactly once in {p.name}")
    p.write_text(text.replace(f'"{f.pin}"', f'"{f.head}"'), encoding="utf-8")


def follow_body(f: Follow) -> str:
    out = [
        f"## data-platform moved: propose the pin `{f.pin[:12]}` → `{f.head[:12]}`",
        "",
        f"`platform-follow` found {len(f.engine)} commit(s) on {TARGET}'s main that change the platform "
        "itself, outside every group. Commits from this repository's own sync are left out. Moving the "
        "pin is a maintainer decision (rule 5): merging this PR is that decision. Nothing merges by itself.",
        "",
        "### Platform commits since the pin", "",
    ]
    out += [f"- [`{c['sha'][:12]}`](https://github.com/{TARGET}/commit/{c['sha']}) {c['subject']}"
            for c in f.engine[-40:]]
    if len(f.engine) > 40:
        out.append(f"- … and {len(f.engine) - 40} earlier")
    out += ["", "### Adopted paths that changed (re-read these)", ""]
    out += [f"- `{a}`" for a in f.adopted] or ["- none"]
    out += ["", "### Before merging", "",
            "- [ ] The adopted paths above still say what this repository's copies assume.",
            "- [ ] `uv run tst platform check` on this branch: the checks pass at the new pin.",
            "- After the merge, `platform-publish` rebuilds data-platform's copy of the group with the "
            "new pf. Until then it waits, so two pf versions never take turns rewriting the group."]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- command line

def main(action: str, args: list[str]) -> int:
    ap = argparse.ArgumentParser(prog=f"tst platform {action}")
    ap.add_argument("--target", type=Path, help="a data-platform checkout with full history")
    ap.add_argument("--json", type=Path, help="write the result as JSON")
    if action == "publish":
        ap.add_argument("--source", help="this repository's commit to name (default HEAD)")
        ap.add_argument("--message", type=Path, help="write the commit message here")
        ap.add_argument("--body", type=Path, help="write the pull request description here")
        ap.add_argument("--carried-by", action="append", default=[], metavar="REF",
                        help="an open sync branch in the target; the result names the one that already holds this build")
    else:
        ap.add_argument("--ref", default="", help="with --target: the ref to compare (default main)")
        ap.add_argument("--write", action="store_true", help="move the pin in vendor.lock.json")
        ap.add_argument("--body", type=Path, help="write the pull request description here")
    a = ap.parse_args(args)
    if action == "publish":
        if not a.target:
            raise SystemExit("publish: --target names the data-platform checkout to write into")
        plan = publish(a.target.resolve(), a.source, a.carried_by)
        if a.json:
            a.json.write_text(json.dumps(asdict(plan), indent=1) + "\n")
        if plan.status == "changed":
            if a.message:
                a.message.write_text(message(plan))
            if a.body:
                a.body.write_text(body(plan))
        print({"changed": f"publish: {len(plan.files)} file(s) staged in {a.target}",
               "unchanged": f"publish: data-platform already has groups/{GROUP} as this commit builds it",
               "pin-behind": f"publish: waiting; data-platform's engine is {len(plan.behind)} commit(s) past "
                             f"the pin. platform-follow proposes the new pin first"}[plan.status])
        if plan.carried:
            print(f"  {plan.carried} already holds this build, stamps aside")
        for c in plan.foreign:
            print(f"  edited in data-platform, replaced by this sync: {c['sha'][:12]} {c['subject']}")
        return 0
    f = follow(a.target.resolve() if a.target else None, a.ref)
    if a.json:
        a.json.write_text(json.dumps(asdict(f), indent=1) + "\n")
    if f.bump:
        if a.body:
            a.body.write_text(follow_body(f))
        if a.write:
            write_pin(f)
        print(f"follow: data-platform's engine moved {len(f.engine)} commit(s) past the pin "
              f"{f.pin[:12]}; main is {f.head[:12]}" + ("; vendor.lock.json now names it" if a.write else ""))
    else:
        print(f"follow: the pin {f.pin[:12]} is current; data-platform's main {f.head[:12]} moved only "
              "outside the engine or through this sync")
    return 0
