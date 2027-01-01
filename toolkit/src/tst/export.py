"""`tst export data-platform`: drop a group into an Atomz-org/data-platform checkout.

This repo is laid out as a data-platform *group* on purpose (docs/integration.md):
`groups/<group>/` with group.yaml, ontology/, okf/, kg/, loops.yaml, tools.yaml, and
`projects/<project>/` with dlt sources using `@annotate`, a dbt project, contracts/,
kg/, decisions/. Export is therefore a copy plus three small patches:

1. the project's pyproject.toml gains the `pf` dependency, so `trading_india._compat`
   delegates `@annotate` to `pf.ontology.annotate` and the platform registry sees
   every resource;
2. its dbt_project.yml gains the platform macro path, if the platform ships one;
3. with `--platform-kinds-only`, kg/graph.json folds this repo's extension kinds
   (Strategy, StrategyCard, Upstream; subclass_of, implements, reads) into platform kinds.

It writes only under `<target>/groups/<group>/`. It never touches the platform's
vendor/ pins or provenance/ audit trail, and never commits: the result is a working
tree for a reviewed data-platform PR (`pf check`, `pf group verify <group>`).
"""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from tst import paths
from tst.kg.build import EXT_EDGE_KINDS, EXT_NODE_KINDS

EXCLUDE_DIRS = {"data", "target", "logs", "dbt_packages", ".venv", "__pycache__", ".pytest_cache",
                "dlt_pipelines", ".ruff_cache"}
EXCLUDE_SUFFIX = {".duckdb", ".duckdb.wal", ".pyc"}
PLATFORM_MACROS = "../../../../../platform/dbt/macros"


@dataclass
class Plan:
    target: Path
    copies: list[str] = field(default_factory=list)
    patches: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    next_steps: list[str] = field(default_factory=list)


def _ignore(directory: str, names: list[str]) -> set[str]:
    out = {n for n in names if n in EXCLUDE_DIRS or any(n.endswith(s) for s in EXCLUDE_SUFFIX)}
    # demo research records stay here; real-data ledgers travel with the project
    if Path(directory).name == "research":
        out |= {n for n in names if n == "synthetic"}
    # a data-science module's upstreams are this machine's pinned clones, never the group's
    if Path(directory).name == "data-science":
        out |= {n for n in names if n == "vendor"}
    return out


def _list_end(text: str, start: int) -> int:
    """Index of the `]` closing the TOML array opened just before `start`; brackets inside
    quoted strings (`"dlt[duckdb]>=1.4"`) and comments don't count."""
    quote, i = "", start
    while i < len(text):
        c = text[i]
        if quote:
            quote = "" if c == quote else quote
        elif c in "\"'":
            quote = c
        elif c == "#":
            i = text.find("\n", i)
            if i < 0:
                break
        elif c == "]":
            return i
        i += 1
    raise ValueError("unterminated dependencies array")


def _patch_pyproject(text: str) -> tuple[str, bool]:
    m = re.search(r"^dependencies\s*=\s*\[", text, re.M)
    if not m:
        return text, False
    end = _list_end(text, m.end())
    body = text[m.end():end]
    if re.search(r'["\']pf["\']', body):
        return text, False
    body = body.rstrip()
    new = '\n    "pf",' + (body if body.startswith("\n") else "\n    " + body.strip())
    return text[:m.end()] + new + "\n" + text[end:], True


def _patch_dbt_project(text: str) -> tuple[str, bool]:
    if PLATFORM_MACROS in text:
        return text, False
    m = re.search(r"^macro-paths:\s*\[([^\]]*)\]", text, re.M)
    if m:
        items = [x.strip() for x in m.group(1).split(",") if x.strip()]
        items.append(f'"{PLATFORM_MACROS}"')
        return text[:m.start()] + f"macro-paths: [{', '.join(items)}]" + text[m.end():], True
    m = re.search(r"^macro-paths:\s*\n((?:\s+-\s.*\n)+)", text, re.M)
    if m:
        return text[:m.end()] + f'  - "{PLATFORM_MACROS}"\n' + text[m.end():], True
    return text + f'\nmacro-paths: ["macros", "{PLATFORM_MACROS}"]\n', True


