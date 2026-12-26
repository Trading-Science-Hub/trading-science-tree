"""PR size and stacked PRs (CLAUDE.md rule 9).

A PR changes at most `gate.yaml` `pr.max_files` files that a person writes. A file the repo
regenerates (`gate.yaml` `paths.generated`) ships with the file it comes from and is not
counted, unless `pr.count_generated` is true. A bigger change ships as a stack: the first
PR targets the base branch, each next PR targets the branch of the one below it, and every
PR is one logical unit that a reviewer can read on its own.

    tst pr size [--base REF] [--head REF]
    tst pr stack plan [--base REF] [--head REF] [--json] [--bodies DIR]
    tst pr stack build --prefix NAME [--base REF] [--head REF] [--bodies DIR] [--force]

How a change is split:
1. Every file goes to the first of LAYERS that matches it. LAYERS run in dependency order,
   so a PR only builds on PRs below it.
2. Within a layer, files group by the largest folder whose files fit in one PR. A test
   `test_x.py` joins the folder that holds `x.py`.
3. Folders pack into as few PRs as the limit allows. A PR never mixes layers.
4. A regenerated file rides in the PR that holds its source: CLAUDE.md for the agent files,
   .mcp.json for the MCP configs, the ontology for the OKF bundle, a skill for its mirror.
   The graph, the context cards and STATE.md summarise the whole change, so they ride in
   the last PR.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path, PurePosixPath

from tst import attribution, gate, paths

P = "groups/*/projects/*"
# (layer, what it is, patterns). A pattern starting with "/" is anchored at the repo root;
# any other pattern follows paths.matches (a bare name matches at any depth).
LAYERS: list[tuple[str, str, list[str]]] = [
    ("workspace and policy",
     "The uv workspace and lock file, the path policy and research criteria (`gate.yaml`), "
     "the upstream pins and the repository metadata. Everything else builds on these.",
     ["/pyproject.toml", "/uv.lock", "/.python-version", "/.gitignore", "/.graphifyignore",
      "/.env.example", "/LICENSE", "/NOTICE", "/gate.yaml", "/vendor.lock.json"]),
    ("toolkit",
     "The `tst` CLI: gate, agent sync, PR report, knowledge graph, ontology, vendor, export "
     "and MCP server. Platform code that every group and project uses.",
     ["toolkit/**"]),
    ("group and ontology",
     "The group: its business rules, loops, tools, evals and ontology, with the OKF bundle "
     "generated from the ontology.",
     ["groups/*/ontology/**", "groups/*/okf/**", "groups/*/evals/**", "groups/*/group.yaml",
      "groups/*/loops.yaml", "groups/*/tools.yaml", "groups/*/CLAUDE.md"]),
    ("project package",
     "The project's package, configuration and contracts, and the pipeline that runs its "
     "stages.",
     [f"{P}/pyproject.toml", f"{P}/CLAUDE.md", f"{P}/config/**", f"{P}/contracts/**",
      f"{P}/src/*/*.py"]),
    ("ingest",
     "dlt sources. Each resource names its ontology concept and its column roles.",
     [f"{P}/src/*/sources/**"]),
    ("dbt project",
     "dbt setup that the models use: the project and profiles, macros, seeds and utility "
     "models.",
     [f"{P}/transform/*", f"{P}/transform/macros/**", f"{P}/transform/seeds/**",
      f"{P}/transform/models/utils/**"]),
    ("dbt staging",
     "One staging model per raw table: names, types and column roles, no business logic.",
     [f"{P}/transform/models/staging/**"]),
    ("dbt intermediate", "Joins and derived fields that more than one mart shares.",
     [f"{P}/transform/models/intermediate/**"]),
    ("dbt marts",
     "The marts that the science, the strategies, the portfolio review and the semantic "
     "layer read.",
     [f"{P}/transform/models/marts/**"]),
    ("semantic layer",
     "MetricFlow semantic models and metrics over the marts; a non-additive role is never "
     "summed.",
     [f"{P}/transform/models/semantic/**"]),
    ("dbt tests and exposures", "Singular data tests and the exposures that name each mart's "
     "consumers.", [f"{P}/transform/**"]),
    ("data science",
     "Labels, classifiers, volatility, regimes, hedge ratios and portfolio construction.",
     [f"{P}/src/*/science/**"]),
    ("strategies and backtest",
     "Strategy specs and the backtest engine they run on: next-open fills, costs always on.",
     [f"{P}/src/*/strategies/**", f"{P}/src/*/backtest/**"]),
    ("research loop", "The pre-registered validation loop, its ledger and the proposer.",
     [f"{P}/src/*/loop/**"]),
    ("portfolio review",
     "`tst portfolio review`: the read-only numbers behind the hedge-fund-manager memo.",
     [f"{P}/src/*/portfolio/**"]),
    ("project code", "Other project code.", [f"{P}/src/**"]),
    ("project tests", "The project's tests.", [f"{P}/tests/**"]),
    ("research record",
     "What the research loop recorded: leads, strategy cards, the ledger and the sealed "
     "hold-out.",
     [f"{P}/research/**"]),
    ("decisions", "Architecture decision records.", [f"{P}/decisions/**"]),
    ("project (other)", "Other group and project files.", [f"{P}/**", "groups/**"]),
    ("agent context",
     "CLAUDE.md and the agent setup: subagents, skills, MCP servers and loops. Every other "
     "agent's context file is regenerated from CLAUDE.md.",
     ["/CLAUDE.md", "/agents.yaml", "/.mcp.json", "/LOOP.md", ".claude/**"]),
    ("ci", "GitHub workflows and repository automation.", [".github/**", ".githooks/**"]),
    ("docs", "The README and the guides.", ["/README.md", "docs/**", "integration/**"]),
    ("other", "Everything else.", ["**"]),
]

# A generated file rides with the last PR that holds one of its sources.
GENERATED_WITH: list[tuple[tuple[str, ...], tuple[str, ...]]] = [
    (("/AGENTS.md", "/GEMINI.md", "/QWEN.md", "/GROK.md", "/KIWI.md", "/OLLAMA.md",
      ".github/copilot-instructions.md", ".ollama/Modelfile"), ("/CLAUDE.md", "/agents.yaml")),
    ((".gemini/**", ".qwen/**", ".cursor/**", ".vscode/**"), ("/.mcp.json",)),
    (("groups/*/okf/**",), ("groups/*/ontology/**",)),
]
MIRRORS = ((".agents/skills/", ".claude/skills/"),)   # mirror prefix -> source prefix


def _match(path: str, pattern: str) -> bool:
    if pattern.startswith("/"):
        return bool(paths._glob_re(pattern[1:]).match(path))  # noqa: SLF001
    return paths.matches(path, pattern)


def policy() -> dict:
    doc = paths.load_yaml(paths.root() / "gate.yaml")
    cfg = (doc.get("pr") if isinstance(doc, dict) else None) or {}
    return {"max_files": int(cfg.get("max_files", 10)),
            "count_generated": bool(cfg.get("count_generated", False))}


# ------------------------------------------------------------------- size ----
@dataclass
class Size:
    limit: int
    counted: list[str]
    regenerated: list[str]

    @property
    def over(self) -> bool:
        return len(self.counted) > self.limit

    def line(self) -> str:
        free = f", {len(self.regenerated)} regenerated file(s) ride free" if self.regenerated else ""
        return f"{len(self.counted)} of at most {self.limit} file(s){free}"


def count(files: list[str]) -> Size:
    pol = policy()
    gen = [] if pol["count_generated"] else gate.rules().get("generated", [])
    regenerated = [f for f in files if paths.first_match(f, gen)]
    return Size(pol["max_files"], [f for f in files if f not in regenerated], regenerated)


def size(base: str, head: str = "HEAD") -> Size:
    return count([p for _, p in paths.changed_files(base, head)])


# ------------------------------------------------------------------- plan ----
@dataclass
class Stack:
    index: int
    layer: str
    about: str
    groups: dict[str, list[str]]          # folder (unit) -> its files in this PR
    riding: list[str] = field(default_factory=list)
    branch: str = ""

    @property
    def files(self) -> list[str]:
        return sorted(f for fs in self.groups.values() for f in fs)

    @property
    def title(self) -> str:
        names = [_label(u, fs) for u, fs in self.groups.items()]
        names = [n.removeprefix(self.layer).strip() for n in names if n]
        text = ", ".join(dict.fromkeys(n for n in names if n))
        if not text:
            return self.layer
        return f"{self.layer} {text}" if text.startswith("(") else f"{self.layer}: {text}"


def _label(unit: str, files: list[str]) -> str:
    """A folder's name for a PR title: the deepest folder its files share."""
    key, _, chunk = unit.partition(" (")
    chunk = f" ({chunk}" if chunk else ""
    if not key:                                   # the whole layer: the layer names it
        return chunk.strip()
    if key.endswith("/*") and len(files) <= 4:    # a few loose files: name them
        return ", ".join(PurePosixPath(f).name for f in files) + chunk
    own = [f for f in files if not PurePosixPath(f).name.startswith("test_")] or files
    common = os.path.commonpath([str(PurePosixPath(f).parent) for f in own])
    return (PurePosixPath(common).name if common not in ("", ".") else "root files") + chunk


