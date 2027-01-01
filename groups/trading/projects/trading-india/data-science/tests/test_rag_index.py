"""The RAG's index: exact terms through BM25, meaning through dense vectors, the same
answers after a save and a load, and no pickle on disk."""

from __future__ import annotations

import numpy as np
import pytest
from trading_india_ds.rag import index
from trading_india_ds.rag.chunking import Chunk


def _chunk(i: int, text: str, title: str = "Doc") -> Chunk:
    return Chunk(f"d{i}#0", f"d{i}", "docs", f"docs/d{i}.md", title, title, 1, text,
                 "2026-12-01T00:00:00Z", "knowledge", False)


CHUNKS = [
    _chunk(0, "The deflated Sharpe ratio must exceed 0.5 over every trial counted in the ledger."),
    _chunk(1, "Costs are charged on every round trip; a fast strategy must clear them."),
    _chunk(2, "Momentum: stocks that rose over the past year keep rising; losers keep losing."),
    _chunk(3, "Drawdown limits: a strategy whose maximum drawdown passes 35% is retired."),
    _chunk(4, "The hold-out is sealed once and a revision sees it a single time."),
    _chunk(5, "xsmom_12_1 ranks stocks by their twelve-month return, skipping the last month."),
    _chunk(6, "Past year winners outperform; momentum rankings rebalance monthly."),
    _chunk(7, "Losses from peak, the drawdown, bound the risk a strategy may take."),
]


def test_tokens_keep_a_compound_whole_and_its_parts():
    assert index.tokenize("xsmom_12_1 and ADR-0016") == \
        ["xsmom_12_1", "xsmom", "12", "1", "adr-0016", "adr", "0016"]
    assert index.tokenize("The rules") == index.tokenize("rule")
    assert "loss" in index.tokenize("loss")


def test_bm25_puts_the_exact_term_first():
    ix = index.Index.build(CHUNKS, dims=4)
    assert int(np.argmax(ix.bm25_scores("deflated sharpe"))) == 0
    assert int(np.argmax(ix.bm25_scores("xsmom_12_1"))) == 5
    assert float(ix.bm25_scores("nothing here matches zzz").max()) == 0.0


def test_dense_vectors_are_unit_length_and_deterministic():
    a = index.Index.build(CHUNKS, dims=4)
    b = index.Index.build(CHUNKS, dims=4)
    assert np.allclose(np.linalg.norm(a.embeddings, axis=1), 1.0, atol=1e-5)
    q = "momentum winners"
    assert np.array_equal(a.dense_scores(q), b.dense_scores(q))
    top = set(np.argsort(a.dense_scores(q))[::-1][:2])
    assert top == {2, 6}


def test_save_and_load_answer_the_same_and_write_no_pickle(tmp_path):
    ix = index.Index.build(CHUNKS, dims=4, extra={"corpus": "abc"})
    d = ix.save(tmp_path / "record")
    loaded = index.Index.load(d)
    for q in ("drawdown", "sealed hold-out", "xsmom_12_1"):
        assert np.allclose(ix.bm25_scores(q), loaded.bm25_scores(q))
        assert np.allclose(ix.dense_scores(q), loaded.dense_scores(q), atol=1e-6)
    assert loaded.chunks == ix.chunks and loaded.manifest["corpus"] == "abc"
    for f in d.glob("*.npy"):
        np.load(f, allow_pickle=False)              # raises on a pickled array
    assert not list(d.glob("*.pkl")) and not list(d.glob("*.pickle"))


def test_an_index_from_another_version_is_refused(tmp_path):
    d = index.Index.build(CHUNKS, dims=4).save(tmp_path / "record")
    (d / "manifest.json").write_text('{"version": 0}')
    with pytest.raises(ValueError, match="rebuild"):
        index.Index.load(d)


def test_ollama_vectors_come_from_the_local_server(monkeypatch):
    calls = []

    def fake_post(self, payload):
        calls.append(payload)
        return {"embeddings": [[float(len(t)), 1.0] for t in payload["input"]]}

    monkeypatch.setattr(index.Ollama, "_post", fake_post)
    ix = index.Index.build(CHUNKS, embedder="ollama:nomic-embed-text")
    assert ix.manifest["embedder"] == "ollama:nomic-embed-text"
    assert calls[0]["model"] == "nomic-embed-text" and len(calls[0]["input"]) == len(CHUNKS)
    assert ix.dense_scores("x").shape == (len(CHUNKS),)
    with pytest.raises(ValueError):
        index.Index.build(CHUNKS, embedder="openai:x")


def test_an_empty_corpus_is_an_error_not_an_empty_index():
    with pytest.raises(ValueError, match="empty"):
        index.Index.build([])
