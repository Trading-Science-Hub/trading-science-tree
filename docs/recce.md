# Recce: a data diff of every pull request

[Recce](https://docs.reccehq.com/) compares two dbt builds of the same project: a base and
the change. Lineage tells you which models a change can reach. Recce shows what it did to
them: schemas, row counts, values, distributions and any query you write.

Here the review runs on every pull request that can move a mart, and locally with one
command. Both sides are built on the spot from synthetic data (ADR-0016). No artifact store
is needed and no account data is involved.

## Run it locally

```bash
uv sync --extra recce                          # Recce 1.x, in this workspace only
git commit ...                                 # the review builds commits, not the working tree
uv run tst recce review --base origin/main     # ~2 minutes at the CI's universe of 8
uv run tst recce serve                         # the same review in Recce's UI, on 127.0.0.1:8000
```

`tst recce review` prints one line per check and exits with:

- 0 when every check ran;
- 1 when a check couldn't run;
- 2 when a side didn't build, or the head has no `transform/recce.yml`.

A check that finds a difference is a finding, not a failure.

| option | default | what |
|---|---|---|
| `--base` | `origin/main` | the branch the change goes into; the base side is its merge-base with `--head` |
| `--head` | `HEAD` | the commit to review |
| `--out` | `.recce/` | the review directory (gitignored) |
| `--comment FILE` | off | also write the pull-request comment |
| `--pr-url`, `--base-branch`, `--head-branch`, `--run-url` | empty | metadata Recce and the comment show |
| `--keep-worktrees` | off | leave the two build worktrees in place, to debug a build |

`tst recce serve --state <file>` opens any state file, including one downloaded from a
workflow run. With the review's two warehouses beside it, as after a local review, new
queries in the UI run against both sides.

## How the two sides are built

1. The base is the merge-base of `--base` and `--head`, so a review shows the change alone,
   not whatever else landed on the base branch since.
2. Each side is checked out into its own throwaway git worktree.
3. Each side runs `tst run --stages ingest transform land research --no-ml`, then
   `dbt docs generate`, which writes the catalog that carries the column types. The
   environment is fixed:
   - `TST_DATA_MODE=synthetic`;
   - `TST_UNIVERSE_LIMIT=8` unless you set it;
   - the Kite and Live-NSE-BSE snapshot directories point at an empty directory;
   - telemetry is off.

   The working checkout's `data/` is never read. The `science` and `loop` stages never run,
   so the ledger is never written (rule 2).
4. The base builds into `trading_india_base.duckdb`, so every relation in its manifest is
   named `trading_india_base`. The head builds into `trading_india.duckdb`.
5. The head's `transform/target-base/` gets the base's `manifest.json` and `catalog.json`.
6. Recce runs once, against the dbt target `recce` (`transform/profiles.yml`). That target
   opens the head's warehouse and attaches the base's read-only as `trading_india_base`,
   so one connection answers both sides.
7. The worktrees are removed. The review directory keeps the two warehouses and the files
   in the next section.

Synthetic data is deterministic, so the same commit always builds the same rows. Any
difference between the sides is the change's.

## What Recce runs

Every step is a Recce OSS command, and every one is in the build log:

| step | Recce command | output |
|---|---|---|
| the base artefacts are in place | `recce check-base` | `base_artifacts` in `review.json`; missing artefacts fail the review |
| the `recce` target connects | `recce debug` | the build log |
| column-level lineage of both sides | `recce init --cache-db` | `cll_cache.db`, used by `tst recce serve` (`recce server --enable-cll-cache`) |
| the preset checks | `recce run --output --summary` | `recce_state.json`, `recce_summary.md` |
| the review UI | `recce server --review` | `tst recce serve` |

`review.json` is this repository's verdict on the state file: each check's status and,
for row counts and value diffs, whether it moved.

## The preset checks

`groups/trading/projects/trading-india/transform/recce.yml` holds the checks, one or more of
each type Recce has:

| type | check | asks |
|---|---|---|
| `lineage_diff` | Lineage of what changed | models, semantic models and metrics the change touches, and everything downstream |
| `schema_diff` | Schema of what changed | columns added, removed or retyped in a changed model or downstream of it |
| `schema_diff` | Schema of the core marts | the marts every strategy and the portfolio review read |
| `row_count_diff` | Row counts of changed tables | rows on each side for every changed table model and its children |
| `row_count_diff` | Row counts of the marts strategies read | the same, for the marts the research loop reads, touched or not |
| `value_diff` | Value diff of daily bars | row-level differences in prices, volume and returns, on `bar_id` |
| `value_diff` | Value diff of the feature store | the features the classifiers read, on `feature_id` |
| `value_diff_detail` | Changed rows of the strategy leaderboard | each leaderboard row whose numbers differ, side by side |
| `profile_diff` | Profile of daily bars | not-null, distinct, min, max, mean and median per column |
| `histogram_diff` | Histogram of daily returns / volume | binned `ret_1d` (a float) and `volume` (an integer) |
| `top_k_diff` | Instruments by sector / Sessions by trend state | the sector mix of the universe; how often each trend state occurs |
| `query_diff` | Sessions and mean return per instrument | one row per instrument per side, so a dropped session shows on its instrument |
| `query` | Research outcomes on this change | strategy revisions per outcome, on the change's build |

Lineage and schema checks are structural. Recce answers them from the two manifests and
records no run for them, so the verdict lists them as `Structural`.

A model that is new in a change reads N/A on the base side of a row count. That is expected.

### Adding or changing a check

Edit `transform/recce.yml` in the same PR as the model it watches.
`toolkit/tests/test_recce.py` fails when:

- a check type is missing;
- a check names a model that doesn't exist, so renaming a model means updating its checks;
- two checks share a name;
- a check that reads rows names a model built from Kite snapshots (`marts/portfolio`,
  `staging/kite`).

The comment goes on a public pull request, so the last rule stays even though the builds
have no snapshots (rule 7).

## In CI

The `recce-review` workflow runs the same command on a pull request that touches the
project's code, models, config, research records or dependencies. It reviews the PR's head
commit against its own parent branch, so in a stack each PR is diffed against the PR below
it. Then it:

- writes the comment into the job summary;
- uploads the `recce-review` artifact, kept for 14 days: the state file, the summary,
  `review.json`, the lineage cache and the build log, never a warehouse;
- keeps one comment on the PR up to date, found by its `<!-- tst-recce-review -->` marker,
  only for a PR from this repository. A fork's PR gets a read-only token; its job summary
  still has the comment.

The workflow reads no secret, and its checkout keeps no token, because the builds run the
PR's code. `toolkit/tests/test_recce_workflow.py` holds it to that.

`trading-india · recce` is a different job: data-platform's own. It diffs against base
builds kept in data-platform's artifact store, and it is skipped while
`PF_ARTIFACTS_ACCESS_KEY_ID` is unset.

## Not used

Recce Cloud (`recce share`, `recce cloud`, `connect-to-cloud`, any `--cloud` flag) and the
Recce MCP server (`recce mcp-server`) are not used. Every review here is local or in this
repository's Actions, and its results are files you can read.

## Reading a red review

- **a side didn't build (exit 2).** `build.log` in the review directory, or in the artifact,
  has the failing `tst run` or `dbt docs generate`. A base that fails to build is the
  parent branch's problem. A head that fails to build fails `ci` too.
- **a check couldn't run (exit 1).** The comment names it. Usually it names a model this
  change renamed or removed: update `transform/recce.yml`.
- **column-level lineage wasn't computed.** `recce init` couldn't parse a model's SQL. The
  review still passes; the UI computes lineage on demand.
