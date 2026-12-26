from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from tst import paths

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def _fresh_root():
    paths.root.cache_clear()
    yield
    paths.root.cache_clear()


@pytest.fixture()
def mini_repo(tmp_path, monkeypatch):
    """A throwaway repo with the gate, a CLAUDE.md and an agents.yaml."""
    (tmp_path / "gate.yaml").write_text((REPO / "gate.yaml").read_text())
    (tmp_path / "CLAUDE.md").write_text("# Rules\n\n@docs/extra.md\n\n## Shared rules\nHoisted.\n")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "extra.md").write_text("Imported text.\n")
    (tmp_path / "agents.yaml").write_text(
        "canonical: CLAUDE.md\n"
        "targets:\n"
        "  - {path: AGENTS.md, mode: inline, agent: Codex}\n"
        "  - {path: GEMINI.md, mode: import, agent: Gemini CLI}\n"
        "  - {path: .ollama/Modelfile, mode: modelfile, agent: Ollama, model: qwen3-coder}\n"
        "skills: {source: .claude/skills, mirrors: [.agents/skills]}\n")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    # Its own identity, so no test depends on the machine's global git config: a CI
    # runner has none, and `git commit-tree` in `tst pr stack build` needs one.
    for key, value in (("user.name", "t"), ("user.email", "t@example.com"), ("commit.gpgsign", "false")):
        subprocess.run(["git", "config", key, value], cwd=tmp_path, check=True)
    monkeypatch.setenv("TST_ROOT", str(tmp_path))
    paths.root.cache_clear()
    return tmp_path
