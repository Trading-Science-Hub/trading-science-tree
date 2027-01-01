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
| `rag` | active | a RAG over the desk's research record: point-in-time hybrid retrieval, cited answers, a golden-set evaluation (ADR-0017) |

## The RAG

```bash
uv run tst rag build                                   # index the record into data/rag/ (about 5 s)
uv run tst rag ask "What does V5 require?"             # a cited answer, or "the record does not answer this"
uv run tst rag ask "Why was high52 retired?" --scope results   # research outcomes and STATE.md as well
uv run tst rag ask "How does Recce review a change?" --as-of 2026-12-26   # what the desk knew that day
uv run tst rag ask "..." --generator claude            # Claude writes from the excerpts (uv sync --extra llm)
uv run tst rag ask "..." --generator ollama:qwen3      # ... or a local Ollama model (OLLAMA_HOST)
uv run tst rag ask "..." --trace --json                # the retrieval's steps; JSON for a script
uv run tst rag eval --check                            # the golden set in every mode, against its floors
uv run tst rag status                                  # is the index current?
```

`ask` and `eval` rebuild the index first when a document, the data mode, the embedder or
the RAG's own code has changed since it was built.

| module | does |
|---|---|
| `rag/corpus.py` | the documents: git-tracked, dated by their last commit, in the `knowledge` or `results` scope, never a `never_reads` path |
| `rag/chunking.py` | chunks cut where the author cut them, each with its title, breadcrumb and `path:line` |
| `rag/index.py` | BM25 and LSA vectors (or Ollama embeddings), saved as plain arrays |
| `rag/retrieve.py` | the agent: rewrite, filter, rank twice, fuse, deduplicate, split, retry, abstain |
| `rag/answer.py` | extractive cited answers; Claude or Ollama with their citations checked |
| `rag/evaluate.py` | the golden-set metrics, the ablation and the floors |
| `rag/cli.py` | `tst rag` |

What it measures, and what it gets wrong, is in ADR-0017. The numbers are in-sample on a
33-case golden set (`evals/golden.yaml`): floors against regression, not a promise about
new questions.

## Upstreams

Pinned in `vendor.lock.json` and fetched into `vendor/` by `uv run tst vendor fetch`. They
are **references**. The module reimplements what it takes from them, offline and
deterministic, and imports none of them (rule 5).

| upstream | what the module takes | license |
|---|---|---|
| [Rag-Equity-Research-Agent](https://github.com/whatifnse/Rag-Equity-Research-Agent) | hybrid search (BM25 beside dense vectors, reciprocal-rank fusion at alpha 0.5, k 60), the reranker (as an option) | MIT, © 2025 Nolan Cacheux |
| [Agentic-RAG-System](https://github.com/whatifnse/Agentic-RAG-System) | retrieve before answering and cite what was retrieved; contextual chunks, with the context made from the title and breadcrumb | MIT, © 2025 Swaraj Khan |
| [trading-rag-mentor](https://github.com/whatifnse/trading-rag-mentor) | 800/100 chunking, k x 2 over-fetch, the evaluation design and the golden-set shape; its transcripts as an optional corpus (`--with mentor`) | MIT, © 2026 Sudhakar Badugu |

No upstream code is copied: the module takes methods and settings, and credits them here
and in ADR-0017.

Git cannot record a SHA-1 submodule in this SHA-256 repository, so each upstream is a
pinned clone at the path a submodule would have (docs/upstreams.md).

## Boundaries

- It never reads what `module.yaml` lists under `never_reads`: the sealed hold-out, the
  ledger, the Kite and IndianAPI snapshots, the portfolio review, the warehouse file and
  secrets.
- It writes only under `data/` (gitignored).
- `uv run tst data-science check` holds `module.yaml` to the tree.
