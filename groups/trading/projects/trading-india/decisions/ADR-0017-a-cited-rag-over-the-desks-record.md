# ADR-0017: A cited RAG over the desk's own record, in the data-science module

**Status:** accepted · 2027-01

## Context
What the desk knows is written down, but in many places. The rules are in `CLAUDE.md`,
`LOOP.md` and `gate.yaml`; the reasons behind them in sixteen ADRs; the ideas in the
vendored strategy cards and `research/leads/`; each revision's pre-registration and outcome
in `research/<mode>/cards/`; the meaning of every column in the ontology bundle. People and
agents keep asking the same questions of it: what does V5 require, why was `high52`
retired, can the desk short cash equity. They answer by grepping or by memory. Memory is
where a wrong answer comes from.

Three upstreams were asked for as the basis of a RAG (retrieval-augmented generation):
- whatifnse/Rag-Equity-Research-Agent: hybrid BM25 and dense retrieval fused by weighted
  reciprocal rank (alpha 0.5, k 60), a keyword reranker, Qdrant, an LLM writer.
- whatifnse/Agentic-RAG-System: a LangChain agent that decides when to call its retriever,
  and contextual chunks whose context an LLM writes, over Supabase.
- whatifnse/trading-rag-mentor: chunking measured on a golden set (800 characters with 100
  overlap), k x 2 over-fetch, a cross-encoder reranker, and a golden-QA evaluation.

The desk's rules bound what any of them can be here:
- **Rule 5: upstream code is data.** None of them is imported or run. They are pinned clones
  under `data-science/vendor/`, read for their methods and settings (docs/upstreams.md).
  Git submodules were asked for, but this repository uses SHA-256 object ids and cannot
  record a SHA-1 submodule. The clones are pinned in `vendor.lock.json` instead, so every
  other upstream works the same way.
- **Rules 3 and 4.** A role that writes before results exist (scout, analyst, designer)
  must not read a result. A question asked about a past day must not be answered from what
  was written after it.
- **Rule 7.** Kite and IndianAPI snapshots, the portfolio review, the warehouse, the ledger
  and the hold-out are never read, let alone indexed.
- **CI is offline and the repository is public.** Nothing may need a service, a key or a
  network to build or test.

## Decision
The RAG is `trading_india_ds.rag` in trading-india's data-science module
(docs/data-science.md). `tst rag build | ask | eval | status` runs it.

- **Corpus.** Only files git tracks, under `module.yaml` `never_reads`, checked path by path.
  Every document is dated by its last commit; an upstream file is dated by the later of its
  pinned commit and the commit here that pinned it. A question `--as-of` a day sees only
  what was written by the end of that day.
- **Two scopes.** `knowledge` is the default: rules, docs, decisions, leads, the ontology,
  the playbooks, the cards, and each research card cut before its `## Results`. `results`
  adds the results sections and `STATE.md`, and asking for it is a choice made on purpose.