def _layer(path: str) -> int:
    for i, (_, _, pats) in enumerate(LAYERS):
        if any(_match(path, p) for p in pats):
            return i
    return len(LAYERS) - 1


def _units(files: list[str], limit: int) -> dict[str, list[str]]:
    """A layer's files, grouped by the shallowest folder whose files fit in one PR."""
    out: dict[str, list[str]] = defaultdict(list)
    for f in files:
        parts = PurePosixPath(f).parts[:-1]
        key = "/".join(parts) + "/*"                 # its own folder's files, if nothing fits
        for depth in range(len(parts) + 1):
            d = "/".join(parts[:depth])
            if sum(1 for g in files if not d or g.startswith(d + "/")) <= limit:
                key = d
                break
        out[key].append(f)
    return out


def _pair_tests(units: dict[tuple[int, str], list[str]], limit: int) -> None:
    """Move `test_x.py` into the unit that holds `x.py`, when it still fits."""
    home = {}
    for key, fs in units.items():
        for f in fs:
            stem = PurePosixPath(f).stem
            if not stem.startswith("test_") and stem not in ("__init__", "conftest"):
                home.setdefault(stem, key)
    for key, fs in list(units.items()):
        for f in [f for f in fs if PurePosixPath(f).name.startswith("test_")]:
            target = home.get(PurePosixPath(f).stem.removeprefix("test_"))
            if target and target != key and len(units[target]) < limit:
                fs.remove(f)
                units[target].append(f)


