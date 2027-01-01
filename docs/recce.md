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
uv run tst recce base --ref main --out .recce/base   # optional: build a base once, for --base-from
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
| `--base-from DIR` | off | a prepared base (`tst recce base`), reused when its commit is the merge-base |
| `--comment FILE` | off | also write the pull-request comment |
| `--pr-url`, `--base-branch`, `--head-branch`, `--run-url` | empty | metadata Recce and the comment show |
| `--keep-worktrees` | off | leave the two build worktrees in place, to debug a build |

`tst recce serve --state <file>` opens any state file, including one downloaded from a
workflow run. With the review's two warehouses beside it, as after a local review, new
queries in the UI run against both sides.

## How the two sides are built

1. The base is the merge-base of `--base` and `--head`, so a review shows the change alone,
   not whatever else landed on the base branch since. When the base branch has moved past
   it, the comment says by how many commits (Recce's branch-sync check).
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

`tst recce base --ref <commit>` runs steps 2–4 for one commit and keeps the base warehouse,
its manifest and catalog, and `base.json` naming the commit. `tst recce review --base-from
<dir>` uses it instead of building the base, but only when that commit is the merge-base.

Synthetic data is deterministic, so the same commit always builds the same rows. Any
difference between the sides is the change's. The rows are also laid out alike: dlt's merge
into its final tables doesn't keep row order, so `fct_daily_bars`, the mart the profile
check reads, is stored in key order, and the `recce` target runs DuckDB on one thread. Without
both, a float average differs in its last digits and the profile check reports a mismatch
on every review.

## What Recce runs

Every step is a Recce OSS command, and every one is in the build log:

| step | Recce command | output |
|---|---|---|
| the base artefacts are in place | `recce check-base` | `base_artifacts` in `review.json`; missing artefacts fail the review |
| the `recce` target connects | `recce debug` | the build log |
| column-level lineage of both sides | `recce init --cache-db` | `cll_cache.db`, used by `tst recce serve` (`recce server --enable-cll-cache`) |
| the preset checks | `recce run --output --summary` | `recce_state.json`, `recce_summary.md` |
| the review UI | `recce server --review` | `tst recce serve` |

`review.json` is this repository's verdict on the state file. It records:

- each check's status;
- whether the check moved: Recce's summary lists it under "Data Mismatch Detected", or a row
  count or value diff differs;
- where the base came from;
- how far the base branch has moved;
- whether any dbt model changed.

When none changed, Recce calls the `state:modified` schema checks incomplete, because they
have nothing to compare. The comment says so.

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

The `recce-review` workflow has two jobs, the shape of Recce's CI and CD guides.

**`base`** runs on main: on every push that touches the watched paths, nightly at 02:00 UTC,
and by hand. It runs `tst recce base --ref HEAD`, reports `recce check-base` in the job
summary, and keeps the result as the `recce-base` artifact for 7 days.

**`review`** runs `tst recce review` on a pull request that touches the project's code,
models, config, research records or dependencies. It reviews the PR's head commit against
its own parent branch, so in a stack each PR is diffed against the PR below it.

Before any of the PR's code runs, it looks for main's last `recce-base` built from the PR's
merge-base. It reuses that base if it finds one, and otherwise builds it. Then it:

- writes the comment into the job summary;
- uploads the `recce-review` artifact, kept for 14 days: the state file, the summary,
  `review.json`, the lineage cache and the build log, never a warehouse;
- keeps one comment on the PR up to date, found by its `<!-- tst-recce-review -->` marker,
  only for a PR from this repository. A fork's PR gets a read-only token; its job summary
  still has the comment.

The workflow reads no secret, and its checkout keeps no token, because the builds run the
PR's code. The one step that uses the job's token, to find and download main's base, runs
before anything from the PR does. `toolkit/tests/test_recce_workflow.py` holds it to all
of that.

## Recce's CI/CD guides, item by item

Recce's guides ([Setup CI](https://docs.reccehq.com/setup-guides/setup-ci/),
[Setup CD](https://docs.reccehq.com/setup-guides/setup-cd/),
[environment best practices](https://docs.reccehq.com/setup-guides/environment-best-practices/))
are written for Recce Cloud. Here is each item and what this repository does in its place,
in open source:

| the guides | here |
|---|---|
| PR workflow: build the PR, `dbt docs generate`, `contents: read` + `pull-requests: write`, `concurrency` with cancel | `review` job: both sides built, docs generated, the same permissions plus `actions: read`, cancel per PR |
| `recce-cloud upload` of the PR's artifacts | the `recce-review` artifact, and the state file through `tst recce serve --state` |
| CD on push to main, a daily `0 2 * * *` refresh, `workflow_dispatch` | `base` job, the same three triggers |
| `recce-cloud upload --type prod` | the `recce-base` artifact, which a review reuses when it is the merge-base |
| base artefacts in GitHub Actions artifacts | yes, both of them |
| a schema per PR | a DuckDB file per side, attached under its own catalog name |
| `state_modified_compare_more_unrendered_values: true` | set in `transform/dbt_project.yml` |
| branch-sync check (`git rev-list --left-only --count`) | the comment says how many commits the base branch has moved; the diff stays against the merge-base |
| preset checks in `recce.yml`, `recce run`, `recce summary` | 15 checks of every type; `recce run --output --summary` |
| `recce server --review <state file>` | `tst recce serve` |
| `recce debug` | in every review's build log |
| fresh base artefacts | `recce check-base` before every review, and in the `base` job's summary |
| column-level lineage | `recce init` into the review directory; `recce server --enable-cll-cache` |
| Slim CI: `dbt build --select state:modified+ --defer` | not used: a full build takes about a minute here, and deferring would read the base while building the head |
| drop the PR schema when the PR closes | nothing to drop: no warehouse outlives its run, and the artifacts expire after 7 and 14 days |

`trading-india · recce` is a different job: data-platform's own. It diffs against base
builds kept in data-platform's artifact store, and it is skipped while
`PF_ARTIFACTS_ACCESS_KEY_ID` is unset.

## Not used

Recce Cloud is not used: `recce-cloud`, `recce share`, `recce cloud`, `connect-to-cloud`, any
`--cloud` flag, the PR agent, `/recce` commands and the LLM summaries. Neither is the Recce
MCP server (`recce mcp-server`). Every review here is local or in this
repository's Actions, and its results are files you can read.

## Reading a red review

- **a side didn't build (exit 2).** `build.log` in the review directory, or in the artifact,
  has the failing `tst run` or `dbt docs generate`. A base that fails to build is the
  parent branch's problem. A head that fails to build fails `ci` too.
- **a check couldn't run (exit 1).** The comment names it. Usually it names a model this
  change renamed or removed: update `transform/recce.yml`.
- **column-level lineage wasn't computed.** `recce init` couldn't parse a model's SQL. The
  review still passes; the UI computes lineage on demand.
