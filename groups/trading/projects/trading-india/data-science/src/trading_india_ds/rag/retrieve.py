"""Retrieval: a small, inspectable agent over the index.

Each question goes through the same steps, and the trace records each one:

1. **Rewrite.** The desk's shorthand is expanded from a glossary ("DSR" becomes "deflated
   Sharpe ratio", "V5" becomes "selection bias"), and a phrase the record shortens gains its
   short form ("pull request" gains "PR"), so BM25 matches the words the record uses.
2. **Filter** to the scope (`knowledge`, or `results` as well), the sources asked for, and
   the point in time: a chunk is a candidate only if its `as_of` is at or before the
   question's.
3. **Retrieve twice.** BM25 and the dense vectors each rank the candidates, over-fetched to
   `max(2k, 20)` (trading-rag-mentor's k x 2, with a floor).
4. **Fuse** the two rankings by weighted reciprocal rank (alpha 0.5, k 60, Rag-Equity-
   Research-Agent's settings). Rank fusion needs no calibration between a BM25 score and a
   cosine.
5. **Deduplicate.** A chunk within cosine 0.95 of one already taken is dropped (every
   research card repeats the same criteria block), and no document gives more than two
   chunks, so an answer can cite more than one source.
6. **Assess and act.** A compound question ("X and Y", "X vs Y") is split, each part is
   retrieved, and the parts are fused with each keeping its best hit. Evidence is the best
   chunk's IDF-weighted coverage of the question: how much of the question's vocabulary it
   holds, each word met by itself, its glossary expansion or its phrase's short form.
   - IDF is taken over the chunks the filter leaves. A word the desk had not written by the
     question's date weighs as the rarest and nothing meets it, like a word it never wrote.
   - When the evidence is weak, the search is tried once more, weighted toward meaning.
   - The retriever **abstains** below `MIN_EVIDENCE`, or below it plus `UNSEEN_MARGIN`
     when a question word appears in no visible chunk: a name the record does not know is
     itself evidence the record lacks the topic.

   Agentic-RAG-System's agent chooses whether to call its retrieve tool. This one always
   retrieves, and it chooses whether to answer.

Two more steps are options, off by default, because the golden set says they cost more than
they give (`tst rag eval` reports both):
- `rerank` mixes coverage into the ranking, a deterministic stand-in for Rag-Equity's keyword
  reranker and trading-rag-mentor's cross-encoder;
- `mmr_lambda` below 1 diversifies by maximal marginal relevance.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

import numpy as np

from trading_india_ds.rag.chunking import Chunk
from trading_india_ds.rag.corpus import SCOPES, as_of_bound
from trading_india_ds.rag.index import STOPWORDS, Index, tokenize

MODES = ("bm25", "dense", "hybrid", "full")
RRF_K = 60
ALPHA = 0.5                 # weight of the dense ranking in the fusion
RETRY_ALPHA = 0.8           # the retry, toward meaning
RERANK = 0.0                # weight of coverage in the final score (off: see the module doc)
MMR_LAMBDA = 1.0            # 1 = no diversity penalty beyond deduplication
DUPLICATE = 0.95
PER_DOC = 2
MIN_EVIDENCE = 0.5
UNSEEN_MARGIN = 0.1

# The desk's shorthand, as the record spells it out. Matched on whole words; the expansion
# is appended, so the original terms still count.
GLOSSARY = {
    "dsr": "deflated sharpe ratio",
    "pbo": "probability of backtest overfitting",
    "hrp": "hierarchical risk parity",
    "tsmom": "time series momentum",
    "xsmom": "cross sectional momentum",
    "fno": "futures and options F&O",
    "f&o": "futures and options fno",
    "oos": "out of sample",
    "mdd": "maximum drawdown",
    "drawdown": "max_drawdown",
    "vol": "volatility",
    "adr": "architecture decision record",
    "kg": "knowledge graph",
    "okf": "ontology bundle",
    "gtt": "good till triggered",
    "sip": "systematic investment plan",
    "pe": "price to earnings",
    "ml": "machine learning",
    "machine-learning": "ml",
    "v1": "baseline pass bar",
    "v2": "optimization neighbourhood stability",
    "v3": "robustness stressed bootstrap",
    "v4": "walk forward",
    "v5": "selection bias deflated sharpe pbo",
    "v6": "hold-out",
    "holdout": "hold-out",
    "hold-out": "holdout",
    "pinned": "pin",
    "submodule": "submodules",
    "minimum": "min",
    "maximum": "max",
    "threshold": "min max pass bar line",
    "cutoff": "min max pass bar line",
}
# Phrases the record shortens. Each word of the phrase can be met by the short form.
PHRASES = {
    "pull request": "pr",
    "machine learning": "ml",
    "hold out": "holdout",
    "knowledge graph": "kg",
    "deflated sharpe": "dsr",
}
_SPLIT = re.compile(r"\s*(?:\?\s+|;\s*|\s+(?:and also|versus|vs\.?|compared with|and)\s+)", re.I)
_WORD = re.compile(r"[a-z0-9&\-_.]+")


@dataclass
class Hit:
    chunk: Chunk
    score: float
    fused: float
    coverage: float
    dense: float
    bm25_rank: int | None
    dense_rank: int | None


@dataclass
class Retrieval:
    question: str
    rewritten: str
    hits: list[Hit]
    evidence: float
    abstained: bool
    scope: str
    as_of: str | None
    mode: str
    trace: list[str] = field(default_factory=list)
    seconds: float = 0.0
    groups: list[tuple[float, set[int]]] = field(default_factory=list)   # the evidence measure


def rewrite(question: str) -> str:
    low = question.lower()
    words = set(_WORD.findall(low))
    extra = [GLOSSARY[w] for w in sorted(words) if w in GLOSSARY]
    extra += [short for phrase, short in PHRASES.items() if phrase in low]
    return f"{question} {' '.join(extra)}".strip()


def decompose(question: str) -> list[str]:
    """The parts of a compound question, each with at least two content words; else itself."""
    parts = [p.strip(" ?.") for p in _SPLIT.split(question) if p and p.strip(" ?.")]
    content = [p for p in parts if len([t for t in tokenize(p) if t not in STOPWORDS]) >= 2]
    return content if len(content) > 1 else [question]


class Retriever:
    def __init__(self, index: Index) -> None:
        self.index = index
        tf = index.tf.tocsr()
        self._present = (tf > 0).astype(np.float32).tocsr()
        self._terms = [set(tf.indices[tf.indptr[i]:tf.indptr[i + 1]].tolist())
                       for i in range(len(index.chunks))]
        self._as_of = np.array([c.as_of for c in index.chunks])
        self._scope = np.array([c.scope for c in index.chunks])
        self._source = np.array([c.source for c in index.chunks])
        self._pos = {c.chunk_id: i for i, c in enumerate(index.chunks)}

    # ------------------------------------------------------------ filter --
    def mask(self, scope: str = "knowledge", as_of: str | None = None,
             sources: tuple[str, ...] | None = None) -> np.ndarray:
        if scope not in SCOPES:
            raise ValueError(f"scope must be one of {SCOPES}")
        m = np.ones(len(self.index.chunks), dtype=bool)
        if scope == "knowledge":
            m &= self._scope == "knowledge"
        bound = as_of_bound(as_of)
        if bound:
            m &= self._as_of <= bound
        if sources:
            m &= np.isin(self._source, list(sources))
        return m

    # ---------------------------------------------------------- evidence --
    def idf(self, m: np.ndarray) -> tuple[np.ndarray, float]:
        """IDF over the chunks `m` leaves, and the weight of a word none of them holds."""
        n = int(m.sum())
        df = np.asarray(self._present[np.flatnonzero(m)].sum(axis=0)).ravel()
        return np.log((1 + n) / (1 + df)) + 1.0, float(np.log(1 + n) + 1.0)

    def groups(self, question: str, idf: tuple[np.ndarray, float]) -> list[tuple[float, set[int]]]:
        """The question's content words as (weight, term ids that meet it).

        A glossary word is met by itself or by any word of its expansion. A word no visible
        chunk holds weighs as the rarest, and only its expansion, if any, can meet it.
        """
        weights, unseen = idf
        vocab = self.index.vocab
        low = question.lower()

        def visible(text: str) -> set[int]:
            return {vocab[t] for t in tokenize(text) if t in vocab and weights[vocab[t]] < unseen}

        by_word = {w: visible(short) for phrase, short in PHRASES.items() if phrase in low
                   for w in phrase.split()}
        out: dict[str, tuple[float, set[int]]] = {}
        for word in _WORD.findall(low):
            toks = [t for t in tokenize(word) if t not in STOPWORDS]
            if not toks or toks[0] in out:
                continue
            own = {vocab[t] for t in toks if t in vocab and weights[vocab[t]] < unseen}
            ids = own | by_word.get(word, set())
            if word in GLOSSARY:
                ids |= visible(GLOSSARY[word])
            out[toks[0]] = (float(max((weights[i] for i in own), default=unseen)), ids)
        return list(out.values())

    def coverage(self, i: int, groups: list[tuple[float, set[int]]]) -> float:
        """IDF-weighted share of the question's words that chunk i meets."""
        total = sum(w for w, _ in groups)
        return sum(w for w, ids in groups if ids & self._terms[i]) / total if total else 0.0

    # ------------------------------------------------------------ search --
    def _rank(self, scores: np.ndarray, m: np.ndarray, n: int, positive: bool) -> list[int]:
        s = np.where(m, scores, -np.inf)
        if positive:
            s = np.where(s > 0, s, -np.inf)
        order = np.argsort(-s, kind="stable")[:n]
        return [int(i) for i in order if np.isfinite(s[i])]

    def _one(self, question: str, k: int, m: np.ndarray, mode: str, alpha: float,
             groups: list, rerank: float, mmr_lambda: float) -> list[Hit]:
        q = rewrite(question)
        fetch = max(2 * k, 20)
        bm = self._rank(self.index.bm25_scores(q), m, fetch, positive=True) if mode != "dense" else []
        dense = self.index.dense_scores(q)
        de = self._rank(dense, m, fetch, positive=False) if mode != "bm25" else []
        weights = {"bm25": (0.0, 1.0), "dense": (1.0, 0.0)}.get(mode, (alpha, 1 - alpha))
        fused: dict[int, float] = {}
        for ranking, w in ((de, weights[0]), (bm, weights[1])):
            for r, i in enumerate(ranking):
                fused[i] = fused.get(i, 0.0) + w / (RRF_K + r + 1)
        if not fused:
            return []
        top = max(fused.values())
        bm_rank = {i: r for r, i in enumerate(bm)}
        de_rank = {i: r for r, i in enumerate(de)}
        hits = []
        for i, f in fused.items():
            cov = self.coverage(i, groups)
            score = f / top if mode != "full" else (1 - rerank) * f / top + rerank * cov
            hits.append(Hit(self.index.chunks[i], score, f, cov, float(dense[i]),
                            bm_rank.get(i), de_rank.get(i)))
        hits.sort(key=lambda h: (-h.score, h.chunk.chunk_id))
        return self._select(hits, k, mmr_lambda) if mode == "full" else hits[:k]

    def _select(self, hits: list[Hit], k: int, mmr_lambda: float) -> list[Hit]:
        """Greedy pick: no near-duplicates, at most PER_DOC a document, MMR below lambda 1."""
        emb = self.index.embeddings
        chosen: list[Hit] = []
        per_doc: dict[str, int] = {}
        pool = list(hits)
        while pool and len(chosen) < k:
            best, best_val = None, -np.inf
            for h in pool:
                if per_doc.get(h.chunk.doc_id, 0) >= PER_DOC:
                    continue
                v = emb[self._pos[h.chunk.chunk_id]]
                sim = max((float(v @ emb[self._pos[c.chunk.chunk_id]]) for c in chosen), default=0.0)
                if sim > DUPLICATE:
                    continue
                val = mmr_lambda * h.score - (1 - mmr_lambda) * sim
                if val > best_val:
                    best, best_val = h, val
            if best is None:
                break
            chosen.append(best)
            pool.remove(best)
            per_doc[best.chunk.doc_id] = per_doc.get(best.chunk.doc_id, 0) + 1
        return chosen

    def _merge(self, runs: list[list[Hit]], k: int) -> list[Hit]:
        """Fuse the parts' rankings; every part keeps at least its best hit."""
        score: dict[str, float] = {}
        best: dict[str, Hit] = {}
        for run in runs:
            for r, h in enumerate(run):
                cid = h.chunk.chunk_id
                score[cid] = score.get(cid, 0.0) + 1.0 / (RRF_K + r + 1)
                if cid not in best or h.score > best[cid].score:
                    best[cid] = h
        firsts = list(dict.fromkeys(run[0].chunk.chunk_id for run in runs if run))
        order = firsts + sorted((c for c in score if c not in firsts), key=lambda c: (-score[c], c))
        return [best[c] for c in order[:k]]

    # ------------------------------------------------------------- agent --
    def retrieve(self, question: str, k: int = 5, scope: str = "knowledge", as_of: str | None = None,
                 sources: tuple[str, ...] | None = None, mode: str = "full",
                 rerank: float = RERANK, mmr_lambda: float = MMR_LAMBDA,
                 min_evidence: float = MIN_EVIDENCE) -> Retrieval:
        if mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")
        t0 = time.perf_counter()
        m = self.mask(scope, as_of, sources)
        idf = self.idf(m)
        groups = self.groups(question, idf)
        trace = [f"filter: scope={scope}, as_of={as_of_bound(as_of) or 'now'}, "
                 f"sources={','.join(sources) if sources else 'all'} -> {int(m.sum())} chunks"]
        q = rewrite(question)
        if q != question:
            trace.append(f"rewrite: {q}")
        parts = decompose(question) if mode == "full" else [question]

        def search(alpha: float) -> list[Hit]:
            if len(parts) == 1:
                return self._one(question, k, m, mode, alpha, groups, rerank, mmr_lambda)
            runs = [self._one(p, k, m, mode, alpha, self.groups(p, idf), rerank, mmr_lambda)
                    for p in parts]
            hits = self._merge(runs, k)
            for h in hits:      # evidence is always measured against the whole question
                h.coverage = self.coverage(self._pos[h.chunk.chunk_id], groups)
            return hits

        if len(parts) > 1:
            trace.append("decompose: " + " | ".join(parts))
        hits = search(ALPHA)
        evidence = max((h.coverage for h in hits), default=0.0)
        unseen = sum(1 for _, ids in groups if not ids)
        bar = min_evidence + (UNSEEN_MARGIN if unseen else 0.0)
        if mode == "full" and evidence < bar:
            retry = search(RETRY_ALPHA)
            again = max((h.coverage for h in retry), default=0.0)
            trace.append(f"weak evidence {evidence:.2f}: retried toward meaning -> {again:.2f}")
            if again > evidence:
                hits, evidence = retry, again
        abstained = mode == "full" and evidence < bar
        words = f" ({unseen} question word(s) in no visible chunk)" if unseen else ""
        if mode == "full":
            trace.append(f"evidence {evidence:.2f} {'<' if abstained else '>='} {bar:.2f}{words}"
                         + (": abstain" if abstained else ": answer"))
        else:
            trace.append(f"evidence {evidence:.2f}{words}: mode {mode} ranks and never abstains")
        return Retrieval(question, q, hits, evidence, abstained, scope, as_of_bound(as_of), mode,
                         trace, time.perf_counter() - t0, groups)