def _pack(units: dict[str, list[str]], limit: int) -> list[dict]:
    """First-fit decreasing: as few PRs as the limit allows; a big folder is chunked."""
    chunks = []
    for key, fs in units.items():
        fs = sorted(fs)
        n = (len(fs) + limit - 1) // limit
        per = (len(fs) + n - 1) // n                  # balanced: 11 files -> 6 + 5, not 10 + 1
        for i in range(n):
            chunks.append((key if n == 1 else f"{key} ({i + 1}/{n})", fs[i * per:(i + 1) * per]))
    bins: list[dict] = []
    for key, fs in sorted(chunks, key=lambda c: (-len(c[1]), c[1][0])):
        for b in bins:
            if sum(map(len, b.values())) + len(fs) <= limit:
                b[key] = fs
                break
        else:
            bins.append({key: fs})
    bins = [dict(sorted(b.items(), key=lambda kv: kv[1][0])) for b in bins]
    return sorted(bins, key=lambda b: min(f for fs in b.values() for f in fs))


def _source_stack(path: str, stacks: list[Stack]) -> Stack:
    for mirror, source in MIRRORS:
        if path.startswith(mirror):
            twin = source + path[len(mirror):]
            for s in stacks:
                if twin in s.files:
                    return s
    for gens, sources in GENERATED_WITH:
        if any(_match(path, g) for g in gens):
            hits = [s for s in stacks if any(_match(f, p) for f in s.files for p in sources)]
            if hits:
                return hits[-1]
    return stacks[-1]


