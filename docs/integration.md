# Integrating with Atomz-org/data-platform

This repository is a **data-platform group that also runs on its own**. It follows the
platform's conventions (layout, ontology, annotations, knowledge-graph schema, loops
and PR report), so the same code works here with the light `tst` toolkit and there
with `pf`, without edits.

```mermaid
flowchart LR
  subgraph TST["trading-science-tree (standalone)"]
    G1["groups/trading/<br/>group.yaml · ontology · okf · loops"]:::grp
    P1["projects/trading-india<br/>dlt · dbt · science · loop"]:::proj
    T1["tst<br/>gate · sync · report · kg · export"]:::tool
  end
  subgraph DP["Atomz-org/data-platform"]
    G2["groups/trading/ (copied)"]:::grp
    PF["pf<br/>check · kg · loops · pr report · Dagster"]:::tool
  end
  P1 -- "@annotate → pf.ontology.annotate<br/>(trading_india._compat)" --> PF
  G1 -- "tst export data-platform" --> G2
  T1 -. "same graph.json schema,<br/>same verdict semantics" .-> PF
  classDef grp fill:#e0f2f1,stroke:#00897b
  classDef proj fill:#ede9fe,stroke:#7c3aed
  classDef tool fill:#dbeafe,stroke:#2563eb
```

## The contract both sides keep

| concern | here | in data-platform | how they stay equal |
|---|---|---|---|
| layout | `groups/<g>/projects/<p>/`, uv workspace `groups/*/projects/*` | same | identical paths and workspace globs |
| names | `^[a-z][a-z0-9]*(-[a-z0-9]+)*$` | same | `trading`, `trading-india` |
| ontology | `ontology/instance.yaml` + `extension.yaml` over platform classes | `pf check` against `platform/src/pf/ontology/concepts.yaml` | `tst ontology validate` checks the same rules against a copied subset (`toolkit/src/tst/ontology/platform_concepts.yaml`) |
| annotations | `trading_india._compat.annotate` | `pf.ontology.annotate` | the shim delegates to pf when it can import it; export format `{"version": 2, "resources": [...]}` in `contracts/annotations.yaml` |
| OKF bundle | `tst okf build` → `groups/<g>/okf/` | `pf tool okf build --group <g>` | same files and front matter |
| knowledge graph | `tst kg build` → `kg/graph.json` | `pf kg build` → `kg/graph.duckdb` + `graph.json` | same node and edge kinds and ID scheme. This repo adds a research layer (`Strategy`, `StrategyCard`, `Upstream`; `implements`, `reads`, `subclass_of`), listed under `schema.extensions`, which `--platform-kinds-only` folds into platform kinds |
| warehouse | DuckDB at `PF_DUCKDB_PATH` | same variable | dbt `profiles.yml` reads it in both |
| loops | `groups/<g>/loops.yaml` (autonomy lower-only) | same file, applied over the platform registry | same keys |
| PR report | `tst pr report` (`<!-- tst-pr-report -->`) | `pf pr report` (`<!-- pf-pr-report -->`) | same verdicts (BLOCK / REVIEW / CLEAR), same footer and readiness idea. Different markers, so both can comment on one PR |
| orchestration | `tst run` (`pipeline.py`) | Dagster via `pf.runtime.dagster_runtime.build_definitions` | `src/trading_india/definitions.py` is loaded only inside the platform |

## Keeping both in step (ADR-0014)

The group lives in both repositories. It is written here. data-platform's
`groups/trading/` is rebuilt from it, and data-platform's platform changes come back as a
proposed pin. The two repositories can't share history: this one is SHA-256 (ADR-0009) and
data-platform is SHA-1, so no submodule or subtree can join them. The link is a copy that
names its source commit in `groups/trading/sync.json` and in a `Sync-Origin` trailer.

```mermaid
flowchart LR
  subgraph TST["trading-science-tree"]
    A["groups/trading/<br/>written here"]:::grp
    PIN["vendor.lock.json<br/>the data-platform pin"]:::tool
  end
  subgraph DP["Atomz-org/data-platform"]
    G["groups/trading/<br/>rebuilt by the sync"]:::grp
    E["platform/ · the pf engine"]:::tool
  end
  A -- "platform-publish: export + pf bootstrap<br/>at the pin, one PR there" --> G
  E -- "platform-follow: engine past the pin,<br/>one PR here" --> PIN
  PIN -. "pf at the pin builds the copy" .-> G
  classDef grp fill:#e0f2f1,stroke:#00897b
  classDef tool fill:#dbeafe,stroke:#2563eb
```

