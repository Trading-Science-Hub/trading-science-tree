"""`tst recce`: a Recce data diff of a change against a base built from the same data.

    uv sync --extra recce
    uv run tst recce review --base origin/main      # build both sides, run the preset checks
    uv run tst recce serve                          # open the last review in Recce's UI
    uv run tst recce base --ref main --out DIR      # build a base once; reviews reuse it (--base-from)

Recce compares two dbt builds. Here both are built on the spot (ADR-0016):

- **base**: the merge-base of `--base` and `--head`;
- **head**: `--head`, by default the commit checked out, so commit first.

A base prepared by `tst recce base` (the workflow keeps one for `main`) is reused when it was
built from the merge-base; any other base is built on the spot. When the base ref has moved
past the merge-base, the review says by how many commits: Recce's branch-sync check.

Each builds in a throwaway git worktree, into its own DuckDB file. Each runs
`tst run --stages ingest transform land research --no-ml` and then `dbt docs generate`,
with synthetic data and empty Kite and Live-NSE-BSE snapshot directories. The working
checkout's `data/` and its real snapshots are never read, and the research loop never runs,
so the ledger is never written (rule 2).

The base file is named `trading_india_base.duckdb`, so the base manifest's relations all say
`trading_india_base`. Recce runs once, against the `recce` dbt target, which opens the head's
warehouse with the base's attached under that name. That's how one connection answers both
sides (transform/profiles.yml).

Before the checks, `recce check-base` confirms the base artefacts are in place, and
`recce init` precomputes column-level lineage for both sides into the review directory.

The review directory (default `.recce/`, gitignored) keeps the two warehouses, Recce's state
file and summary, the column-level lineage cache and `review.json`. A check that finds a difference is a finding. A check
that can't run, a failed build or a missing Recce fails the review.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

from tst.paths import root

PROJECT = Path("groups/trading/projects/trading-india")
TRANSFORM = PROJECT / "transform"
#: The base file's stem is the catalog the `recce` target attaches (transform/profiles.yml).
BASE_DB = "trading_india_base.duckdb"
HEAD_DB = "trading_india.duckdb"
#: Everything a mart reads, and nothing that writes the ledger or the research outputs.
STAGES = ("ingest", "transform", "land", "research")
STATE_FILE = "recce_state.json"
SUMMARY_FILE = "recce_summary.md"
REVIEW_FILE = "review.json"
#: Column-level lineage of both sides, precomputed by `recce init` for `recce server`.
CLL_FILE = "cll_cache.db"
#: A prepared base (`tst recce base`) names the commit it was built from here.
BASE_META = "base.json"
#: Base artefacts Recce compares against. The catalog carries the column types.
ARTEFACTS = ("manifest.json", "catalog.json")
DEFAULT_UNIVERSE = "8"
#: Check types Recce answers from the two manifests alone. `recce run` records no run for
#: them; its summary renders them from the artefacts the state file carries.
STRUCTURAL = frozenset({"lineage_diff", "schema_diff"})
#: GitHub refuses a comment over 65,536 characters.
COMMENT_LIMIT = 60_000

Runner = Callable[..., subprocess.CompletedProcess]


class ReviewError(RuntimeError):
    """A side failed to build, or the head can't be reviewed."""


@dataclass
class Review:
    base: str
    head: str
    merge_base: str
    out: str
    checks: list[dict] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    #: `recce check-base` on the copied base artefacts: fresh, stale_time or stale_sha.
    base_artifacts: str = ""
    #: Whether `recce init` computed column-level lineage for both sides.
    cll: bool = False
    #: Commits the base ref has gained since the merge-base (Recce's branch-sync check).
    base_moved: int = 0
    #: "built" here, or "prepared": a `tst recce base` build of the same commit, reused.
    base_source: str = "built"
    #: False when Recce's summary found no changed dbt node.
    models_changed: bool | None = None

    @property
    def ok(self) -> bool:
        return not (self.failed or self.missing)


def recce_bin() -> str | None:
    """The recce in this interpreter's environment, or one on PATH."""
    here = Path(sys.executable).with_name("recce")
    return str(here) if here.exists() else shutil.which("recce")


