"""`tst vendor serve`: an upstream MCP server runs at its pin, isolated, with only its own secret."""

from __future__ import annotations

import json

import pytest
from tst import paths, vendor

NAME = "Live-NSE-BSE-MCP"


def test_serve_runs_the_locked_commit_in_isolation(tmp_path):
    lock = {u.name: u for u in vendor.load()}[NAME]
    dotenv = tmp_path / ".env"
    dotenv.write_text("ANTHROPIC_API_KEY=sk-not-for-upstream\nexport ISE_API_KEY='from-dotenv'\n")
    cmd, env, missing = vendor.serve_plan(NAME, environ={"PATH": "/usr/bin", "HOME": "/h",
                                                         "AWS_SECRET_ACCESS_KEY": "x",
                                                         "UV_CACHE_DIR": "/c"}, dotenv=dotenv)
    assert f"git+{lock.url}@{lock.commit}" in " ".join(cmd)      # the pin, never vendor/
    assert "vendor/" not in " ".join(cmd)
    assert cmd[cmd.index("python"):] == ["python", "-I", "-m", "ise_mcp.stdio_server"]
    assert env["ISE_API_KEY"] == "from-dotenv" and not missing
    assert "ANTHROPIC_API_KEY" not in env and "AWS_SECRET_ACCESS_KEY" not in env
    assert env["UV_CACHE_DIR"] == "/c" and env["ISE_API_BASE_URL"] == "https://stock.indianapi.in"


def test_serve_reports_a_missing_key_and_prefers_the_environment(tmp_path):
    _, env, missing = vendor.serve_plan(NAME, environ={"PATH": "/usr/bin"}, dotenv=tmp_path / "none")
    assert missing == ["ISE_API_KEY"] and "ISE_API_KEY" not in env
    (tmp_path / ".env").write_text("ISE_API_KEY=file\n")
    _, env, _ = vendor.serve_plan(NAME, environ={"ISE_API_KEY": "shell"}, dotenv=tmp_path / ".env")
    assert env["ISE_API_KEY"] == "shell"


def test_only_upstreams_with_a_serve_block_can_be_served():
    with pytest.raises(KeyError, match="no `serve` block"):
        vendor.serve_plan("awesome-claude-trading", environ={})
    with pytest.raises(KeyError, match="not in"):
        vendor.serve_plan("no-such-upstream", environ={})


def test_every_agent_gets_the_live_market_server():
    mcp = json.loads((paths.root() / ".mcp.json").read_text())["mcpServers"]
    assert f"tst vendor serve {NAME}" in " ".join(mcp["live-nse-bse"]["args"])
    for target in (".gemini/settings.json", ".qwen/settings.json", ".cursor/mcp.json"):
        assert "live-nse-bse" in json.loads((paths.root() / target).read_text())["mcpServers"]
    assert "live-nse-bse" in json.loads((paths.root() / ".vscode/mcp.json").read_text())["servers"]
