"""Answers from a retrieval: extractive and cited by default, generated only when asked.

- **Extractive** (the default; offline, deterministic, free). Sentences are taken from the
  retrieved chunks and picked greedily. Each pick must meet a part of the question that
  no earlier pick met, weighted as retrieval weights it. Each sentence carries its source
  number, so every claim in the answer is a quotation.
- **Generated** (`generator="claude"` or `"ollama:<model>"`). The model sees only the
  numbered excerpts and must cite them. Its answer is then checked: a citation to a number
  that was never given is removed and noted, and an answer with no valid citation falls
  back to the extractive one (Agentic-RAG-System's retrieve-then-cite, with the citations
  verified). The Claude call follows the repository's other calls (`trading_india.loop.
  proposer`): `claude-opus-5-5`, server-side fallbacks, a refusal checked before any text
  is read. Ollama runs on this machine (`OLLAMA_HOST`).
- **Abstention.** When retrieval abstains, no model is called. The answer says the record
  does not answer, as of the question's date where there is one, and lists the closest
  passages.

Numbers in research cards and STATE.md come from the data mode they were run in. An answer
that cites a synthetic chunk says so.
"""

from __future__ import annotations

import json
import os
import re
import urllib.request
from dataclasses import dataclass, field

from trading_india_ds.rag.chunking import Chunk
from trading_india_ds.rag.index import Index, tokenize
from trading_india_ds.rag.retrieve import Retrieval

