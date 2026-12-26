---
name: pr-report
description: Generate or explain the PR impact report (verdict, blast radius, gate, ontology conformance, agent sync, ledger delta, vendor drift, loop readiness). Use when asked what a change affects, whether a PR is safe, or to reproduce the CI comment locally.
---

# PR impact report

- Local, against main: `uv run tst pr report --base origin/main` (prints markdown);
  uncommitted work: `--head WORKTREE`; upstream drift: `--online`; a Claude reviewer summary:
  `--narrate` (needs credentials; never decides the verdict).
- CI: `.github/workflows/pr-report.yml` posts/updates one comment (marker
  `<!-- tst-pr-report -->`), uploads the JSON, fails on BLOCK.

Reading it:
- **BLOCK** — a gate rule broken (read-only/append-only/secrets), ontology errors, a ledger rewrite
  or broken chain, criteria changed without an ADR, a removed node that fed others, conflicting
  skill copies. Fix the cause; do not argue with the report.
- **REVIEW** — toolkit, engine, strategies, costs, semantic layer, ontology, workflows or vendor pins
  touched; generated files stale. A human reviews.
- **Loop readiness /100** — gate 25, agents 15, conformance 15, ledger 15, KG 10, tests 10, OKF 5,
  criteria 5.
- **Blast radius** — graph reachability from the changed files: models → metrics → exposures,
  features → strategies. Exposure owners are who to tell.
