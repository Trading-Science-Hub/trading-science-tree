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
| AI governance · Provenance chain | ai-governance · `provenance` | `uv run tst ledger verify --base origin/main` (the research ledger: chain, an independent reading, append-only, the sealed hold-out) |
| AI governance · Timestamp anchor coverage | ai-governance · `anchor` (not on pull requests, never blocks) | `ls groups/*/projects/*/research/*/anchors/*.tsr` |
| AI governance · ASQAV compliance scan | ai-governance · `compliance-scan` (reports, never blocks) | not local: data-platform's scanner at its pin, a GitHub Action, configured by `.asqav.json` |
| AI governance · AI control baseline | ai-governance · `air-baseline` | `uv run tst platform run -- air verify && uv run tst platform check --only "air baseline"` |
| AI governance · Runtime governance & DORA config | ai-governance · `runtime-governance` | `uv run tst platform run -- govern check trading && uv run tst platform run -- dora check` |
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
| Claude review (opt-in, label `claude-review`) | claude-review · `review` | not local: the prompt reads `tst pr report`, `tst gate check`, `tst ledger verify` and `tst ontology validate`, as the job collects them |
| Copilot setup steps | Copilot setup steps · `copilot-setup-steps` | `uv sync && uv run tst attribution install && uv run tst vendor fetch && uv run tst ledger verify` |

## This repository's own checks

| workflow · job | asks | local command |
|---|---|---|
| ci · `test` | lint, ontology and concept chain, OKF, agent files, evals, gate, tests, graph, a synthetic dbt build | the steps of `.github/workflows/ci.yml` |
| attribution · `check` | every commit and the PR text name whatifnse and no generator line (rule 8) | `uv run tst attribution check --base origin/main` |
| pr-report · `report` | verdict, blast radius, size (rule 9), ledger delta, loop readiness | `uv run tst pr report --base origin/main` |
| platform-publish · `publish` (main, daily) | rebuilds data-platform's copy of the group and opens one PR there; waits while the pin is behind (ADR-0014) | `uv run tst platform publish --target ../data-platform` |
| platform-follow · `follow` (daily, or a dispatch from data-platform) | has data-platform's engine moved past the pin? If so, a PR here proposes the new pin | `uv run tst platform follow` |
| kite-daily · `pull` (main, weekdays 17:00 IST, environment `kite`) | pulls your own Kite account read-only with the day's token, builds the portfolio marts and the review, prints statuses and counts only and keeps the rest age-encrypted for 30 days (ADR-0015) | `uv run tst kite pull && uv run tst portfolio land && uv run tst portfolio review --warehouse` |
| recce-review · `review` | a Recce data diff of the PR against its own parent, both built from synthetic data: lineage, schema, row counts, values, profile, histograms, top-k and queries; one comment, one artifact, no secret (ADR-0016, docs/recce.md) | `uv sync --extra recce && uv run tst recce review --base origin/<parent>` |
| recce-review · `base` (main: push, nightly, by hand) | builds main as the base a review reuses when it is the merge-base, and keeps it as the `recce-base` artifact | `uv run tst recce base --ref main` |

## Reading a red job

- **checkout.** `fatal: couldn't find remote ref <64 hex digits>` in the first step means an
  `actions/checkout` older than v6.0.3. Older versions make a SHA-1 clone, and this repository's
  objects are SHA-256 (ADR-0009). Use v7; `toolkit/tests/test_workflows.py` fails on an older one.
- **base.** A PR job that reports a whole stack's files (rule 9's count far over 10, a gate
  finding from a PR below) is reading the stack's trunk as its base. In a GitHub stack the
  event's top-level base ref is the trunk; the PR's parent is `github.event.pull_request.base.ref`.
  The workflows read it through the `BASE_REF` env key, and `toolkit/tests/test_workflows.py`
  fails on a workflow that doesn't.
- **architecture.** A line in its output is drift: run `uv run tst platform sync` and commit
  what it writes. An unmapped directory needs a feature in data-platform's registry
  (`pf.architecture`), not a move here; `config/` and `research/` got theirs in
  Atomz-org/data-platform#677 (docs/platform.md).
- **impact-gate.** A changed model that feeds a metric or an exposure is a breaking radius.
  It passes once a decision record (`decisions/ADR-*.md`) is in the same change; the gate
  then reports the radius instead of blocking. Name the owners in the PR.
- **Provenance chain.** `tst ledger verify` names the line. A content or hash mismatch is an
  edited record; "append-only" means a line at the merge base changed or went missing; a
  hold-out change means `holdout.yaml` was touched. None of these is fixed by editing the
  ledger again (rule 2): revert the commit that touched it, and add any new record through
  `Ledger.append`.
- **dora.** A breached DORA article. A fixable Critical or High vulnerability in `uv.lock` is
  fixed by moving the dependency; an accepted one is a dated, owned `dora.sbom.exceptions`
  entry in `governance/aidf.yaml`, never a silenced scanner. `unverified` rows (no Prowler
  scan, no anchor) are gaps, not failures. Locally the audit also judges any provenance
  chain an earlier recorded `pf dora audit` left in `.platform/data-platform/provenance/`;
  CI's workspace is fresh and has none.
- **recce-review.** A side that didn't build, or a check that names a renamed model: docs/recce.md, "Reading a red review".
- **converged.** A generator would write something the commit doesn't have. Run the
  command in the failing step and commit its output; never edit a generated file by hand.
