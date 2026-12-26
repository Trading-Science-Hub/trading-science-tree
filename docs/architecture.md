# Architecture

One group (`groups/trading/`) and one project (`trading-india`, NSE large caps).
Each stage reads only what the stage before it wrote. Every artefact is tied back to
an ontology concept in the knowledge graph.

```mermaid
flowchart TB
  subgraph IN["Ingest · dlt (raw only)"]
    MD["market_data<br/>synthetic | Yahoo EOD"]:::src
    SL["strategy_library<br/>vendored cards + registry"]:::src
  end
  subgraph DBT["Transform · dbt + MetricFlow"]
    STG["staging<br/>stg_*"]:::dbt
    INT["intermediate<br/>adjusted returns · technical · market-relative"]:::dbt
    CORE["marts/core<br/>dim_instruments · fct_daily_bars · fct_index_daily"]:::dbt
    SCI["marts/science<br/>fct_feature_store_daily · fct_market_state_daily"]:::dbt
  end
  subgraph DS["Science (Python)"]
    LBL["triple-barrier meta-labels"]:::ds
    ML["purged walk-forward ensemble<br/>logit · RF · HGB (lgbm/xgb optional)"]:::ds
    VOL["GARCH(1,1)"]:::ds
    REG["causal GMM regimes"]:::ds
    KAL["Kalman hedge ratio"]:::ds
    HRP["HRP portfolio"]:::ds
  end
  subgraph LOOP["Research loop · L1"]
    PROP["proposer<br/>Thompson | Claude"]:::loop
    VAL["R → B → V1…V6<br/>DSR · PBO · bootstrap · hold-out"]:::loop
    LED[("ledger.jsonl<br/>hash chain")]:::loop
  end
  subgraph OUT["Land + research marts"]
    RL["research_ledger (dlt)"]:::src
    STR["marts/strategy<br/>signals · trials · leaderboard · forecasts · regimes"]:::dbt
    SEM["semantic models + metrics"]:::dbt
  end
  KG[("kg/graph.json<br/>concept → source → model → metric → strategy → evidence → decision")]:::kg
  ONT["ontology<br/>platform classes + extension.yaml"]:::kg

  MD --> STG
  SL --> STG
  STG --> INT --> CORE --> SCI
  SCI --> LBL --> ML
  SCI --> VOL & REG & KAL
  ML & VOL & REG & KAL --> VAL
  PROP --> VAL --> LED
  VAL --> HRP
  LED --> RL --> STR --> SEM
  ONT -.-> IN & DBT & KG
  SEM & STR & CORE & LED --> KG

  classDef src fill:#e0f2f1,stroke:#00897b
  classDef dbt fill:#dbeafe,stroke:#2563eb
  classDef ds fill:#ede9fe,stroke:#7c3aed
  classDef loop fill:#fef3c7,stroke:#d97706
  classDef kg fill:#fce7f3,stroke:#db2777
```

## Layers

| layer | code | rules |
|---|---|---|
| ingest | `src/trading_india/sources/` | dlt lands raw only. Every resource is `@annotate`d with a concept and column roles, exported to `contracts/annotations.yaml`. `strategy_library` is optional: it is skipped when `vendor/` is not fetched |
| transform | `transform/models/` | staging renames and casts; intermediate adjusts and builds features (a feature at t uses data to the close of t); marts carry `meta.ontology_class`; columns carry `meta.role` |
| semantic | `transform/models/**/sem_*.yml` | means and ratios over non-additive roles. A `sum` exists only behind a metric with `meta.ratio_component: true` (`tst ontology validate`) |
| science | `src/trading_india/science/` | features come only from `fct_feature_store_daily` via `panel.py`. Labels: triple barrier (AFML §3), learned target "positive at exit" (meta-label). CV: purged k-fold with embargo; refits expand walk-forward; importance is permutation-based |
| backtest | `src/trading_india/backtest/` | weights decided at close t trade at open t+1. Costs from `config/costs_nse_equity.yaml` (delivery; futures for `requires_fno`). Metrics: Sharpe, Sortino, Calmar, PSR, DSR, PBO (CSCV), stationary bootstrap |
| loop | `src/trading_india/loop/` | `proposer.py` picks; `stages.py` runs R/B/V1…V6 against `gate.yaml` criteria; `ledger.py` appends hash-chained records; `cycle.py` writes cards, signals, the portfolio and `STATE.md` |
| portfolio | `src/trading_india/sources/kite.py`, `sources/nse_bse.py`, `portfolio/review.py` | Kite (read-only, ADR-0010) and Live-NSE-BSE (IndianAPI, ADR-0011) MCP results saved by an agent under `data/`, landed by dlt, modelled in `marts/portfolio` and `marts/market`. `tst portfolio review` computes every number; `seeds/fundamental_metric_map.csv` picks headline fundamentals for dbt and the review alike. Point-in-time: nothing in science, strategies or the backtest reads these marts |
| graph | `toolkit/src/tst/kg/build.py` | the pf ID scheme (`concept:`, `source:`, `table:`, `model:`, `col:model:`, `metric:`, `dim:`, `decision:`, `evidence:`) plus research kinds (`strategy:`, `card:`, `upstream:`) |

## The validation pipeline

| stage | question | fails when (bars from `gate.yaml` `research:`) |
|---|---|---|
| R | is it pre-registered? | the spec lacks a hypothesis, rationale or reference. A hold-out already used for this revision **blocks** the run |
| B | does it build and trade? | fewer than 12 rebalances in development, or non-finite returns |
| V1 | is the baseline worth testing? | net Sharpe < 0.40, drawdown worse than −35%, or turnover > 30×/yr |
| V2 | is the optimum a plateau? | neighbourhood stability < 0.50 or a losing neighbour (cliff). A gain under 0.10 Sharpe keeps the defaults |
| V3 | is it robust? | Sharpe at 2× costs < 0.10, bootstrap 5th-percentile Sharpe < −0.50, or fewer than half the blocks profitable |
| V4 | does it hold walk-forward? | warning only: efficiency < 0.30 |
| V5 | is it more than luck? | deflated Sharpe < 0.50 over every trial in the ledger, or PBO > 0.50 |
| V6 | does the sealed hold-out agree? | the V1 bar fails on the hold-out. One look per revision |

A failed strategy is **retired**, not tuned. A new idea is a new revision, with a new
card and a fresh hold-out look. Trials count towards every later DSR.

## Toolkit

`toolkit/src/tst/` is repo infrastructure. None of it is strategy code:

| module | job |
|---|---|
| `gate.py` | path policy from `gate.yaml`; the PreToolUse hook; PR findings |
| `agents_sync.py` | CLAUDE.md → every agent file; hoists proposed rules; mirrors skills |
| `pr_report.py` | the PR impact report (verdict, blast radius, readiness, Mermaid) |
| `kg/build.py` | the project graph, its context card and the group card |
| `ontology/` | the conformance validator and the OKF bundle |
| `vendor.py` | pinned upstream clones, drift and adopted-path changes |
| `export.py` | the data-platform export |
| `mcp_server.py` | read-only MCP server over the desk |