def side_env(warehouse: Path, empty: Path, base_env: dict[str, str] | None = None) -> dict[str, str]:
    """The environment one side builds in: synthetic, offline, its own warehouse.

    The snapshot roots point at an empty directory, so no Kite or Live-NSE-BSE snapshot on this
    machine is landed. A universe limit set by the caller is kept; otherwise the CI's 8.
    """
    env = dict(os.environ if base_env is None else base_env)
    env.pop("VIRTUAL_ENV", None)          # each worktree runs in its own environment
    env.update({
        "TST_DATA_MODE": "synthetic",
        "PF_DUCKDB_PATH": str(warehouse),
        "DBT_TARGET": "ci",
        "KITE_SNAPSHOT_DIR": str(empty),
        "NSE_BSE_SNAPSHOT_DIR": str(empty),
        "RECCE_DISABLE_TELEMETRY": "1",
        "DO_NOT_TRACK": "1",
    })
    env.pop("TST_RESEARCH_DIR", None)     # the committed ledger, never another one
    env.setdefault("TST_UNIVERSE_LIMIT", DEFAULT_UNIVERSE)
    return env


def _git(*args: str, cwd: Path, run: Runner = subprocess.run) -> str:
    r = run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        raise ReviewError(f"git {' '.join(args)}: {(r.stderr or r.stdout).strip()}")
    return r.stdout.strip()


def build(side: Path, env: dict[str, str], log: Path, run: Runner = subprocess.run) -> None:
    """Build one side's warehouse and its dbt artefacts, in that side's own environment."""
    t = str(TRANSFORM)
    steps = (
        ["uv", "run", "--frozen", "tst", "run", "--stages", *STAGES, "--no-ml"],
        ["uv", "run", "--frozen", "dbt", "docs", "generate", "--project-dir", t, "--profiles-dir", t],
    )
    with log.open("a", encoding="utf-8") as fh:
        for argv in steps:
            fh.write(f"$ {' '.join(argv)}\n")
            fh.flush()
            r = run(argv, cwd=side, env=env, stdout=fh, stderr=subprocess.STDOUT, text=True)
            if r.returncode != 0:
                raise ReviewError(f"{side.name}: `{' '.join(argv[3:6])}` failed; see {log}")


def verdict(state: dict) -> tuple[list[dict], list[str], list[str]]:
    """Each preset check's latest run: its status and, where the result says, whether it moved.

    Returns the rows, the names of checks whose run failed, and of checks with no run.
    """
    runs: dict[str, dict] = {}
    for r in state.get("runs") or []:
        runs[r.get("check_id")] = r        # later runs of a check replace earlier ones
    rows, failed, missing = [], [], []
    for c in state.get("checks") or []:
        r = runs.get(c.get("check_id"))
        if r is None and c.get("type") in STRUCTURAL:
            rows.append({"name": c["name"], "type": c["type"], "status": "Structural"})
            continue
        if r is None:
            missing.append(c["name"])
            rows.append({"name": c["name"], "type": c["type"], "status": "not run"})
            continue
        status = r.get("status") or "Finished"
        if status != "Finished":
            failed.append(c["name"])
        rows.append({"name": c["name"], "type": c["type"], "status": status,
                     "changed": _changed(c["type"], r.get("result")),
                     **({"error": str(r["error"])[:300]} if r.get("error") else {})})
    return rows, failed, missing


def _changed(kind: str, result) -> bool | None:
    """Whether a result shows a difference, for the types whose result says so plainly."""
    if not isinstance(result, dict):
        return None
    if kind == "row_count_diff":
        return any(isinstance(v, dict) and v.get("base") != v.get("curr") for v in result.values())
    if kind == "value_diff":
        s = result.get("summary") or {}
        rows = (result.get("data") or {}).get("data") or []
        return bool(s.get("added") or s.get("removed")) or any(
            len(x) > 2 and str(x[2]) not in ("1", "1.0") for x in rows)
    return None


def _recce(argv: list[str], cwd: Path, env: dict[str, str], log: Path,
           run: Runner = subprocess.run) -> subprocess.CompletedProcess:
    """One recce command, its output appended to the build log."""
    with log.open("a", encoding="utf-8") as fh:
        fh.write(f"$ {' '.join(argv)}\n")
        fh.flush()
        return run(argv, cwd=cwd, env=env, stdout=fh, stderr=subprocess.STDOUT, text=True)


