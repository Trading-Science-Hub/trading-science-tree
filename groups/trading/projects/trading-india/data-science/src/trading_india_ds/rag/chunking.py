"""Structure-aware chunks with a contextual header.

A document is cut where its author cut it, so a chunk holds one idea:

1. **Blocks.** Markdown headings set a breadcrumb (`Decision › Costs`). Paragraphs,
   lists, tables and fenced code are blocks. A fence stays whole, blank lines included.
   In a YAML file (`gate.yaml`) each top-level key is a section, with the comments just
   above it, and its lines stay lines: a YAML block is cut between lines, like code, and
   never overlaps.
2. **Packing.** Within one section, blocks are packed greedily up to `max_chars` (800:
   trading-rag-mentor's measured best for concepts of three to six sentences). A block
   too long for one chunk is cut at sentence ends. A table is cut between rows, and each
   piece repeats the header row, so every piece can still be read on its own.
3. **Overlap.** A new chunk in the same section starts with the previous chunk's last
   sentences, up to `overlap` (100) characters, so a question about the seam still finds
   both halves. A sentence longer than that is not split to make an overlap.
4. **Small pieces merge.** A chunk under `min_chars` joins the one before it, where the
   two fit: in its own section as is, or across a heading with that heading kept in the
   text as a label ("Data you need: daily prices"). Rag-Equity-Research-Agent drops small
   pieces instead; here nothing the author wrote is lost.
5. **Context.** Each chunk carries its document's title and its breadcrumb. Agentic-RAG-
   System asks an LLM to write that context. Here it is the title and breadcrumb, so it is
   deterministic and costs nothing. Retrieval scores `context + text`; answers quote `text`.

Every chunk records its file and its first line, so a citation reads `path:line`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from trading_india_ds.rag.corpus import Document

MAX_CHARS = 800
OVERLAP = 100
MIN_CHARS = 120

HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
FENCE = re.compile(r"^\s*(```|~~~)")
YAML_KEY = re.compile(r"^([A-Za-z_][\w-]*)\s*:")
SENTENCE_END = re.compile(r"(?<=[.!?])[\"')\]]*\s+(?=[A-Z0-9(\"'`*_\[])")
# Markup that carries no meaning for a question: badges and images, link targets, HTML tags
# and rules. Link text stays.
_NOISE = ((re.compile(r"!\[[^\]]*\]\([^)]*\)"), ""),
          (re.compile(r"\[([^\]]*)\]\((?:[^()]|\([^)]*\))*\)"), r"\1"),
          (re.compile(r"</?[A-Za-z][^>]*>"), ""),
          (re.compile(r"(?m)^\s*(?:-{3,}|\*{3,}|_{3,})\s*$"), ""))


def clean(text: str) -> str:
    for rx, sub in _NOISE:
        text = rx.sub(sub, text)
    return text


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    doc_id: str
    source: str
    path: str
    title: str
    heading: str
    line: int
    text: str
    as_of: str
    scope: str
    synthetic: bool

    @property
    def context(self) -> str:
        return f"{self.title} › {self.heading}" if self.heading and self.heading != self.title \
            else self.title

    @property
    def indexed(self) -> str:
        """What retrieval scores: the contextual header, then the text."""
        return f"{self.context}\n{self.text}"

    @property
    def citation(self) -> str:
        return f"{self.path}:{self.line}"


@dataclass
class _Block:
    heading: str
    line: int
    text: str
    kind: str        # prose | table | code


def _blocks(doc: Document) -> list[_Block]:
    out: list[_Block] = []
    stack: list[tuple[int, str]] = []
    buf: list[str] = []
    start, kind, fence = 0, "prose", ""

    def crumb() -> str:
        return " › ".join(t for _, t in stack if t != doc.title)

    def flush() -> None:
        nonlocal buf
        text = "\n".join(buf).strip("\n")
        if kind != "code":
            text = clean(text).strip("\n")
        if text.strip():
            out.append(_Block(crumb(), start, text, kind))
        buf = []

    if _is_yaml(doc):
        return _yaml_blocks(doc)
    markdown = doc.path.endswith(".md")
    for n, line in enumerate(doc.text.splitlines(), start=doc.first_line):
        if fence:
            buf.append(line)
            if FENCE.match(line) and line.strip().startswith(fence):
                fence = ""
                flush()
            continue
        if markdown and FENCE.match(line):
            flush()
            fence, start, kind = FENCE.match(line).group(1), n, "code"
            buf.append(line)
            continue
        h = HEADING.match(line) if markdown else None
        if h:
            flush()
            level = len(h.group(1))
            stack = [(lv, t) for lv, t in stack if lv < level] + [(level, h.group(2).strip())]
            continue
        if not line.strip():
            flush()
            continue
        is_row = line.lstrip().startswith("|")
        if buf and (kind == "table") != is_row:
            flush()
        if not buf:
            start, kind = n, "table" if is_row else "prose"
        buf.append(line)
    flush()
    return out


def _is_yaml(doc: Document) -> bool:
    return doc.path.endswith((".yaml", ".yml"))


def _yaml_blocks(doc: Document) -> list[_Block]:
    """Top-level keys as sections, each with the comment run just above it; blocks split at
    blank lines; every line kept as written."""
    lines = list(enumerate(doc.text.splitlines(), start=doc.first_line))
    starts: list[tuple[int, str]] = []                  # (index where a section starts, key)
    for i, (_, line) in enumerate(lines):
        key = YAML_KEY.match(line)
        if key:
            j = i
            while j > 0 and lines[j - 1][1].startswith("#"):
                j -= 1
            starts.append((j, key.group(1)))
    bounds = [(0, "")] + starts if not starts or starts[0][0] > 0 else starts
    out: list[_Block] = []
    for (a, heading), (b, _) in zip(bounds, [*bounds[1:], (len(lines), "")], strict=True):
        buf: list[tuple[int, str]] = []
        for n, line in [*lines[a:b], (0, "")]:
            if line.strip():
                buf.append((n, line))
            elif buf:
                out.append(_Block(heading, buf[0][0], "\n".join(t for _, t in buf), "code"))
                buf = []
    return out


def _sentences(text: str) -> list[str]:
    parts = [p for p in SENTENCE_END.split(text) if p.strip()]
    return parts or [text]


def _hard_split(text: str, limit: int) -> list[str]:
    """Cut a run with no sentence end at whitespace, never mid-word where avoidable."""
    out, rest = [], text
    while len(rest) > limit:
        cut = rest.rfind(" ", 0, limit)
        cut = cut if cut > limit // 2 else limit
        out.append(rest[:cut].rstrip())
        rest = rest[cut:].lstrip()
    return [*out, rest] if rest else out


def _pieces(block: _Block, limit: int) -> list[tuple[int, str]]:
    """A block as (line, text) pieces no longer than `limit`, cut where its kind allows. A
    code piece cites its own first line, a table piece its first row after the repeated
    header, and a prose piece its paragraph's first line."""
    if len(block.text) <= limit:
        return [(block.line, block.text)]
    if block.kind == "table":
        rows = block.text.splitlines()
        head = rows[:2] if len(rows) > 1 and set(rows[1].replace("|", "").strip()) <= set("-: ") \
            else rows[:1]
        out: list[tuple[int, str]] = []
        cur, first = list(head), len(head)
        for i, row in enumerate(rows[len(head):], start=len(head)):
            if len(cur) > len(head) and len("\n".join([*cur, row])) > limit:
                out.append((block.line + first, "\n".join(cur)))
                cur, first = list(head), i
            cur.append(row)
        out.append((block.line + first, "\n".join(cur)))
        return out
    if block.kind == "code":
        out, cur, first = [], [], 0
        for i, row in enumerate(block.text.splitlines()):
            if cur and len("\n".join([*cur, row])) > limit:
                out.append((block.line + first, "\n".join(cur)))
                cur, first = [], i
            cur.append(row)
        return [*out, (block.line + first, "\n".join(cur))] if cur else out
    prose, cur = [], ""
    for sent in _sentences(block.text.replace("\n", " ")):
        for s in _hard_split(sent.strip(), limit):
            if cur and len(cur) + 1 + len(s) > limit:
                prose.append(cur)
                cur = ""
            cur = f"{cur} {s}".strip()
    return [(block.line, p) for p in ([*prose, cur] if cur else prose)]


