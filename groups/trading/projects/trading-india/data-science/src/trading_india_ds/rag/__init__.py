"""A RAG over the desk's research record (manifest: ../../../module.yaml, component `rag`).

    corpus     the record as point-in-time documents, in a knowledge or a results scope,
               with the module's `never_reads` enforced on every path
    chunking   structure-aware chunks with a contextual header and a file:line citation
    index      BM25 beside dense vectors (LSA by default, Ollama optionally), saved as plain arrays

Adapted from three pinned upstreams, none imported (data-science/vendor/):
Rag-Equity-Research-Agent (hybrid search, fusion, chunking), Agentic-RAG-System
(contextual chunks, retrieve-then-cite) and trading-rag-mentor (chunk size and overlap,
evaluation).
"""
