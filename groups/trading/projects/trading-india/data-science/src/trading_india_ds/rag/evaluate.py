"""The RAG's evaluation: the golden set, scored the same way for every retrieval mode.

For each case and each mode (`bm25`, `dense`, `hybrid`, `full`, and two ablations of `full`:
`full+rerank` with coverage mixed into the ranking, `full+mmr` with diversification):

- **Recall@k**: any document that holds the answer is among the top k.
- **MRR**: one over the rank of the first such document.
- **nDCG@k**: over distinct documents, with binary relevance; the ideal counts every
  relevant document visible to the question, up to k.
- **Context recall**: the share of the case's context keywords in the retrieved text
  (trading-rag-mentor's retrieval recall).
- **Answer recall** (`full` only): the share of answer keywords in the extractive answer.
- **Abstention**: on unanswerable cases, the share where the retriever abstained (recall),
  and of all abstentions, the share that were right (precision). Answerable cases that
  abstained are counted as false abstentions. Only `full` abstains.
- **Point-in-time violations**: hits dated after the question. Must be 0.
- **Leaks**: a results chunk in a knowledge-scope answer, or any path the module may never
  read. Must be 0.

Cases whose `needs` are missing from the index (the strategy cards before `tst vendor
fetch`) are skipped and listed, never counted as passes. The keyword checks are lexical,
so they miss paraphrases, as trading-rag-mentor notes of its own. An LLM judge of
faithfulness is left out on purpose: the extractive answers are quotations.

`Report.check` holds a run to the floors below, the same ones the tests apply. They sit
under what the golden set measured on 2027-01-01, with and without the vendored cards
(ADR-0017). The set is small and its thresholds were tuned on it, so they are floors
against regression, not an estimate of accuracy on new questions.
"""

from __future__ import annotations

import json
import math
import statistics
from dataclasses import asdict, dataclass, field
from pathlib import Path

import yaml
from trading_india import catalog

from trading_india_ds.rag.answer import extractive
from trading_india_ds.rag.corpus import MODULE_DIR, as_of_bound, denied, matches
from trading_india_ds.rag.retrieve import MODES, Retriever

GOLDEN = MODULE_DIR / "evals" / "golden.yaml"
VARIANTS = {"full+rerank": ("full", {"rerank": 0.4}), "full+mmr": ("full", {"mmr_lambda": 0.7})}
ALL_MODES = (*MODES, *VARIANTS)
# (mode, metric) -> the least a run may score; "@k" is the run's k. "*" is every mode.
FLOORS = {("hybrid", "recall@k"): 0.9, ("hybrid", "mrr"): 0.75,
          ("full", "recall@k"): 0.9, ("full", "mrr"): 0.75,
          ("full", "answer_recall"): 0.5, ("full", "abstain_recall"): 0.6}
# (mode, metric) -> the most a run may count
CEILINGS = {("*", "pit_violations"): 0, ("*", "leaks"): 0, ("full", "false_abstentions"): 1}
# Cases `full` must abstain on: topics the record had not written by the question's date,
# and questions off the desk's subject. `none-france` is left out: "France" stems to "franc",
# which a currency card holds, and the evidence measure cannot tell the two apart.
MUST_ABSTAIN = ("pit-recce-before", "pit-kite-daily-before", "none-worldcup", "none-recipe")


@dataclass(frozen=True)
class Case:
    id: str
    question: str
    category: str
    expect: tuple[str, ...] = ()
    context_keywords: tuple[str, ...] = ()
    answer_keywords: tuple[str, ...] = ()
    answerable: bool = True
    scope: str = "knowledge"
    as_of: str | None = None
    needs: tuple[str, ...] = ()


