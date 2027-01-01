# Data-science modules

Every project in every group has a data-science module: `data-science/` beside the project's
pipeline. It holds the analysis, models and retrieval that go beyond the pipeline's
`science` stage. Each one has the same shape, so a reader, an agent or data-platform finds
each part in the same place.

```text
groups/<group>/projects/<project>/data-science/
├── module.yaml          # the manifest `tst data-science check` holds to the tree
├── README.md            # what the module is for and how to run it
├── src/<package>_ds/    # the code: an importable package, in the project's wheel
├── tests/               # its tests, collected by the root `uv run pytest -q`
├── evals/               # evaluation sets, for a component that has one
└── vendor/<name>/       # upstreams it reads, pinned clones (gitignored)
```

`<package>` is the project's own import name (`trading_india`), so trading-india's module
is `trading_india_ds`.

## Commands

```bash
uv run tst data-science init                     # scaffold a module in every project that lacks one
uv run tst data-science init trading/trading-us  # ... or in one project
uv run tst data-science check                    # every project has one, and each manifest is true
```

`init` never overwrites a file. It writes `module.yaml`, `README.md` and the package's
`__init__.py`, and it adds `data-science/src/<package>_ds` to the project's
`[tool.hatch.build.targets.wheel] packages`. The toolkit's tests run `check` over the whole
repository, so a project without a module fails CI.

## The manifest

```yaml
version: 1
package: trading_india_ds          # <project package>_ds
purpose: >-                        # one paragraph
owner: trading                     # a team, never a person
components:                        # one per component
  - name: rag
    path: src/trading_india_ds/rag/
    status: planned                # planned | active; an active path must exist
    summary: >-
upstreams: [Rag-Equity-Research-Agent, ...]   # each pinned at data-science/vendor/<name>
writes: [data/rag/]                # all under the project's gitignored data/
never_reads: [...]                 # the required entries, plus the module's own
```

`check` fails when:
- a project has no `module.yaml`;
- `package` is not the project's package with `_ds`, or `src/<package>/__init__.py` is missing;
- the project's wheel does not list the package;
- a component has no unique name, no summary, a path outside the package, or is `active`
  with no code at its path;
- an upstream is declared but not pinned in the module, or pinned there but not declared;
- `never_reads` drops a required entry.

## What no module reads

`never_reads` starts from a list that every module keeps (`tst.data_science.NEVER_READS`):

| pattern | why |
|---|---|
| `research/*/holdout.yaml` | the sealed hold-out boundary (rule 2) |
| `research/*/ledger.jsonl` | the trial record behind the deflated Sharpe; it stays out of anything that could steer a design (rules 2 and 3) |
| `data/kite/**`, `data/nse_bse/**` | the account's own broker and market snapshots: personal data (rule 7) |
| `**/.env`, `**/secrets.toml` | secrets |

A module adds to the list and never drops an entry. trading-india also keeps out the
warehouse file and the portfolio review's reports.

## Upstreams in a module

An upstream that only one module reads is pinned in `vendor.lock.json` at
`data-science/vendor/<name>` and fetched by `uv run tst vendor fetch`, like every other
upstream (docs/upstreams.md). A `sparse` list keeps large media off disk. The path is
gitignored and read-only in `gate.yaml`. `tst platform publish` and `tst export` leave it
behind. The module reimplements what it takes and imports nothing from it (rule 5).

## Inside data-platform

The module ships in the project's wheel, so it imports the same way in the exported copy.
pf's architecture map has an optional `data science` feature (data-platform#677). It
claims `data-science/`, counts the Python modules under `data-science/src/` and shows `—`
for a project that has none.
