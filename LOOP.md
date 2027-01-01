# LOOP.md — the loops, their autonomy, and how they learn

Loop engineering here means four things.

- **A loop is a scheduled, bounded job.** Each one has a token budget, a written
  record and an autonomy level.
- **A loop improves only through its record.** It has no hidden state; the ledger is
  what it learns from.
- **What a loop may change is gated.** `gate.yaml` paths, enforced by the
  `tst gate hook` and the PR report.
- **Autonomy is earned from that record and granted by a person.** A loop never
  grants it to itself.

The shape follows Atomz-org/data-platform's LOOP.md and ath-quant-desk's charter.

## The loops

| loop | cadence | budget | autonomy | what it does | where it writes |
|---|---|---|---|---|---|
| `strategy-research` | weekdays 10:30 UTC (after the NSE close) | 8k tokens with the Claude proposer, else 0 | **L1** | propose → R/B/V1…V6 → signals + HRP → land → dbt research → graph | `research/<mode>/`, `STATE.md`, `kg/` |
| `agent-context-sync` | every PR, and main after merge | 0 | **L2** | CLAUDE.md → every agent file; hoists proposed rules; mirrors skills | agent files, `.agents/skills/` |
| `vendor-drift` | weekly | 0 | **L1** | how far each pinned upstream moved; whether adopted paths changed | an issue |
| `freshness-triage` | daily after the close | 0 | **L1** | stale sources and marts (inside data-platform, the platform loop) | a finding |

Per-group settings live in `groups/trading/loops.yaml`. A group may only *lower*
the autonomy of a loop, never raise it.

## The autonomy ladder

| level | may | for `strategy-research` |
|---|---|---|
| L0 | nothing; dry run | the run is printed, no record is kept |
| **L1** | report | the cycle runs in CI. STATE.md goes to the job summary and to the *Research desk* issue, and the ledger delta is uploaded. **Nothing is committed.** To land a result, a human runs the cycle and opens a PR |
| L2 | reviewed PRs | the workflow also opens a PR with the ledger delta, STATE.md and `kg/`. The PR report grades it and a human merges it |
| L3 | unattended | not granted to any loop. A research result is never merged by a machine |

The current level is `gate.yaml` `autonomy.strategy-research`, a maintainer path.

### Promotion and demotion

L1 → L2 is proposed in a PR that edits `gate.yaml` and cites the ledger. It needs all
of these:
- at least 20 scheduled cycles on `yahoo` data with the chain intact;
- no BLOCK verdict on any research PR;
- no hold-out used twice;
- no criteria change without an ADR.

A maintainer approves it. Any revert of a loop-authored change, a broken chain or a
gate violation demotes the loop one level at once, in the same PR that fixes the cause.

## How the research loop improves itself

1. **It learns from its record.** The proposer reads the ledger. By default it uses
   Thompson sampling: each strategy family has a Beta(1 + validated, 1 + retired)
   posterior, and the loop samples families and tries their untested strategies
   first. A family that keeps failing is tried less but never banned. The proposer
   is deterministic for a given ledger and needs no model or network.
2. **It turns failures into lessons.** Every retirement writes a `lesson` record (the
   stage and the reason). The designer and head-of-desk agents read those lessons
   before proposing anything new.
3. **It proposes new work as leads, never as code.** With `TST_PROPOSER=claude`,
   Claude Opus 5.5 reads the leaderboard, the lessons and the published cards that
   no strategy implements yet. It answers through structured output (a JSON schema,
   validated again with pydantic) with a ranking plus *leads*: card-grounded ideas,
   each with a falsification test. Effort is set explicitly, server-side refusal
   fallbacks are on, and any failure falls back to Thompson sampling. At L1 and L2
   the loop never writes strategy code. A human or a coding agent builds the lead
   through the `add-strategy` skill.
4. **The bar rises with every trial.** V5's deflated Sharpe counts every V1 and
   V2-sweep trial in the ledger. The more the desk tries, the higher the Sharpe a
   new strategy needs to clear the luck line. That is what keeps a self-improving
   loop from becoming a self-deceiving one.
5. **The criteria never move to fit a result.** They are pre-registered: copied into
   each card and hashed into the ledger before the first stage runs.

## The validation pipeline (per strategy revision)

| stage | question | fails when (gate.yaml) |
|---|---|---|
| R | Is it pre-registered? | the spec lacks a hypothesis, rationale or reference (a hold-out already used for this revision **blocks** the run) |
| B | Does it build and trade? | fewer than 12 rebalances in the development window |
| V1 | Is the baseline worth testing? | Sharpe < 0.40, drawdown worse than −35%, or turnover > 30×/yr |
| V2 | Does optimisation help, and is the optimum stable? | neighbourhood stability < 0.50, or a neighbouring parameter loses money (cliff). A gain under 0.10 Sharpe keeps the defaults |
| V3 | Is it robust? | Sharpe at 2× costs < 0.10, bootstrap 5th-percentile Sharpe < −0.50, or block consistency < 0.50 |
| V4 | Does it hold walk-forward? | (warning) efficiency < 0.30 |
| V5 | Is it luck? | deflated Sharpe < 0.50 over all trials, or PBO > 0.50 |
| V6 | Does the sealed hold-out agree? | the V1 bar fails on the hold-out. Run **once** per revision |

Every stage is one hash-chained ledger record. `tst kg query <strategy>` shows the
evidence, and `fct_backtest_trials` and `rpt_research_funnel` put it in the warehouse.