def _tail(text: str, overlap: int) -> str:
    """The last whole sentences of `text` that fit in `overlap` characters."""
    if overlap <= 0 or "\n|" in text or text.lstrip().startswith(("|", "```", "~~~")):
        return ""
    tail = ""
    for sent in reversed(_sentences(text.replace("\n", " "))):
        cand = f"{sent.strip()} {tail}".strip()
        if len(cand) > overlap:
            break
        tail = cand
    return tail


def chunk(doc: Document, max_chars: int = MAX_CHARS, overlap: int = OVERLAP,
          min_chars: int = MIN_CHARS) -> list[Chunk]:
    yaml = _is_yaml(doc)
    if yaml:
        overlap = 0                  # an overlap is cut from sentences; YAML has lines
    sections: list[tuple[str, list[tuple[int, str]]]] = []   # heading -> (line, text) pieces
    for b in _blocks(doc):
        if not sections or sections[-1][0] != b.heading:
            sections.append((b.heading, []))
        # prose leaves room for the overlap a following chunk starts with
        room = max_chars - overlap if b.kind == "prose" else max_chars
        sections[-1][1].extend(_pieces(b, room))

    packed: list[tuple[str, int, str]] = []
    for heading, pieces in sections:
        first_of_section = len(packed)
        cur_line, cur = 0, ""
        for line, piece in pieces:
            if cur and len(cur) + 2 + len(piece) > max_chars:
                packed.append((heading, cur_line, cur))
                lead = _tail(cur, overlap)
                cur_line, cur = line, f"{lead}\n\n{piece}" if lead and \
                    len(lead) + 2 + len(piece) <= max_chars else piece
                continue
            if not cur:
                cur_line = line
            cur = f"{cur}\n\n{piece}" if cur else piece
        if cur:
            if len(cur) < min_chars and packed and \
                    len(packed[-1][2]) + 2 + len(cur) <= max_chars + min_chars:
                h, ln, prev = packed.pop()
                if len(packed) >= first_of_section:        # same section: join as is
                    cur_line, cur = ln, f"{prev}\n\n{cur}"
                else:                                      # across a heading: keep it as a label
                    label = heading.rsplit(" › ", 1)[-1] if heading and not yaml else ""
                    cur_line, cur = ln, f"{prev}\n\n{label}: {cur}" if label else f"{prev}\n\n{cur}"
                    heading = h
            packed.append((heading, cur_line, cur))

    # a document's opening piece has nothing before it: it joins the chunk after it instead
    if len(packed) > 1 and len(packed[0][2]) < min_chars and \
            len(packed[0][2]) + 2 + len(packed[1][2]) <= max_chars + min_chars:
        (heading0, line0, text0), (heading1, _, text1) = packed[0], packed[1]
        label = heading1.rsplit(" › ", 1)[-1] if heading1 and heading1 != heading0 and not yaml \
            else ""
        packed[:2] = [(heading1, line0, f"{text0}\n\n{label}: {text1}" if label else f"{text0}\n\n{text1}")]

    return [Chunk(f"{doc.doc_id}#{i}", doc.doc_id, doc.source, doc.path, doc.title,
                  heading or doc.title, line, text, doc.as_of, doc.scope, doc.synthetic)
            for i, (heading, line, text) in enumerate(packed)]


def chunk_all(docs: list[Document], **kw) -> list[Chunk]:
    return [c for d in docs for c in chunk(d, **kw)]
