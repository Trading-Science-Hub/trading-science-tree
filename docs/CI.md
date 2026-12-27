# CI: every check, and the command that reproduces it

Every job in `.github/workflows/` runs a command you can run locally. Most of the checks
are data-platform's own (Atomz-org/data-platform, as on its pull request 651). Those run
pf at the pin through `tst platform` (ADR-0012, docs/platform.md). The rest are this
repository's own.

## data-platform's checks, run here

| data-platform check | workflow · job | local command |
|---|---|---|
| `<project>` · changes | trading-india · `changes` | `git diff --name-only origin/main...HEAD -- groups/trading/projects/trading-india` |
| `<project>` · air-baseline | trading-india · `air-baseline` | `uv run tst platform check --only "air baseline"` |
| `<project>` · architecture | trading-india · `architecture` | `uv run tst platform check --only architecture` |
| `<project>` · impact-gate | trading-india · `impact-gate` | `uv run tst platform run -- impact-gate trading trading-india model:<name> --decisions <ADR path>` |
| `<project>` · kg-current | trading-india · `kg-current` | `uv run tst kg build --check && uv run tst platform check --only graph` |
| DORA compliance · supply chain | dora · `supply-chain` | `uv run tst platform check --only dora` (files only; CI adds a Trivy SBOM and scan with `--vulns` and `--sbom`) |
| DORA compliance · infrastructure (GitHub posture) | dora · `github-posture` (nightly, needs `DORA_GITHUB_TOKEN`) | `GH_REPO=<owner>/<repo> uv run tst platform run -- dora audit trading trading-india --no-run --no-record --live` |
| `<project>` · recce | trading-india · `recce` | `uv run tst platform run -- tool recce ci trading trading-india` (needs data-platform's artifact store) |
| platform · tests | ci · `test` | `uv run pytest -q && uv run ruff check .` |
| platform · gates | platform · `gates` | `uv run tst platform check --only group --only tokens --only ontology --only loops` |
| platform · converged | platform · `converged` | `uv run tst agents sync --check && uv run tst okf build --check && uv run tst kg build --check && uv run tst platform sync --check` |
| platform-tests · suite | ci · `test` | `uv run pytest -q` |
| agent-context · check / refresh / heal-main | agent-sync · `check` / `refresh` / `heal-main` | `uv run tst agents sync --check` |
| agent-context · harness maps | platform · `converged` | `uv run tst platform check --only harness` |
| PR impact report · report | pr-report · `report` | `uv run tst pr report --base origin/main` |
| Vendor pins · Pins resolve | Vendor pins · `Pins resolve` | the loop in `.github/workflows/vendor-pins.yml` |
| workflows awake | workflows awake · `workflows awake` | `gh api repos/<owner>/<repo>/actions/workflows --jq '.workflows[] \| "\(.path) \(.state)"'` |
| bot findings | coderabbit-issues · `sync` | `uv run tst coderabbit sync --as whatifnse` |
| vendor-sync (scheduled) | vendor-drift · `drift` | `uv run tst vendor status` |
| loop-observations (scheduled) | research-loop · `cycle` | `uv run tst loop run strategy-research` |
| claude (`@claude`) | claude · `claude` | not applicable |

## This repository's own checks

| workflow · job | asks | local command |
|---|---|---|
| ci · `test` | lint, ontology and concept chain, OKF, agent files, evals, gate, tests, graph, a synthetic dbt build | the steps of `.github/workflows/ci.yml` |
| attribution · `check` | every commit and the PR text name whatifnse and no generator line (rule 8) | `uv run tst attribution check --base origin/main` |
| pr-report · `report` | verdict, blast radius, size (rule 9), ledger delta, loop readiness | `uv run tst pr report --base origin/main` |

## Reading a red job

- **architecture.** A line in its output is drift: run `uv run tst platform sync` and commit
  what it writes. An unmapped directory needs a feature in data-platform's registry
  (`pf.architecture`), not a move here; `config/` and `research/` got theirs in
  Atomz-org/data-platform#677 (docs/platform.md).
- **impact-gate.** A changed model that feeds a metric or an exposure is a breaking radius.
  It passes once a decision record (`decisions/ADR-*.md`) is in the same change; the gate
  then reports the radius instead of blocking. Name the owners in the PR.
- **dora.** A breached DORA article. A fixable Critical or High vulnerability in `uv.lock` is
  fixed by moving the dependency; an accepted one is a dated, owned `dora.sbom.exceptions`
  entry in `governance/aidf.yaml`, never a silenced scanner. `unverified` rows (no Prowler
  scan, no anchor) are gaps, not failures. Locally the audit also judges any provenance
  chain an earlier recorded `pf dora audit` left in `.platform/data-platform/provenance/`;
  CI's workspace is fresh and has none.
- **converged.** A generator would write something the commit doesn't have. Run the
  command in the failing step and commit its output; never edit a generated file by hand.