def check_base(recce: str, head_t: Path, env: dict[str, str], log: Path,
               run: Runner = subprocess.run) -> str:
    """`recce check-base` on target-base/. Missing artefacts would diff the head against
    nothing, so they fail the review; stale ones can't happen here and are only reported."""
    argv = [recce, "check-base", "--project-dir", ".", "--format", "json"]
    r = run(argv, cwd=head_t, env=env, capture_output=True, text=True)
    with log.open("a", encoding="utf-8") as fh:
        fh.write(f"$ {' '.join(argv)}\n{r.stdout}{r.stderr}")
    if r.returncode == 1:
        raise ReviewError("the base build left no artefacts in target-base/; see the build log")
    try:
        return str(json.loads(r.stdout).get("status") or "fresh")
    except (json.JSONDecodeError, AttributeError):
        return "fresh" if r.returncode == 0 else "stale"


def mismatched(summary: str) -> set[str]:
    """The checks Recce's own summary lists under "Data Mismatch Detected"."""
    names: set[str] = set()
    if "### Checks of Data Mismatch Detected" not in summary:
        return names
    table = summary.split("### Checks of Data Mismatch Detected", 1)[1]
    for line in table.strip().splitlines():
        if not line.startswith("|"):
            if names:
                break
            continue
        cell = line.strip("|").split("|")[0].strip()
        if cell and cell != "Name" and not set(cell) <= set("-: "):
            names.add(cell)
    return names


def apply_summary(rv: Review, summary: str) -> None:
    """Mark each check Recce found a mismatch in, and whether any dbt node changed."""
    moved = mismatched(summary)
    for c in rv.checks:
        if c["name"] in moved:
            c["changed"] = True
    if "## Lineage Graph" in summary:
        rv.models_changed = "No changed module was detected." not in summary.split("## Lineage Graph", 1)[1][:200]


def _prepared(base_from: Path | None, sha: str) -> Path | None:
    """A prepared base of exactly `sha`, or None."""
    if base_from is None:
        return None
    meta = Path(base_from) / BASE_META
    try:
        built = json.loads(meta.read_text(encoding="utf-8")).get("commit")
    except (OSError, json.JSONDecodeError, AttributeError):
        return None
    need = [Path(base_from) / f for f in (*ARTEFACTS, BASE_DB)]
    return Path(base_from) if built == sha and all(p.exists() for p in need) else None


def prepare_base(ref: str = "HEAD", out: Path | None = None, *, repo: Path | None = None,
                 run: Runner = subprocess.run) -> dict:
    """Build `ref` the way a review builds its base, and keep it for later reviews.

    The directory holds the base warehouse, its manifest and catalog, and `base.json` naming
    the commit. `tst recce review --base-from <dir>` reuses it when that commit is the merge-base.
    """
    repo = Path(repo or root())
    out = Path(out or repo / ".recce" / "base").resolve()
    out.mkdir(parents=True, exist_ok=True)
    sha = _git("rev-parse", "--verify", f"{ref}^{{commit}}", cwd=repo, run=run)
    work = Path(tempfile.mkdtemp(prefix="tst-recce-base-"))
    empty = work / "no-snapshots"
    empty.mkdir()
    log = out / "build.log"
    log.write_text("", encoding="utf-8")
    side = work / "base"
    try:
        (out / BASE_DB).unlink(missing_ok=True)
        _git("worktree", "add", "--detach", "--quiet", str(side), sha, cwd=repo, run=run)
        build(side, side_env(out / BASE_DB, empty), log, run=run)
        for f in ARTEFACTS:
            src = side / TRANSFORM / "target" / f
            if not src.exists():
                raise ReviewError(f"the build of {sha[:12]} wrote no {f}; see {log}")
            shutil.copy2(src, out / f)
    finally:
        if side.exists():
            run(["git", "worktree", "remove", "--force", str(side)], cwd=repo, capture_output=True, text=True)
        shutil.rmtree(work, ignore_errors=True)
    meta = {"commit": sha, "ref": ref, "warehouse": BASE_DB, "artefacts": list(ARTEFACTS)}
    (out / BASE_META).write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
    return meta


