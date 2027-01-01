"""The index: BM25 for exact terms and dense vectors for meaning, over the same chunks.

- **Tokens.** Lower case, with a light stemmer (plurals, then -ed, -ing and a final e). A
  compound identifier (`xsmom_12_1`, `ADR-0016`, `0.5`) is kept whole and also split into its
  parts, so a question naming a strategy id or a threshold matches it exactly.
- **BM25** (Okapi, k1 = 1.5, b = 0.75, as in Rag-Equity-Research-Agent) is precomputed
  as one sparse weight matrix, so a query costs one column slice and one sum.
- **Dense vectors.** The default is latent semantic analysis: TF-IDF (sublinear, smoothed)
  reduced by a truncated SVD with a fixed seed. It is offline, deterministic, needs no
  model download, and links words that share contexts ("drawdown" and "loss"). With
  `embedder="ollama:<model>"` the vectors come from a local Ollama server instead
  (`OLLAMA_HOST`, default http://127.0.0.1:11434). Queries must then reach the same server.

An index is saved as plain arrays (NumPy `.npy`, SciPy `.npz`, JSON), never a pickle, under
the project's gitignored `data/rag/<name>/`. `manifest.json` records what built it: the
corpus fingerprint, the commit, the parameters and the embedder.
"""

from __future__ import annotations

import json
import os
import re
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from scipy import sparse
from trading_india import catalog

from trading_india_ds.rag.chunking import Chunk

VERSION = 1
INDEX_DIR = catalog.DATA_DIR / "rag"
TOKEN = re.compile(r"[a-z0-9]+(?:[_\-.][a-z0-9]+)*")
STOPWORDS = frozenset("""
a about above after again against all am an and any are as at be because been before being
below between both but by can could did do does doing down during each few for from further
had has have having he her here hers him his how i if in into is it its itself just me more
most my no nor not now of off on once only or other our ours out over own same she should so
some such than that the their theirs them then there these they this those through to too
under until up very was we were what when where which while who whom why will with would you
your yours one also may might must shall us via per e g ie eg etc
happen happens happened many much
""".split())
# The last line holds words a question asks with that say nothing of its topic ("how many",
# "what happens"): rare in the record, they would weigh most in the evidence measure.


def _plural(word: str) -> str:
    """Harman's S-stemmer: 'rules' and 'rule' meet; 'loss' and 'analysis' stay."""
    if word.endswith("ies") and not word.endswith(("eies", "aies")):
        return word[:-3] + "y"
    if word.endswith("es") and not word.endswith(("aes", "ees", "oes", "ses", "xes")):
        return word[:-1]
    if word.endswith("s") and not word.endswith(("us", "ss", "is")):
        return word[:-1]
    return word


def _stem(word: str) -> str:
    """Plurals, then -ed and -ing, then a final e, wherever four letters remain: 'charges',
    'charged' and 'charge' meet, as do 'trade', 'traded' and 'trading'. Applied to questions
    and chunks alike, so a stem need not be a word."""
    if len(word) <= 3 or not word.isalpha():
        return word
    w = _plural(word)
    for suffix in ("ing", "ed"):
        if w.endswith(suffix) and len(w) - len(suffix) >= 4:
            w = w[:-len(suffix)]
            if len(w) >= 5 and w[-1] == w[-2] and w[-1] not in "lsz":
                w = w[:-1]                                  # stopped -> stop
            break
    if w.endswith("e") and len(w) >= 5:
        w = w[:-1]
    return w


def tokenize(text: str) -> list[str]:
    out: list[str] = []
    for m in TOKEN.finditer(text.lower()):
        word = m.group()
        parts = re.split(r"[_\-.]", word)
        if len(parts) > 1:
            out.append(word)
        out.extend(_stem(p) for p in parts if p not in STOPWORDS and (len(p) > 1 or p.isdigit()))
    return out


def _counts(tokens: list[str], vocab: dict[str, int]) -> dict[int, int]:
    c: dict[int, int] = {}
    for t in tokens:
        i = vocab.get(t)
        if i is not None:
            c[i] = c.get(i, 0) + 1
    return c


