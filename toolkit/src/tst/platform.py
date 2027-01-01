"""data-platform's `pf`, run at its pin against this group (ADR-0012).

    tst platform prepare              the workspace: the platform at its pin, this group inside it
    tst platform run PF_ARGS...       any pf command, inside the workspace
    tst platform check                the platform's pull-request checks, scoped to this group
    tst platform sync [--check]       pf's generated maps, made at the pin and brought back

The workspace is `.platform/<upstream>` (gitignored; `TST_PLATFORM_DIR` moves it) and is
throwaway. `prepare` does four things:

1. **Checks out the platform.** It clones the one upstream that `vendor.lock.json` marks
   with an `engine` block, checks out its pin, and discards anything a previous run left.
   The platform's environment is kept. It also initialises the platform submodules the
   block lists, which pf's checks read (the AIR catalogue for `pf air gate`).
2. **Exports this group.** It runs `tst export data-platform --platform-kinds-only` into
   the workspace, then commits the export there: the platform reads tracked files.
3. **Syncs the platform's environment** with `uv sync`. The workspace's lock re-resolves,
   because the exported project joins the platform's uv workspace.
4. **Parses each exported dbt project**, so `pf kg` and `pf arch` see the models.

pf is never imported. Only `sync` writes into this repository, and only the files in
`GENERATED`: the maps data-platform commits beside a project and compares in its CI on
a runner with no warehouse. They are listed in `gate.yaml` `paths.generated`.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from tst import export, paths, vendor

GROUP = "trading"
COMMITTER = ["-c", "user.name=tst platform", "-c", "user.email=tst-platform@localhost",
             "-c", "commit.gpgsign=false"]
HIDDEN_ENV = ("VIRTUAL_ENV", "PF_DUCKDB_PATH", "UV_PROJECT_ENVIRONMENT", "DBT_PROFILES_DIR")


@dataclass
class Step:
    name: str
    ok: bool
    detail: str = ""


@dataclass
class Check:
    name: str
    args: list[str]
    required: bool = True
    about: str = ""
    before: list[list[str]] = field(default_factory=list)   # pf commands the check needs first


#: pf's generated maps, made in the workspace and copied back, in the order they are made.
#: The harness maps come first because the architecture map counts them as a feature, and
#: `pf kg build` precedes `pf arch` as in data-platform's `architecture` job. The MDL and the
#: architecture blueprint are projections of a built warehouse, which the platform's CI never
#: compares with a commit, so they stay in the workspace. `{p}` is each project.
GENERATED: tuple[tuple[tuple[str, ...], tuple[tuple[str, ...], ...]], ...] = (
    (("HARNESS.md", "projects/{p}/HARNESS.md"), (("harness", GROUP),)),
    (("projects/{p}/kg/architecture.md",), (("kg", "build", GROUP, "{p}"), ("arch", GROUP, "{p}"))),
)


@dataclass
class Result:
    check: Check
    ok: bool
    output: str = ""
    skipped: str = ""


@dataclass
class Workspace:
    path: Path
    commit: str
    projects: list[str] = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)


def upstream() -> vendor.Upstream:
    engines = [u for u in vendor.load() if u.engine]
    if len(engines) != 1:
        raise SystemExit("platform: vendor.lock.json must mark exactly one upstream with an `engine` "
                         f"block (found {len(engines)})")
    return engines[0]


def workspace_dir(u: vendor.Upstream) -> Path:
    base = os.environ.get("TST_PLATFORM_DIR")
    return (Path(base) if base else paths.root() / ".platform") / u.name


def env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """This repository's environment without the settings that would point the platform here."""
    out = {k: v for k, v in os.environ.items() if k not in HIDDEN_ENV}
    return {**out, **(extra or {})}


