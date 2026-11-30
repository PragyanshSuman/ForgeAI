"""Hybrid retrieval: FAISS dense cosine search + BM25 lexical scoring, fused linearly."""
from __future__ import annotations

import hashlib
import math
import threading
from collections import Counter, OrderedDict
from dataclasses import dataclass

import faiss
import numpy as np

from app.retrieval.chunking import chunk_corpus
from app.retrieval.embeddings import Embedder, make_embedder
from app.schemas.agent import ChunkingConfig, EmbeddingConfig
from app.schemas.documents import Chunk, ParsedDocument
from app.utils.text import content_tokens


@dataclass
class Hit:
    chunk: Chunk
    score: float
    dense: float
    lexical: float


class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.4, b: float = 0.75):
        self.k1, self.b = k1, b
        self.docs = [Counter(d) for d in docs]
        self.lens = [len(d) for d in docs]
        self.avg = (sum(self.lens) / len(self.lens)) if self.lens else 0.0
        df: Counter = Counter()
        for d in self.docs:
            df.update(d.keys())
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def scores(self, q: list[str]) -> np.ndarray:
        out = np.zeros(len(self.docs), dtype="float32")
        for i, d in enumerate(self.docs):
            s = 0.0
            for t in q:
                if t not in d:
                    continue
                tf = d[t]
                s += self.idf[t] * tf * (self.k1 + 1) / (tf + self.k1 * (1 - self.b + self.b * self.lens[i] / (self.avg or 1)))
            out[i] = s
        return out


class HybridIndex:
    def __init__(self, chunks: list[Chunk], embedder: Embedder):
        if not chunks:
            raise ValueError("cannot build an index with no chunks")
        self.chunks = chunks
        self.embedder = embedder.fit([c.text for c in chunks])
        vecs = self.embedder.encode([c.text for c in chunks])
        self.index = faiss.IndexFlatIP(vecs.shape[1])
        self.index.add(vecs)
        self.bm25 = BM25([content_tokens(c.text) for c in chunks])
        self.by_id = {c.chunk_id: c for c in chunks}

    def search(self, query: str, top_k: int = 5, alpha: float = 0.65, min_score: float = 0.0,
               pool: int | None = None) -> list[Hit]:
        n = len(self.chunks)
        qv = self.embedder.encode([query])
        dense = np.zeros(n, dtype="float32")
        D, I = self.index.search(qv, n)
        for d, i in zip(D[0], I[0]):
            if i >= 0:
                dense[i] = max(0.0, float(d))
        lex = self.bm25.scores(content_tokens(query))
        if lex.max() > 0:
            lex = lex / lex.max()
        fused = alpha * dense + (1 - alpha) * lex
        order = np.argsort(-fused)[: (pool or top_k)]
        hits = [Hit(self.chunks[i], float(fused[i]), float(dense[i]), float(lex[i])) for i in order]
        return [h for h in hits if h.score >= min_score] if pool is None else hits

    def rank_of_source(self, query: str, sources: list[str], alpha: float, depth: int = 30) -> int | None:
        """1-based rank of the first chunk from any of `sources` (diagnostics for retrieval misses)."""
        for r, h in enumerate(self.search(query, top_k=depth, alpha=alpha, pool=depth), start=1):
            if h.chunk.source in sources:
                return r
        return None


_cache: "OrderedDict[str, HybridIndex]" = OrderedDict()
_cache_lock = threading.Lock()


def _key(docs: list[ParsedDocument], chunking: ChunkingConfig, emb: EmbeddingConfig) -> str:
    h = hashlib.sha1()
    for d in docs:
        h.update(d.filename.encode())
        h.update(hashlib.sha1(d.text.encode()).digest())
    h.update(chunking.model_dump_json().encode())
    h.update(emb.model_dump_json().encode())
    return h.hexdigest()


def get_index(docs: list[ParsedDocument], chunking: ChunkingConfig, emb: EmbeddingConfig) -> HybridIndex:
    """Build (or reuse) an index. Cached in-process because indexes are cheap to rebuild from documents."""
    k = _key(docs, chunking, emb)
    with _cache_lock:
        if k in _cache:
            _cache.move_to_end(k)
            return _cache[k]
    idx = HybridIndex(chunk_corpus(docs, chunking), make_embedder(emb.provider, emb.model))
    with _cache_lock:
        _cache[k] = idx
        while len(_cache) > 12:
            _cache.popitem(last=False)
    return idx