def plan_files(sz: Size) -> list[Stack]:
    by_layer: dict[int, list[str]] = defaultdict(list)
    for f in sz.counted:
        by_layer[_layer(f)].append(f)
    units: dict[tuple[int, str], list[str]] = {}
    for li, fs in by_layer.items():
        for key, ufs in _units(fs, sz.limit).items():
            units[(li, key)] = ufs
    _pair_tests(units, sz.limit)
    stacks: list[Stack] = []
    for li in sorted({li for li, _ in units}):
        layer_units = {k: v for (lj, k), v in units.items() if lj == li and v}
        for b in _pack(layer_units, sz.limit):
            name, about, _ = LAYERS[li]
            stacks.append(Stack(len(stacks) + 1, name, about, b))
    if not stacks:
        stacks = [Stack(1, "regenerated", "Files regenerated from sources already merged.", {})]
    for g in sz.regenerated:
        _source_stack(g, stacks).riding.append(g)
    return stacks


def plan(base: str, head: str = "HEAD") -> tuple[Size, list[Stack]]:
    sz = size(base, head)
    return sz, plan_files(sz)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:48].rstrip("-")


def name_branches(stacks: list[Stack], prefix: str) -> None:
    for s in stacks:
        s.branch = f"{prefix}/{s.index:02d}-{_slug(s.title)}"


# ------------------------------------------------------------- markdown ----
def plan_markdown(stacks: list[Stack], base: str, head: str) -> str:
    out = [f"**{len(stacks)} stacked PR(s)** for `{head}` against `{base}`. Open them in this "
           "order; each targets the branch of the one before it.", "",
           "| # | PR | targets | files | + regenerated |", "|---:|---|---|---:|---:|"]
    for s in stacks:
        target = stacks[s.index - 2].branch or f"#{s.index - 1}" if s.index > 1 else base
        name = f"`{s.branch}`<br>{s.title}" if s.branch else s.title
        out.append(f"| {s.index} | {name} | `{target}` | {len(s.files)} | {len(s.riding) or ''} |")
    return "\n".join(out) + "\n"


def pr_body(s: Stack, stacks: list[Stack], base: str, head: str) -> str:
    n = len(stacks)
    target = stacks[s.index - 2].branch if s.index > 1 else base
    nxt = f"`{stacks[s.index].branch}` builds on it" if s.index < n else "it is the top of the stack"
    out = [f"> **Stack {s.index} of {n}**, split from `{head}` (CLAUDE.md rule 9: at most "
           f"{policy()['max_files']} files a PR). This PR targets `{target}`; {nxt}. Merge from the "
           "bottom up with a merge commit, not a squash, and delete each branch as it merges; GitHub "
           "then retargets the PR above it.", "",
           f"## {s.title}", "", f"**{s.layer}.** {s.about}", "",
           "### Files", ""]
    for u, fs in s.groups.items():
        out.append(f"**{_label(u, fs) or s.layer}**")
        out += [f"- `{f}`" for f in fs] + [""]
    if s.riding:
        out += [f"Regenerated, riding with their source ({len(s.riding)}, not counted):", ""]
        out += [f"- `{f}`" for f in sorted(s.riding)] + [""]
    out += ["### Where it sits", "", "| # | PR | layer | files |", "|---:|---|---|---:|"]
    for t in stacks:
        mark = "**→**" if t.index == s.index else ""
        out.append(f"| {mark} {t.index} | `{t.branch}` | {t.layer} | {len(t.files)} |")
    below = ", ".join(dict.fromkeys(t.layer for t in stacks[:s.index - 1])) or "nothing but the base branch"
    above = ("Later PRs in the stack use it, so a change asked for here may move code above it."
             if s.index < n else "Nothing in the stack builds on it.")
    out += ["", "### How to review", "",
            f"Read it as one {s.layer} change. It builds on {below}. {above}", ""]
    return "\n".join(out)


