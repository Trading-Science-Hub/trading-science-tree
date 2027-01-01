# trading-science-tree

**A research-only quant desk for NSE large caps. It runs end to end: dlt ingestion →
ontology and knowledge graph → dbt with a MetricFlow semantic layer → data-science
models and strategies → a pre-registered research loop with a hash-chained ledger.
A read-only Zerodha Kite connection, with IndianAPI fundamentals and market lists from
the Live-NSE-BSE MCP, lets any agent review your own portfolio the way an investment
committee would. Every coding agent works from one instruction file. Every
PR gets an impact report.
The repo is laid out as an [Atomz-org/data-platform](https://github.com/Atomz-org/data-platform)
group, so it exports there unchanged.**

> [!IMPORTANT]
> **Research only. Nothing here trades.** There is no order path, and nothing holds
> broker credentials. The one broker connection, Zerodha's official Kite MCP, is
> **read-only**: the gate refuses every order, GTT and alert tool, and you place any
> order in Kite yourself. A "validated" strategy or a rebalance proposal is evidence
> for a human to read, not a signal to act on. The default data is **synthetic** and every
> number from it is flagged as synthetic. Real-data results suffer from survivorship
> bias (ADR-0003). Nothing in this repository is investment advice.

```bash
uv sync && uv run tst vendor fetch && uv run tst run    # synthetic data: deterministic, no API keys
```

---

## Contents

- [What is in the box](#what-is-in-the-box)
- [Architecture](#architecture)
- [Quickstart](#quickstart)
- [Repository layout](#repository-layout)
- [Data engineering: dlt](#data-engineering-dlt)
- [Ontology and knowledge graph](#ontology-and-knowledge-graph)
- [Analytics: dbt and the semantic layer](#analytics-dbt-and-the-semantic-layer)
- [Data-science models](#data-science-models)
- [Strategies](#strategies)
- [The research loop](#the-research-loop)
- [Portfolio review with Zerodha Kite](#portfolio-review-with-zerodha-kite)
- [One instruction file for every agent](#one-instruction-file-for-every-agent)
- [The PR impact report](#the-pr-impact-report)
- [Claude features used](#claude-features-used)
- [Integration with data-platform](#integration-with-data-platform)
- [Upstreams](#upstreams)
- [CI workflows](#ci-workflows)
- [Configuration](#configuration)
- [Guard rails](#guard-rails)
- [Limitations](#limitations)
- [Contributing](#contributing)
- [Licence and attribution](#licence-and-attribution)

## What is in the box

| | |
|---|---|
| **Universe** | 30 NSE large caps; NIFTY 50, NIFTY BANK and India VIX; daily bars from 2016 |
| **Data modes** | `synthetic` (default; a deterministic regime-switching market, offline) or `yahoo` (real end-of-day data) |
| **Ingest** | 5 dlt sources, 18 resources. Each resource carries an ontology concept and column roles |
| **Transform** | 46 dbt models (staging → intermediate → marts core / science / strategy / portfolio / market), 122 tests, 2 exposures |
| **Semantic layer** | MetricFlow semantic models and 45 metrics. Means and ratios only over non-additive roles; money measures over snapshots are semi-additive |
| **Science** | triple-barrier meta-labels, a purged walk-forward ensemble (logit, random forest, gradient boosting; LightGBM and XGBoost in the zoo with `ml-extra`), GARCH(1,1), causal GMM regimes, a Kalman hedge ratio, HRP |
| **Strategies** | 10 published strategies: momentum, reversal, low volatility, 52-week high, volatility-managed momentum, regime-filtered trend, Kalman pairs and ML meta-labelling |
| **Validation** | a pre-registered R → B → V1…V6 pipeline: costs on, next-open fills, parameter plateaus, stress, walk-forward, deflated Sharpe, PBO, stationary bootstrap and a sealed hold-out |
| **Loop** | scheduled research cycles at autonomy L1. Thompson-sampling or Claude proposer. Lessons fed back. A hash-chained, append-only ledger |
| **Knowledge graph** | about 860 nodes linking concepts → sources → tables → models → columns → metrics → strategies → cards → evidence → decisions → upstreams |
| **Portfolio review** | the official Zerodha Kite MCP, read-only, for every agent. Holdings, sectors, concentration, beta to NIFTY 50, volatility, drawdown, correlation, today's move, limit breaches and a cost-aware rebalance proposal (`tst portfolio review`, the `hedge-fund-manager` skill) |
| **Live market data** | the Live-NSE-BSE MCP over IndianAPI: P/E, P/B, dividend yield, ROE, analyst targets, news, trending stocks, 52-week highs and lows, most active and price shockers. Landed by dlt, modelled in dbt, used by the review |
| **Agents** | `CLAUDE.md` generates AGENTS.md, GEMINI.md, QWEN.md, GROK.md, KIWI.md, OLLAMA.md, Copilot instructions and an Ollama Modelfile. `.mcp.json` generates the Gemini, Qwen, Cursor and VS Code MCP configs. A PR re-syncs them, and so does a merge |
| **PR report** | verdict, blast radius, Mermaid impact graph, gate, ontology conformance, agent sync, ledger delta, criteria changes, vendor drift and loop readiness |

## Architecture

```mermaid
flowchart LR
  subgraph ingest["dlt · raw"]
    A1["market_data"]:::src
    A2["strategy_library<br/>(vendored cards)"]:::src
    A3["kite · nse_bse<br/>(MCP snapshots)"]:::src
  end
  subgraph dbt["dbt + MetricFlow"]
    B1["staging"]:::dbt --> B2["intermediate<br/>features"]:::dbt --> B3["marts<br/>core · science<br/>portfolio · market"]:::dbt
  end
  subgraph science["science"]
    C1["labels · ML · GARCH<br/>regimes · Kalman · HRP"]:::ds
  end
  subgraph loop["research loop (L1)"]
    D1["proposer"]:::loop --> D2["R→B→V1…V6"]:::loop --> D3[("ledger")]:::loop
  end
  subgraph land["land + research marts"]
    E1["research_ledger (dlt)"]:::src --> E2["marts/strategy<br/>+ metrics"]:::dbt
  end
  KG[("knowledge graph")]:::kg
  A1 & A2 & A3 --> B1
  B3 --> PR["portfolio review<br/>(read-only)"]:::ds
  B3 --> C1 --> D2
  D3 --> E1
  B3 & E2 & D3 -.-> KG
  classDef src fill:#e0f2f1,stroke:#00897b
  classDef dbt fill:#dbeafe,stroke:#2563eb
  classDef ds fill:#ede9fe,stroke:#7c3aed
  classDef loop fill:#fef3c7,stroke:#d97706
  classDef kg fill:#fce7f3,stroke:#db2777
```

`tst run` runs seven stages, each reading only what the stage before it wrote:

| stage | does | writes |
|---|---|---|
| `ingest` | dlt: `market_data`, `strategy_library`; `kite` and `nse_bse` when snapshots exist | raw schemas, `contracts/annotations.yaml` |
| `transform` | `dbt seed` + `dbt build --exclude tag:research` | staging → intermediate → marts core / science |
| `science` | regimes, GARCH, walk-forward ML ensemble | `data/research/*.parquet`, `research/<mode>/model_scores.json` |
| `loop` | proposer → R/B/V1…V6 per strategy → signals + HRP | `research/<mode>/` ledger, cards, hold-out, portfolio; `STATE.md` |
| `land` | dlt: `research_ledger` | raw research schema |
| `research` | `dbt build --select tag:research` | marts/strategy, research metrics |
| `graph` | `tst kg build` (`pf kg build` inside data-platform) | `kg/graph.json`, `kg/context_card.md`, group card |

More detail: [docs/architecture.md](docs/architecture.md).

## Quickstart

Requirements: [uv](https://docs.astral.sh/uv/) and git. uv installs Python 3.12.

```bash
git clone https://github.com/Trading-Science-Hub/trading-science-tree && cd trading-science-tree
uv sync                                   # toolkit + project + dbt-duckdb, Python 3.12
uv run tst vendor fetch                   # the eleven upstreams at their pins (read-only)
uv run tst run                            # all seven stages on synthetic data
uv run tst state                          # the desk's state and leaderboard
```

Then:

```bash
uv run tst loop run strategy-research --budget 4     # one more research cycle
uv run tst kg query regime_trend                     # what the graph knows about a strategy
uv run tst kg query fct_feature_store_daily          # lineage and readers of a mart
uv run tst pr report --base main --head WORKTREE     # the PR report for your local changes
uv run pytest -q && uv run ruff check .              # tests and lint
TST_DATA_MODE=yahoo uv run tst run                   # real NSE end-of-day data (network)
uv run tst portfolio review                          # read-only review of your latest Kite snapshot
uv run tst rag ask "What does V5 require?"           # a cited answer from the desk's own record (ADR-0017)
```

Optional extras: `uv sync --extra llm` adds the Claude proposer and PR narration;
`--extra mcp` adds `tst mcp`; `--extra ml-extra` adds LightGBM and XGBoost;
`--extra semantic` adds MetricFlow (`mf validate-configs`, `mf query`).

## Repository layout

```text
.
├── CLAUDE.md                     # the one source of agent instructions
├── AGENTS.md GEMINI.md QWEN.md   # generated from CLAUDE.md, never edited
├── GROK.md KIWI.md OLLAMA.md     #   "
├── .github/copilot-instructions.md, .ollama/Modelfile   #   "
├── agents.yaml                   # which agent files exist and how they render
├── gate.yaml                     # path policy + pre-registered research criteria + autonomy
├── LOOP.md                       # loops, autonomy ladder, promotion rules
├── STATE.md                      # desk state, regenerated every research cycle
├── vendor.lock.json              # eleven pinned upstreams (vendor/ and a module's data-science/vendor/, gitignored)
├── .claude/                      # settings + hooks, 9 subagents, 7 skills
├── .agents/skills/               # skill mirror for agents that read that path
├── .mcp.json                     # trading-desk (this repo), kite (read-only), live-nse-bse, algotradinghub, vibe-trading, openbar
├── .gemini/ .qwen/ .cursor/ .vscode/mcp.json   # MCP configs generated from .mcp.json
├── docs/                         # architecture, integration, upstreams, kite, live-nse-bse
├── integration/data-platform/    # the platform export kit
├── toolkit/src/tst/              # the `tst` CLI: gate, sync, report, kg, ontology, okf, vendor (+ serve), export, mcp, portfolio
└── groups/trading/               # a data-platform group
    ├── group.yaml CLAUDE.md loops.yaml tools.yaml
    ├── ontology/                 # instance.yaml (platform classes) + extension.yaml (21 classes, 8 roles)
    ├── okf/                      # generated, browsable ontology bundle
    ├── kg/group_card.md          # generated group index
    ├── evals/                    # agent eval cases
    └── projects/trading-india/
        ├── src/trading_india/    # sources/ science/ strategies/ backtest/ loop/ portfolio/ pipeline.py
        ├── transform/            # dbt: models, seeds (incl. the fundamentals rules), macros, tests, semantic models
        ├── config/               # NSE cost schedule (delivery + futures), portfolio policy
        ├── data/                 # warehouse, Kite and Live-NSE-BSE snapshots, portfolio reports (gitignored)
        ├── contracts/            # exported dlt annotations
        ├── research/<mode>/      # ledger.jsonl, holdout.yaml, cards/, portfolio.json
        ├── research/leads/       # ideas waiting for a card
        ├── decisions/            # ADR-0001 … ADR-0011
        ├── kg/                   # graph.json + context_card.md (generated)
        └── tests/                # 72 tests: costs, metrics, look-ahead, ledger, science, Kite, live market, portfolio
```

## Data engineering: dlt

Ingestion is [dlt](https://dlthub.com). It **lands raw only**: no joins, adjustment or
grain changes in a resource; dbt owns all of that. Every resource is declared with
`@annotate(concept=..., roles={...})`, following data-platform's `pf.ontology.annotate`
contract. The annotations are exported to `contracts/annotations.yaml` and checked by
`tst ontology validate`.

| source | resources | concept | notes |
|---|---|---|---|
| `market_data` | `daily_bars`, `index_bars` | PriceBar, IndexLevel | `synthetic` (seeded: a two-regime market factor, sector factors, idiosyncratic noise, weak planted momentum and short-term reversal, an India VIX proxy) or `yahoo` (yfinance). Merged on `bar_id` / `index_bar_id` |
| `strategy_library` | `strategy_cards`, `strategy_registry` | StrategyCard, Strategy | parses the vendored awesome-claude-trading cards; every row keeps its path and upstream commit. Skipped cleanly when `vendor/` is absent |
| `research_ledger` | `backtest_trials`, `signals`, `model_forecasts`, `market_regimes` | BacktestTrial, Signal, ModelForecast, MarketRegime | lands the loop's outputs so dbt can model them |
| `kite` | `kite_profile`, `kite_margins`, `kite_holdings`, `kite_positions`, `kite_mf_holdings`, `kite_candles` | BrokerAccount, FundsSnapshot, Holding, Position, PriceBar | lands saved Kite MCP read results from `data/kite/<date>/`. It never calls Kite. The profile keeps entitlements only; the account is a salted hash. Skipped when no snapshot exists |
| `nse_bse` | `nse_bse_stock_metrics`, `nse_bse_news`, `nse_bse_market_movers`, `nse_bse_documents` | FundamentalMetric, NewsItem, MarketMover, MarketDataDocument | lands saved Live-NSE-BSE MCP results from `data/nse_bse/<date>/`. Every value lands in long form, and dbt picks the headline ratios with a shared seed. It never calls IndianAPI. Skipped when no snapshot exists |

The warehouse is DuckDB at `PF_DUCKDB_PATH`, the same variable data-platform uses.

## Ontology and knowledge graph

**Ontology.** `groups/trading/ontology/instance.yaml` uses the platform's classes
(Organization, Product, Event, Currency, Location). `extension.yaml` adds the market
vocabulary:
- 12 classes: Exchange, Instrument, MarketIndex, PriceBar, IndexLevel, MarketFeature,
  StrategyCard, Strategy, BacktestTrial, Signal, ModelForecast, MarketRegime;
- 8 column roles, including `unit_price`, `return_fraction`, `ratio_statistic`,
  `probability` and `weight`;
- 11 relations.

`tst okf build` renders the browsable bundle in `groups/trading/okf/`.

**Additivity is enforced.** A price, a return, a Sharpe, a volatility, an RSI and a
probability are non-additive. `tst ontology validate` fails a semantic measure that sums
one of them. The exception is a building block flagged `meta.ratio_component: true`
that only feeds a ratio metric. It also checks that every mart has `meta.ontology_class`
and every meaningful column a `meta.role`.

**Knowledge graph.** `tst kg build` writes `kg/graph.json` with data-platform's node ID
scheme (`concept:`, `source:`, `table:`, `col:table:`, `model:`, `col:model:`, `metric:`,
`dim:`, `exposure:`, `relation:`, `policy:`, `evidence:`, `decision:`). It adds a research
layer: `strategy:` implements `card:`, and strategies read `col:model:fct_feature_store_daily.*`
features. Ledger verdicts become `evidence:` nodes, and ADRs become `decision:` nodes
that govern what they decide. The graph is regenerated on every change, CI checks it
is current, and agents query it rather than reading it whole:

```text
$ uv run tst kg query xsmom_12_1
  StrategyCard card:equities/cross-sectional-momentum
  Column       col:model:fct_feature_store_daily.mom_12_1
  Concept      concept:Strategy
  Decision     decision:ADR-0005
  Evidence     evidence:synthetic:xsmom_12_1:r1
  Project      project:trading-india
* Strategy     strategy:xsmom_12_1
    decision:ADR-0005 -[decides]-> strategy:xsmom_12_1
    strategy:xsmom_12_1 -[implements]-> card:equities/cross-sectional-momentum
    strategy:xsmom_12_1 -[reads]-> col:model:fct_feature_store_daily.mom_12_1
    strategy:xsmom_12_1 -[instantiates]-> concept:Strategy
    strategy:xsmom_12_1 -[evidenced_by]-> evidence:synthetic:xsmom_12_1:r1
```

[graphify](https://github.com/safishamsi/graphify) maps the code structure the same way
(`graphify query "<question>"`; `.graphifyignore` keeps data and generated files out).

## Analytics: dbt and the semantic layer

dbt (duckdb adapter) builds four layers. Marts carry `meta.ontology_class`; columns
carry `meta.role`.

| layer | models |
|---|---|
| staging | `stg_market_data__daily_bars`, `__index_bars`, `stg_strategy_library__strategy_cards`, `__strategy_registry`, `stg_research_ledger__backtest_trials`, `__signals`, `__model_forecasts`, `__market_regimes` |
| intermediate | `int_bars__adjusted_returns`, `int_index__daily`, `int_features__technical` (returns, 12-1 momentum, MA gaps, RSI, Bollinger z, PPO, ATR, close-to-close and Parkinson volatility, distance to 52-week high, volume z), `int_features__market_relative` (60-day beta, relative strength, cross-sectional ranks) |
| marts/core | `dim_instruments`, `dim_exchanges`, `dim_market_indices`, `dim_trading_calendar`, `fct_daily_bars`, `fct_index_daily` |
| marts/science | `fct_feature_store_daily` (the only feature source for Python), `fct_market_state_daily` |
| marts/strategy | `dim_strategies`, `fct_backtest_trials`, `fct_strategy_signals_daily`, `fct_strategy_leaderboard`, `fct_model_forecasts_daily`, `fct_market_regimes_daily`, `rpt_research_funnel` |

Singular tests assert OHLC consistency, that development trials precede the hold-out,
and that each revision has exactly one hold-out run.

**Semantic layer (MetricFlow).** These are the metrics people ask for:
- `realized_volatility_annualized`, `avg_daily_log_return` and its benchmark
  counterpart, `up_session_ratio`;
- `avg_trial_sharpe`, `avg_deflated_sharpe`, `stage_pass_rate`, `strategies_tried`,
  `trials`;
- `forecast_precision`, `mean_forecast_probability`, `realised_up_rate`;
- `avg_gross_exposure`, `traded_volume`, `sessions`.

Each one is a ratio of simple building blocks flagged `ratio_component`, so nothing
non-additive is ever summed across instruments.

## Data-science models

| model | where | what it does |
|---|---|---|
| Triple-barrier labels | `science/labels.py` | profit-take / stop / time barriers scaled by volatility (López de Prado, *AFML* §3). The learned target is the **meta-label**: "the trade was positive at exit" |
| Purged k-fold + embargo | `science/cv.py` | removes training samples whose label windows overlap the test fold; expanding walk-forward refits |
| Model ensemble | `science/models.py` | logistic regression, random forest and histogram gradient boosting by default; `lgbm` and `xgb` join the zoo with the `ml-extra` extra. Walk-forward probabilities; permutation importance on held-out data |
| GARCH(1,1) | `science/volatility.py` | a causal one-step conditional-volatility forecast for the benchmark, landed with the regimes (`fct_market_regimes_daily`) |
| Causal regimes | `science/regime.py` | Gaussian mixture on trailing features, refit on an expanding window, so a regime at t uses data up to t only |
| Kalman hedge ratio | `science/kalman.py` | a time-varying β for pairs on log prices (δ=1e-6, observation variance 1e-4; ADR-0008). Frozen at entry |
| Hierarchical risk parity | `science/portfolio.py` | combines validated strategies' return streams (López de Prado 2016) |
| Metrics | `backtest/metrics.py` | Sharpe, Sortino, Calmar, information ratio, probabilistic Sharpe, **deflated Sharpe** (Bailey & López de Prado 2014), **PBO via CSCV** (Bailey et al. 2017) |
| Resampling | `backtest/validation.py` | stationary bootstrap (Politis & Romano 1994), block consistency, neighbourhood stability, walk-forward efficiency |
| RAG over the record | `data-science/src/trading_india_ds/rag/` | point-in-time hybrid retrieval (BM25 + LSA, reciprocal-rank fusion) over the rules, decisions, cards and ontology; cited quotations or an abstention; a golden-set evaluation (ADR-0017). `uv run tst rag ask "..."` |

The backtest engine (`backtest/engine.py`) takes target weights decided at the close
and trades them at the **next open**. It charges the full NSE statutory schedule from
`config/costs_nse_equity.yaml`:
- delivery: STT 0.1% each side, exchange and SEBI fees, stamp duty, GST on fees, the
  DP charge per sell day, and 5 bps slippage per side;
- the futures schedule, for strategies that need a short leg.

## Strategies

Each strategy is a `StrategySpec` in `strategies/library.py`. It names a published
reference, a hypothesis and a rationale, the features it reads, a parameter grid
declared **before** testing, its rebalance frequency, the card it implements and
whether it needs F&O.

| id | family | idea | reference | card |
|---|---|---|---|---|
| `xsmom_12_1` | momentum | 12-1 cross-sectional momentum | Jegadeesh & Titman (1993) | equities/cross-sectional-momentum |
| `tsmom` | momentum | time-series momentum | Moskowitz, Ooi & Pedersen (2012) | multi-asset/time-series-momentum |
| `vol_managed_mom` | momentum | volatility-scaled momentum | Barroso & Santa-Clara (2015) | multi-asset/volatility-targeting |
| `high52` | momentum | 52-week-high anchoring | George & Hwang (2004) | equities/52-week-high |
| `st_reversal` | mean reversion | weekly short-term reversal | Jegadeesh (1990), Lehmann (1990) | equities/short-term-reversal |
| `rsi_pullback` | mean reversion | RSI pullback inside an uptrend | Connors & Alvarez (2008) | — |
| `low_vol` | defensive | low-volatility anomaly | Ang et al. (2006), Frazzini & Pedersen (2014) | equities/low-volatility |
| `regime_trend` | regime | trend only in calm regimes | Faber (2007), Hamilton (1989) | multi-asset/trend-filter-asset-allocation |
| `pairs_kalman` | relative value | Kalman-hedged pairs (`requires_fno`) | Gatev, Goetzmann & Rouwenhorst (2006) | equities/pairs-trading |
| `ml_meta` | machine learning | meta-labelled trend sized by the ensemble | López de Prado (2018) | — |

Cash equity is long-only. `pairs_kalman` needs a short leg, so it is costed as stock
futures and stays research-only. On the committed synthetic record:
- `regime_trend` validated: development Sharpe 0.74, DSR 0.99, PBO 0.03;
- `xsmom_12_1`, `high52` and `vol_managed_mom` were retired at V5, by the luck line;
- the rest were retired at V1.

That is the pipeline doing its job on a market with no planted edge for most of them.
See `STATE.md`.

## The research loop

The design follows [ath-quant-desk](https://github.com/whatifnse/ath-quant-desk)'s
charter. The loop runs on a schedule (`research-loop.yml`, weekdays after the NSE
close) and from the CLI.

```mermaid
flowchart LR
  P["proposer<br/>Thompson sampling · or Claude"] --> R["R pre-register<br/>card + criteria hash"]
  R --> B["B build"] --> V1["V1 baseline"] --> V2["V2 plateau"] --> V3["V3 stress"]
  V3 --> V4["V4 walk-forward"] --> V5["V5 luck line<br/>DSR · PBO"] --> V6["V6 sealed hold-out<br/>once"]
  V6 --> L[("ledger.jsonl<br/>SHA-256 chain")]
  V1 & V2 & V3 & V5 -- fail --> X["retired + lesson"] --> L
  L --> P
```

| stage | fails when (bars from `gate.yaml` `research:`) |
|---|---|
| R | the spec lacks a hypothesis, rationale or reference. A hold-out already used for this revision **blocks** the run |
| B | fewer than 12 rebalances in development |
| V1 | net Sharpe < 0.40, drawdown worse than −35%, or turnover > 30×/yr |
| V2 | the chosen parameters are not on a plateau (neighbourhood stability < 0.50) or a neighbour loses money |
| V3 | Sharpe at 2× costs < 0.10, bootstrap 5th-percentile Sharpe < −0.50, or under half the blocks profitable |
| V4 | (warning) walk-forward efficiency < 0.30 |
| V5 | deflated Sharpe < 0.50 over **every trial the desk has run**, or PBO > 0.50 |
| V6 | the V1 bar fails on the sealed hold-out, which is looked at once per revision |

**How it improves itself without overfitting** (detail in [LOOP.md](LOOP.md)):
1. **Thompson sampling.** Each strategy family keeps a Beta(1 + validated,
   1 + retired) posterior, so the proposer explores families that keep producing
   survivors.
2. **Lessons.** Every retirement records the stage and reasons. The next proposal
   reads them.
3. **Claude proposer** (`TST_PROPOSER=claude`). Claude Opus 5.5 ranks candidates from
   the registry, the lessons and the unimplemented vendored cards, using structured
   JSON output. It writes leads for new ideas to `research/<mode>/leads.md`. It never
   writes strategy code or edits a rule, and it never sees the hold-out. Without
   credentials or on any error, the loop falls back to Thompson sampling.
4. **A rising bar.** Every trial counts towards every later deflated Sharpe, so the
   more the desk tries, the harder it is to pass.
5. **Pre-registration.** Criteria and the card are hashed into the ledger before
   any result. Changing a bar needs an ADR and applies only to the next revision.

**The autonomy ladder.**
- L0: off.
- L1: report only. This is the current rung.
- L2: opens a PR with the results.
- L3: merges its own record. Never for strategy research.

Promotion to L2 needs at least 20 scheduled real-data cycles with an intact chain and
no violations, plus a maintainer's approval. Demotion is automatic.

**The ledger** (`research/<mode>/ledger.jsonl`) is append-only and SHA-256
hash-chained:
- `Ledger.verify()` recomputes the chain;
- the gate blocks any PR that removes a line;
- the hold-out boundary (`holdout.yaml`) is written once per data mode and never moves.

## Portfolio review with Zerodha Kite

Zerodha's official [Kite MCP](https://mcp.kite.trade/mcp) reads **your own** account:
holdings, positions, funds, mutual funds and daily candles. You sign in to Kite in the
browser through OAuth, so no API key or broker credential is stored anywhere in this
repository. The review follows Kushal Banda's "AI Hedge Fund Manager Using Zerodha's
MCP & OpenAI", rebuilt for every agent, with deterministic numbers and without the order
tools.

```text
agent ──(read modes only)──► Kite MCP ─────────► data/kite/<date>/*.json ────┐
agent ──(optional)─────────► Live-NSE-BSE MCP ─► data/nse_bse/<date>/*.json ──┼──► tst portfolio review ──► memo
                                                  kite · nse_bse dlt sources ◄─┘     ▲
                                                  └──► dbt portfolio + market marts ─┘
```

- **Read-only, enforced.** `gate.yaml` `broker:` lists the allowed modes for each Kite
  tool. For Claude Code, the `PreToolUse` hook refuses anything else, including
  `orders` place/modify/cancel, GTTs and alerts. The Gemini and Qwen configs exclude
  those tools. For the other clients, see [docs/kite.md](docs/kite.md).
- **Numbers from code.** `tst portfolio review` computes value, P&L, allocation, sector
  exposure, HHI, winners and laggards, volatility, beta to NIFTY 50, drawdown, 1M/3M
  against the index, correlated and anti-correlated pairs, today's move against its
  beta-implied value, and breaches of `config/portfolio_policy.yaml`. It proposes an
  inverse-volatility or HRP rebalance inside the caps, with NSE delivery costs. The
  agent writes the memo and quotes only those numbers.
- **One skill for every agent.** The `hedge-fund-manager` skill (`.claude/skills/`,
  mirrored to `.agents/skills/`) and the `hedge-fund-manager` subagent. The subagent
  has Kite's portfolio, market, mutual-fund and session tools, and no order tools.
- **Personal data stays local.** Snapshots and reports live under the gitignored
  `data/`. The client ID, name, email and PAN are dropped before the warehouse. Set
  `KITE_USER_ID` in `.env` to refuse another account's files.
- **What Kite can't tell you, from IndianAPI.** P/E, dividend yield and news are not
  in Kite. With the optional `live-nse-bse` server ([Live-NSE-BSE-MCP](https://github.com/whatifnse/Live-NSE-BSE-MCP),
  an IndianAPI key in `.env`), the review adds, per holding:
  - P/E, P/B, dividend yield, ROE and the analyst target against price;
  - the book's P/E and yield;
  - headlines;
  - which holdings are on today's trending, 52-week, most-active and price-shocker
    lists.

  It also gives names outside the universe a sector. Without the server, the report
  lists these as unavailable instead of estimating them.
- **The upstream runs pinned and isolated.** `tst vendor serve Live-NSE-BSE-MCP` builds
  the locked commit from git into a throwaway environment, starts it in an empty
  directory and passes it `ISE_API_KEY` and nothing else.

Setup for each agent, the snapshot layout and scheduling: [docs/kite.md](docs/kite.md)
and [docs/live-nse-bse.md](docs/live-nse-bse.md). Decision records: ADR-0010, ADR-0011.

## One instruction file for every agent

`CLAUDE.md` is the **only** instruction file anyone edits. `tst agents sync` renders
everything else, as declared in `agents.yaml`:

| file | agent | how it renders |
|---|---|---|
| `AGENTS.md` | Codex, Cursor, Aider, Jules, Amp and other AGENTS.md readers | inlined (imports expanded) |
| `GEMINI.md` | Gemini CLI | `@./CLAUDE.md` import |
| `QWEN.md` | Qwen Code | `@./CLAUDE.md` import |
| `GROK.md` | Grok CLI | inlined |
| `KIWI.md` | Kiwi / Kimi CLI | inlined |
| `OLLAMA.md` | Ollama-backed agents | inlined |
| `.github/copilot-instructions.md` | GitHub Copilot | inlined |
| `.ollama/Modelfile` | `ollama create trading-desk -f .ollama/Modelfile` | `SYSTEM` block, `qwen3-coder` |
| `.agents/skills/**` | agents that read `.agents/skills` | mirror of `.claude/skills/**` |
| `.gemini/settings.json`, `.qwen/settings.json` | Gemini CLI, Qwen Code | MCP servers from `.mcp.json`; kite's write tools in `excludeTools` |
| `.cursor/mcp.json`, `.vscode/mcp.json` | Cursor, VS Code / Copilot | MCP servers from `.mcp.json` |

Every generated file carries a header with the SHA-256 of its source, and
`tst agents sync --check` fails when any file is stale.

**How a feature from any agent reaches all of them:**
1. Gemini, Codex or any other agent adds bullets under `## Proposed shared rules` at
   the end of *its own* file, or adds a skill under either skills mirror.
2. On the PR, `agent-sync.yml` runs `tst agents sync`. It hoists the bullets into
   `CLAUDE.md`'s `## Shared rules` (deduplicated and attributed), copies the skill to
   the other mirror, regenerates every file and pushes the result to the PR branch.
3. On merge to `main`, the workflow runs again and heals any drift.
4. Locally, a Claude Code `PostToolUse` hook runs the same sync after every edit to
   `CLAUDE.md`, `agents.yaml` or a skill.

`.claude/` holds the Claude-specific parts:
- 9 subagents: the eight desk roles (scout, analyst, designer, builder, verifier,
  quant, portfolio-manager and head-of-desk) and hedge-fund-manager;
- 7 skills: research-cycle, add-strategy, add-source, add-metric, pr-report,
  sync-agents and hedge-fund-manager.

## The PR impact report

Every PR gets one comment, updated in place, modelled on data-platform's
`pf pr report` (see [PR #635](https://github.com/Atomz-org/data-platform/pull/635)):

- **Verdict:** 🔴 BLOCK / 🟡 REVIEW / 🟢 CLEAR, with every reason listed.
- **Headline:** files, layers, blast radius (models, metrics, exposures, strategies),
  conformance, agent sync and **loop readiness** (0–100). Readiness is weighted:
  gate 25, agents 15, conformance 15, ledger 15, tests 10, kg 10, okf 5, criteria 5.
- **A Mermaid impact graph** from the PR to the layers, projects and graph nodes it
  touches.
- **Layers touched**, with severity: strategies, backtest engine, costs, research
  loop, dbt marts, semantic layer, ontology, toolkit, CI and so on.
- **Projects touched:** blast radius from the knowledge graph (downstream of every
  changed seed, source and model), exposure owners and conformance.
- **Graph diff:** nodes and edges added and removed, by kind.
- **Gate:** path-policy findings (read-only, append-only, generated, maintainer and
  secrets), each with its reason from `gate.yaml`.
- **Ontology conformance, OKF currency, agent-context sync.**
- **Research ledger:** new records, trials and verdicts per mode, and whether the
  chain is intact.
- **Criteria changes:** a changed `gate.yaml` `research:` bar without a new ADR blocks
  the PR.
- **Vendored upstreams:** pin → upstream head, commits behind, adopted paths that
  changed.
- **An optional three-sentence Claude summary** (`--narrate`, when `ANTHROPIC_API_KEY`
  is set as a repository secret).

Reproduce it locally with `uv run tst pr report --base origin/main`
(`--head WORKTREE` for uncommitted work). It also writes JSON for other tools.

## Claude features used

| feature | where |
|---|---|
| **Loop engineering** | a scheduled research loop with an autonomy ladder, promotion from the ledger's record, pre-registration and a self-tightening luck line (`LOOP.md`, `research-loop.yml`) |
| **Subagents** | `.claude/agents/`: the eight desk roles and the hedge-fund-manager, each with only the tools its job needs |
| **Skills** | `.claude/skills/`: research-cycle, add-strategy, add-source, add-metric, pr-report, sync-agents, hedge-fund-manager (mirrored to `.agents/skills/`) |
| **Hooks** | `SessionStart` prints `STATE.md`. `PreToolUse` runs `tst gate hook`, which refuses edits to generated files, the ledger, the hold-out, `vendor/` and secrets, refuses force-pushes and pin bumps, and refuses any Kite tool mode outside the read-only list. `PostToolUse` re-syncs the agent files and MCP configs |
| **MCP** | `tst mcp`, a read-only server over the desk (state, verdicts, strategies, KG queries, ontology, criteria), plus Zerodha Kite (read-only, OAuth), Live-NSE-BSE (IndianAPI, run pinned and isolated by `tst vendor serve`), AlgoTradingHub (remote validation, OAuth), Vibe-Trading and OpenBar. One `.mcp.json` generates every other agent's MCP config |
| **Claude API** | the loop's proposer and the PR narration use `claude-opus-5-5` with structured JSON outputs, an effort setting, server-side refusal fallbacks and a deterministic fallback when no credentials exist |
| **Claude Code GitHub Action** | `claude.yml`: mention `@claude` on an issue or PR. It works under the same `CLAUDE.md` and gate |

## Integration with data-platform

This repository follows data-platform's group contract: the layout, names, ontology,
annotations, OKF, knowledge-graph IDs, `loops.yaml`, the `PF_DUCKDB_PATH` warehouse and
the PR-report semantics. Three ways in:

1. **Export** (recommended). `uv run tst export data-platform --target ../data-platform`
   copies `groups/trading/` into a platform checkout:
   - it adds `pf` to the project dependencies, which switches `@annotate` to the
     platform registry;
   - it adds the platform dbt macro path;
   - with `--platform-kinds-only`, it folds the research graph kinds into platform
     kinds.

   It writes nothing outside `groups/trading/`, and it never touches the platform's
   `vendor/` pins or `provenance/` trail.
2. **Adopt by URL** with the platform's onboarding command. The project is already in
   the shape it expects.
3. **Side by side.** A platform project attaches this warehouse READ_ONLY and reads
   the strategy marts.

Inside the platform, `pf check`, `pf group verify trading`, `pf kg build` and the
Dagster definitions in `src/trading_india/definitions.py` take over from `tst`. Full
contract and checklist: [docs/integration.md](docs/integration.md) and
[integration/data-platform/](integration/data-platform/README.md).

## Upstreams

| upstream | role here |
|---|---|
| [whatifnse/ath-quant-desk](https://github.com/whatifnse/ath-quant-desk) | the desk charter, roles and R/B/V1–V6 pipeline; the AlgoTradingHub MCP ([connect your AI](https://algotradinghub.io/docs/connect-your-ai)) |
| [whatifnse/india-day-trader-skill](https://github.com/whatifnse/india-day-trader-skill) | 11 NSE/BSE day-trading skills, installable as a Claude Code plugin from `vendor/` |
| [whatifnse/awesome-claude-trading](https://github.com/whatifnse/awesome-claude-trading) | 44 strategy cards, ingested by `strategy_library` and linked to strategies in the graph |
| [whatifnse/Vibe-Trading](https://github.com/whatifnse/Vibe-Trading) | optional multi-market research agent over MCP ([vibetrading.wiki](https://vibetrading.wiki/home/)) |
| [whatifnse/OpenBar](https://github.com/whatifnse/OpenBar) | optional local market terminal over MCP |
| [whatifnse/kite-mcp-server](https://github.com/whatifnse/kite-mcp-server) | the reference for Zerodha's Kite MCP: tool modes, response shapes and client setup (the hosted server at `mcp.kite.trade` is what agents connect to) |
| [whatifnse/Live-NSE-BSE-MCP](https://github.com/whatifnse/Live-NSE-BSE-MCP) | the `live-nse-bse` MCP server over IndianAPI (fundamentals, analyst targets, news, market lists, mutual funds, commodities), served at its pin by `tst vendor serve`; its results land through the `nse_bse` source |
| [Atomz-org/data-platform](https://github.com/Atomz-org/data-platform) | the platform this group is built for: `tst platform` runs its `pf` engine at the pin, with this group exported into an isolated workspace, and CI runs the platform's pull-request checks through it (docs/platform.md, ADR-0012) |

They are pinned to exact commits in `vendor.lock.json` and fetched **read-only** by
`tst vendor fetch`. Upstream code is data: `vendor/` is never imported or executed, and
moving a pin is a maintainer decision. The one upstream that runs, the Live-NSE-BSE MCP
server, is built from git at its pin into an isolated environment by `tst vendor serve`.

They are not git submodules yet. This repository uses git's SHA-256 object format and
the upstreams are SHA-1, so git refuses to record them as submodules.
[docs/upstreams.md](docs/upstreams.md) gives the options: recreate the repository as
SHA-1 and run `tst vendor fetch --submodules`, keep the pinned clones, or mirror the
upstreams as SHA-256.

## CI workflows

| workflow | when | what |
|---|---|---|
| `ci.yml` | PR, push | ruff; ontology validate; OKF, agent-sync and KG `--check`; eval cases; gate; pytest; a small synthetic `dbt build` |
| `agent-sync.yml` | PR, push to main | re-syncs every agent file and skill mirror; pushes the fix to the PR branch; heals main after merge |
| `pr-report.yml` | PR | builds and upserts the impact report; uploads it as an artefact; fails on BLOCK |
| `research-loop.yml` | weekdays 10:30 UTC (16:00 IST), manual | fetches upstreams, re-ingests, runs one cycle (data mode from the `TST_DATA_MODE` repository variable, synthetic by default), posts the outcome to the `research-desk` issue (a PR only at L2) |
| `vendor-drift.yml` | weekly | opens or updates an issue when an upstream moves past its pin |
| `claude.yml` | `@claude` mentions | Claude Code under this repo's rules |

Secrets: `ANTHROPIC_API_KEY` is optional (Claude proposer, PR narration and
`@claude`). `AGENT_CONTEXT_TOKEN` is optional; it lets the sync push trigger CI again.

## Configuration

| variable | default | meaning |
|---|---|---|
| `TST_DATA_MODE` | `synthetic` | `synthetic` or `yahoo` |
| `PF_DUCKDB_PATH` | `groups/trading/projects/trading-india/data/trading_india.duckdb` | the warehouse |
| `TST_PROPOSER` | `thompson` | `claude` to let Claude rank candidates (needs the `llm` extra and credentials: `ant auth login` or `ANTHROPIC_API_KEY`) |
| `TST_UNIVERSE_LIMIT` | all 30 | smaller universe for fast runs (CI uses 8) |
| `TST_RESEARCH_DIR` | `research/<mode>` | where the ledger and cards go (tests use a temp dir) |
| `OPENBAR_API_KEY` | — | only for the optional OpenBar MCP server |
| `KITE_USER_ID` | — | optional guard: refuse Kite snapshots of any other account. Never committed |
| `KITE_SNAPSHOT_DIR` | `data/kite` | where Kite MCP snapshots are read from |
| `ISE_API_KEY` | — | IndianAPI key for the optional `live-nse-bse` server. Only `tst vendor serve` reads it |
| `NSE_BSE_SNAPSHOT_DIR` | `data/nse_bse` | where Live-NSE-BSE MCP snapshots are read from |

Copy `.env.example` to `.env` for local values. `.env` is gitignored, and the gate
blocks it.

## Guard rails

| rule | enforced by |
|---|---|
| no orders, no credentials | no order code; Kite is read-only (`gate.yaml` `broker:`, the hook, `excludeTools`, a test scanning for order paths); Kite OAuth lives in the agent's client; the gate blocks secrets |
| personal data stays local | Kite snapshots and reports under gitignored `data/`; PII dropped before the warehouse; never in a PR, `STATE.md`, the ledger or the graph |
| ledger append-only, hold-out sealed | `gate.yaml` + `tst gate hook` (agents) + `tst gate check` (PRs) + `Ledger.verify()` |
| criteria fixed before results | criteria hash in the ledger; the PR report blocks a bar change without an ADR |
| no look-ahead, costs always on | the engine's next-open fills; a truncation test for every rule-based strategy; costs loaded from config |
| upstream code is data | `vendor/` is read-only to agents; nothing imports it; pins need a maintainer; the one served upstream runs at its pin, isolated, with one key |
| generated files are regenerated | the hook refuses the edit and names the command; CI `--check`s |
| non-additive measures are never summed | `tst ontology validate` |
| a PR changes at most 10 files; bigger changes ship as stacked PRs | `gate.yaml` `pr:`; `tst pr size`; `tst pr stack plan` / `build` split by layer in dependency order (the `stack-prs` skill); the PR report blocks a PR over the limit |
| whatifnse is the co-author, no Claude Code line | `.claude/settings.json` `attribution`; the `.githooks/commit-msg` hook (`uv run tst attribution install` once per clone); the `attribution` workflow on every PR |
| CodeRabbit comments become issues, posted as whatifnse | `tst coderabbit sync` (refuses any other login) and the `coderabbit-issues` workflow: one issue per review thread on [org project 1](https://github.com/orgs/Trading-Science-Hub/projects/1), closed when the thread is resolved ([docs/coderabbit.md](docs/coderabbit.md)) |

## Limitations

- **Synthetic by default.** The synthetic market is a regime-switching process. It
  exercises the pipeline but says nothing about real markets.
- **Survivorship bias.** The universe is today's large caps, so real-data backtests
  overstate returns (ADR-0003).
- **Costs are an approximation** of the NSE schedule. The futures STT rate in
  `config/costs_nse_equity.yaml` is flagged for verification against the current
  circular.
- **End-of-day only.** There are no intraday bars, no corporate-action feed beyond
  adjusted closes, and no borrow market.
- **A validated strategy is not a recommendation.** Validation lowers the chance a
  result is luck; it does not remove it.
- **The portfolio review describes the past.** Volatility, beta and correlation come
  from a year of daily closes, and the rebalance is a starting point for your own
  decision. P/E, dividend yield and news need the optional IndianAPI snapshot; they
  are point-in-time, as IndianAPI reports them, and never feed a backtest.

## Contributing

1. Read `STATE.md`, then `groups/trading/projects/trading-india/kg/context_card.md`.
2. Use the skill for the job: `add-source`, `add-strategy` or `add-metric`. A new
   strategy starts as a lead and a card, **before** any backtest.
3. Run `uv run pytest -q && uv run ruff check . && uv run tst ontology validate && uv run tst kg build --check && uv run tst agents sync --check`.
4. Open a PR. The impact report comments with the verdict.

Edit `CLAUDE.md`, never a generated agent file. To propose a rule from another agent,
use `## Proposed shared rules` in that agent's file.

## Licence and attribution

MIT ([LICENSE](LICENSE)). Upstreams keep their own licences ([NOTICE](NOTICE)). The
strategy cards are CC BY 4.0, based on
[awesome-claude-trading](https://github.com/RitOnchain/awesome-claude-trading) by
@RitOnchain. The research pipeline and desk roles are adapted from ath-quant-desk.
kite-mcp-server is by Zerodha Tech, and Live-NSE-BSE-MCP by GKDEV (both MIT, via the
whatifnse forks). The hedge-fund-manager review follows an article by Kushal Banda.