def load_cases(path: Path = GOLDEN) -> list[Case]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    cases = []
    for c in raw.get("cases") or []:
        c = dict(c)
        for key in ("expect", "context_keywords", "answer_keywords", "needs"):
            c[key] = tuple(str(x) for x in c.get(key) or ())
        cases.append(Case(**c))
    ids = [c.id for c in cases]
    if len(set(ids)) != len(ids):
        raise ValueError(f"{path}: case ids repeat")
    return cases


@dataclass
class CaseResult:
    case: str
    category: str
    mode: str
    answerable: bool
    hit: bool
    rr: float
    ndcg: float
    context_recall: float
    answer_recall: float | None
    abstained: bool
    pit_violations: int
    leaks: int
    ms: float
    top: list[str] = field(default_factory=list)


def _keywords(words: tuple[str, ...], text: str) -> float:
    if not words:
        return 1.0
    low = text.lower()
    return sum(w.lower() in low for w in words) / len(words)


def score_case(retriever: Retriever, case: Case, mode: str, k: int = 5) -> CaseResult:
    base, options = VARIANTS.get(mode, (mode, {}))
    r = retriever.retrieve(case.question, k=k, scope=case.scope, as_of=case.as_of, mode=base,
                           **options)
    docs: list[str] = []
    paths: dict[str, str] = {}
    for h in r.hits:
        if h.chunk.doc_id not in paths:
            docs.append(h.chunk.doc_id)
            paths[h.chunk.doc_id] = h.chunk.path
    rel = [any(matches(paths[d], g) for g in case.expect) for d in docs]
    visible = retriever.mask(case.scope, case.as_of)
    n_relevant = len({c.doc_id for c, v in zip(retriever.index.chunks, visible, strict=True)
                      if v and any(matches(c.path, g) for g in case.expect)})
    dcg = sum(1 / math.log2(i + 2) for i, x in enumerate(rel[:k]) if x)
    idcg = sum(1 / math.log2(i + 2) for i in range(min(n_relevant, k)))
    first = next((i for i, x in enumerate(rel) if x), None)
    text = "\n".join(h.chunk.text for h in r.hits)
    answer = None
    if base == "full" and case.answerable:
        answer = _keywords(case.answer_keywords, extractive(r, retriever.index).text)
    bound = as_of_bound(case.as_of)
    pit = sum(1 for h in r.hits if bound and h.chunk.as_of > bound)
    leaks = sum(1 for h in r.hits if (case.scope == "knowledge" and h.chunk.scope != "knowledge")
                or denied(catalog.REPO_ROOT / h.chunk.path))
    return CaseResult(case.id, case.category, mode, case.answerable, first is not None,
                      1 / (first + 1) if first is not None else 0.0, dcg / idcg if idcg else 0.0,
                      _keywords(case.context_keywords, text), answer, r.abstained, pit, leaks,
                      r.seconds * 1000, [h.chunk.citation for h in r.hits])


