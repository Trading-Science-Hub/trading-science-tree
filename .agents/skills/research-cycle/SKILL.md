---
name: research-cycle
description: Run one research cycle of the strategy desk (propose → validate V1-V6 → land → dbt research models → knowledge graph) and explain the outcome. Use when asked to run the research loop, test strategies, or refresh STATE.md.
---

# Research cycle

1. Orient: read `STATE.md` (last cycle, ledger head, leaderboard). If the warehouse is missing, run
   `uv run tst run --stages ingest transform science` first (synthetic data unless
   `TST_DATA_MODE=yahoo`).
2. Run: `uv run tst loop run strategy-research` (budget from `groups/trading/loops.yaml`; override
   with `--budget N`; `TST_PROPOSER=claude` to let Claude rank candidates and write leads).
3. Explain from the record, never from a re-run: each verdict's failing stage and reasons
   (`STATE.md`, `fct_strategy_leaderboard`, or `tst mcp` → `verdicts`). Name the deflated-Sharpe trial
   count — it rises with every trial and is why a later strategy needs a higher Sharpe.
4. Verify integrity: `uv run tst kg build --check`, and that STATE.md says *chain intact*.
5. At autonomy L1 the result lands only through a PR: commit `research/<mode>/`, `STATE.md` and
   `kg/` on a branch; the PR report shows the ledger delta.

Never edit the ledger or hold-out, never re-run V6 for a revision, never change `gate.yaml` criteria
to rescue a strategy.
