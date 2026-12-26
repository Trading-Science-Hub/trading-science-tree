---
name: add-strategy
description: Add a new trading strategy to the desk the right way: a lead with evidence, a pre-registered card, a StrategySpec, tests for look-ahead, then the research loop. Use when asked to add, implement or test a new strategy idea.
---

# Add a strategy

The order matters: **idea → card → code → test → loop**, and nothing is tuned after a result.

1. **Lead** — copy `lead-template.md` (next to this file) to
   `groups/trading/projects/trading-india/research/leads/<yyyy-mm-dd>-<slug>.md`. Cite the card (`tst kg query StrategyCard`) or paper,
   give the evidence tier, and the mechanism (who is on the other side of the trade).
2. **Card** — fill the Card section *before any run*: hypothesis, rebalance, default params, a grid
   of ≤ 9 points, features (columns of `fct_feature_store_daily`; add a feature in dbt first if
   needed — `int_features__technical.sql`, documented with a role in `_science__models.yml`),
   `requires_fno` for any short leg.
3. **Code** — in `groups/trading/projects/trading-india/src/trading_india/strategies/library.py`: a function
   `_name(p: MarketPanel, a: dict) -> pd.DataFrame` of target weights (rows = sessions, cols =
   instruments, decided at the close) using `top_fraction`, `equal_weight` or `inverse_vol_weights`
   from `base.py`; then a `StrategySpec(...)` entry in `REGISTRY` with `revision=1`.
4. **Test** — `uv run pytest -q groups/trading/projects/trading-india/tests/test_strategies.py` (every registry entry is checked for
   look-ahead by truncating the panel and comparing weights, and for producing trades).
5. **Loop** — `uv run tst loop run strategy-research --budget 1`; the proposer picks untested
   strategies first. Read the verdict; do not change the code because of it. A different idea is a
   new revision (`revision=2`) with a new card.
6. **Graph** — `uv run tst kg build` and commit with the ledger delta.
