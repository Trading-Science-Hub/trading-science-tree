"""Fixtures for the RAG's tests: a small made-up record whose answers are known, and the
desk's real record, built once a session."""

from __future__ import annotations

import pytest
from trading_india_ds.rag import chunking, corpus
from trading_india_ds.rag.chunking import Chunk
from trading_india_ds.rag.index import Index
from trading_india_ds.rag.retrieve import Retriever

OLD = "2026-06-01T00:00:00Z"
NEW = "2026-12-30T00:00:00Z"


def chunk(doc: int, part: int, text: str, *, as_of: str = OLD, scope: str = "knowledge",
          source: str = "docs", heading: str = "Rules", synthetic: bool = False,
          title: str = "") -> Chunk:
    return Chunk(f"d{doc}#{part}", f"d{doc}", source, f"docs/d{doc}.md", title or f"Doc {doc}",
                 heading, 1 + 10 * part, text, as_of, scope, synthetic)


SMALL = [
    chunk(0, 0, "The deflated Sharpe ratio must reach 0.95 before a strategy passes selection bias."),
    chunk(1, 0, "Costs are charged on every round trip. A fast strategy must clear its costs."),
    chunk(2, 0, "Momentum buys the stocks that rose over the past year and holds them a month."),
    chunk(3, 0, "The hold-out is sealed once. A revision sees its hold-out a single time."),
    chunk(4, 0, "A weight decided at the close trades at the next open, never the same close."),
    chunk(5, 0, "Drawdown: a strategy whose maximum drawdown passes 35 percent is retired."),
    chunk(6, 0, "Recce compares a change's dbt models with a base build of main.", as_of=NEW),
    chunk(7, 0, "Outcome: high52 reached a deflated Sharpe of 0.11 at V5 and was retired.",
          scope="results", source="research", heading="Results", synthetic=True),
    # one document that says the same thing three times, and a copy of it elsewhere
    chunk(8, 0, "Pull requests change at most ten files; a bigger change ships as a stack."),
    chunk(8, 1, "A pull request changes at most ten files, and a stack carries a bigger change."),
    chunk(8, 2, "Ten files at most in a pull request: a bigger change becomes stacked pull requests."),
    chunk(9, 0, "Pull requests change at most ten files; a bigger change ships as a stack.",
          title="Doc 8"),
    chunk(10, 0, "The ledger is append-only. Records are added through Ledger.append alone."),
    chunk(11, 0, "An order is never placed, modified or cancelled: the desk is research only."),
]


@pytest.fixture(scope="session")
def small() -> Retriever:
    return Retriever(Index.build(SMALL, dims=12))


@pytest.fixture(scope="session")
def record() -> Retriever:
    """The desk's record as it stands: every source but the optional ones."""
    docs = corpus.load(mode="synthetic")
    return Retriever(Index.build(chunking.chunk_all(docs), extra={"corpus": corpus.fingerprint(docs)}))
