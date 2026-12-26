from tst import gate, paths

FORCE_PUSH = "git push " + "--force origin main"   # split so no shell hook sees it literally


def test_glob_semantics():
    assert paths.matches("vendor/x/y.py", "vendor/**")
    assert paths.matches("groups/trading/projects/p/research/synthetic/ledger.jsonl",
                         "groups/*/projects/*/research/*/ledger.jsonl")
    assert not paths.matches("groups/trading/projects/p/research/ledger.jsonl",
                             "groups/*/projects/*/research/*/ledger.jsonl")
    assert paths.matches("a/b/.env", "**/.env") and paths.matches(".env", "**/.env")
    assert paths.matches("deep/dir/AGENTS.md", "AGENTS.md")        # bare name: any depth
    assert not paths.matches("AGENTS.md.bak", "AGENTS.md")


def _event(tool, root, **tin):
    return {"tool_name": tool, "tool_input": tin, "cwd": str(root)}


def test_hook_blocks_generated_append_only_and_secrets(mini_repo):
    ok, why = gate.hook_decision(_event("Edit", mini_repo, file_path=str(mini_repo / "AGENTS.md")))
    assert not ok and "generated" in why
    ok, why = gate.hook_decision(_event(
        "Write", mini_repo, file_path="groups/g/projects/p/research/yahoo/ledger.jsonl"))
    assert not ok and "append-only" in why
    ok, _ = gate.hook_decision(_event("Write", mini_repo, file_path=str(mini_repo / ".env")))
    assert not ok
    ok, _ = gate.hook_decision(_event("Edit", mini_repo, file_path=str(mini_repo / "vendor/x/a.md")))
    assert not ok


def test_hook_allows_ordinary_edits_and_paths_outside_the_repo(mini_repo, tmp_path_factory):
    assert gate.hook_decision(_event("Edit", mini_repo, file_path=str(mini_repo / "README.md")))[0]
    outside = tmp_path_factory.mktemp("elsewhere") / "AGENTS.md"
    assert gate.hook_decision(_event("Edit", mini_repo, file_path=str(outside)))[0]
    assert gate.hook_decision(_event("Read", mini_repo, file_path=str(mini_repo / ".env")))[0]


def test_hook_checks_shell_commands(mini_repo):
    assert not gate.hook_decision(_event("Bash", mini_repo, command=FORCE_PUSH))[0]
    assert not gate.hook_decision(_event("Bash", mini_repo, command="git submodule update --remote"))[0]
    assert not gate.hook_decision(_event("Bash", mini_repo, command="echo x > AGENTS.md"))[0]
    assert not gate.hook_decision(_event(
        "Bash", mini_repo, command="rm groups/g/projects/p/research/synthetic/holdout.yaml"))[0]
    assert gate.hook_decision(_event("Bash", mini_repo, command="uv run tst agents sync"))[0]
    assert gate.hook_decision(_event("Bash", mini_repo, command="git push origin feat/x"))[0]


def _git(root, *args):
    import subprocess
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                   cwd=root, check=True, capture_output=True)


def test_check_reviews_a_first_seal_and_blocks_a_moved_one(mini_repo):
    _git(mini_repo, "add", "-A")
    _git(mini_repo, "commit", "-qm", "base")
    seal = mini_repo / "groups/g/projects/p/research/yahoo/holdout.yaml"
    seal.parent.mkdir(parents=True)
    seal.write_text("holdout_start: 2024-10-15\n")
    created = [f for f in gate.check("HEAD", "WORKTREE") if f.rule == "read_only"]
    assert [f.severity for f in created] == ["review"]

    _git(mini_repo, "add", "-A")
    _git(mini_repo, "commit", "-qm", "seal")
    seal.write_text("holdout_start: 2025-01-01\n")
    moved = [f for f in gate.check("HEAD", "WORKTREE") if f.rule == "read_only"]
    assert [f.severity for f in moved] == ["block"]
    assert gate.verdict(moved) == "block"


def test_classify_reads_rules_with_reasons(mini_repo):
    rules = dict(gate.classify("vendor.lock.json"))
    assert "maintainer" in rules
    assert gate.reason("maintainer", rules["maintainer"])


def test_kite_mcp_is_read_only(mini_repo):
    def ok(tool, **tin):
        return gate.hook_decision(_event(f"mcp__kite__{tool}", mini_repo, **tin))[0]

    for tool, mode in [("portfolio", "holdings"), ("portfolio", "profile"), ("orders", "list"),
                       ("orders", "trades"), ("market", "historical"), ("gtt", "list"),
                       ("alerts", "get"), ("mutual_funds", "holdings"), ("session", "status")]:
        assert ok(tool, mode=mode), (tool, mode)
    assert ok("help", key="/")
    for tool, mode in [("orders", "place"), ("orders", "modify"), ("orders", "cancel"),
                       ("gtt", "place"), ("gtt", "delete"), ("alerts", "create"),
                       ("session", "logout"), ("portfolio", ""), ("orders", "PLACE")]:
        assert not ok(tool, mode=mode), (tool, mode)
    assert not ok("open_kite_view", view="holdings")          # not on the allow-list
    assert not ok("some_new_write_tool", mode="list")          # unknown tools are refused
    assert gate.hook_decision(_event("mcp__other__orders", mini_repo, mode="place"))[0]
