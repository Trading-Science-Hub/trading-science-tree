# trading — group context

@kg/group_card.md

Projects under `projects/` share this ontology (ontology/), its generated OKF
bundle (okf/) and the group rules below. Each project is one **market**: one
exchange calendar, one currency, one cost schedule, one warehouse. Today there
is one, `trading-india` (NSE). A second market (`trading-us`, …) is a new
sister with its own seeds and `config/costs_*.yaml`, never a column.

## Business rules the graph cannot encode
- A price is a `unit_price`, a return a `return_fraction`, a Sharpe a
  `ratio_statistic`: none is additive. The semantic layer builds averages and
  ratios over them, never sums across instruments.
- Every number the desk reports is **net of costs** from
  `config/costs_nse_equity.yaml`. A gross-only result is not a result.
- No look-ahead. A feature at session t uses data up to the close of t; a
  weight decided at close t trades at the **next open**. The engine enforces
  it; a strategy that needs to see t+1 is a bug, not an idea.
- NSE cash equity cannot be shorted overnight. A strategy that needs a short
  leg sets `requires_fno=True`, is costed as stock futures and stays research
  only. It never emits a live signal.
- The research ledger (`research/<mode>/ledger.jsonl`) is append-only and hash
  chained; the hold-out boundary (`research/<mode>/holdout.yaml`) is sealed
  once. Neither is edited by hand or by an agent (gate.yaml).
- Acceptance criteria live in the root `gate.yaml` `research:` block and are
  fixed before results. Changing a bar after seeing a result is p-hacking;
  it needs an ADR and applies to the *next* revision only.
- dlt lands raw only; dbt owns staging, adjustment and grain. Never transform
  in a dlt resource; never join in staging.

## Cross-entity work
Only a future `trading-rollup` project may read sister warehouses, and only via
ATTACH READ_ONLY. Never read a sister project's files from another project.