def fold_kinds(graph: dict) -> dict:
    for n in graph["nodes"]:
        if n["kind"] in EXT_NODE_KINDS:
            n["props"]["tst_kind"] = n["kind"]
            n["kind"] = EXT_NODE_KINDS[n["kind"]]
    for e in graph["edges"]:
        if e["kind"] in EXT_EDGE_KINDS:
            e["props"]["tst_kind"] = e["kind"]
            e["kind"] = EXT_EDGE_KINDS[e["kind"]]
    graph.get("schema", {}).pop("extensions", None)
    return graph


def export(target: Path, group: str = "trading", dry_run: bool = False, force: bool = False,
           platform_kinds_only: bool = False) -> Plan:
    target = target.resolve()
    plan = Plan(target)
    if not (target / "platform" / "src" / "pf").exists() or not (target / "groups").exists():
        raise SystemExit(f"{target} does not look like a data-platform checkout "
                         "(expected platform/src/pf and groups/)")
    src = paths.group_dir(group)
    dst = target / "groups" / group
    if dst.exists() and not force:
        raise SystemExit(f"{dst} exists; re-run with --force to replace it (it is a git working "
                         "tree: review the diff before committing)")
    plan.copies.append(f"{paths.rel(src)}/ -> {dst.relative_to(target)}/")
    if not dry_run:
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(src, dst, ignore=_ignore)
    platform_macros = (target / "platform" / "dbt" / "macros").exists()
    for proj in paths.projects(group):
        pdst = dst / "projects" / proj
        psrc = paths.project_dir(group, proj)
        text, changed = _patch_pyproject((psrc / "pyproject.toml").read_text(encoding="utf-8"))
        if changed:
            plan.patches.append(f"{proj}/pyproject.toml: + dependency pf")
            if not dry_run:
                (pdst / "pyproject.toml").write_text(text, encoding="utf-8")
        dbtp = psrc / "transform" / "dbt_project.yml"
        if platform_macros and dbtp.exists():
            text, changed = _patch_dbt_project(dbtp.read_text(encoding="utf-8"))
            if changed:
                plan.patches.append(f"{proj}/transform/dbt_project.yml: + platform macro path")
                if not dry_run:
                    (pdst / "transform" / "dbt_project.yml").write_text(text, encoding="utf-8")
        gj = psrc / "kg" / "graph.json"
        if platform_kinds_only and gj.exists():
            plan.patches.append(f"{proj}/kg/graph.json: extension kinds folded into platform kinds")
            if not dry_run:
                g = fold_kinds(json.loads(gj.read_text(encoding="utf-8")))
                (pdst / "kg" / "graph.json").write_text(json.dumps(g, indent=1) + "\n", encoding="utf-8")
    owner = (paths.load_yaml(src / "group.yaml").get("owner") or {}).get("contact", "")
    if "@" in str(owner) and not str(owner).startswith("http"):
        plan.warnings.append("group.yaml owner.contact looks like a personal address; use a team channel")
    plan.next_steps = [
        f"cd {target}",
        "uv sync                      # picks up groups/*/projects/* as workspace members",
        "uv run pf check             # ontology + layout against platform concepts.yaml",
        f"uv run pf group verify {group}",
        f"uv run pf kg build {group} {paths.projects(group)[0] if paths.projects(group) else '<project>'}",
        "git checkout -b feat/add-trading-group && git add groups/" + group,
        "open a PR; the platform's own pr-report grades it",
    ]
    return plan


def render(plan: Plan, dry_run: bool) -> str:
    lines = [f"{'Would export' if dry_run else 'Exported'} to {plan.target}:"]
    lines += [f"  copy   {c}" for c in plan.copies]
    lines += [f"  patch  {p}" for p in plan.patches]
    lines += [f"  warn   {w}" for w in plan.warnings]
    lines += ["", "Next:"] + [f"  {s}" for s in plan.next_steps]
    return "\n".join(lines)
