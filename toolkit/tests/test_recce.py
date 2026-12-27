"""`tst recce`: what a review builds, what it runs, and what it may never touch (ADR-0016)."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest
import yaml
from tst import recce
from tst.paths import root

ROOT = root()
TRANSFORM = ROOT / recce.TRANSFORM

#: Every check type Recce's preset-check file accepts.
ALL_TYPES = {"lineage_diff", "schema_diff", "row_count_diff", "value_diff", "value_diff_detail",
             "profile_diff", "histogram_diff", "top_k_diff", "query_diff", "query"}
#: Types that read a model's rows, and so may never name account data (rule 7).
VALUE_LEVEL = {"value_diff", "value_diff_detail", "profile_diff", "histogram_diff", "top_k_diff"}
#: Marts and staging built from Kite snapshots.
ACCOUNT_DIRS = ("models/marts/portfolio", "models/staging/kite")


def _checks() -> list[dict]:
    return yaml.safe_load((TRANSFORM / "recce.yml").read_text(encoding="utf-8"))["checks"]


def _models() -> dict[str, Path]:
    return {p.stem: p for p in (TRANSFORM / "models").rglob("*.sql")}


# ------------------------------------------------------------------ config ---
def test_the_preset_checks_cover_every_check_type() -> None:
    assert {c["type"] for c in _checks()} == ALL_TYPES


def test_every_check_has_a_name_a_description_and_params() -> None:
    names = [c["name"] for c in _checks()]
    assert len(names) == len(set(names)), "a check name is the key a reviewer quotes"
    for c in _checks():
        assert c.get("description") and c.get("params"), c["name"]


def test_every_model_a_check_names_exists() -> None:
    models = _models()
    for c in _checks():
        p = c["params"]
        for name in [p.get("model"), *(p.get("node_names") or [])]:
            if name:
                assert name in models, f"{c['name']}: no model {name}"
        for ref in re.findall(r"ref\(\"(\w+)\"\)", p.get("sql_template", "")):
            assert ref in models, f"{c['name']}: no model {ref}"


def test_no_value_level_check_reads_account_data() -> None:
    """A summary goes on a public pull request, so a row-reading check never names a model
    built from Kite snapshots (rule 7). The builds have no snapshots either; this keeps the
    file honest on its own."""
    models = _models()
    for c in _checks():
        p = c["params"]
        named = [p.get("model"), *(p.get("node_names") or [])]
        named += re.findall(r"ref\(\"(\w+)\"\)", p.get("sql_template", ""))
        for name in filter(None, named):
            rel = models[name].relative_to(TRANSFORM).as_posix()
            if c["type"] in VALUE_LEVEL | {"query", "query_diff", "row_count_diff"}:
                assert not rel.startswith(ACCOUNT_DIRS), f"{c['name']} reads {rel}"


def test_the_recce_target_attaches_the_base_under_the_name_its_manifest_uses() -> None:
    prof = yaml.safe_load((TRANSFORM / "profiles.yml").read_text(encoding="utf-8"))
    out = prof["trading_india"]["outputs"]["recce"]
    assert out["type"] == "duckdb"
    (attach,) = out["attach"]
    assert attach["alias"] == Path(recce.BASE_DB).stem
    assert attach["read_only"] is True
    assert "RECCE_BASE_DUCKDB_PATH" in attach["path"]
    assert "PF_DUCKDB_PATH" in out["path"]


# ------------------------------------------------------------- environment ---
def test_a_review_never_runs_the_loop_or_science() -> None:
    """`loop` appends to the ledger (rule 2) and `science` writes research outputs."""
    assert "loop" not in recce.STAGES and "science" not in recce.STAGES
    assert set(recce.STAGES) == {"ingest", "transform", "land", "research"}


def test_each_side_builds_synthetic_offline_and_into_its_own_file(tmp_path: Path) -> None:
    env = recce.side_env(tmp_path / "x.duckdb", tmp_path / "empty", {
        "TST_DATA_MODE": "yahoo", "KITE_SNAPSHOT_DIR": "/real/kite", "VIRTUAL_ENV": "/v",
        "TST_RESEARCH_DIR": "/other", "PF_DUCKDB_PATH": "/real.duckdb", "PATH": "/bin"})
    assert env["TST_DATA_MODE"] == "synthetic"
    assert env["PF_DUCKDB_PATH"] == str(tmp_path / "x.duckdb")
    assert env["KITE_SNAPSHOT_DIR"] == env["NSE_BSE_SNAPSHOT_DIR"] == str(tmp_path / "empty")
    assert env["RECCE_DISABLE_TELEMETRY"] == "1" and env["DO_NOT_TRACK"] == "1"
    assert env["TST_UNIVERSE_LIMIT"] == recce.DEFAULT_UNIVERSE
    assert "VIRTUAL_ENV" not in env and "TST_RESEARCH_DIR" not in env
    assert env["PATH"] == "/bin"


def test_a_universe_limit_the_caller_set_is_kept(tmp_path: Path) -> None:
    env = recce.side_env(tmp_path / "x.duckdb", tmp_path, {"TST_UNIVERSE_LIMIT": "30"})
    assert env["TST_UNIVERSE_LIMIT"] == "30"


# ----------------------------------------------------------------- verdict ---
def _state(*runs: dict, checks: list[dict]) -> dict:
    return {"checks": checks, "runs": list(runs)}


def test_the_verdict_separates_findings_from_failures() -> None:
    checks = [{"check_id": str(i), "name": n, "type": t} for i, (n, t) in enumerate([
        ("rows", "row_count_diff"), ("values", "value_diff"), ("prof", "profile_diff"),
        ("lineage", "lineage_diff"), ("gone", "top_k_diff")])]
    state = _state(
        {"check_id": "0", "status": "Finished", "result": {"m": {"base": 1, "curr": 2}}},
        {"check_id": "1", "status": "Finished", "result": {
            "summary": {"total": 3, "added": 0, "removed": 0},
            "data": {"data": [["id", "3", "1.0"], ["x", "1", "0.33"]]}}},
        {"check_id": "2", "status": "Failed", "error": "no such model"},
        checks=checks)

    rows, failed, missing = recce.verdict(state)

    by = {r["name"]: r for r in rows}
    assert by["rows"]["changed"] is True and by["values"]["changed"] is True
    assert by["lineage"]["status"] == "Structural"
    assert failed == ["prof"] and by["prof"]["error"] == "no such model"
    assert missing == ["gone"]


def test_a_later_run_of_a_check_replaces_an_earlier_one() -> None:
    checks = [{"check_id": "a", "name": "rows", "type": "row_count_diff"}]
    state = _state({"check_id": "a", "status": "Failed"},
                   {"check_id": "a", "status": "Finished", "result": {"m": {"base": 1, "curr": 1}}},
                   checks=checks)
    rows, failed, _ = recce.verdict(state)
    assert failed == [] and rows[0]["changed"] is False


def test_the_comment_is_marked_and_fits_github(tmp_path: Path) -> None:
    rv = recce.Review(base="b" * 40, head="h" * 40, merge_base="m" * 40, out=str(tmp_path), cll=True,
                      checks=[{"name": "rows", "type": "row_count_diff", "status": "Finished",
                               "changed": True}], missing=["gone"])
    body = recce.comment(rv, "x" * 200_000, run_url="https://example.invalid/run/1")
    assert body.startswith("<!-- tst-recce-review -->")
    assert len(body) <= recce.COMMENT_LIMIT
    assert "Review incomplete" in body and "`gone`" in body and "Moved: `rows`" in body
    assert "cut to fit a comment" in body


# ------------------------------------------------------------------ review ---
class FakeRun:
    """Plays git, uv and recce. Worktrees become directories; builds write artefacts."""

    def __init__(self, tmp: Path, *, head_has_config: bool = True, recce_fails: bool = False,
                 base_status: int = 0, init_fails: bool = False, moved: int = 0,
                 summary: str = ""):
        self.tmp, self.calls = tmp, []
        self.head_has_config, self.recce_fails = head_has_config, recce_fails
        self.base_status, self.init_fails = base_status, init_fails
        self.moved, self.summary = moved, summary
        self.base_manifest = None

    def __call__(self, argv, cwd=None, env=None, **kw):
        self.calls.append({"argv": list(argv), "cwd": cwd, "env": dict(env or {})})
        out = ""
        if argv[:2] == ["git", "rev-parse"]:
            out = {"origin/main^{commit}": "b" * 40, "HEAD^{commit}": "h" * 40,
                   "main^{commit}": "m" * 40}[argv[-1]]
        elif argv[:2] == ["git", "merge-base"]:
            out = "m" * 40
        elif argv[:2] == ["git", "rev-list"]:
            out = str(self.moved)
        elif argv[:3] == ["git", "worktree", "add"]:
            wt = Path(argv[-2])
            (wt / recce.TRANSFORM).mkdir(parents=True)
            (wt / ".git").write_text("gitdir: elsewhere\n")
            if wt.name == "head" and self.head_has_config:
                (wt / recce.TRANSFORM / "recce.yml").write_text("checks: []\n")
        elif argv[:2] == ["git", "worktree"]:
            pass
        elif argv[:3] == ["uv", "run", "--frozen"] and "docs" in argv:
            t = Path(cwd) / recce.TRANSFORM / "target"
            t.mkdir(parents=True, exist_ok=True)
            for f in recce.ARTEFACTS:
                (t / f).write_text(json.dumps({"side": Path(cwd).name}))
        elif Path(argv[0]).name == "recce" and argv[1] == "check-base":
            status = {0: "fresh", 1: "missing", 2: "stale_time"}[self.base_status]
            return subprocess.CompletedProcess(argv, self.base_status, json.dumps({"status": status}), "")
        elif Path(argv[0]).name == "recce" and argv[1] == "init":
            return subprocess.CompletedProcess(argv, 1 if self.init_fails else 0, "", "")
        elif Path(argv[0]).name == "recce" and argv[1] == "run":
            base = Path(cwd) / "target-base" / "manifest.json"
            self.base_manifest = json.loads(base.read_text()) if base.exists() else None
            o = Path(argv[argv.index("--output") + 1])
            if self.summary:
                Path(argv[argv.index("--summary") + 1]).write_text(self.summary)
            if not self.recce_fails:
                o.write_text(json.dumps({"checks": [{"check_id": "1", "name": "rows",
                                                     "type": "row_count_diff"}],
                                         "runs": [{"check_id": "1", "status": "Finished",
                                                   "result": {}}]}))
        return subprocess.CompletedProcess(argv, 0, out, "")


@pytest.fixture
def fake_recce(monkeypatch, tmp_path: Path) -> Path:
    exe = tmp_path / "bin" / "recce"
    exe.parent.mkdir()
    exe.write_text("")
    monkeypatch.setattr(recce, "recce_bin", lambda: str(exe))
    return exe


def test_a_review_builds_the_merge_base_and_the_head_then_runs_recce(fake_recce, tmp_path: Path) -> None:
    run = FakeRun(tmp_path)
    out = tmp_path / "review"

    rv = recce.review("origin/main", "HEAD", out, pr_url="https://example.invalid/pull/9",
                      base_branch="main", head_branch="feat", repo=tmp_path, run=run)

    assert rv.ok and rv.merge_base == "m" * 40 and rv.head == "h" * 40
    adds = [c["argv"] for c in run.calls if c["argv"][:3] == ["git", "worktree", "add"]]
    assert [a[-1] for a in adds] == ["m" * 40, "h" * 40]
    builds = [c for c in run.calls if c["argv"][:5] == ["uv", "run", "--frozen", "tst", "run"]]
    assert [Path(c["env"]["PF_DUCKDB_PATH"]).name for c in builds] == [recce.BASE_DB, recce.HEAD_DB]
    assert all(c["env"]["TST_DATA_MODE"] == "synthetic" for c in builds)
    recce_calls = [c for c in run.calls if c["argv"][0] == str(fake_recce)]
    assert [c["argv"][1] for c in recce_calls] == ["check-base", "debug", "init", "run"]
    rr = recce_calls[-1]
    init = recce_calls[2]["argv"]
    assert Path(init[init.index("--cache-db") + 1]) == out / recce.CLL_FILE
    assert rv.base_artifacts == "fresh" and rv.cll is True
    assert rr["argv"][:4] == [str(fake_recce), "run", "--target", "recce"]
    assert "--github-pull-request-url" in rr["argv"] and "--git-base-branch" in rr["argv"]
    assert rr["env"]["DBT_TARGET"] == "recce"
    assert Path(rr["env"]["RECCE_BASE_DUCKDB_PATH"]) == out / recce.BASE_DB
    # Recce saw the base build's artefacts in target-base/, not the head's own.
    assert run.base_manifest == {"side": "base"}
    removes = [c["argv"] for c in run.calls if c["argv"][:3] == ["git", "worktree", "remove"]]
    assert len(removes) == 2
    review = json.loads((out / recce.REVIEW_FILE).read_text())
    assert review["ok"] is True and review["checks"][0]["name"] == "rows"


def test_a_head_without_preset_checks_is_refused(fake_recce, tmp_path: Path) -> None:
    run = FakeRun(tmp_path, head_has_config=False)
    with pytest.raises(recce.ReviewError, match="recce.yml"):
        recce.review(out=tmp_path / "r", repo=tmp_path, run=run)
    assert len([c for c in run.calls if c["argv"][:3] == ["git", "worktree", "remove"]]) == 2


def test_a_base_with_no_artefacts_is_refused(fake_recce, tmp_path: Path) -> None:
    with pytest.raises(recce.ReviewError, match="no artefacts"):
        recce.review(out=tmp_path / "r", repo=tmp_path, run=FakeRun(tmp_path, base_status=1))


def test_lineage_that_cannot_be_computed_is_reported_not_failed(fake_recce, tmp_path: Path) -> None:
    rv = recce.review(out=tmp_path / "r", repo=tmp_path, run=FakeRun(tmp_path, init_fails=True))
    assert rv.ok and rv.cll is False
    assert "Column-level lineage wasn't computed" in recce.comment(rv, "")


def test_no_state_file_is_a_failed_review(fake_recce, tmp_path: Path) -> None:
    with pytest.raises(recce.ReviewError, match="no state file"):
        recce.review(out=tmp_path / "r", repo=tmp_path, run=FakeRun(tmp_path, recce_fails=True))


def test_without_recce_installed_a_review_says_how_to_install_it(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(recce, "recce_bin", lambda: None)
    with pytest.raises(recce.ReviewError, match="--extra recce"):
        recce.review(out=tmp_path / "r", repo=tmp_path, run=FakeRun(tmp_path))


def test_serve_opens_a_state_file_on_this_machine_only(fake_recce, tmp_path: Path) -> None:
    state = tmp_path / ".recce" / recce.STATE_FILE
    state.parent.mkdir()
    state.write_text("{}")
    run = FakeRun(tmp_path)

    assert recce.serve(state, port=8123, repo=tmp_path, run=run) == 0

    (c,) = run.calls
    assert c["argv"][1:4] == ["server", "--review", str(state.resolve())]
    assert c["argv"][c["argv"].index("--host") + 1] == "127.0.0.1"
    assert c["env"]["DBT_TARGET"] == "recce"
    assert "--enable-cll-cache" not in c["argv"] and "CLL_CACHE_DB" not in c["env"]


def test_serve_uses_the_reviews_column_level_lineage(fake_recce, tmp_path: Path) -> None:
    state = tmp_path / ".recce" / recce.STATE_FILE
    state.parent.mkdir()
    state.write_text("{}")
    (state.parent / recce.CLL_FILE).write_bytes(b"")
    run = FakeRun(tmp_path)

    recce.serve(state, repo=tmp_path, run=run)

    (c,) = run.calls
    assert "--enable-cll-cache" in c["argv"]
    assert c["env"]["CLL_CACHE_DB"] == str(state.resolve().parent / recce.CLL_FILE)


# ------------------------------------------------------- Recce's summary ---
SUMMARY = """# Recce Summary
## Lineage Graph
```mermaid
graph LR
```