MODEL = "claude-opus-5-5"
NOT_IN_RECORD = "NOT IN THE RECORD"
SYSTEM = f"""You answer questions for a quantitative research desk from numbered excerpts of its own record.
- Use only the excerpts. Do not add facts, numbers or advice that they do not contain.
- End every sentence with the number of the excerpt it comes from, like [2].
- If the excerpts do not answer the question, reply with exactly: {NOT_IN_RECORD}
- The desk is research only. Never recommend placing, changing or cancelling an order."""
_CITE = re.compile(r"\[(\d+)\]")
_SPACED_CITE = re.compile(r"\s*\[(\d+)\]")
_SKIP_LINE = re.compile(r"^\s*(\|?\s*:?-{3,}[-|: ]*$|```|~~~)")
_FENCE = re.compile(r"^\s*(```|~~~)")
_ITEM = re.compile(r"^\s*(?:[-*+>]\s|\d+[.)]\s)")
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(`*\[])")
STANZA_CHARS = 300             # a criteria block with its numbers; a section is more


@dataclass
class Answer:
    question: str
    text: str
    sources: list[Chunk]
    abstained: bool
    generator: str
    retrieval: Retrieval
    notes: list[str] = field(default_factory=list)

    @property
    def synthetic(self) -> bool:
        return any(c.synthetic for c in self.sources)


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def _split(text: str) -> list[tuple[str, bool]]:
    text = " ".join(text.split())
    return [(s.strip(), False) for s in _SENTENCE.split(text) if len(s.strip()) >= 20]


def _stanzas(lines: list[str]) -> list[tuple[str, bool]]:
    """YAML or JSON as stanzas: a key with the lines indented under it, when it is short
    enough to quote (a criteria block with its numbers), else its lines one by one. A run of
    comments reads as prose."""
    rows = [ln for ln in lines if ln.strip() and not _SKIP_LINE.match(ln)]
    out: list[tuple[str, bool]] = []
    i = 0
    while i < len(rows):
        row = rows[i]
        if row.lstrip().startswith("#"):
            j = i
            while j < len(rows) and rows[j].lstrip().startswith("#") and \
                    _indent(rows[j]) == _indent(row):
                j += 1
            out.extend(_split(" ".join(r.strip().lstrip("#") for r in rows[i:j])))
            i = j
            continue
        j = i + 1
        while j < len(rows) and _indent(rows[j]) > _indent(row):
            j += 1
        if j > i + 1 and j < len(rows) and rows[j].strip() in ("}", "]", "},", "],"):
            j += 1                                   # a JSON object's closing brace
        stanza = "\n".join(r[_indent(row):] for r in rows[i:j])
        if j > i + 1 and len(stanza) <= STANZA_CHARS:
            out.append((stanza, True))
            i = j
        else:
            if len(row.strip()) >= 8:
                out.append((row.strip(), True))
            i += 1
    return out


def _units(text: str, structured: bool = False) -> list[tuple[str, bool]]:
    """What an answer may quote, in order: (text, whether it keeps a line of its own).

    Prose is rejoined across the author's line wraps and cut at sentence ends. A list
    item, with its wrapped lines, and a table row are units of their own. Fenced code, and
    the whole of a YAML chunk (`structured`), are quoted by stanza."""
    if structured:
        return _stanzas(text.splitlines())
    lines = text.splitlines()
    out: list[tuple[str, bool]] = []
    para: list[str] = []

    def flush() -> None:
        if para:
            out.extend(_split(" ".join(para)))
            para.clear()

    i = 0
    while i < len(lines):
        line = lines[i]
        if _FENCE.match(line):
            flush()
            j = i + 1
            while j < len(lines) and not _FENCE.match(lines[j]):
                j += 1
            out.extend(_stanzas(lines[i + 1:j]))
            i = j + 1
        elif not line.strip() or _SKIP_LINE.match(line):
            flush()
            i += 1
        elif line.lstrip().startswith("|"):
            flush()
            out.append((line.strip(), True))
            i += 1
        elif _ITEM.match(line):
            flush()
            j = i + 1
            while j < len(lines) and lines[j].strip() and _indent(lines[j]) > _indent(line) \
                    and not _ITEM.match(lines[j]) and not _FENCE.match(lines[j]):
                j += 1
            item = " ".join(" ".join(ln.split()) for ln in lines[i:j])
            if len(item) >= 20:
                out.append((item, True))
            i = j
        else:
            para.append(line)
            i += 1
    flush()
    return out


def _met(sentence: str, groups: list[tuple[float, set[int]]], index: Index) -> set[int]:
    ids = {index.vocab[t] for t in tokenize(sentence) if t in index.vocab}
    return {g for g, (_, gids) in enumerate(groups) if gids & ids}


def _abstain(r: Retrieval, generator: str) -> Answer:
    when = f" as of {r.as_of[:10]}" if r.as_of else ""
    text = (f"The desk's record does not answer this{when}. The closest passages are listed "
            "below; none of them holds enough of the question to quote as an answer.")
    return Answer(r.question, text, [h.chunk for h in r.hits[:3]], True, generator, r)


def extractive(r: Retrieval, index: Index, max_sentences: int = 4) -> Answer:
    if r.abstained or not r.hits:
        return _abstain(r, "extractive")
    weights = [w for w, _ in r.groups]
    cands = []
    for rank, h in enumerate(r.hits):
        structured = h.chunk.path.endswith((".yaml", ".yml"))
        for pos, (sent, own) in enumerate(_units(h.chunk.text, structured)):
            met = _met(sent, r.groups, index)
            if met:
                cands.append((rank, pos, sent, met, own))
    chosen: list[tuple[int, int, str, bool]] = []
    covered: set[int] = set()
    while cands and len(chosen) < max_sentences:
        def gain(c, covered=covered):
            rank, pos, _, met, _ = c
            return (sum(weights[g] for g in met - covered) / (1 + 0.15 * rank), -rank, -pos)
        best = max(cands, key=gain)
        if gain(best)[0] <= 0:
            break
        cands.remove(best)
        chosen.append((*best[:3], best[4]))
        covered |= best[3]
    if not chosen:
        return _abstain(r, "extractive")
    order: list[int] = []
    for rank, *_ in sorted(chosen):
        if rank not in order:
            order.append(rank)
    number = {rank: n for n, rank in enumerate(order, start=1)}
    # in the order the sources wrote them; a line of its own keeps its own line
    text, prev_own = "", False
    for rank, _, sent, own in sorted(chosen):
        sep = "" if not text else "\n" if own or prev_own else " "
        text, prev_own = f"{text}{sep}{sent} [{number[rank]}]", own
    return Answer(r.question, text, [r.hits[rank].chunk for rank in order], False, "extractive", r)


# --------------------------------------------------------------- generate ---
def _excerpts(r: Retrieval) -> str:
    return "\n\n".join(f"[{n}] {h.chunk.context} ({h.chunk.citation}, as of {h.chunk.as_of[:10]})\n"
                       f"{h.chunk.text}" for n, h in enumerate(r.hits, start=1))


def _claude(system: str, user: str) -> str:
    import anthropic  # noqa: PLC0415 - optional: uv sync --extra llm
    client = anthropic.Anthropic()
    resp = client.beta.messages.create(
        model=MODEL,
        max_tokens=2000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": "medium"},
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError(f"declined: {getattr(resp.stop_details, 'category', None)}")
    return "".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()


def _ollama(model: str, system: str, user: str) -> str:
    host = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
    payload = {"model": model, "stream": False, "options": {"temperature": 0},
               "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    req = urllib.request.Request(f"{host}/api/chat", data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as resp:  # noqa: S310 - a local server
        return json.loads(resp.read())["message"]["content"].strip()


def complete(generator: str, system: str, user: str) -> str:
    if generator == "claude":
        return _claude(system, user)
    if generator.startswith("ollama:"):
        return _ollama(generator.split(":", 1)[1], system, user)
    raise ValueError(f"unknown generator {generator!r}: extractive, claude or ollama:<model>")


def generate(r: Retrieval, index: Index, generator: str) -> Answer:
    if generator == "extractive":
        return extractive(r, index)
    if r.abstained or not r.hits:
        return _abstain(r, generator)
    user = f"Question: {r.question}\n\nExcerpts:\n\n{_excerpts(r)}"
    try:
        text = complete(generator, SYSTEM, user)
    except Exception as exc:  # noqa: BLE001 - any failure falls back, and says so
        a = extractive(r, index)
        a.notes.append(f"{generator} unavailable ({type(exc).__name__}); extractive answer instead")
        return a
    if text.strip() == NOT_IN_RECORD:
        a = _abstain(r, generator)
        a.notes.append(f"{generator} found no answer in the excerpts")
        return a
    cited = [int(n) for n in _CITE.findall(text)]
    bad = sorted({n for n in cited if not 1 <= n <= len(r.hits)})
    if bad:
        text = _SPACED_CITE.sub(lambda m: m.group(0) if 1 <= int(m.group(1)) <= len(r.hits) else "",
                                text)
    valid = sorted({n for n in cited if 1 <= n <= len(r.hits)})
    if not valid:
        a = extractive(r, index)
        a.notes.append(f"{generator}'s answer cited no excerpt; extractive answer instead")
        return a
    renumber = {old: new for new, old in enumerate(valid, start=1)}
    text = _CITE.sub(lambda m: f"[{renumber[int(m.group(1))]}]", text)
    a = Answer(r.question, text, [r.hits[n - 1].chunk for n in valid], False, generator, r)
    if bad:
        a.notes.append("removed citations to excerpts that were never given: "
                       + ", ".join(f"[{n}]" for n in bad))
    return a


# ----------------------------------------------------------------- render ---
def render(a: Answer, trace: bool = False) -> str:
    lines = [a.text, ""]
    if a.sources:
        lines.append("Closest passages:" if a.abstained else "Sources:")
        for n, c in enumerate(a.sources, start=1):
            flag = " · synthetic data" if c.synthetic else ""
            lines.append(f"[{n}] {c.context} — {c.citation} · as of {c.as_of[:10]}{flag}")
    if a.synthetic and not a.abstained:
        lines += ["", "Numbers from research cards and STATE.md come from the synthetic data mode: "
                      "they show the method, not the market."]
    for note in a.notes:
        lines += ["", f"Note: {note}"]
    if trace:
        lines += ["", "Trace:", *(f"  {t}" for t in a.retrieval.trace)]
    return "\n".join(lines).rstrip() + "\n"
