# data-platform as the engine: `tst platform`

This group is built for [Atomz-org/data-platform](https://github.com/Atomz-org/data-platform)
(docs/integration.md). The platform's `pf` engine is the authority on its conventions:
ontology conformance, the knowledge graph, impact analysis, architecture and harness maps,
loops, AI governance and DORA evidence. `tst platform` runs `pf` against this group, at
the commit pinned in `vendor.lock.json`, without copying the platform into this repository
(ADR-0012).

```bash
uv run tst platform prepare                        # build or refresh the workspace
uv run tst platform check                          # the platform's PR checks, scoped to `trading`
uv run tst platform check --only graph             # the checks whose name starts with "graph"
uv run tst platform run -- kg build trading trading-india   # any pf command
uv run tst platform run --no-prepare -- arch trading trading-india
uv run tst platform sync                           # bring pf's maps back; commit what it writes
uv run tst platform sync --check                   # are the committed maps current? writes nothing
```

`run` and `check` prepare the workspace first; `--no-prepare` reuses it as it is.
`tst platform`'s own flags go before `--`, and pf's after it.

## The workspace

`.platform/data-platform` is gitignored and throwaway (`TST_PLATFORM_DIR` moves it).
`prepare` rebuilds it to a known state every time:

| step | what | why |
|---|---|---|
| check out | clone the upstream marked with an `engine` block, check out its pin, discard anything a previous run left | every run starts from the platform as pinned |
| submodules | initialise the platform submodules the engine block lists (`vendor/ai-governance-framework`) | `pf air gate` assesses nothing without the AIR catalogue |
| export | `tst export data-platform --platform-kinds-only` into `groups/trading/`, then a local commit | pf reads tracked files: an untracked export shows every feature as a gap |
| environment | `uv sync` in the workspace | the exported project joins the platform's uv workspace, so its lock re-resolves there, never here |
| dbt parse | `dbt parse` for each exported project, with the platform's dbt | `pf kg` and `pf arch` read the manifest |

The workspace runs with this repository's environment minus `VIRTUAL_ENV`,
`PF_DUCKDB_PATH`, `UV_PROJECT_ENVIRONMENT` and `DBT_PROFILES_DIR`, so nothing in it
points back at this repository's warehouse or environment. pf is never imported by the
toolkit or the project. The workspace never writes here.

## The checks

`tst platform check` runs the checks data-platform runs on its own pull requests, each
scoped to this group. A required check that fails fails the command. A failed `prepare`
step fails it too, and the checks after a failed environment sync are skipped.

| check | pf command | asks | data-platform CI job |
|---|---|---|---|
| `environment`, `dbt parse <p>` | (prepare) | does the platform's environment install, and does its dbt parse the project | — |
| `group` | `pf group verify trading` | is the group manifest valid: lifecycle, owner, readiness | platform · `gates` |
| `tokens` | `pf tokens --group trading` | is every always-on card within budget | platform · `gates` |
| `ontology <p>` | `pf check --group trading --project <p> --no-impact` | does every source conform to the ontology and its topology | platform · `gates` |
| `graph <p>` | `pf kg check trading <p> --strict` | is the knowledge graph current | `<project>` · `kg-current` |
| `architecture <p>` | `pf kg build trading <p>`, then `pf arch trading <p> --check` | is the committed architecture map current | `<project>` · `architecture` |
| `air baseline <p>` | `pf air gate trading <p>` | is every AI control the project committed to enforced | `<project>` · `air-baseline` |
| `dora <p>` | `pf dora audit trading <p> --no-run --no-record` | is any DORA article breached by the committed governance files (gaps pass) | dora · `supply-chain` |
| `harness` | `pf harness trading --check` | are the group's and each project's harness maps current | agent-context · `check` |
| `loops` (reported) | `pf loop audit --group trading` | how well loops manage the group | platform · `gates` |

`architecture` fails at the current pin for one reason. `pf arch --check` refuses a
project directory that no platform feature claims, and two of this desk's are unclaimed:
`config/` (the cost schedule, universe and portfolio limits) and `research/` (the ledger,
hold-out, cards and leads). Neither can move, because rule 2 fixes the ledger's path.
The fix belongs in data-platform: a feature for each, or a way for a project to declare
its own. A `pf.tools` entry point in this project would add the two rows to every
project in a shared platform environment, so this repository does not use one. Until
the platform changes, the map is still made and synced, and every other row is checked.

`tst ontology validate` stays as the fast, offline check, against a copied subset of the
platform's rules. When it and `pf check` disagree, `pf check` wins, and the local rules
are brought into line.

## The maps pf makes

data-platform commits two maps beside each project and checks them on every pull request.
`tst platform sync` makes them at the pin and copies them back:
- `HARNESS.md`, for the group and for each project: what sits between an agent and the
  project inside the platform (settings, hooks, gate verdicts, loops);
- `kg/architecture.md`, for each project: every feature a project can have, each marked
  present or a gap. It is made after `pf kg build` and after the harness maps, because it
  counts them.

Both describe the group as it runs inside data-platform, not this repository's own
harness. They are `gate.yaml` generated paths: never edited by hand, and refreshed by
`sync` whenever the group or the pin changes. The MDL (`pf semantic mdl`) and the
architecture blueprint (`pf blueprint build`) stay in the workspace. They are projections
of a built warehouse, and data-platform's own CI never compares them with a commit.

## The governance files

data-platform governs every entity through five hand-written files. They are in
data-platform's format, in the places it reads them from:

| file | pf reads it for | what this desk declares |
|---|---|---|
| `groups/trading/notify.yaml` | loop findings and answers (DORA Art. 14) | `default`, `loops` and `ask` channels as `${PF_NOTIFY_WEBHOOK_TRADING*}` variables, never URLs |
| `groups/trading/air.yaml` | the family's AI control baseline | none yet: a family-wide commitment waits for a second market |
| `groups/trading/projects/trading-india/air.yaml` | the project's AI control baseline, gated by `pf air gate` | the 12 controls `air baseline --suggest` found passing |
| `.../trading-india/governance/aidf.yaml` | the AI governance and DORA overlay, tighten-only | owner `trading-science-desk`, DuckDB, marts named `fct_`/`dim_`/`rpt_`, a GitHub posture scope |
| `.../trading-india/governance/policy.yaml` | the project's policy overlay, tighten-only | no policy of its own: the desk's obligations are checked outside pf (gate.yaml, the ledger, `tst ontology validate`) |

With them in place, `tst platform check --only dora` reports PASS_WITH_GAPS at the pin in a
fresh workspace: 19 pass, 0 fail, 15 unverified. The `dora` workflow adds a Trivy SBOM and
vulnerability scan of this checkout on every pull request that can move it, and the GitHub
posture scan nightly (docs/CI.md). The unverified checks are the
ones Prowler evidences. No infrastructure scan runs for a local DuckDB warehouse, and
"no scan ran" is never read as "no findings". The matrix pf writes
(`governance/dora/matrix.md`) stays in the workspace, as it does in data-platform; CI
archives it with the scans. Every audit here runs with `--no-record`: data-platform's
provenance chain belongs to its own checkout, and this desk's hash-chained record is the
research ledger.

The baseline is a commitment: once it merges, `pf air gate` blocks any change that breaks
one of the twelve. The nine controls `air gaps` reports failing are not declared, because
declaring one would block every merge. `groups/trading/projects/trading-india/tests/test_governance.py`
keeps all five files to rule 7: no webhook URL, no personal owner, and no acceptance
without a reason and an owner.

## Every other pf feature

Any of pf's 58 commands runs on this group through `tst platform run -- <command>`. Some
examples:
- `impact` and `impact-gate`: the blast radius of a change;
- `atlas`, `harness` and `blueprint`: generated views of the project;
- `semantic mdl`: the MDL manifest;
- `evals-gen` and `evals`: eval cases;
- `ui` and `mcp`: the dashboard and the MCP server;
- `dora` and `provenance`: governance evidence.

`pf arch trading trading-india` writes the platform's own map of every feature a project
can have, marked present or a gap for this one.

## Moving the pin

Moving the pin is a maintainer decision (rule 5). It changes the code that runs and the
rules that gate a merge: a platform release can tighten a rule, and the tighter rule then
fails in the PR that moves the pin. `uv run tst vendor status` reports how far the pin is
behind and which adopted paths changed.