def _normalize(m: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(m, axis=-1, keepdims=True)
    return (m / np.where(norms == 0, 1, norms)).astype(np.float32)


# ------------------------------------------------------------------ BM25 ----
@dataclass
class Bm25:
    weights: sparse.csc_matrix        # chunks x vocabulary
    k1: float = 1.5
    b: float = 0.75

    @classmethod
    def fit(cls, tf: sparse.csr_matrix, k1: float = 1.5, b: float = 0.75) -> Bm25:
        n = tf.shape[0]
        dl = np.asarray(tf.sum(axis=1)).ravel()
        avgdl = dl.mean() if n else 1.0
        df = np.asarray((tf > 0).sum(axis=0)).ravel()
        idf = np.log1p((n - df + 0.5) / (df + 0.5))
        coo = tf.tocoo()
        norm = k1 * (1 - b + b * dl[coo.row] / (avgdl or 1.0))
        w = idf[coo.col] * coo.data * (k1 + 1) / (coo.data + norm)
        return cls(sparse.csc_matrix((w, (coo.row, coo.col)), shape=tf.shape), k1, b)

    def scores(self, term_ids: list[int]) -> np.ndarray:
        if not term_ids:
            return np.zeros(self.weights.shape[0], dtype=np.float32)
        return np.asarray(self.weights[:, sorted(set(term_ids))].sum(axis=1)).ravel().astype(np.float32)


# --------------------------------------------------------------- vectors ----
@dataclass
class Lsa:
    """TF-IDF reduced by a seeded truncated SVD; `terms` maps vocabulary ids to its columns."""
    terms: np.ndarray                  # vocabulary id of each kept column
    idf: np.ndarray
    components: np.ndarray             # dims x kept columns
    name: str = "lsa"

    @staticmethod
    def _tfidf(tf: sparse.csr_matrix, idf: np.ndarray) -> sparse.csr_matrix:
        x = tf.astype(np.float64).tocsr(copy=True)
        x.data = 1.0 + np.log(x.data)
        x = x.multiply(idf).tocsr()
        norms = np.sqrt(np.asarray(x.multiply(x).sum(axis=1)).ravel())
        return sparse.diags(1.0 / np.where(norms == 0, 1, norms)) @ x

    @classmethod
    def fit(cls, tf: sparse.csr_matrix, dims: int = 192, seed: int = 0) -> tuple[Lsa, np.ndarray]:
        from sklearn.decomposition import TruncatedSVD  # noqa: PLC0415
        n = tf.shape[0]
        df = np.asarray((tf > 0).sum(axis=0)).ravel()
        keep = np.flatnonzero(df >= (2 if n >= 50 else 1))
        sub = tf[:, keep]
        idf = np.log((1 + n) / (1 + df[keep])) + 1.0
        x = cls._tfidf(sub, idf)
        k = max(1, min(dims, x.shape[0] - 1, x.shape[1] - 1))
        svd = TruncatedSVD(n_components=k, random_state=seed, n_iter=7)
        emb = svd.fit_transform(x)
        return cls(keep, idf, svd.components_.astype(np.float32)), _normalize(emb)

    def embed(self, counts: list[dict[int, int]]) -> np.ndarray:
        col = {int(t): j for j, t in enumerate(self.terms)}
        rows, cols, vals = [], [], []
        for r, c in enumerate(counts):
            for t, v in c.items():
                if t in col:
                    rows.append(r)
                    cols.append(col[t])
                    vals.append(v)
        tf = sparse.csr_matrix((vals, (rows, cols)), shape=(len(counts), len(self.terms)))
        return _normalize(np.asarray(self._tfidf(tf, self.idf) @ self.components.T))


@dataclass
class Ollama:
    """Vectors from a local Ollama server (`ollama pull <model>` first)."""
    model: str
    host: str = field(default_factory=lambda: os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434"))

    @property
    def name(self) -> str:
        return f"ollama:{self.model}"

    def _post(self, payload: dict) -> dict:
        req = urllib.request.Request(f"{self.host.rstrip('/')}/api/embed",
                                     data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:  # noqa: S310 - a local server
            return json.loads(r.read())

    def embed_texts(self, texts: list[str], batch: int = 64) -> np.ndarray:
        out = []
        for i in range(0, len(texts), batch):
            out.extend(self._post({"model": self.model, "input": texts[i:i + batch]})["embeddings"])
        return _normalize(np.asarray(out, dtype=np.float32))


# ----------------------------------------------------------------- index ----
@dataclass
class Index:
    chunks: list[Chunk]
    vocab: dict[str, int]
    tf: sparse.csr_matrix
    embeddings: np.ndarray
    embedder: Lsa | Ollama
    manifest: dict
    bm25: Bm25 = field(init=False)

    def __post_init__(self) -> None:
        k1, b = self.manifest.get("params", {}).get("bm25", [1.5, 0.75])
        self.bm25 = Bm25.fit(self.tf, k1, b)

    # ------------------------------------------------------------ build --
    @classmethod
    def build(cls, chunks: list[Chunk], embedder: str = "lsa", dims: int = 192,
              k1: float = 1.5, b: float = 0.75, extra: dict | None = None) -> Index:
        if not chunks:
            raise ValueError("no chunks to index: is the corpus empty?")
        tokens = [tokenize(c.indexed) for c in chunks]
        vocab: dict[str, int] = {}
        for toks in tokens:
            for t in toks:
                vocab.setdefault(t, len(vocab))
        rows, cols, vals = [], [], []
        for r, toks in enumerate(tokens):
            for t, v in _counts(toks, vocab).items():
                rows.append(r)
                cols.append(t)
                vals.append(v)
        tf = sparse.csr_matrix((np.asarray(vals, dtype=np.float32), (rows, cols)),
                               shape=(len(chunks), len(vocab)))
        if embedder == "lsa":
            emb_model, emb = Lsa.fit(tf, dims=dims)
        elif embedder.startswith("ollama:"):
            emb_model = Ollama(embedder.split(":", 1)[1])
            emb = emb_model.embed_texts([c.indexed for c in chunks])
        else:
            raise ValueError(f"unknown embedder {embedder!r}: lsa or ollama:<model>")
        by_source: dict[str, int] = {}
        for c in chunks:
            by_source[c.source] = by_source.get(c.source, 0) + 1
        manifest = {"version": VERSION, "built_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "embedder": emb_model.name, "chunks": len(chunks), "vocabulary": len(vocab),
                    "dims": int(emb.shape[1]), "by_source": dict(sorted(by_source.items())),
                    "params": {"bm25": [k1, b], "lsa_dims": dims}, **(extra or {})}
        return cls(chunks, vocab, tf, emb, emb_model, manifest)

    # ------------------------------------------------------------ query --
    def term_ids(self, text: str) -> list[int]:
        return [self.vocab[t] for t in tokenize(text) if t in self.vocab]

    def bm25_scores(self, text: str) -> np.ndarray:
        return self.bm25.scores(self.term_ids(text))

    def embed_query(self, text: str) -> np.ndarray:
        if isinstance(self.embedder, Lsa):
            return self.embedder.embed([_counts(tokenize(text), self.vocab)])[0]
        return self.embedder.embed_texts([text])[0]

    def dense_scores(self, text: str) -> np.ndarray:
        return (self.embeddings @ self.embed_query(text)).astype(np.float32)

    # ------------------------------------------------------- persistence --
    def save(self, directory: Path) -> Path:
        directory.mkdir(parents=True, exist_ok=True)
        with (directory / "chunks.jsonl").open("w", encoding="utf-8") as f:
            for c in self.chunks:
                f.write(json.dumps(asdict(c), ensure_ascii=False) + "\n")
        (directory / "vocabulary.json").write_text(json.dumps(self.vocab), encoding="utf-8")
        sparse.save_npz(directory / "tf.npz", self.tf)
        np.save(directory / "embeddings.npy", self.embeddings, allow_pickle=False)
        if isinstance(self.embedder, Lsa):
            np.save(directory / "lsa_terms.npy", self.embedder.terms, allow_pickle=False)
            np.save(directory / "lsa_idf.npy", self.embedder.idf, allow_pickle=False)
            np.save(directory / "lsa_components.npy", self.embedder.components, allow_pickle=False)
        (directory / "manifest.json").write_text(json.dumps(self.manifest, indent=2) + "\n",
                                                 encoding="utf-8")
        return directory

    @classmethod
    def load(cls, directory: Path) -> Index:
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        if manifest.get("version") != VERSION:
            raise ValueError(f"{directory}: index version {manifest.get('version')}, "
                             f"expected {VERSION}; rebuild it")
        with (directory / "chunks.jsonl").open(encoding="utf-8") as f:
            chunks = [Chunk(**json.loads(line)) for line in f if line.strip()]
        vocab = json.loads((directory / "vocabulary.json").read_text(encoding="utf-8"))
        tf = sparse.load_npz(directory / "tf.npz").tocsr()
        emb = np.load(directory / "embeddings.npy", allow_pickle=False)
        name = manifest["embedder"]
        if name == "lsa":
            embedder: Lsa | Ollama = Lsa(np.load(directory / "lsa_terms.npy", allow_pickle=False),
                                         np.load(directory / "lsa_idf.npy", allow_pickle=False),
                                         np.load(directory / "lsa_components.npy", allow_pickle=False))
        else:
            embedder = Ollama(name.split(":", 1)[1])
        return cls(chunks, vocab, tf, emb, embedder, manifest)


def index_dir(include: tuple[str, ...] = ()) -> Path:
    """`data/rag/record`, or `data/rag/record+mentor` with the optional transcripts."""
    return INDEX_DIR / "+".join(("record", *sorted(include)))
