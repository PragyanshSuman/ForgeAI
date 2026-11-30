"""Embedding backends. `sentence_transformers` (default) or `tfidf` (no torch, tiny memory)."""
from __future__ import annotations

import logging
import threading
from functools import lru_cache

import numpy as np

log = logging.getLogger("forgeai.embeddings")
_lock = threading.Lock()


class Embedder:
    name = "base"

    def fit(self, corpus: list[str]) -> "Embedder":
        return self

    def encode(self, texts: list[str]) -> np.ndarray:  # pragma: no cover - interface
        raise NotImplementedError


class SentenceTransformerEmbedder(Embedder):
    name = "sentence_transformers"

    def __init__(self, model_name: str):
        self.model = _load_st(model_name)

    def encode(self, texts: list[str]) -> np.ndarray:
        with _lock:
            v = self.model.encode(texts, batch_size=32, normalize_embeddings=True, show_progress_bar=False)
        return np.asarray(v, dtype="float32")


@lru_cache(maxsize=2)
def _load_st(model_name: str):
    from sentence_transformers import SentenceTransformer

    log.info("Loading embedding model %s", model_name)
    return SentenceTransformer(model_name, device="cpu")


class TfidfEmbedder(Embedder):
    """Corpus-fitted TF-IDF + truncated SVD (LSA) vectors; dependency-light fallback."""

    name = "tfidf"

    def __init__(self):
        self._vec = None
        self._svd = None

    def fit(self, corpus: list[str]) -> "TfidfEmbedder":
        from sklearn.decomposition import TruncatedSVD
        from sklearn.feature_extraction.text import TfidfVectorizer

        self._vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=1, stop_words="english")
        X = self._vec.fit_transform(corpus)
        n_comp = min(256, X.shape[0] - 1, X.shape[1] - 1)
        self._svd = TruncatedSVD(n_components=n_comp, random_state=0).fit(X) if n_comp >= 2 else None
        return self

    def encode(self, texts: list[str]) -> np.ndarray:
        if self._vec is None:
            raise RuntimeError("TfidfEmbedder.fit must be called first")
        X = self._vec.transform(texts)
        V = self._svd.transform(X) if self._svd is not None else X.toarray()
        V = np.asarray(V, dtype="float32")
        norms = np.linalg.norm(V, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return V / norms


def make_embedder(provider: str, model: str) -> Embedder:
    if provider == "sentence_transformers":
        try:
            return SentenceTransformerEmbedder(model)
        except Exception as e:  # missing torch / offline: degrade loudly, not silently
            log.error("sentence-transformers unavailable (%s); falling back to TF-IDF embeddings", e)
            return TfidfEmbedder()
    return TfidfEmbedder()