def _run(args: list[str], cwd: Path, extra: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(args, cwd=cwd, env=env(extra), capture_output=True, text=True)


def _git(ws: Path, *args: str) -> str:
    r = _run(["git", *args], ws)
    if r.returncode:
        raise RuntimeError(f"git {' '.join(args[:2])} in {ws}: {r.stderr.strip()}")
    return r.stdout.strip()


def _checkout(u: vendor.Upstream, ws: Path) -> None:
    if not (ws / ".git").exists():
        ws.parent.mkdir(parents=True, exist_ok=True)
        r = subprocess.run(["git", "clone", "--quiet", "--filter=blob:none", "--no-checkout", u.url, str(ws)],
                           capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(f"clone of {u.url} failed: {r.stderr.strip()}")
    if _run(["git", "cat-file", "-e", f"{u.commit}^{{commit}}"], ws).returncode:
        _git(ws, "fetch", "--quiet", "origin", u.commit)
    _git(ws, "checkout", "--quiet", "--force", "--detach", u.commit)
    _git(ws, "reset", "--quiet", "--hard", u.commit)
    _git(ws, "clean", "-fdq", "-e", ".venv", "-e", ".tst")
    subs = (u.engine or {}).get("submodules", [])
    if subs:                              # what pf's checks read, such as the AIR catalogue
        _git(ws, "submodule", "update", "--init", "--quiet", "--depth", "1", "--", *subs)


def _sync(ws: Path, python: str) -> Step:
    r = _run(["uv", "sync", "--python", python, "--quiet"], ws)
    return Step("environment", r.returncode == 0, (r.stderr or r.stdout).strip()[-2000:])


def _parse(ws: Path, project: str) -> Step:
    tdir = ws / "groups" / GROUP / "projects" / project / "transform"
    if not (tdir / "dbt_project.yml").exists():
        return Step(f"dbt parse {project}", True, "no dbt project")
    (ws / ".tst").mkdir(exist_ok=True)
    r = _run(["uv", "run", "--no-sync", "dbt", "parse", "--project-dir", str(tdir), "--profiles-dir", str(tdir)],
             ws, {"PF_DUCKDB_PATH": str(ws / ".tst" / f"{project}.duckdb")})
    tail = "\n".join((r.stdout + r.stderr).strip().splitlines()[-12:])
    return Step(f"dbt parse {project}", r.returncode == 0, tail)


def prepare(sync: bool = True) -> Workspace:
    u = upstream()
    ws = workspace_dir(u)
    _checkout(u, ws)
    export.export(ws, GROUP, force=True, platform_kinds_only=True)
    _git(ws, "add", "-A", "--", f"groups/{GROUP}")
    _git(ws, *COMMITTER, "commit", "--quiet", "--no-verify", "--allow-empty",
         "-m", f"workspace: groups/{GROUP} exported by tst platform")
    w = Workspace(ws, u.commit, paths.projects(GROUP))
    if sync:
        w.steps.append(_sync(ws, (u.engine or {}).get("python", "3.12")))
        if w.steps[-1].ok:
            w.steps += [_parse(ws, p) for p in w.projects]
    return w


def pf(w: Workspace, args: list[str], capture: bool = True) -> subprocess.CompletedProcess:
    cli = (upstream().engine or {}).get("cli", "pf")
    cmd = ["uv", "run", "--no-sync", cli, *args]
    if capture:
        return _run(cmd, w.path, {"COLUMNS": "160"})
    return subprocess.run(cmd, cwd=w.path, env=env())


def checks(projects: list[str]) -> list[Check]:
    """The checks data-platform runs on its own pull requests, scoped to this group."""
    out = [Check("group", ["group", "verify", GROUP], about="pf group verify: manifest, lifecycle, readiness"),
           Check("tokens", ["tokens", "--group", GROUP], about="pf tokens: the always-on context budget")]
    for p in projects:
        out += [
            Check(f"ontology {p}", ["check", "--group", GROUP, "--project", p, "--no-impact"],
                  about="pf check: ontology conformance and topology"),
            Check(f"graph {p}", ["kg", "check", GROUP, p, "--strict"], about="pf kg check: the graph is current"),
            Check(f"architecture {p}", ["arch", GROUP, p, "--check"], before=[["kg", "build", GROUP, p]],
                  about="pf kg build, then pf arch --check: the committed architecture map is current"),
            Check(f"air baseline {p}", ["air", "gate", GROUP, p], about="pf air gate: the AI control baseline"),
            # --no-run: Prowler and Trivy are CI's (dora.yml); here the files are judged.
            # --no-record: the audit's provenance chain is data-platform's, never written from here.
            Check(f"dora {p}", ["dora", "audit", GROUP, p, "--no-run", "--no-record"],
                  about="pf dora audit: the DORA evidence matrix, failing only on a breached article"),
        ]
    out.append(Check("harness", ["harness", GROUP, "--check"],
                     about="pf harness --check: the group's and each project's harness maps are current"))
    out.append(Check("loops", ["loop", "audit", "--group", GROUP], required=False,
                     about="pf loop audit: how well loops manage the group (reported, not gated)"))
    return out


def check(w: Workspace | None = None, only: list[str] | None = None) -> list[Result]:
    w = w or prepare()
    results = [Result(Check(s.name, [], about="tst platform prepare"), s.ok, s.detail) for s in w.steps]
    ready = all(s.ok for s in w.steps if s.name == "environment")
    for c in checks(w.projects):
        if only and not any(c.name.startswith(o) for o in only):
            continue
        if not ready:
            results.append(Result(c, False, skipped="the platform environment did not sync"))
            continue
        pre = [pf(w, b) for b in c.before]
        bad = next((r for r in pre if r.returncode), None)
        if bad is not None:
            results.append(Result(c, False, (bad.stdout + bad.stderr).strip()))
            continue
        r = pf(w, c.args)
        results.append(Result(c, r.returncode == 0, (r.stdout + r.stderr).strip()))
    return results


def _commit_in(ws: Path, rels: list[str]) -> None:
    """Track a map in the workspace, so the next one counts it (pf reads the git index)."""
    _git(ws, "add", "--", *rels)
    _git(ws, *COMMITTER, "commit", "--quiet", "--no-verify", "--allow-empty", "-m", "workspace: pf maps")


def sync(w: Workspace, check_only: bool = False) -> list[Step]:
    """Make pf's maps at the pin and bring each back into this repository.

    With `check_only`, compare instead and write nothing: a step fails on a map that is
    missing or stale here.
    """
    steps: list[Step] = []
    group = Path("groups") / GROUP
    root = paths.root()
    for files, commands in GENERATED:
        # A command that names a project runs once per project; one scoped to the group runs
        # once and writes every project's file.
        per_project = any("{p}" in a for c in commands for a in c)
        for p in (w.projects if per_project else [""]):
            rels = sorted({str(group / f.format(p=q)) for f in files for q in ([p] if per_project else w.projects)})
            name = ", ".join(rels)
            runs = [pf(w, [a.format(p=p) for a in c]) for c in commands]
            bad = next((r for r in runs if r.returncode), None)
            if bad is not None:
                steps.append(Step(name, False, (bad.stdout + bad.stderr).strip()))
                continue
            stale = []
            for rel in rels:
                fresh, here = w.path / rel, root / rel
                if not fresh.exists():
                    steps.append(Step(rel, False, "pf wrote no such file"))
                    continue
                if here.exists() and here.read_bytes() == fresh.read_bytes():
                    continue
                stale.append(rel)
                if not check_only:
                    here.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(fresh, here)
            _commit_in(w.path, [r for r in rels if (w.path / r).exists()])
            if check_only and stale:
                steps.append(Step(name, False, "stale or missing here: " + ", ".join(stale)
                                  + "; run `uv run tst platform sync` and commit"))
            else:
                steps.append(Step(name, True, ("written: " + ", ".join(stale)) if stale else "current"))
    return steps


def report(results: list[Result], commit: str) -> str:
    lines = [f"platform checks at data-platform {commit[:12]} (group {GROUP})", ""]
    for r in results:
        mark = "ok  " if r.ok else ("skip" if r.skipped else ("FAIL" if r.check.required else "warn"))
        cmd = f"pf {' '.join(r.check.args)}" if r.check.args else r.check.about
        lines.append(f"  {mark}  {r.check.name:<28} {cmd}")
    for r in results:
        if not r.ok and (r.output or r.skipped):
            lines += ["", f"--- {r.check.name}: {'skipped, ' + r.skipped if r.skipped else 'output'}"]
            lines += [ln for ln in (r.output or "").splitlines() if "VIRTUAL_ENV" not in ln
                      and "hint: Use `--active`" not in ln][-25:]
    return "\n".join(lines)


def failed(results: list[Result]) -> bool:
    return any(not r.ok and (r.check.required or not r.check.args) for r in results)


def split(action: str, args: list[str], no_prepare: bool = False,
          only: list[str] | None = None) -> tuple[list[str], bool, list[str]]:
    """(pf args, no_prepare, only): this command's own flags come before a `--`, pf's after it.
    Without a `--`, `run` passes everything to pf and `check` and `prepare` read their flags."""
    only = list(only or [])
    if "--" in args:
        own, rest = args[:args.index("--")], args[args.index("--") + 1:]
    else:
        own, rest = ([], args) if action == "run" else (args, [])
    it = iter(own)
    for x in it:
        if x == "--no-prepare":
            no_prepare = True
        elif x == "--only":
            only.append(next(it, ""))
        elif x == "--check" and action == "sync":
            only.append("--check")
        else:
            raise SystemExit(f"platform: unknown option {x} (pf's own arguments go after `--`)")
    return rest, no_prepare, only


def main(action: str, args: list[str], no_prepare: bool = False, only: list[str] | None = None) -> int:
    args, no_prepare, only = split(action, args, no_prepare, only)
    if shutil.which("uv") is None:
        raise SystemExit("platform: uv is required (https://docs.astral.sh/uv/)")
    try:
        if action == "prepare":
            w = prepare()
            print(f"platform workspace {w.path} at {w.commit[:12]} with groups/{GROUP} exported")
            for s in w.steps:
                print(f"  {'ok  ' if s.ok else 'FAIL'}  {s.name}" + ("" if s.ok else f"\n{s.detail}"))
            return 0 if all(s.ok for s in w.steps) else 1
        u = upstream()
        w = Workspace(workspace_dir(u), u.commit, paths.projects(GROUP)) if no_prepare else prepare()
        if action == "run":
            if not args:
                raise SystemExit("platform: name the pf command, e.g. `tst platform run -- check`")
            if args[0] == (u.engine or {}).get("cli", "pf"):
                args = args[1:]
            return pf(w, args, capture=False).returncode
        if action == "check":
            results = check(w, only)
            print(report(results, w.commit))
            return 1 if failed(results) else 0
        if action == "sync":
            steps = sync(w, check_only="--check" in only)
            for s in steps:
                print(f"  {'ok  ' if s.ok else 'FAIL'}  {s.name}  {s.detail if s.ok else ''}".rstrip())
                if not s.ok:
                    print("\n".join(s.detail.splitlines()[-25:]))
            return 0 if all(s.ok for s in steps) else 1
    except RuntimeError as e:
        print(f"platform: {e}", file=sys.stderr)
        return 1
    raise SystemExit(f"platform: unknown action {action}")
