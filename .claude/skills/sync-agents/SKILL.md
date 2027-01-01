---
name: sync-agents
description: Keep every agent's context file (AGENTS.md, GEMINI.md, QWEN.md, GROK.md, KIWI.md, OLLAMA.md, Copilot, Ollama Modelfile) and skill mirrors in step with CLAUDE.md. Use after editing CLAUDE.md or a skill, or when the agent-sync check fails.
---

# Sync agent context

- `uv run tst agents sync` — regenerates every file listed in `agents.yaml` from `CLAUDE.md`, hoists
  bullets under `## Proposed shared rules` from any agent file into CLAUDE.md's `## Shared rules`,
  and mirrors skills between `.claude/skills/` and `.agents/skills/`.
- `uv run tst agents sync --check` — CI mode, changes nothing, exits 1 if anything is stale.
- Add an agent: a new `targets:` entry in `agents.yaml` (`import` if it resolves `@file` imports,
  `inline` otherwise), then sync and commit.
- Never edit a generated file: the gate hook refuses it. Edit CLAUDE.md (Claude) or add a proposal
  section (any other agent); merge to main regenerates everything.