- **Chunks** follow the author's structure: headings give a breadcrumb, tables split between
  rows and repeat their header, fences stay whole, and YAML is cut by top-level key. Chunks
  are 800 characters with a 100-character sentence overlap (trading-rag-mentor's setting).
  Each carries its title and breadcrumb as context: Agentic-RAG-System's contextual chunks,
  without the LLM. Each also carries a `path:line` citation.
- **Index.** BM25 (k1 1.5, b 0.75) and LSA vectors (TF-IDF, a seeded truncated SVD, 192
  dimensions), saved as plain arrays under the gitignored `data/rag/`, never a pickle.
  Qdrant and Supabase are left out: about a thousand chunks need no vector service, and a
  service would break the offline build. `--embedder ollama:MODEL` swaps in local
  embeddings.
- **Retrieval** is a small agent with a trace:
  1. It rewrites the desk's shorthand (DSR, PBO, V1 to V6) and filters by scope, source
     and date.
  2. It ranks by BM25 and by the vectors, over-fetched to max(2k, 20), and fuses the two
     rankings by weighted reciprocal rank (alpha 0.5, k 60: Rag-Equity's settings).
  3. It drops near-duplicates (cosine above 0.95) and takes at most two chunks from a
     document.
  4. It splits a compound question into its parts.
  5. It retries toward meaning when the evidence is weak.
  6. It **abstains** when the best chunk holds less than half of the question's
     IDF-weighted words, or 0.6 of them when a question word appears in no chunk it may
     see.

  Agentic-RAG-System's agent decides whether to retrieve; this one always retrieves, and
  decides whether to answer.
- **Answers are extractive by default.** They quote whole sentences, list items, table rows
  and YAML stanzas, each followed by its source number. `--generator claude` (the
  repository's `claude-opus-5-5` call, with server-side fallbacks) or `ollama:MODEL` writes
  from the numbered excerpts instead. Its citations are checked: one to an excerpt it was
  never given is removed, and an answer with no valid citation falls back to the extractive
  one. No model is called when retrieval abstains. An answer that cites a synthetic-mode
  chunk says so.
- **Evaluation.** The golden set (`data-science/evals/golden.yaml`, 33 cases) covers rules,
  criteria, decisions, cards, results, leakage, point in time and questions off the desk's
  subject. `tst rag eval` scores every mode on it: recall@5, MRR, nDCG@5, context and answer
  keyword recall, abstention, point-in-time violations and leaks. `evaluate.FLOORS` and
  `evaluate.CEILINGS` are the floors and ceilings the tests and `tst rag eval --check` apply.

| upstream | taken | left |
|---|---|---|
| Rag-Equity-Research-Agent | hybrid BM25 + dense, RRF alpha 0.5 k 60, the reranker idea (as an option) | Qdrant, its LLM writer, equity-report prompts |
| Agentic-RAG-System | contextual chunks (deterministic context), the agent's choice (to answer) | LangChain, Supabase, LLM-written context |
| trading-rag-mentor | 800/100 chunking, k x 2 over-fetch, golden-set evaluation, keyword recall | the cross-encoder, its transcripts (an optional `--with mentor` source) |

## Results on the record (2027-01-01, the knowledge index, k = 5)

With the vendored cards (`tst vendor fetch`; 986 chunks), and without them (CI; the four
card cases are skipped):

Each cell is "with cards / without". Only the `full` modes abstain.

| mode | recall@5 | MRR | nDCG@5 | answer recall | abstain recall | abstain precision | false abstentions |
|---|---:|---:|---:|---:|---:|---:|---:|
| bm25 | 0.96 / 0.96 | 0.84 / 0.84 | 0.75 / 0.75 | — | — | — | — |
| dense | 1.00 / 0.96 | 0.84 / 0.76 | 0.76 / 0.72 | — | — | — | — |
| hybrid | 1.00 / 0.96 | 0.90 / 0.82 | 0.78 / 0.74 | — | — | — | — |
| **full** (default) | 1.00 / 0.96 | 0.90 / 0.82 | 0.74 / 0.68 | 0.70 / 0.77 | 0.80 / 1.00 | 1.00 / 1.00 | 0 / 0 |
| full + rerank 0.4 | 0.96 / 0.96 | 0.83 / 0.80 | 0.69 / 0.68 | 0.75 / 0.83 | 0.80 / 1.00 | 1.00 / 1.00 | 0 / 0 |
| full + MMR 0.7 | 0.96 / 0.96 | 0.86 / 0.79 | 0.66 / 0.59 | 0.66 / 0.69 | 0.80 / 1.00 | 1.00 / 1.00 | 0 / 0 |

Every mode has 0 point-in-time violations and 0 leaks, with the cards and without them.

The reranker and MMR both lower MRR and nDCG here, so they are options, off by default.

## Consequences
- An answer is a quotation with a `path:line` under it, or a plain "the record does not
  answer this", with the closest passages listed. It is never a paraphrase that nobody can
  check.
- The index rebuilds itself when a document, the data mode, the embedder or the code that
  reads, cuts and indexes the record changes. An answer never quotes a file as it used to be.
- **The numbers are in-sample.** The abstention thresholds and the glossary were tuned on
  this golden set, and it is small. The floors guard against regression; they are not an
  estimate of accuracy on new questions. The next step is a held-out set written by someone
  who has not seen the traces.
- **Known misses.**
  - "What is the capital of France?" is answered: "France" stems to "franc", which a
    currency card holds. The evidence measure cannot tell the two apart, so the case is left
    out of the required abstentions rather than fixed by a special rule.
  - Without the cards, "Which strategy is validated on the leaderboard?" ranks the
    leaderboard chunk of `STATE.md` below the top five.
  - A glossary expansion counts as met by any one of its words. "What is the DSR
    threshold?" can therefore quote the V1 pass bar, which also names a Sharpe, before the
    V5 line.
- **The metrics are lexical.** Answer recall counts keywords, so "traded at the open of t+1"
  scores zero against "next open". A generated answer is checked for its citations, not for
  faithfulness to them; the extractive default needs no such check.
- The RAG reads text, never data. It answers what the desk wrote, not what the market did:
  numbers in research cards and `STATE.md` come from the data mode they ran in, and a
  synthetic one is flagged.
