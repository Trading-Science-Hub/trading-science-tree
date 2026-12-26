import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from tst import attribution

REPO = Path(__file__).resolve().parents[2]
CLAUDE = "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
FOOTER = "🤖 Generated with [Claude Code](https://claude.com/claude-code)"


def _git(root, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                           "-c", "commit.gpgsign=false", *args],
                          cwd=root, check=True, capture_output=True, text=True).stdout


def test_fix_replaces_claude_and_drops_the_footer():
    msg = f"feat: x\n\nBody that mentions Generated with Claude Code in prose.\n\n{FOOTER}\n\n{CLAUDE}\n"
    out = attribution.fix(msg)
    assert attribution.CO_AUTHOR in out and "anthropic" not in out and FOOTER not in out
    assert "mentions Generated with Claude Code in prose" in out      # prose is kept
    assert attribution.fix(out) == out                                  # idempotent
    assert attribution.problems(out) == []


def test_fix_covers_trailer_spellings_and_keeps_one_whatifnse_line():
    msg = ("fix: y\n\nco-authored-by: Claude <noreply@anthropic.com>\n"
           "Co-authored-by: Someone <bot@anthropic.com>\n"
           f"{attribution.CO_AUTHOR}\nCo-Authored-By: Ana <ana@example.com>\n")
    out = attribution.fix(msg)
    assert out.count(attribution.CO_AUTHOR) == 1
    assert "Ana <ana@example.com>" in out                               # humans stay


def test_problems_name_each_offending_line():
    found = attribution.problems(f"x\n\n{FOOTER}\n{CLAUDE}\n")
    assert [f.split(":")[0] for f in found] == ["Claude Code attribution line",
                                                "Claude co-author trailer"]


def test_check_flags_bad_commits_and_description(mini_repo, monkeypatch):
    _git(mini_repo, "commit", "-q", "--allow-empty", "-m", "base")
    base = _git(mini_repo, "rev-parse", "HEAD").strip()
    _git(mini_repo, "commit", "-q", "--allow-empty", "-m", f"good\n\n{attribution.CO_AUTHOR}")
    assert attribution.check(base) == []
    _git(mini_repo, "commit", "-q", "--allow-empty", "-m", f"bad\n\n{CLAUDE}")
    found = attribution.check(base, body=f"Summary\n\n{FOOTER}")
    assert len(found) == 2 and found[1].startswith("PR description")
    monkeypatch.setenv("PR_BODY", "clean")
    assert attribution.main("check", base=base, body_env="PR_BODY") == 1


def test_install_and_the_hook_rewrite_a_real_commit(mini_repo):
    hooks = mini_repo / attribution.HOOKS_DIR
    hooks.mkdir()
    shutil.copy2(REPO / attribution.HOOKS_DIR / "commit-msg", hooks / "commit-msg")
    (mini_repo / ".venv" / "bin").mkdir(parents=True)
    tst = Path(sys.executable).parent / "tst"
    if not tst.exists():
        pytest.skip("tst console script is not installed next to this interpreter")
    os.symlink(tst, mini_repo / ".venv" / "bin" / "tst")
    attribution.install()
    assert _git(mini_repo, "config", "core.hooksPath").strip() == attribution.HOOKS_DIR
    _git(mini_repo, "commit", "-q", "--allow-empty", "-m", f"feat: z\n\n{FOOTER}\n\n{CLAUDE}")
    msg = _git(mini_repo, "log", "-1", "--format=%B")
    assert attribution.CO_AUTHOR in msg and "Claude" not in msg


def test_install_refuses_to_replace_another_hooks_path(mini_repo):
    (mini_repo / attribution.HOOKS_DIR).mkdir()
    (mini_repo / attribution.HOOKS_DIR / "commit-msg").write_text("#!/bin/sh\n")
    _git(mini_repo, "config", "core.hooksPath", ".husky")
    with pytest.raises(RuntimeError, match="already"):
        attribution.install()


def test_repo_wiring_matches_the_rule():
    hook = REPO / attribution.HOOKS_DIR / "commit-msg"
    assert os.access(hook, os.X_OK) and "tst\" attribution fix" in hook.read_text()
    settings = json.loads((REPO / ".claude" / "settings.json").read_text())
    assert settings["attribution"]["commit"] == attribution.CO_AUTHOR
    assert settings["attribution"]["pr"] == ""
    wf = (REPO / ".github" / "workflows" / "attribution.yml").read_text()
    assert "tst attribution check" in wf and "edited" in wf
