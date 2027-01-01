"""The RAG's corpus: the desk's research record, as point-in-time documents.

A document is one file, or one part of a file, with the moment it became known:

- a file tracked in this repository is dated by the last commit that changed it. A file
  changed in the working tree but not yet committed is dated by that change (its
  modification time), which is after every commit;
- a file from a pinned upstream is dated by the later of two times: the pinned commit,
  and the first commit of this repository that pinned it. The desk could not have read
  it before both.

Retrieval filters on that date. A question asked `as_of` a day sees only what the desk
knew by then (rule 4's no-look-ahead, applied to text). The corpus is conservative: it
indexes each file's text at HEAD, so a file edited after the day is left out, not
rewound.

What is in it, and what never is:

- **knowledge**, the default scope: the strategy cards, the desk's rules and docs, the
  decisions, the leads, the ontology bundle, the agents' playbooks, and each research
  card up to its `## Results`. The scout, designer and analyst write before any result
  exists (rule 3), so nothing in this scope reports one;
- **results**, opt-in: each research card's results and STATE.md, for the quant, the
  portfolio manager and the head of desk;
- **never**: whatever `module.yaml` lists under `never_reads` (the sealed hold-out, the
  ledger, the Kite and IndianAPI snapshots, the portfolio review, the warehouse,
  secrets), and any file git does not track. The check runs on every candidate path,
  whatever source offers it.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

import yaml
from trading_india import catalog

MODULE_DIR = catalog.PROJECT_DIR / "data-science"
GROUP_DIR = catalog.PROJECT_DIR.parents[1]
SCOPES = ("knowledge", "results")
RESULTS_HEADING = re.compile(r"(?m)^## Results\s*$")


@dataclass(frozen=True)
class Source:
    name: str
    root: str                     # repo | group | project | vendor:<upstream>
    patterns: tuple[str, ...]     # gitignore-style globs under that root
    label: str
    scope: str = "knowledge"
    optional: bool = False        # indexed only when asked for by name


SOURCES: tuple[Source, ...] = (
    Source("cards", "vendor:awesome-claude-trading", ("strategies/*/*.md",),
           "strategy cards (awesome-claude-trading)"),
    Source("rules", "repo", ("CLAUDE.md", "LOOP.md", "gate.yaml"), "the repository's rules"),
    Source("rules", "group", ("CLAUDE.md",), "the group's rules"),
    Source("rules", "project", ("CLAUDE.md",), "the project's rules"),
    Source("docs", "repo", ("README.md", "docs/*.md"), "the desk's documentation"),
    Source("docs", "project", ("data-science/README.md",), "the data-science module"),
    Source("decisions", "project", ("decisions/ADR-*.md",), "architecture decisions"),
    Source("leads", "project", ("research/leads/*.md",), "research leads"),
    Source("research", "project", ("research/{mode}/cards/*/rev-*.md",),
           "pre-registered research cards"),
    Source("ontology", "group", ("okf/**/*.md",), "the ontology bundle"),
    Source("playbooks", "repo", (".claude/skills/*/SKILL.md", ".claude/agents/*.md"),
           "the agents' skills and roles"),
    Source("state", "repo", ("STATE.md",), "the desk's state", scope="results"),
    Source("mentor", "vendor:trading-rag-mentor", ("data/transcripts/**/*.txt",),
           "momentum and price-action transcripts (trading-rag-mentor)", optional=True),
)


@dataclass(frozen=True)
class Document:
    doc_id: str          # "<source>:<repo path>", plus "#results" for a card's results
    source: str
    path: str            # repo-relative, for citations
    title: str
    text: str
    as_of: str           # UTC, "YYYY-MM-DDTHH:MM:SSZ": when the desk could first know it
    scope: str = "knowledge"
    synthetic: bool = False   # its numbers come from the synthetic data mode
    first_line: int = 1       # the file line `text` starts on


# ------------------------------------------------------------------ globs ----
@lru_cache(maxsize=256)
def _glob(pattern: str) -> re.Pattern:
    """gitignore-style: `**` spans directories, `*` and `?` stay inside one."""
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out) + r"\Z")


def matches(path: str, pattern: str) -> bool:
    return bool(_glob(pattern).match(path))


@lru_cache(maxsize=1)
def never_reads() -> tuple[str, ...]:
    """The module's `never_reads`, as patterns relative to the project directory."""
    m = yaml.safe_load((MODULE_DIR / "module.yaml").read_text(encoding="utf-8")) or {}
    patterns = tuple(m.get("never_reads") or ())
    if not patterns:
        raise RuntimeError("data-science/module.yaml has no never_reads; refusing to build a corpus")
    return patterns


