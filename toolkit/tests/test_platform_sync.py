"""The two-way sync with data-platform settles, and neither direction feeds the other (ADR-0014)."""

import json
import subprocess
from pathlib import Path

import pytest
import yaml
from tst import platform_sync as ps

PROJECTS = ["trading-india"]
IDENT = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *IDENT, *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def repo(tmp: Path, name: str, files: dict[str, str]) -> Path:
    r = tmp / name
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    write(r, files)
    git(r, "add", "-A")
    git(r, "commit", "-q", "-m", "root")
    return r


def write(r: Path, files: dict[str, str | None]) -> None:
    for p, text in files.items():
        f = r / p
        if text is None:
            f.unlink()
            continue
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)


def commit(r: Path, files: dict[str, str | None], msg: str) -> str:
    write(r, files)
    git(r, "add", "-A")
    git(r, "commit", "-q", "-m", msg)
    return git(r, "rev-parse", "HEAD")


def test_which_commits_are_this_syncs_own():
    assert ps.ours(f"sync(trading): x\n\nSync-Origin: {ps.SOURCE}@abc\n")
    assert ps.ours("Merge pull request #9 from Atomz-org/sync/trading-science-tree\n\nsync(trading): x")
    assert ps.ours("Merge pull request #9 from Atomz-org/sync/trading-science-tree/1a2b3c4\n")
    assert not ps.ours("Merge pull request #8 from Atomz-org/feat/acme-eu\n")
    assert not ps.ours("Heal generated context on main (1)\n")


def test_owned_paths_are_the_group_and_its_workflows_only():
    assert ps.owned("groups/trading/projects/trading-india/kg/graph.json", PROJECTS)
    assert ps.owned(".github/workflows/trading-india.yml", PROJECTS)
    assert not ps.owned("groups/tradingx/a.md", PROJECTS)
    assert not ps.owned(".github/workflows/platform.yml", PROJECTS)
    assert not ps.owned("uv.lock", PROJECTS) and not ps.owned("docs/VENDOR-CARD.md", PROJECTS)
    assert ps.engine_path("platform/src/pf/cli.py") and ps.engine_path("gate.yaml")
    assert not ps.engine_path("groups/acme/group.yaml") and not ps.engine_path("uv.lock")


def test_the_engine_moves_only_through_platform_commits(tmp_path):
    dp = repo(tmp_path, "dp", {"platform/pf.py": "v1\n", "uv.lock": "a\n"})
    pin = git(dp, "rev-parse", "HEAD")
    commit(dp, {"groups/acme/model.sql": "select 1\n", "uv.lock": "b\n"}, "acme: a model")
    commit(dp, {"groups/trading/a.md": "x\n", ".github/workflows/trading-india.yml": "on: push\n"},
           f"sync(trading): groups/trading\n\nSync-Origin: {ps.SOURCE}@{'0' * 64}\n")
    git(dp, "switch", "-q", "-c", "sync/trading-science-tree/1")
    commit(dp, {"groups/trading/b.md": "y\n", "AGENTS.md": "refreshed by a bot on the branch\n"}, "bot refresh")
    git(dp, "switch", "-q", "main")
    git(dp, "merge", "-q", "--no-ff", "sync/trading-science-tree/1",
        "-m", "Merge pull request #7 from Atomz-org/sync/trading-science-tree/1")
    commit(dp, {"groups/acme/projects/acme-eu/dbt_project.yml": "name: eu\n",
                ".github/workflows/acme-eu.yml": "on: push\n", ".github/workflows/acme-rollup.yml": "on: push\n"},
           "acme: bootstrap rewrote its project workflow")
    assert ps.engine_commits(dp, pin) == [], "the group's own sync and another group's work are not the engine"
    assert ps.engine_path(".github/workflows/acme-eu.yml") and not ps.engine_path(
        ".github/workflows/acme-eu.yml", ps.group_workflows(dp, "HEAD")), "a group's workflow is the group's"
    moved = commit(dp, {"platform/pf.py": "v2\n"}, "pf: a tighter rule")
    assert [c.sha for c in ps.engine_commits(dp, pin)] == [moved]


def test_follow_names_its_proposal_for_the_newest_engine_commit(tmp_path, monkeypatch):
    dp = repo(tmp_path, "dp", {"platform/pf.py": "v1\n"})

    class Up:
        commit = git(dp, "rev-parse", "HEAD")
        branch, adopted = "main", []
    monkeypatch.setattr(ps.platform, "upstream", lambda: Up)
    assert not ps.follow(dp).bump
    moved = commit(dp, {"platform/pf.py": "v2\n"}, "pf: v2")
    elsewhere = commit(dp, {"groups/acme/model.sql": "select 1\n"}, "acme: a model")
    f = ps.follow(dp)
    assert f.bump and f.head == elsewhere and f.latest == moved, "main moving elsewhere keeps the proposal's name"


