"""The evaluation: a golden set that means what it says, metrics that count what they
claim, and floors on the desk's own record that no change may fall through.

What the golden set measured on 2027-01-01, with the vendored strategy cards and without
them (CI runs without them), against the floors in `evaluate.FLOORS`:

| mode   | recall@5    | MRR         | abstain recall | point-in-time violations | leaks |
|--------|------------:|------------:|---------------:|-------------------------:|------:|
| hybrid | 1.00 / 0.96 | 0.90 / 0.82 | —              | 0 | 0 |
| full   | 1.00 / 0.96 | 0.90 / 0.82 | 0.80 / 1.00    | 0 | 0 |
| floor  | 0.90        | 0.75        | 0.60           | 0 | 0 |
"""

from __future__ import annotations

import json
from dataclasses import replace

import pytest
from trading_india_ds.rag import corpus, evaluate
from trading_india_ds.rag.corpus import SCOPES, SOURCES, matches
from trading_india_ds.rag.evaluate import Case

CATEGORIES = {"guardrail", "rules", "process", "criteria", "compound", "decisions", "cards",
              "research", "ontology", "results", "leakage", "point-in-time", "unanswerable"}


@pytest.fixture(scope="module")
def cases() -> list[Case]:
    return evaluate.load_cases()


@pytest.fixture(scope="module")
def report(record, cases) -> evaluate.Report:
    return evaluate.run(record, cases)


def test_the_golden_set_is_well_formed(cases):
    assert len(cases) >= 30
    sources = {s.name for s in SOURCES}
    for c in cases:
        assert c.category in CATEGORIES, c.id
        assert c.scope in SCOPES, c.id
        assert set(c.needs) <= sources, c.id
        assert bool(c.expect) == c.answerable, c.id
        if c.as_of:
            assert corpus.as_of_bound(c.as_of), c.id
    assert sum(not c.answerable for c in cases) >= 5
    assert {c.category for c in cases} == CATEGORIES


def test_every_expected_glob_names_a_document_of_the_record(record, cases):
    present = set(record.index.manifest["by_source"])
    paths = {c.path for c in record.index.chunks}
    for c in cases:
        if set(c.needs) <= present:
            for glob in c.expect:
                assert any(matches(p, glob) for p in paths), f"{c.id}: {glob}"


def test_rank_metrics_count_distinct_documents(small):
    q = "How many files may a pull request change?"
    first = evaluate.score_case(small, Case("a", q, "rules", expect=("docs/d8.md",)), "hybrid", k=4)
    assert first.hit and first.rr == 1.0 and first.ndcg == pytest.approx(1.0)
    # d8's three chunks are one document: d9 is the second document, not the fourth hit
    second = evaluate.score_case(small, Case("b", q, "rules", expect=("docs/d9.md",)), "hybrid", k=4)
    assert second.rr == 0.5 and second.ndcg == pytest.approx(1 / 1.5849625, rel=1e-6)
    miss = evaluate.score_case(small, Case("c", q, "rules", expect=("docs/none.md",)), "hybrid", k=4)
    assert not miss.hit and miss.rr == 0.0 and miss.ndcg == 0.0
    assert first.pit_violations == first.leaks == 0 and first.answer_recall is None


def test_keyword_recall_is_the_share_of_words_found():
    assert evaluate._keywords(("ten", "Stack", "merge"), "At most ten files; a stack.") == \
        pytest.approx(2 / 3)
    assert evaluate._keywords((), "anything") == 1.0


def test_a_case_whose_source_is_absent_is_skipped_and_reported(small):
    rep = evaluate.run(small, [Case("m", "What did the mentor say?", "cards",
                                    expect=("x.md",), needs=("mentor",))], modes=("hybrid",))
    assert rep.results == [] and rep.skipped == [("m", "needs mentor")]
    assert "Skipped: `m` (needs mentor)" in rep.to_markdown()


def test_the_report_holds_every_mode_in_both_forms(report):
    data = json.loads(report.to_json())
    assert set(data["summary"]) == set(evaluate.ALL_MODES)
    md = report.to_markdown()
    for mode in evaluate.ALL_MODES:
        assert f"\n| {mode} | " in md


def test_no_mode_ever_reads_past_the_question_date_or_outside_its_scope(report):
    for mode in evaluate.ALL_MODES:
        s = report.summary(mode)
        assert s["pit_violations"] == 0 and s["leaks"] == 0, mode


def test_the_record_stays_above_every_floor_and_abstains_where_it_must(report):
    assert report.check() == []
    abstained = {r.case for r in report.results if r.mode == "full" and r.abstained}
    assert set(evaluate.MUST_ABSTAIN) <= abstained
    assert set(evaluate.MUST_ABSTAIN) <= {c.id for c in evaluate.load_cases() if not c.answerable}


def test_a_breach_is_named(report):
    # copies: the module's report stays as it was run
    worse = evaluate.Report(report.k, ("full",), [
        replace(r, hit=False, rr=0.0) if r.answerable else replace(r)
        for r in report.results if r.mode == "full" and r.case != "none-recipe"], [], {})
    found = worse.check()
    assert "full recall@5 0.00 < 0.9" in found and "full mrr 0.00 < 0.75" in found
    assert not any("none-recipe" in f for f in found)          # a case not run is not a breach
    worse.results[0].pit_violations = 1
    assert "full pit_violations 1.00 > 0" in worse.check()