def review(base: str = "origin/main", head: str = "HEAD", out: Path | None = None, *,
           pr_url: str = "", base_branch: str = "", head_branch: str = "",
           base_from: Path | None = None, keep: bool = False, repo: Path | None = None,
           run: Runner = subprocess.run) -> Review:
    """Build the base and the head, run Recce's preset checks, write the review directory."""
    repo = Path(repo or root())
    recce = recce_bin()
    if recce is None:
        raise ReviewError("recce is not installed here; run `uv sync --extra recce`")
    out = Path(out or repo / ".recce").resolve()
    out.mkdir(parents=True, exist_ok=True)
    head_sha = _git("rev-parse", "--verify", f"{head}^{{commit}}", cwd=repo, run=run)
    base_sha = _git("rev-parse", "--verify", f"{base}^{{commit}}", cwd=repo, run=run)
    mb = _git("merge-base", base_sha, head_sha, cwd=repo, run=run)
    rv = Review(base=base_sha, head=head_sha, merge_base=mb, out=str(out))
    if mb != base_sha:
        rv.base_moved = int(_git("rev-list", "--count", f"{mb}..{base_sha}", cwd=repo, run=run) or 0)
    prepared = _prepared(base_from, mb)
    work = Path(tempfile.mkdtemp(prefix="tst-recce-"))
    empty = work / "no-snapshots"
    empty.mkdir()
    sides = {"base": (mb, out / BASE_DB), "head": (head_sha, out / HEAD_DB)}
    log = out / "build.log"
    log.write_text("", encoding="utf-8")
    try:
        for name, (sha, db) in sides.items():
            if name == "base" and prepared is not None:
                # The same commit, built the same way by `tst recce base`: reuse it.
                shutil.copy2(prepared / BASE_DB, db)
                (work / name / TRANSFORM / "target").mkdir(parents=True)
                for f in ARTEFACTS:
                    shutil.copy2(prepared / f, work / name / TRANSFORM / "target" / f)
                rv.base_source = "prepared"
                with log.open("a", encoding="utf-8") as fh:
                    fh.write(f"# base {sha[:12]}: reused the prepared build in {prepared}\n")
                continue
            db.unlink(missing_ok=True)
            _git("worktree", "add", "--detach", "--quiet", str(work / name), sha, cwd=repo, run=run)
            build(work / name, side_env(db, empty), log, run=run)
        head_t = work / "head" / TRANSFORM
        if not (head_t / "recce.yml").exists():
            raise ReviewError(f"{head_sha[:12]} has no {TRANSFORM}/recce.yml to review with")
        base_target = head_t / "target-base"
        base_target.mkdir(exist_ok=True)
        for f in ARTEFACTS:
            src = work / "base" / TRANSFORM / "target" / f
            if src.exists():
                shutil.copy2(src, base_target / f)
        env = side_env(out / HEAD_DB, empty)
        env.update({"DBT_TARGET": "recce", "RECCE_BASE_DUCKDB_PATH": str(out / BASE_DB)})
        rv.base_artifacts = check_base(recce, head_t, env, log, run=run)
        _recce([recce, "debug", "--target", "recce"], head_t, env, log, run=run)
        (out / CLL_FILE).unlink(missing_ok=True)
        rv.cll = _recce([recce, "init", "--target", "recce", "--cache-db", str(out / CLL_FILE)],
                        head_t, env, log, run=run).returncode == 0
        argv = [recce, "run", "--target", "recce",
                "--output", str(out / STATE_FILE), "--summary", str(out / SUMMARY_FILE)]
        if pr_url:
            argv += ["--github-pull-request-url", pr_url]
        if base_branch:
            argv += ["--git-base-branch", base_branch]
        if head_branch:
            argv += ["--git-current-branch", head_branch]
        r = _recce(argv, head_t, env, log, run=run)
        state_path = out / STATE_FILE
        if not state_path.exists():
            raise ReviewError(f"recce run wrote no state file (exit {r.returncode}); see {log}")
        rv.checks, rv.failed, rv.missing = verdict(json.loads(state_path.read_text(encoding="utf-8")))
        if (out / SUMMARY_FILE).exists():
            apply_summary(rv, (out / SUMMARY_FILE).read_text(encoding="utf-8"))
    finally:
        if not keep:
            for name in sides:
                if (work / name / ".git").exists():
                    run(["git", "worktree", "remove", "--force", str(work / name)],
                        cwd=repo, capture_output=True, text=True)
            shutil.rmtree(work, ignore_errors=True)
    (out / REVIEW_FILE).write_text(json.dumps({**asdict(rv), "ok": rv.ok}, indent=1) + "\n",
                                   encoding="utf-8")
    return rv