def test_publish_waits_while_the_pin_is_behind_the_engine(tmp_path, monkeypatch):
    dp = repo(tmp_path, "dp", {"platform/pf.py": "v1\n"})
    pin = git(dp, "rev-parse", "HEAD")
    commit(dp, {"platform/pf.py": "v2\n"}, "pf: v2")

    class Up:
        commit = pin
    monkeypatch.setattr(ps.platform, "upstream", lambda: Up)
    monkeypatch.setattr(ps.paths, "projects", lambda g: PROJECTS)
    monkeypatch.setattr(ps, "build", lambda: pytest.fail("built while the pin was behind"))
    plan = ps.publish(dp, source="f" * 64)
    assert plan.status == "pin-behind" and [c["subject"] for c in plan.behind] == ["pf: v2"]


def workspace(tmp: Path, files: dict[str, str], name: str = "ws") -> ps.Built:
    ws = repo(tmp, name, files)
    return ps.built_from(ws, git(ws, "rev-parse", "HEAD^{tree}"), PROJECTS)


def test_the_copy_touches_only_owned_paths_and_settles(tmp_path):
    built = workspace(tmp_path, {
        "groups/trading/group.yaml": "name: trading\n",
        "groups/trading/projects/trading-india/HARNESS.md": "map\n",
        ".github/workflows/trading-india.yml": "on: pull_request\n",
        "docs/VENDOR-CARD.md": "the workspace's copy, not the group's\n",
    })
    assert "docs/VENDOR-CARD.md" not in built.files
    dp = repo(tmp_path, "dp", {
        "groups/trading/stale.md": "removed upstream\n",
        "groups/acme/group.yaml": "name: acme\n",
        "docs/VENDOR-CARD.md": "data-platform's own\n",
    })
    plan = ps.transplant(dp, built, "a" * 64, "b" * 40, PROJECTS, relock=False)
    assert plan.status == "changed"
    staged = {p: s for s, p in plan.files}
    assert staged == {"groups/trading/group.yaml": "A", "groups/trading/projects/trading-india/HARNESS.md": "A",
                      ".github/workflows/trading-india.yml": "A", "groups/trading/stale.md": "D",
                      ps.ORIGIN: "A"}
    assert (dp / "groups/acme/group.yaml").exists() and "own" in (dp / "docs/VENDOR-CARD.md").read_text()
    origin = json.loads((dp / ps.ORIGIN).read_text())
    assert origin["commit"] == "a" * 64 and origin["engine_commit"] == "b" * 40
    git(dp, "commit", "-q", "-m", ps.message(plan))
    # merged: the same build on its own result changes nothing, so nothing reopens
    again = ps.transplant(dp, built, "c" * 64, "b" * 40, PROJECTS, relock=False)
    assert again.status == "unchanged" and again.files == []
    assert git(dp, "status", "--porcelain") == ""
    assert json.loads((dp / ps.ORIGIN).read_text())["commit"] == "a" * 64, "no new origin without a change"


OTOP = "groups/trading/projects/trading-india/governance/otop.json"
USER = "groups/trading/projects/trading-india/transform/.user.yml"


def stamped(commit: str, at: str, rule: str = "money-requires-currency") -> str:
    """otop.json as pf writes it: the workspace's commit and the clock on every record."""
    meta = {"created_at": at, "observed_at": at, "verified_at": at}
    return json.dumps({"document": {"commit": commit, "metadata": meta},
                       "records": [{"title": f"pf check for {rule}", "metadata": meta}]})


def test_a_rebuild_that_differs_only_in_pf_stamps_changes_nothing(tmp_path):
    otop, user = OTOP, USER
    first = workspace(tmp_path, {otop: stamped("1" * 40, "T1"), user: "id: one\n"}, "ws1")
    dp = repo(tmp_path, "dp", {"groups/acme/group.yaml": "name: acme\n"})
    git(dp, "commit", "-q", "-m", ps.message(ps.transplant(dp, first, "a" * 64, "b" * 40, PROJECTS, relock=False)))
    again = workspace(tmp_path, {otop: stamped("2" * 40, "T2"), user: "id: two\n"}, "ws2")
    assert ps.transplant(dp, again, "c" * 64, "b" * 40, PROJECTS, relock=False).status == "unchanged"
    assert "id: one" in (dp / user).read_text() and git(dp, "status", "--porcelain") == ""
    moved = workspace(tmp_path, {otop: stamped("3" * 40, "T3", "entity-requires-identity"), user: "id: three\n"}, "ws3")
    plan = ps.transplant(dp, moved, "d" * 64, "b" * 40, PROJECTS, relock=False)
    assert plan.status == "changed" and {p for _, p in plan.files} == {otop, ps.ORIGIN}


def test_an_edit_made_in_data_platform_is_named_before_it_is_replaced(tmp_path):
    built = workspace(tmp_path, {"groups/trading/group.yaml": "name: trading\n"})
    dp = repo(tmp_path, "dp", {"README.md": "dp\n"})
    plan = ps.transplant(dp, built, "a" * 64, "b" * 40, PROJECTS, relock=False)
    git(dp, "commit", "-q", "-m", ps.message(plan))
    hand = commit(dp, {"groups/trading/group.yaml": "name: trading\nowner: someone\n"}, "trading: tweak the owner here")
    plan = ps.transplant(dp, built, "c" * 64, "b" * 40, PROJECTS, relock=False)
    assert plan.status == "changed" and [c["sha"] for c in plan.foreign] == [hand]
    assert "tweak the owner here" in ps.body(plan)


