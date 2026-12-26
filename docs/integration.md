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

## Pattern 1: export (recommended)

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