@dataclass
class Report:
    k: int
    modes: tuple[str, ...]
    results: list[CaseResult]
    skipped: list[tuple[str, str]]
    manifest: dict

    def summary(self, mode: str) -> dict:
        rs = [r for r in self.results if r.mode == mode]
        ans = [r for r in rs if r.answerable]
        una = [r for r in rs if not r.answerable]
        abst = [r for r in rs if r.abstained]
        answers = [r.answer_recall for r in ans if r.answer_recall is not None]
        return {
            "cases": len(rs), "answerable": len(ans), "unanswerable": len(una),
            f"recall@{self.k}": _mean([r.hit for r in ans]),
            "mrr": _mean([r.rr for r in ans]),
            f"ndcg@{self.k}": _mean([r.ndcg for r in ans]),
            "context_recall": _mean([r.context_recall for r in ans]),
            "answer_recall": _mean(answers) if answers else None,
            "abstain_recall": _mean([r.abstained for r in una]) if mode.startswith("full") else None,
            "abstain_precision": (_mean([not r.answerable for r in abst]) if abst else None)
            if mode.startswith("full") else None,
            "false_abstentions": sum(r.abstained for r in ans),
            "pit_violations": sum(r.pit_violations for r in rs),
            "leaks": sum(r.leaks for r in rs),
            "p50_ms": statistics.median([r.ms for r in rs]) if rs else 0.0,
        }

    def failures(self, mode: str = "full") -> list[CaseResult]:
        return [r for r in self.results if r.mode == mode and
                ((r.answerable and (not r.hit or r.abstained)) or (not r.answerable and not r.abstained))]

    def to_markdown(self) -> str:
        cols = [f"recall@{self.k}", "mrr", f"ndcg@{self.k}", "context_recall", "answer_recall",
                "abstain_recall", "abstain_precision", "false_abstentions", "pit_violations",
                "leaks", "p50_ms"]
        lines = [f"RAG evaluation: {len(self.results) // max(1, len(self.modes))} cases, k={self.k}, "
                 f"index {self.manifest.get('embedder')} over {self.manifest.get('chunks')} chunks", "",
                 "| mode | " + " | ".join(cols) + " |", "|---|" + "---:|" * len(cols)]
        for mode in self.modes:
            s = self.summary(mode)
            lines.append(f"| {mode} | " + " | ".join(_fmt(s[c]) for c in cols) + " |")
        fails = self.failures()
        if fails:
            lines += ["", "Cases `full` gets wrong:"]
            for r in fails:
                why = ("abstained" if r.abstained else "no relevant document in the top k") \
                    if r.answerable else "answered an unanswerable question"
                lines.append(f"- `{r.case}` ({r.category}): {why}; top: {', '.join(r.top[:3]) or '—'}")
        if self.skipped:
            lines += ["", "Skipped: " + "; ".join(f"`{c}` ({why})" for c, why in self.skipped)]
        return "\n".join(lines) + "\n"

    def check(self) -> list[str]:
        """Every floor, ceiling and required abstention this run breaks; empty when none."""
        out = []
        for modes, limits, worse in ((FLOORS, True, "<"), (CEILINGS, False, ">")):
            for (mode, metric), bound in modes.items():
                for m in (self.modes if mode == "*" else (mode,) if mode in self.modes else ()):
                    v = self.summary(m).get(metric.replace("@k", f"@{self.k}"))
                    if v is not None and (v < bound if limits else v > bound):
                        out.append(f"{m} {metric.replace('@k', f'@{self.k}')} {v:.2f} {worse} {bound}")
        if "full" in self.modes:
            ran = {r.case for r in self.results}
            abstained = {r.case for r in self.results if r.mode == "full" and r.abstained}
            out += [f"full answered {c}, which it must abstain on" for c in MUST_ABSTAIN
                    if c in ran and c not in abstained]
        return out

    def to_json(self) -> str:
        return json.dumps({"k": self.k, "manifest": self.manifest,
                           "summary": {m: self.summary(m) for m in self.modes},
                           "breaches": self.check(),
                           "skipped": self.skipped, "results": [asdict(r) for r in self.results]},
                          indent=2, default=str) + "\n"


def _mean(xs) -> float:
    xs = list(xs)
    return float(sum(xs) / len(xs)) if xs else 0.0


def _fmt(v) -> str:
    if v is None:
        return "—"
    if isinstance(v, float):
        return f"{v:.0f}" if v >= 10 else f"{v:.2f}"
    return str(v)


def run(retriever: Retriever, cases: list[Case] | None = None, k: int = 5,
        modes: tuple[str, ...] = ALL_MODES) -> Report:
    cases = load_cases() if cases is None else cases
    present = set(retriever.index.manifest.get("by_source", {}))
    results, skipped = [], []
    for case in cases:
        missing = [n for n in case.needs if n not in present]
        if missing:
            skipped.append((case.id, f"needs {', '.join(missing)}"))
            continue
        results.extend(score_case(retriever, case, mode, k) for mode in modes)
    return Report(k, tuple(modes), results, skipped, retriever.index.manifest)