def comment(rv: Review, summary: str, *, run_url: str = "") -> str:
    """The pull request comment: a verdict line, the checks, then Recce's own summary."""
    changed = [c["name"] for c in rv.checks if c.get("changed")]
    head = (f"**{'Review ran' if rv.ok else 'Review incomplete'}**: {len(rv.checks)} preset "
            f"check(s) on `{rv.head[:12]}` against its base `{rv.merge_base[:12]}`, both built "
            "from synthetic data (ADR-0016).")
    lines = ["<!-- tst-recce-review -->", "## Recce review", "", head]
    if rv.failed or rv.missing:
        lines += ["", "Couldn't run: " + ", ".join(f"`{n}`" for n in rv.failed + rv.missing)
                  + ". A check that names a renamed model needs `transform/recce.yml` updated in this PR."]
    if changed:
        lines += ["", "Moved: " + ", ".join(f"`{n}`" for n in changed) + "."]
    if not rv.cll:
        lines += ["", "Column-level lineage wasn't computed (`recce init`); the build log says why."]
    if rv.models_changed is False:
        lines += ["", "No dbt model changed, so the `state:modified` checks have nothing to compare, "
                  "and Recce calls their schema comparison incomplete."]
    if rv.base_moved:
        lines += ["", f"The base branch has gained {rv.base_moved} commit(s) since this branch left it. "
                  f"The review compares against the merge-base `{rv.merge_base[:12]}`, so it shows "
                  "this change alone; merge the base branch in to review against where it is now."]
    if rv.base_source == "prepared":
        lines += ["", f"Base: the prepared build of `{rv.merge_base[:12]}` from the `recce-base` "
                  "artifact, reused."]
    lines += ["", "| check | type | status |", "|---|---|---|"]
    lines += [f"| {c['name']} | `{c['type']}` | {c['status']}"
              + (" · moved" if c.get("changed") else "") + " |" for c in rv.checks]
    if run_url:
        lines += ["", f"State file: the `recce-review` artifact of [this run]({run_url}). "
                  "Open it with `uv run tst recce serve --state <file>`."]
    body = "\n".join(lines) + "\n\n<details><summary>Recce's summary</summary>\n\n"
    tail = "\n\n</details>\n"
    note = "\n\n…(cut to fit a comment; the full summary is in the artifact)"
    if len(body) + len(summary) + len(tail) > COMMENT_LIMIT:
        summary = summary[:max(0, COMMENT_LIMIT - len(body) - len(tail) - len(note))] + note
    return body + summary + tail


def serve(state: Path | None = None, port: int = 8000, *, repo: Path | None = None,
          run: Runner = subprocess.run) -> int:
    """`recce server --review` on a state file, on this machine only.

    The state file carries both manifests, so it opens anywhere. With the review's warehouses
    beside it, new queries in the UI run against them too.
    """
    repo = Path(repo or root())
    recce = recce_bin()
    if recce is None:
        print("recce is not installed here; run `uv sync --extra recce`", file=sys.stderr)
        return 2
    state = Path(state or repo / ".recce" / STATE_FILE).resolve()
    if not state.exists():
        print(f"no state file at {state}; run `uv run tst recce review` first", file=sys.stderr)
        return 2
    env = side_env(state.parent / HEAD_DB, state.parent, dict(os.environ))
    env.update({"DBT_TARGET": "recce", "RECCE_BASE_DUCKDB_PATH": str(state.parent / BASE_DB)})
    argv = [recce, "server", "--review", str(state), "--host", "127.0.0.1", "--port", str(port)]
    if (state.parent / CLL_FILE).exists():
        env["CLL_CACHE_DB"] = str(state.parent / CLL_FILE)    # recce server reads it from here
        argv += ["--enable-cll-cache"]
    return run(argv, cwd=repo / TRANSFORM, env=env).returncode
