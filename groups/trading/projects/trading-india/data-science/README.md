# trading-india — data science

The desk's data science that goes beyond the pipeline's `science` stage. It follows the
convention every project in this repository follows (docs/data-science.md):

| path | what |
|---|---|
| `module.yaml` | the manifest: package, components, upstreams, what it writes, what it never reads |
| `src/trading_india_ds/` | the code, shipped in trading-india's wheel beside `trading_india` |
| `tests/` | its tests, in the root `uv run pytest -q` |
| `evals/` | evaluation sets, for a component that has one |
| `vendor/` | the upstreams it reads, pinned clones (gitignored; `uv run tst vendor fetch`) |

## Components

| component | status | what |
|---|---|---|
| `rag` | planned | a RAG over the desk's research record: point-in-time hybrid retrieval, cited answers, a golden-set evaluation |

## Upstreams

Pinned in `vendor.lock.json` and fetched into `vendor/` by `uv run tst vendor fetch`. They
are **references**. The module reimplements what it takes from them, offline and
deterministic, and imports none of them (rule 5).

| upstream | what the module takes |
|---|---|
| [Rag-Equity-Research-Agent](https://github.com/whatifnse/Rag-Equity-Research-Agent) | hybrid search (BM25 beside dense vectors, reciprocal-rank fusion), structure-aware chunking, reranking |
| [Agentic-RAG-System](https://github.com/whatifnse/Agentic-RAG-System) | retrieve before answering and cite what was retrieved; contextual chunks |
| [trading-rag-mentor](https://github.com/whatifnse/trading-rag-mentor) | chunk size and overlap, the evaluation design and the golden-set shape; its transcripts as an optional local corpus |

Git cannot record a SHA-1 submodule in this SHA-256 repository, so each upstream is a
pinned clone at the path a submodule would have (docs/upstreams.md).

## Boundaries

- It never reads what `module.yaml` lists under `never_reads`: the sealed hold-out, the
  ledger, the Kite and IndianAPI snapshots, the portfolio review, the warehouse file and
  secrets.
- It writes only under `data/` (gitignored).
- `uv run tst data-science check` holds `module.yaml` to the tree.
