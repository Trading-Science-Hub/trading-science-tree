from tst import agents_sync


def test_sync_renders_every_mode_and_check_is_then_clean(mini_repo):
    res = agents_sync.sync(write=True)
    assert set(res.written) >= {"AGENTS.md", "GEMINI.md", ".ollama/Modelfile"}
    agents = (mini_repo / "AGENTS.md").read_text()
    assert "Imported text." in agents                  # inline mode expands @imports
    assert "GENERATED" in agents
    gemini = (mini_repo / "GEMINI.md").read_text()
    assert "@./CLAUDE.md" in gemini and "Imported text." not in gemini
    modelfile = (mini_repo / ".ollama/Modelfile").read_text()
    assert modelfile.splitlines()[1] == "FROM qwen3-coder"
    assert "Imported text." in modelfile
    assert agents_sync.sync(write=False).clean


def test_hand_edit_is_detected_and_overwritten(mini_repo):
    agents_sync.sync(write=True)
    (mini_repo / "AGENTS.md").write_text("hand edit\n")
    check = agents_sync.sync(write=False)
    assert "AGENTS.md" in check.stale and not check.clean
    agents_sync.sync(write=True)
    assert "hand edit" not in (mini_repo / "AGENTS.md").read_text()


def test_a_rule_proposed_in_any_agent_file_reaches_every_agent(mini_repo):
    agents_sync.sync(write=True)
    g = mini_repo / "GEMINI.md"
    g.write_text(g.read_text() + "\n## Proposed shared rules\n- Never trade on a holiday.\n")
    pending = agents_sync.sync(write=False)
    assert pending.hoisted == [("GEMINI.md", "Never trade on a holiday.")]
    agents_sync.sync(write=True)
    claude = (mini_repo / "CLAUDE.md").read_text()
    assert "- Never trade on a holiday. (from GEMINI.md)" in claude
    assert "Never trade on a holiday." in (mini_repo / "AGENTS.md").read_text()
    assert "\n## Proposed shared rules" not in g.read_text()     # proposal consumed
    # proposing it again from another agent does not duplicate it
    a = mini_repo / "AGENTS.md"
    a.write_text(a.read_text() + "\n## Proposed shared rules\n- never trade on a holiday\n")
    agents_sync.sync(write=True)
    assert (mini_repo / "CLAUDE.md").read_text().lower().count("never trade on a holiday") == 1
    assert agents_sync.sync(write=False).clean


def test_skills_are_mirrored_both_ways(mini_repo):
    src = mini_repo / ".claude/skills/alpha"
    src.mkdir(parents=True)
    (src / "SKILL.md").write_text("---\nname: alpha\n---\n")
    other = mini_repo / ".agents/skills/beta"
    other.mkdir(parents=True)
    (other / "SKILL.md").write_text("---\nname: beta\n---\n")
    res = agents_sync.sync(write=True)
    assert (mini_repo / ".agents/skills/alpha/SKILL.md").exists()
    assert (mini_repo / ".claude/skills/beta/SKILL.md").exists()
    assert len(res.skills_copied) == 2
    assert agents_sync.sync(write=False).clean


def test_mcp_configs_are_generated_for_every_agent(mini_repo):
    import json

    from tst import agents_sync

    (mini_repo / ".mcp.json").write_text(json.dumps({"mcpServers": {
        "kite": {"type": "http", "url": "https://mcp.kite.trade/mcp"},
        "local": {"command": "uv", "args": ["run", "x"]},
        "keyed": {"type": "http", "url": "http://127.0.0.1:1/mcp",
                  "headers": {"Authorization": "Bearer ${SOME_KEY}"}}}}))
    with (mini_repo / "agents.yaml").open("a") as fh:
        fh.write("mcp:\n  source: .mcp.json\n  exclude_tools: {kite: [orders, gtt, alerts]}\n"
                 "  targets:\n"
                 "    - {path: .gemini/settings.json, format: gemini}\n"
                 "    - {path: .vscode/mcp.json, format: vscode}\n"
                 "    - {path: .cursor/mcp.json, format: cursor}\n")
    res = agents_sync.sync(write=True)
    assert {".gemini/settings.json", ".vscode/mcp.json", ".cursor/mcp.json"} <= set(res.written)
    gem = json.loads((mini_repo / ".gemini/settings.json").read_text())["mcpServers"]
    assert gem["kite"] == {"httpUrl": "https://mcp.kite.trade/mcp", "excludeTools": ["orders", "gtt", "alerts"]}
    assert gem["local"] == {"command": "uv", "args": ["run", "x"]}
    vs = json.loads((mini_repo / ".vscode/mcp.json").read_text())["servers"]
    assert vs["kite"] == {"type": "http", "url": "https://mcp.kite.trade/mcp"}
    assert vs["keyed"]["headers"]["Authorization"] == "Bearer ${env:SOME_KEY}"
    cur = json.loads((mini_repo / ".cursor/mcp.json").read_text())["mcpServers"]
    assert cur["local"]["command"] == "uv" and "excludeTools" not in cur["kite"]
    assert agents_sync.sync(write=False).clean                  # idempotent