## Checks Summary
|Checks Run|Data Mismatch Detected|Incomplete Schema Comparisons|
|----------|----------------------|-----------------------------|
|    15    |           2          |              0              |


### Checks of Data Mismatch Detected
|Name                  |Type         |Mismatched Nodes|
|----------------------|-------------|----------------|
|Profile of daily bars |Profile Diff |fct_daily_bars  |
|rows                  |Row Count Diff|fct_x          |

:warning: something else
"""


def test_the_checks_recce_found_a_mismatch_in_are_the_ones_that_moved() -> None:
    assert recce.mismatched(SUMMARY) == {"Profile of daily bars", "rows"}
    assert recce.mismatched("# Recce Summary\n## Lineage Graph\nNo changed module was detected.\n") == set()


def test_a_review_marks_every_type_recce_found_moving(fake_recce, tmp_path: Path) -> None:
    rv = recce.review(out=tmp_path / "r", repo=tmp_path, run=FakeRun(tmp_path, summary=SUMMARY))
    assert rv.checks[0]["changed"] is True and rv.models_changed is True


def test_a_change_to_no_model_says_why_its_schema_checks_are_incomplete(fake_recce, tmp_path: Path) -> None:
    summary = "# Recce Summary\n## Lineage Graph\nNo changed module was detected.\n"
    rv = recce.review(out=tmp_path / "r", repo=tmp_path, run=FakeRun(tmp_path, summary=summary))
    assert rv.models_changed is False
    assert "No dbt model changed" in recce.comment(rv, summary)


# ------------------------------------------------------------ branch sync ---
def test_the_review_says_how_far_the_base_branch_has_moved(fake_recce, tmp_path: Path) -> None:
    rv = recce.review(out=tmp_path / "r", repo=tmp_path, run=FakeRun(tmp_path, moved=3))
    assert rv.base_moved == 3
    assert "gained 3 commit(s)" in recce.comment(rv, "")


# ---------------------------------------------------------- prepared base ---
def test_a_prepared_base_is_built_like_a_review_base(fake_recce, tmp_path: Path) -> None:
    run = FakeRun(tmp_path)
    out = tmp_path / "base"

    meta = recce.prepare_base("main", out, repo=tmp_path, run=run)

    assert meta["commit"] == "m" * 40
    (build,) = [c for c in run.calls if c["argv"][:5] == ["uv", "run", "--frozen", "tst", "run"]]
    assert Path(build["env"]["PF_DUCKDB_PATH"]) == out / recce.BASE_DB
    assert build["env"]["TST_DATA_MODE"] == "synthetic"
    assert all((out / f).exists() for f in recce.ARTEFACTS)
    assert json.loads((out / recce.BASE_META).read_text())["commit"] == meta["commit"]
    assert [c["argv"][:3] for c in run.calls].count(["git", "worktree", "remove"]) == 1


def _prepared_dir(tmp_path: Path, commit: str) -> Path:
    d = tmp_path / "prepared"
    d.mkdir()
    for f in (*recce.ARTEFACTS, recce.BASE_DB):
        (d / f).write_text(json.dumps({"side": "prepared"}))
    (d / recce.BASE_META).write_text(json.dumps({"commit": commit}))
    return d


def test_a_prepared_base_of_the_merge_base_is_reused(fake_recce, tmp_path: Path) -> None:
    run = FakeRun(tmp_path)
    rv = recce.review(out=tmp_path / "r", repo=tmp_path, run=run,
                      base_from=_prepared_dir(tmp_path, "m" * 40))
    assert rv.base_source == "prepared" and rv.ok
    adds = [c["argv"] for c in run.calls if c["argv"][:3] == ["git", "worktree", "add"]]
    assert [a[-1] for a in adds] == ["h" * 40], "only the head is built"
    assert run.base_manifest == {"side": "prepared"}
    assert (tmp_path / "r" / recce.BASE_DB).read_text() == json.dumps({"side": "prepared"})
    assert "prepared build" in recce.comment(rv, "")


def test_a_prepared_base_of_another_commit_is_not(fake_recce, tmp_path: Path) -> None:
    run = FakeRun(tmp_path)
    rv = recce.review(out=tmp_path / "r", repo=tmp_path, run=run,
                      base_from=_prepared_dir(tmp_path, "x" * 40))
    assert rv.base_source == "built"
    adds = [c["argv"] for c in run.calls if c["argv"][:3] == ["git", "worktree", "add"]]
    assert [a[-1] for a in adds] == ["m" * 40, "h" * 40]
