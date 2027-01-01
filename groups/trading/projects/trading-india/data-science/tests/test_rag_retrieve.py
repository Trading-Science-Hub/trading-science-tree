"""Retrieval: the filter holds (scope, date, source), the set of passages is not one
document said five times, and the agent abstains when the record is silent."""

from __future__ import annotations

import pytest
from trading_india import catalog
from trading_india_ds.rag import corpus, retrieve
from trading_india_ds.rag.index import tokenize

PR_QUESTION = "How many files may a pull request change?"


# ------------------------------------------------------------ rewrite, split --
def test_the_rewrite_spells_out_the_desks_shorthand_and_keeps_the_question():
    q = retrieve.rewrite("What DSR does V5 need?")
    assert q.startswith("What DSR does V5 need?")
    assert "deflated sharpe ratio" in q and "selection bias" in q
    assert retrieve.rewrite(PR_QUESTION).endswith(" pr")
    assert retrieve.rewrite("What is momentum?") == "What is momentum?"


def test_a_compound_question_splits_only_into_parts_that_say_something():
    assert retrieve.decompose("How are costs charged and when does a weight trade?") == \
        ["How are costs charged", "when does a weight trade"]
    assert retrieve.decompose("How does high52 rank stocks versus how does xsmom_12_1 rank them?") \
        == ["How does high52 rank stocks", "how does xsmom_12_1 rank them"]
    # a part of one content word is no question of its own
    for q in ("What are profit and loss?", "What is the DSR?", "high52 vs xsmom_12_1 momentum ranking"):
        assert retrieve.decompose(q) == [q]


# ------------------------------------------------------------------ filter --
def test_the_knowledge_scope_never_returns_a_result(small):
    q = "What deflated Sharpe did high52 reach at V5?"
    for mode in retrieve.MODES:
        hits = small.retrieve(q, k=10, mode=mode).hits
        assert hits and all(h.chunk.scope == "knowledge" for h in hits), mode
    hits = small.retrieve(q, k=3, scope="results").hits
    assert hits[0].chunk.doc_id == "d7"


def test_a_question_asked_in_the_past_sees_only_what_was_written_by_then(small):
    q = "How does Recce compare a change with a base build?"
    now = small.retrieve(q, k=3)
    assert now.hits[0].chunk.doc_id == "d6" and not now.abstained
    then = small.retrieve(q, k=10, as_of="2026-12-26")
    assert all(h.chunk.as_of <= "2026-12-26T23:59:59Z" for h in then.hits)
    assert "d6" not in {h.chunk.doc_id for h in then.hits}
    assert then.abstained          # "recce" was a word the desk had not written yet


def test_idf_counts_only_the_chunks_the_filter_leaves(small):
    [term] = [small.index.vocab[t] for t in tokenize("Recce")]
    weights, unseen = small.idf(small.mask(as_of="2026-12-26"))
    assert weights[term] == pytest.approx(unseen)
    weights, unseen = small.idf(small.mask())
    assert weights[term] < unseen


def test_sources_filter_and_bad_arguments_are_refused(small):
    hits = small.retrieve("deflated Sharpe", k=5, scope="results", sources=("research",)).hits
    assert {h.chunk.source for h in hits} == {"research"}
    with pytest.raises(ValueError):
        small.retrieve("x", scope="everything")
    with pytest.raises(ValueError):
        small.retrieve("x", mode="magic")


# --------------------------------------------------------------- selection --
def test_full_mode_drops_duplicates_and_caps_a_document_at_two_chunks(small):
    plain = [h.chunk.chunk_id for h in small.retrieve(PR_QUESTION, k=5, mode="hybrid").hits]
    assert {"d8#0", "d8#1", "d8#2", "d9#0"} <= set(plain)
    full = small.retrieve(PR_QUESTION, k=5)
    docs = [h.chunk.doc_id for h in full.hits]
    assert docs.count("d8") == retrieve.PER_DOC
    # d9#0 is d8#0 word for word: whichever comes first, the other is dropped
    assert not {"d8#0", "d9#0"} <= {h.chunk.chunk_id for h in full.hits}
    assert len(set(docs)) >= 3


# -------------------------------------------------------------- abstention --
def test_the_agent_abstains_on_what_the_record_never_wrote_and_says_why(small):
    r = small.retrieve("What is the capital of France?")
    assert r.abstained and r.evidence < retrieve.MIN_EVIDENCE
    assert any("retried toward meaning" in t for t in r.trace)
    assert r.trace[-1].endswith(": abstain") and "in no visible chunk" in r.trace[-1]


def test_only_full_mode_abstains_the_others_rank(small):
    for mode in ("bm25", "dense", "hybrid"):
        r = small.retrieve("zebra quantum pasta", mode=mode)
        assert not r.abstained and "never abstains" in r.trace[-1], mode


def test_a_word_is_met_by_its_own_term_or_its_expansion(small):
    idf = small.idf(small.mask())
    [dsr] = small.groups("DSR", idf)
    vocab = small.index.vocab
    assert {vocab[t] for t in tokenize("deflated sharpe ratio")} <= dsr[1]
    [zebra] = small.groups("zebra", idf)
    assert zebra == (pytest.approx(idf[1]), set())
    assert small.coverage(0, small.groups("deflated Sharpe zebra", idf)) < 1.0
    assert small.coverage(0, small.groups("deflated Sharpe", idf)) == pytest.approx(1.0)


# ------------------------------------------------------- the real record --
def test_the_record_answers_from_its_own_rules_and_never_from_what_it_must_not_read(record):
    r = record.retrieve(PR_QUESTION)
    assert not r.abstained
    assert any(h.chunk.path in ("CLAUDE.md", ".claude/skills/stack-prs/SKILL.md") for h in r.hits)
    for q in ("What deflated Sharpe did high52 reach at V5?", "Which holdings are in my Kite account?"):
        for h in record.retrieve(q, k=10, scope="results").hits:
            assert not corpus.denied(catalog.REPO_ROOT / h.chunk.path), h.chunk.path
        assert all(h.chunk.scope == "knowledge" for h in record.retrieve(q, k=10).hits)


def test_the_record_abstains_before_a_topic_was_written(record):
    r = record.retrieve("How does Recce review a change against a base build?", as_of="2026-12-26")
    assert r.abstained
    assert all(h.chunk.as_of <= "2026-12-26T23:59:59Z" for h in r.hits)