def denied(path: Path) -> bool:
    """True when the module may never read `path`, matched from the project and the repo."""
    p = path.resolve()
    rels = [p.relative_to(base).as_posix() for base in (catalog.PROJECT_DIR, catalog.REPO_ROOT)
            if p.is_relative_to(base)]
    return any(matches(r, pattern) for pattern in never_reads() for r in rels)


# ------------------------------------------------------------------- git -----
def _git(*args: str, cwd: Path) -> str:
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else ""


def _utc(stamp: str) -> str:
    return datetime.fromisoformat(stamp.strip()).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def tracked(repo: Path) -> list[str]:
    """Files git tracks under `repo` (skip-worktree entries of a sparse clone included)."""
    return [p for p in _git("ls-files", "-z", cwd=repo).split("\0") if p]


def _mtime(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def last_changed(repo: Path, rel_paths: list[str]) -> dict[str, str]:
    """Each path's last commit time (UTC). A path changed in the working tree is dated by its
    modification time, or its last commit if that is later: after every commit, so no past
    question sees the change, and the same from one call to the next, so the corpus's
    fingerprint holds still while nothing is edited."""
    out: dict[str, str] = {}
    if not rel_paths:
        return out
    stamp = ""
    for line in _git("log", "--no-renames", "--format=@@%cI", "--name-only", "--", *rel_paths,
                     cwd=repo).splitlines():
        if line.startswith("@@"):
            stamp = _utc(line[2:])
        elif line and line not in out and stamp:
            out[line] = stamp
    for line in _git("status", "--porcelain", "--", *rel_paths, cwd=repo).splitlines():
        p = line[3:].strip().strip('"')
        if (repo / p).exists():
            out[p] = max(out.get(p, ""), _mtime(repo / p))
    for p in rel_paths:
        out.setdefault(p, _mtime(repo / p) if (repo / p).exists() else _now())
    return out


@lru_cache(maxsize=16)
def _lock() -> dict[str, dict]:
    lock = catalog.REPO_ROOT / "vendor.lock.json"
    if not lock.exists():
        return {}
    return {u["name"]: u for u in json.loads(lock.read_text(encoding="utf-8")).get("upstreams", [])
            if "name" in u and "path" in u and "commit" in u}


def upstream_dir(name: str) -> Path | None:
    u = _lock().get(name)
    if u is None:
        return None
    if u["path"].startswith("vendor/"):
        return catalog.VENDOR_DIR / name          # honours TST_VENDOR_DIR, as the ingest does
    return catalog.REPO_ROOT / u["path"]


def upstream_as_of(name: str) -> str:
    """The later of the pinned commit's time and the first commit here that pinned it."""
    u, d = _lock().get(name), upstream_dir(name)
    if u is None or d is None:
        return _now()
    times = []
    committed = _git("log", "-1", "--format=%cI", u["commit"], cwd=d).strip()
    if committed:
        times.append(_utc(committed))
    pinned = _git("log", "--reverse", "--format=%cI", f"-S{u['commit']}", "--", "vendor.lock.json",
                  cwd=catalog.REPO_ROOT).splitlines()
    times.append(_utc(pinned[0]) if pinned else _now())
    return max(times)


# ------------------------------------------------------------- documents ----
def _title(text: str, fallback: str) -> str:
    m = re.search(r"(?m)^#\s+(.+?)\s*$", text)
    return m.group(1).strip() if m else fallback


def _frontmatter(text: str) -> tuple[dict, str, int]:
    """(front matter, body, the body's first line) for a file that starts with `---`."""
    if not text.startswith("---\n"):
        return {}, text, 1
    end = text.find("\n---\n", 4)
    if end < 0:
        return {}, text, 1
    try:
        meta = yaml.safe_load(text[4:end]) or {}
    except yaml.YAMLError:
        return {}, text, 1
    return (meta if isinstance(meta, dict) else {}), text[end + 5:], text[:end + 5].count("\n") + 1


def _documents(source: Source, path: Path, rel: str, as_of: str, mode: str) -> list[Document]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    meta, body, first = _frontmatter(raw)
    # a markdown file is titled by its first heading; a YAML comment is no heading
    title = str(meta.get("title") or (_title(body, path.stem.replace("-", " ")) if path.suffix == ".md"
                                      else path.name))
    if meta.get("description"):
        # the description lives in the front matter, so the document cites the file's top
        # ("Role unit_price — …" for an ontology entry, "<skill title> — …" for a playbook)
        lead = f"{meta['type']} {title}" if meta.get("type") else title
        body, first = f"{lead} — {meta['description']}\n\n{body}", 1
    synthetic = source.name in ("research", "state") and mode == "synthetic"
    doc_id = f"{source.name}:{rel}"
    if source.name == "research":
        cut = RESULTS_HEADING.search(body)
        if cut:
            results_line = first + body[:cut.start()].count("\n")
            return [Document(doc_id, source.name, rel, title, body[:cut.start()].rstrip() + "\n",
                             as_of, "knowledge", synthetic, first),
                    Document(doc_id + "#results", source.name, rel, f"{title} — results",
                             body[cut.start():], as_of, "results", synthetic, results_line)]
    return [Document(doc_id, source.name, rel, title, body, as_of, source.scope, synthetic, first)]


def _candidates(source: Source, mode: str) -> tuple[Path, list[str], str | None]:
    """(root directory, matching tracked paths under it, upstream as_of or None)."""
    kind, _, upstream = source.root.partition(":")
    if kind == "vendor":
        d = upstream_dir(upstream)
        if d is None or not (d / ".git").exists():
            return Path(), [], None
        root, fixed = d, upstream_as_of(upstream)
    else:
        root = {"repo": catalog.REPO_ROOT, "group": GROUP_DIR, "project": catalog.PROJECT_DIR}[kind]
        fixed = None
    patterns = [p.format(mode=mode) for p in source.patterns]
    if kind == "vendor":
        files = tracked(root)
    else:
        prefix = root.relative_to(catalog.REPO_ROOT).as_posix()
        prefix = "" if prefix == "." else prefix + "/"
        files = [f[len(prefix):] for f in tracked(catalog.REPO_ROOT) if f.startswith(prefix)]
    hits = sorted(f for f in files if any(matches(f, p) for p in patterns) and (root / f).is_file())
    return root, hits, fixed


def load(include: tuple[str, ...] = (), mode: str | None = None) -> list[Document]:
    """Every document of every source, optional sources only when named in `include`."""
    mode = mode or catalog.data_mode()
    unknown = set(include) - {s.name for s in SOURCES if s.optional}
    if unknown:
        raise ValueError(f"not an optional source: {', '.join(sorted(unknown))}")
    docs: list[Document] = []
    seen: set[str] = set()
    for source in SOURCES:
        if source.optional and source.name not in include:
            continue
        root, rels, fixed = _candidates(source, mode)
        keep = [r for r in rels if not denied(root / r)]
        repo_rel = {r: (root / r).resolve().relative_to(catalog.REPO_ROOT).as_posix() for r in keep}
        dates = (None if fixed is not None
                 else last_changed(catalog.REPO_ROOT, list(repo_rel.values())))
        for r in keep:
            rel = repo_rel[r]
            if rel in seen:
                continue
            seen.add(rel)
            as_of = fixed if dates is None else dates[rel]
            docs.extend(_documents(source, root / r, rel, as_of, mode))
    return docs


def fingerprint(docs: list[Document]) -> str:
    """One hash over every document's id, date and text: it changes when the corpus does."""
    h = hashlib.sha256()
    for d in sorted(docs, key=lambda d: d.doc_id):
        h.update(f"{d.doc_id}\0{d.as_of}\0{d.scope}\0".encode())
        h.update(hashlib.sha256(d.text.encode()).digest())
    return h.hexdigest()


def as_of_bound(value: str | None) -> str | None:
    """A query's as_of as a UTC stamp: a bare date means the end of that day."""
    if not value:
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return f"{value}T23:59:59Z"
    return _utc(value)