| direction | runs | writes | never writes | lands as |
|---|---|---|---|---|
| down | `platform-publish`: on a push to main that touches the group or the pin, and daily | data-platform's `groups/trading/**`, the project's generated workflow and the group's share of `uv.lock` | data-platform's engine, its other groups and its `main` | one pull request on `sync/trading-science-tree/…`; an open one with the same build stays, and a newer build closes it |
| up | `platform-follow`: daily, or on a `data-platform-main` dispatch | this repository's `vendor.lock.json` pin and the maps pf derives from it | the group | one pull request here per newest engine commit; merging it is the maintainer's decision (rule 5) |

**Why there is no loop:**
- **Separate writes.** Each direction writes only what the other never writes.
- **The rebuild settles.** It is a function of the group and the pin. It runs `pf bootstrap`
  until a pass changes nothing, so merging its output gives the next run nothing to do. A file
  that differs only in pf's per-run stamps (otop's commit and times, dbt's `.user.yml` id)
  keeps data-platform's copy.
- **It waits for the pin.** The rebuild waits while the pin is behind data-platform's engine,
  so two pf versions never take turns rewriting the group.
- **The pin side skips sync commits.** `platform-follow` ignores commits that carry the sync's
  trailer or merge its branch. It also ignores changes to other groups.
- **A person merges every sync.** One human change starts at most one pin PR here and one
  group PR there, and both then sit at a fixed point.

**An edit made to `groups/trading` inside data-platform** is replaced by the next sync. That
sync's pull request lists the edit, and a `platform-sync` issue here asks for it to be made
in this repository.

### Setup

| secret | where | what it lets the sync do |
|---|---|---|
| `DATA_PLATFORM_TOKEN` | this repository | open pull requests on Atomz-org/data-platform: a fine-grained token, or a GitHub App's, with contents and pull-request write there. Without it, `platform-publish` publishes nothing. |
| `PLATFORM_FOLLOW_TOKEN` (optional) | this repository | open the pin pull request with its checks running. A pull request opened with the repository's own token starts no workflow. |

To have data-platform start `platform-follow` on every push to its main, a data-platform
maintainer can add a step that sends the dispatch:

```bash
gh api repos/Trading-Science-Hub/trading-science-tree/dispatches -f event_type=data-platform-main
```

Locally, with a data-platform checkout beside this one:

```bash
uv run tst platform follow                                  # has the engine moved past the pin?
uv run tst platform publish --target ../data-platform       # stage data-platform's copy there
```

## Pattern 1: export by hand

Copy the group into a platform checkout and open a platform PR:

```bash
uv run tst export data-platform --target ../data-platform --dry-run      # see the plan
uv run tst export data-platform --target ../data-platform --platform-kinds-only
cd ../data-platform
uv sync && uv run pf check && uv run pf group verify trading
uv run pf kg build trading trading-india
git checkout -b feat/add-trading-group && git add groups/trading   # then open a PR
```

The export writes **only** under `<target>/groups/trading/`. It never touches the
platform's `vendor/` pins or its `provenance/` audit trail, and it never commits.
It leaves out warehouses, dbt targets and the synthetic demo ledger. It applies three
patches:
- adds `pf` to the project dependencies;
- adds the platform dbt macro path;
- with `--platform-kinds-only`, folds the graph's extension kinds into platform kinds.

## Pattern 2: adopt by URL

data-platform can onboard an external repository as a project
(`pf onboard <group> <project> <git-url>`). This repository's project is already in
the platform's shape, so onboarding finds annotated dlt sources, a dbt project with
`meta.ontology_class` and roles, `contracts/annotations.yaml`, `kg/`, `decisions/` and
evals where it expects them.

## Pattern 3: run side by side

Keep this repository as the research desk and let the platform read its outputs. The
marts (`fct_strategy_signals_daily`, `fct_strategy_leaderboard`,
`fct_model_forecasts_daily`) are ordinary dbt models in a DuckDB file. A platform
project can attach that file READ_ONLY, the way the platform's roll-up projects read
their sister projects.

## What changes ownership inside the platform

| | here | inside data-platform |
|---|---|---|
| path policy | `gate.yaml` + `tst gate hook` | the platform gate and agent hook |
| upstream pins | `vendor.lock.json` (`tst vendor`) | the platform vendor registry; bumping a pin stays a maintainer decision |
| research ledger | `research/<mode>/ledger.jsonl` (append-only) | same file. It is research data, not platform provenance |
| agent context | `tst agents sync` | the platform's agent-context workflow (`pf` agentcontext) |

## Checklist for a platform PR

- `pf check` is clean. The ontology extension needs no platform class change.
- `pf group verify trading` passes at `lifecycle: provisioned`, where a shortfall is a
  warning. Set it to `active`, where it is an error, once the first live-data cycle is
  reviewed.
- `group.yaml` `owner.contact` is a team channel, not a personal address.
- The project's `tools.yaml` enables only tools the platform ships.
- The research ledger for `yahoo` (if present) has an intact chain:
  `uv run python -c "from trading_india.loop.ledger import Ledger; print(Ledger().verify())"`.