def test_the_commit_names_its_source_and_asks_for_an_exemption_only_when_it_needs_one():
    small = ps.Plan("changed", "a" * 64, "b" * 40, "c" * 40, files=[["M", f"groups/trading/{i}.md"] for i in range(3)])
    big = ps.Plan("changed", "a" * 64, "b" * 40, "c" * 40, files=[["A", f"groups/trading/{i}.md"] for i in range(13)])
    for plan in (small, big):
        msg = ps.message(plan)
        assert f"Sync-Origin: {ps.SOURCE}@{'a' * 64}" in msg and ps.CO_AUTHOR in msg
        assert "Claude" not in msg and "Claude" not in ps.body(plan)
    assert "Gate-Exempt:" not in ps.message(small) and "Gate-Exempt:" in ps.message(big)


def test_follow_moves_only_the_engine_pin(tmp_path):
    lock = tmp_path / "vendor.lock.json"
    old, new = "1" * 40, "2" * 40
    lock.write_text(json.dumps({"upstreams": [{"name": "data-platform", "commit": old},
                                              {"name": "other", "commit": "3" * 40}]}, indent=2) + "\n")
    f = ps.Follow(pin=old, head=new, bump=True, engine=[{"sha": new, "subject": "pf: v2", "files": 1}])
    ps.write_pin(f, lock)
    data = json.loads(lock.read_text())
    assert [u["commit"] for u in data["upstreams"]] == [new, "3" * 40]
    body = ps.follow_body(f)
    assert "maintainer decision" in body and "Claude" not in body


def test_data_platform_copy_turns_off_only_the_tools_it_does_not_register(tmp_path):
    tools = tmp_path / "tools.yaml"
    tools.write_text(
        "# Which tools this group runs.\nversion: 1\ntools:\n"
        "  okf:\n    enabled: true          # tst okf build\n"
        "  metricflow:\n    enabled: true          # dbt semantic layer\n"
        "  openbar:\n    enabled: false\n    reason: \"Optional.\"\n"
        "  kite-mcp:\n    enabled: true          # read-only\n    reason: \"The user's own account.\"\n")
    assert ps.tools_for_platform(tools, {"okf", "evidence"}) == ["metricflow", "kite-mcp"]
    data = yaml.safe_load(tools.read_text())["tools"]
    assert data["okf"]["enabled"] is True and data["openbar"] == {"enabled": False, "reason": "Optional."}
    for name in ("metricflow", "kite-mcp"):
        assert data[name]["enabled"] is False and ps.SOURCE in data[name]["reason"]
    assert tools.read_text().startswith("# Which tools this group runs.") and "# read-only" in tools.read_text()
    assert ps.tools_for_platform(tools, {"okf"}) == [], "a second pass changes nothing"


def test_an_open_sync_branch_that_holds_the_same_build_is_kept(tmp_path):
    group = {"groups/trading/group.yaml": "name: trading\n", USER: "id: one\n"}
    dp = repo(tmp_path, "dp", {"groups/acme/group.yaml": "name: acme\n"})
    ps.transplant(dp, workspace(tmp_path, {**group, OTOP: stamped("1" * 40, "T1")}, "ws1"),
                  "a" * 64, "b" * 40, PROJECTS, relock=False)
    git(dp, "checkout", "-q", "-b", "sync/trading-science-tree/one")
    git(dp, "commit", "-q", "-m", "sync")
    git(dp, "checkout", "-q", "main")
    # the next day: a new source commit and new stamps, the same group, main still without it
    later = workspace(tmp_path, {**group, OTOP: stamped("2" * 40, "T2"), USER: "id: two\n"}, "ws2")
    assert ps.transplant(dp, later, "c" * 64, "b" * 40, PROJECTS, relock=False).status == "changed"
    assert ps.carries(dp, "sync/trading-science-tree/one", PROJECTS), "the open PR stays; nothing reopens"
    git(dp, "reset", "-q", "--hard")
    moved = workspace(tmp_path, {**group, OTOP: stamped("3" * 40, "T3", "entity-requires-identity")}, "ws3")
    ps.transplant(dp, moved, "d" * 64, "b" * 40, PROJECTS, relock=False)
    assert not ps.carries(dp, "sync/trading-science-tree/one", PROJECTS), "a real change supersedes it"


def test_the_pull_request_says_what_data_platforms_own_checks_found():
    plan = ps.Plan("changed", "a" * 64, "b" * 40, "c" * 40, files=[["A", "groups/trading/group.yaml"]],
                   gates=[{"check": "kg-current trading-india", "ok": True, "detail": ""},
                          {"check": "architecture trading-india", "ok": False,
                           "detail": "✗ trading/trading-india: 2 unmapped entry(ies): config/, research/"}])
    text = ps.body(plan)
    assert "| `kg-current trading-india` | pass |" in text
    assert "| `architecture trading-india` | **fail**: ✗ trading/trading-india: 2 unmapped" in text
