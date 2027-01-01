"""`tst rag`: build the index, ask the record, evaluate the retriever.

    tst rag build [--with mentor] [--embedder lsa|ollama:MODEL]
    tst rag ask "QUESTION" [--scope knowledge|results] [--as-of DATE] [--source NAME ...]
                [--k 5] [--mode full] [--generator extractive|claude|ollama:MODEL]
                [--with mentor] [--trace] [--json] [--no-rebuild]
    tst rag eval [--k 5] [--mode M ...] [--check] [--json] [--out FILE]
    tst rag status

The index lives under `data/rag/` (gitignored). Every command that reads it first hashes
the corpus as it stands, and rebuilds an index built from another corpus, data mode,
embedder or version of the code that reads, cuts and indexes it, so an answer never quotes
a file as it used to be. `--no-rebuild` uses the index
as it is and says that it is stale.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from trading_india import catalog

from trading_india_ds.rag import answer as answers
from trading_india_ds.rag import chunking, corpus, evaluate, index
from trading_india_ds.rag.corpus import SCOPES, SOURCES
from trading_india_ds.rag.index import Index, index_dir
from trading_india_ds.rag.retrieve import MODES, Retriever

OPTIONAL = tuple(s.name for s in SOURCES if s.optional)


def _say(msg: str) -> None:
    print(msg, file=sys.stderr)


def _builder() -> str:
    """A hash of the code an index depends on: how documents are read, cut and indexed."""
    h = hashlib.sha256()
    for module in (corpus, chunking, index):
        h.update(Path(module.__file__).read_bytes())
    return h.hexdigest()[:16]


def _wanted(include: tuple[str, ...], embedder: str) -> tuple[list[corpus.Document], dict]:
    docs = corpus.load(include)
    return docs, {"corpus": corpus.fingerprint(docs), "builder": _builder(),
                  "data_mode": catalog.data_mode(), "include": list(include),
                  "embedder_asked": embedder}


def build(include: tuple[str, ...] = (), embedder: str = "lsa",
          directory: Path | None = None) -> Index:
    docs, stamp = _wanted(include, embedder)
    ix = Index.build(chunking.chunk_all(docs), embedder=embedder, extra=stamp)
    ix.save(directory or index_dir(include))
    return ix


def stale(ix: Index, stamp: dict) -> list[str]:
    """What differs between the index and the corpus as it stands; empty when current."""
    return [f"{key}: built from {ix.manifest.get(key)!r}, now {value!r}"
            if key not in ("corpus", "builder") else
            f"{key}: {'a document' if key == 'corpus' else 'the code'} changed since the build"
            for key, value in stamp.items() if ix.manifest.get(key) != value]


def load(include: tuple[str, ...] = (), embedder: str = "lsa", rebuild: bool = True,
         directory: Path | None = None) -> Index:
    """The index, current with the corpus: built when missing, rebuilt when stale."""
    directory = directory or index_dir(include)
    docs, stamp = _wanted(include, embedder)
    if not (directory / "manifest.json").exists():
        _say(f"rag: no index at {directory}; building it")
    else:
        try:
            ix = Index.load(directory)
        except (ValueError, KeyError, OSError) as exc:
            _say(f"rag: {exc}; rebuilding")
        else:
            why = stale(ix, stamp)
            if not why:
                return ix
            if not rebuild:
                _say("rag: the index is stale (" + "; ".join(why) + "); using it as it is")
                return ix
            _say("rag: rebuilding the index (" + "; ".join(why) + ")")
    ix = Index.build(chunking.chunk_all(docs), embedder=embedder, extra=stamp)
    ix.save(directory)
    return ix


def _answer_json(a: answers.Answer) -> dict:
    r = a.retrieval
    return {"question": a.question, "answer": a.text, "abstained": a.abstained,
            "generator": a.generator, "evidence": round(r.evidence, 4), "scope": r.scope,
            "as_of": r.as_of, "mode": r.mode, "synthetic": a.synthetic, "notes": a.notes,
            "sources": [{"n": n, "citation": c.citation, "context": c.context, "as_of": c.as_of,
                         "source": c.source, "synthetic": c.synthetic}
                        for n, c in enumerate(a.sources, start=1)],
            "trace": r.trace}


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="tst rag", description="a cited RAG over the desk's record "
                                "(ADR-0017)")
    sub = p.add_subparsers(dest="action", required=True)

    def common(s: argparse.ArgumentParser) -> None:
        s.add_argument("--with", dest="include", action="append", default=[], choices=OPTIONAL,
                       help="an optional source to index as well")
        s.add_argument("--embedder", default="lsa", help="lsa (default) or ollama:MODEL")

    b = sub.add_parser("build", help="build the index under data/rag/")
    common(b)
    a = sub.add_parser("ask", help="ask the record a question")
    a.add_argument("question")
    a.add_argument("--scope", default="knowledge", choices=SCOPES,
                   help="knowledge (default): rules, decisions and pre-registrations; "
                        "results: research outcomes and STATE.md as well")
    a.add_argument("--as-of", help="answer from what was written by this date (YYYY-MM-DD)")
    a.add_argument("--source", action="append", choices=sorted({s.name for s in SOURCES}),
                   help="only these sources")
    a.add_argument("--k", type=int, default=5)
    a.add_argument("--mode", default="full", choices=MODES)
    a.add_argument("--generator", default="extractive",
                   help="extractive (default), claude, or ollama:MODEL")
    a.add_argument("--trace", action="store_true", help="show the retrieval's steps")
    a.add_argument("--json", action="store_true")
    a.add_argument("--no-rebuild", action="store_true", help="use a stale index as it is")
    common(a)
    e = sub.add_parser("eval", help="score the retriever on the golden set")
    e.add_argument("--k", type=int, default=5)
    e.add_argument("--mode", dest="modes", action="append", choices=evaluate.ALL_MODES)
    e.add_argument("--check", action="store_true", help="exit 1 when a floor is broken")
    e.add_argument("--json", action="store_true")
    e.add_argument("--out", help="also write the report here")
    common(e)
    st = sub.add_parser("status", help="the index and whether it is current")
    common(st)
    return p


def main(argv: list[str] | None = None) -> int:
    a = parser().parse_args(argv)
    include = tuple(sorted(set(a.include)))
    if a.action == "build":
        ix = build(include, a.embedder)
        m = ix.manifest
        print(f"rag: {m['chunks']} chunks, {m['vocabulary']} terms, {m['embedder']} "
              f"({m['dims']} dims) -> {index_dir(include)}")
        print("by source: " + ", ".join(f"{k} {v}" for k, v in m["by_source"].items()))
        return 0
    if a.action == "status":
        d = index_dir(include)
        if not (d / "manifest.json").exists():
            print(f"rag: no index at {d}; run `tst rag build`")
            return 1
        ix = Index.load(d)
        why = stale(ix, _wanted(include, a.embedder)[1])
        print(f"rag: {ix.manifest['chunks']} chunks built {ix.manifest['built_at']} at {d}")
        print("current" if not why else "stale: " + "; ".join(why))
        return 0 if not why else 1
    ix = load(include, a.embedder, rebuild=not getattr(a, "no_rebuild", False))
    retriever = Retriever(ix)
    if a.action == "ask":
        r = retriever.retrieve(a.question, k=a.k, scope=a.scope, as_of=a.as_of,
                               sources=tuple(a.source) if a.source else None, mode=a.mode)
        ans = answers.generate(r, ix, a.generator) if a.mode == "full" else answers.extractive(r, ix)
        print(json.dumps(_answer_json(ans), indent=2) if a.json else answers.render(ans, a.trace),
              end="\n" if a.json else "")
        return 0
    report = evaluate.run(retriever, k=a.k, modes=tuple(a.modes) if a.modes else evaluate.ALL_MODES)
    text = report.to_json() if a.json else report.to_markdown()
    print(text, end="")
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    breaches = report.check()
    if a.check:
        for b in breaches:
            _say(f"rag eval: {b}")
        return 1 if breaches else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
