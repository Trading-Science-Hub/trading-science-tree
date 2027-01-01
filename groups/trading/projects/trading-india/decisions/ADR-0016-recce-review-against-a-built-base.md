# ADR-0016: Recce reviews every change against a base built from the same synthetic data

**Status:** accepted · 2026-12

## Context
`tst pr report` and the knowledge graph give the *structural* answer to "what does this
change affect": which marts sit downstream, which metrics read them. They say nothing about
what the change did to the numbers. A rounded return, a dropped session or a sector that
disappears passes every dbt test and moves every backtest.

[Recce](https://docs.reccehq.com/) answers that half. It compares a change's dbt build with
a base build: lineage, schema, row counts, value, profile, histogram, top-k and query diffs,
driven by the preset checks in `transform/recce.yml`. A diff needs two warehouses, and the
base one is the hard part. data-platform's `pf tool recce ci` pulls a base build from an
artifact bucket. This repository has no bucket, so the `recce` job mirrored from data-platform
(`trading-india.yml`) always skips its diff, and Recce had never compared anything here.

Two facts make a bucket unnecessary here:
- The synthetic data is deterministic and offline. A base built in CI from the base commit is
  the same base every time, and any difference between the two sides is the change's.
- dbt-duckdb names a node's database after its warehouse file. A base built into
  `trading_india_base.duckdb` has a manifest whose every relation says `trading_india_base`.
  A connection to the change's warehouse that attaches the base file under that name answers
  both sides' queries correctly. No schema prefix is needed, and the project's schema names
  stay as they are.

## Decision
- **`tst recce review` builds both sides itself.** It builds the merge-base of the base ref
  and the head commit, and the head commit, each in a throwaway worktree. Each build runs
  `tst run --stages ingest transform land research --no-ml` and then `dbt docs generate`,
  with `TST_DATA_MODE=synthetic` and empty Kite and Live-NSE-BSE snapshot directories. Each
  writes its own DuckDB file.
- **The research loop never runs in a review.** `loop` appends to the ledger (rule 2), and
  `science` writes research outputs. `land` and `research` only read the committed ledger.
- **Recce runs once, against the `recce` dbt target.** That target opens the change's
  warehouse and attaches the base warehouse read-only. The base build's `manifest.json` and
  `catalog.json` become `target-base/`. `recce run` writes a state file and a summary, and
  the state file carries both manifests, so `recce server --review` opens it anywhere.
- **The recce-review workflow runs it on every pull request that touches the project.** It
  posts the summary as one comment that it updates in place, and keeps the state file as an
  artifact for 14 days. A check that finds a difference is a finding for the reviewer. A
  check that can't run fails the job.
- **The base on main is kept fresh, as Recce's CD step does.** On every push to `main`, nightly
  and by hand, the workflow builds `main` the same way and keeps it as the `recce-base`
  artifact. A pull request whose merge-base is that commit reuses it instead of building
  its base again. Any other base is built on the spot, so a stacked PR is still diffed
  against the PR below it.
- **The review says when its base branch has moved.** That is Recce's branch-sync check. The
  review still compares against the merge-base, and the comment says how many commits the
  base branch is ahead.
- **Both sides are laid out alike.** dlt's merge into its final tables doesn't keep row
  order, so a float average differs in its last digits between two builds of the same rows.
  `fct_daily_bars`, the mart the profile check reads, is stored in key order, and the
  `recce` target runs DuckDB on one thread. A profile mismatch is then a real one.
  `dbt_project.yml` sets `state_modified_compare_more_unrendered_values`, so a side's
  warehouse file never makes a model look modified.
- **Open source only.** No Recce Cloud upload, PR agent or LLM insights, and no Recce MCP
  server for now. Telemetry is off in every run (`RECCE_DISABLE_TELEMETRY`, `DO_NOT_TRACK`).
- **The `recce` job mirrored from data-platform stays as it is.** It is data-platform's
  per-project check, job for job (ADR-0012), and it runs there where the bucket exists.

## Consequences
- Each review builds the warehouse twice. On the 8-instrument CI universe that takes
  roughly a minute and a half.
- The review compares *code*, not data: both sides read the same synthetic inputs. A
  change to a source's synthetic generator shows up as a data difference, which is what it is.
- This repository is public, so its comments and artifacts are public. The review reads
  synthetic data only, and its value-level checks name no portfolio or Kite model, so no
  account data can reach one (rule 7).
- A preset check that names a model renamed by a change fails that change's review, and the
  same PR updates `transform/recce.yml`.