# ------------------------------------------------------------------ build ----
def _run(args: list[str], env: dict, stdin: str | None = None) -> str:
    res = subprocess.run(args, cwd=paths.root(), env=env, input=stdin, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"{' '.join(args[:3])} failed: {res.stderr.strip()}")
    return res.stdout.strip()


def build(base: str, head: str, prefix: str, force: bool = False) -> list[Stack]:
    """Create one branch per stack, each a commit on the one below; nothing is checked out."""
    sz, stacks = plan(base, head)
    name_branches(stacks, prefix)
    for s in stacks:
        exists = paths.git("rev-parse", "--verify", "--quiet", f"refs/heads/{s.branch}", check=False)
        if exists.strip() and not force:
            raise RuntimeError(f"branch {s.branch} exists; pass --force to move it")
    tree_at = {}
    for entry in paths.git("ls-tree", "-r", "-z", "--full-tree", head).split("\0"):
        if entry:
            meta, path = entry.split("\t", 1)
            mode, _, oid = meta.split(" ")
            tree_at[path] = (mode, oid)
    parent = paths.git("merge-base", base, head).strip()
    with tempfile.TemporaryDirectory() as d:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(d) / "index")}
        _run(["git", "read-tree", parent], env)
        for s in stacks:
            files = s.files + s.riding
            adds = [f"{tree_at[f][0]} {tree_at[f][1]}\t{f}" for f in files if f in tree_at]
            gone = [f for f in files if f not in tree_at]
            if adds:
                _run(["git", "update-index", "-z", "--index-info"], env, "\0".join(adds) + "\0")
            if gone:
                _run(["git", "update-index", "--force-remove", "--", *gone], env)
            tree = _run(["git", "write-tree"], env)
            riding = f"; {len(s.riding)} regenerated file(s) ride with their source" if s.riding else ""
            msg = (f"{s.title}\n\nStack {s.index} of {len(stacks)}, split from {head} by "
                   f"`tst pr stack build` (CLAUDE.md rule 9).\n{s.about}\n"
                   f"{len(s.files)} file(s){riding}.\n\n{attribution.CO_AUTHOR}\n")
            parent = _run(["git", "commit-tree", tree, "-p", parent, "-F", "-"], env, msg)
            paths.git("update-ref", f"refs/heads/{s.branch}", parent)
    if paths.git("rev-parse", f"{parent}^{{tree}}").strip() != paths.git("rev-parse", f"{head}^{{tree}}").strip():
        raise RuntimeError("the stack does not add up to head; branches were left for inspection")
    return stacks


# -------------------------------------------------------------------- cli ----
def main(action: str, base: str, head: str, prefix: str | None = None, as_json: bool = False,
         bodies: str | None = None, force: bool = False) -> int:
    if action == "size":
        sz = size(base, head)
        verdict = "over the limit" if sz.over else "ok"
        print(f"PR size: {sz.line()}: {verdict} (CLAUDE.md rule 9)")
        if sz.over:
            print(f"Split it into stacked PRs: uv run tst pr stack plan --base {base}")
        return 1 if sz.over else 0
    if action == "build":
        if not prefix:
            print("tst pr stack build needs --prefix, e.g. stack/my-change")
            return 2
        stacks = build(base, head, prefix, force=force)
    else:
        sz, stacks = plan(base, head)
        name_branches(stacks, prefix or "stack/" + _slug(head.rsplit("/", 1)[-1]))
    if bodies:
        out = Path(bodies)
        out.mkdir(parents=True, exist_ok=True)
        for s in stacks:
            (out / f"{s.index:02d}.md").write_text(pr_body(s, stacks, base, head), encoding="utf-8")
    if as_json:
        print(json.dumps([asdict(s) | {"title": s.title, "files": s.files} for s in stacks], indent=2))
    else:
        print(plan_markdown(stacks, base, head))
    return 0
