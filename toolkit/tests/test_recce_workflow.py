"""The Recce review workflow builds from synthetic data and holds no secret (ADR-0016).

This repository is public, so the workflow's log, its artifact and its comment are public.
The review reads no secret, never runs with a write token in the PR's code, and posts its
comment only on a pull request from this repository.
"""

from __future__ import annotations

import glob
from pathlib import Path

import yaml
from tst import recce

REPO = Path(__file__).resolve().parents[2]
WORKFLOW = REPO / ".github" / "workflows" / "recce-review.yml"


def workflow() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def steps() -> list[dict]:
    return workflow()["jobs"]["review"]["steps"]


def step(name: str) -> dict:
    (s,) = [s for s in steps() if s.get("name") == name]
    return s


def test_it_runs_on_pull_requests_only_and_reads_no_secret() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "secrets." not in text
    on = workflow()[True]                      # YAML 1.1 reads the `on` key as True
    assert set(on) == {"pull_request"}, "never pull_request_target: it would run fork code with a write token"


def test_every_side_builds_from_synthetic_data() -> None:
    env = workflow()["env"]
    assert env["TST_DATA_MODE"] == "synthetic"
    assert env["RECCE_DISABLE_TELEMETRY"] == "1" and env["DO_NOT_TRACK"] == "1"


def test_the_checkout_keeps_no_token_and_has_the_history() -> None:
    (co,) = [s for s in steps() if str(s.get("uses", "")).startswith("actions/checkout@")]
    assert co["with"]["persist-credentials"] is False
    assert co["with"]["fetch-depth"] == 0


def test_the_review_diffs_the_pr_head_against_its_own_parent() -> None:
    run = step("Build both sides and run the preset checks")["run"]
    assert '--base "origin/$BASE_REF"' in run and '--head "$HEAD_SHA"' in run
    env = workflow()["env"]
    assert env["HEAD_SHA"] == "${{ github.event.pull_request.head.sha }}"


def test_the_artifact_holds_results_never_a_warehouse_or_data() -> None:
    (up,) = [s for s in steps() if str(s.get("uses", "")).startswith("actions/upload-artifact@")]
    paths = [p.strip() for p in up["with"]["path"].splitlines() if p.strip()]
    assert paths and all("/recce/" in p for p in paths)
    assert not any(p.endswith(".duckdb") or "/data/" in p for p in paths)
    assert {Path(p).name for p in paths} >= {recce.STATE_FILE, recce.SUMMARY_FILE, recce.REVIEW_FILE}


def test_the_comment_is_posted_only_on_this_repositorys_own_pull_requests() -> None:
    c = step("Upsert the PR comment")
    assert "github.event.pull_request.head.repo.full_name == github.repository" in c["if"]
    assert "<!-- tst-recce-review -->" in c["with"]["script"]
    assert recce.comment(recce.Review("b", "h", "m", "."), "").startswith("<!-- tst-recce-review -->")


def test_every_path_the_trigger_watches_exists() -> None:
    for p in workflow()[True]["pull_request"]["paths"]:
        assert glob.glob(str(REPO / p), recursive=True), f"the trigger watches {p}, which matches nothing"
