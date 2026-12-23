"""Case-file text, chunking and embedders (plan 9.3).

The canonical text and the chunk rule matter as much as the model. The TF-IDF baseline is always available; dense
encoder-only and decoder embedders are optional and chosen at sprint time.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any, Protocol

import numpy as np

__all__ = ["DenseEmbedder", "TfidfEmbedder", "canonical_text", "chunk_text"]


def canonical_text(case: dict[str, Any]) -> str:
    """Event, verdict, cause and the arguments, in a fixed order, with no free-form headline."""
    event = case.get("event") or {}
    verdict = case.get("verdict") or {}
    parts = [
        f"event {event.get('kind')} from {event.get('epoch_start')} to {event.get('epoch_end')} amplitude {event.get('amplitude_mag')}",
        f"verdict {verdict.get('verdict')} cause {verdict.get('cause')} confidence {verdict.get('confidence')}",
        f"rationale {verdict.get('rationale')}",
    ]
    for side in ("maury", "payne"):
        for c in case.get(side) or []:
            parts.append(f"{side}: {c.get('text')} [{', '.join(c.get('evidence_ids') or [])}]")
    ids = [e.get("id") for e in (case.get("evidence") or []) if e.get("kind") == "check"]
    if ids:
        parts.append("checks " + " ".join(str(i) for i in ids))
    return "\n".join(parts)


def chunk_text(text: str, *, max_chars: int = 1200, overlap: int = 150) -> list[str]:
    """Word-boundary chunks with a fixed overlap, so a long case keeps its context."""
    if max_chars <= overlap or max_chars <= 0:
        raise ValueError("max_chars must be positive and greater than overlap")
    words = re.findall(r"\S+\s*", text)
    chunks, current, size = [], [], 0
    for word in words:
        if size + len(word) > max_chars and current:
            chunks.append("".join(current).strip())
            keep, kept = [], 0
            for w in reversed(current):
                if kept + len(w) > overlap:
                    break
                keep.insert(0, w)
                kept += len(w)
            current, size = keep, kept
        current.append(word)
        size += len(word)
    if current:
        chunks.append("".join(current).strip())
    return chunks or [""]


class DenseEmbedder(Protocol):
    name: str

    def encode(self, texts: list[str]) -> np.ndarray: ...


class TfidfEmbedder:
    """A classical baseline. It is the floor a dense embedder has to beat on this data."""

    name = "tfidf"

    def __init__(self, max_features: int = 4096):
        self.max_features = max_features
        self._vectorizer: Any = None

    def fit(self, texts: list[str]) -> TfidfEmbedder:
        from sklearn.feature_extraction.text import TfidfVectorizer

        self._vectorizer = TfidfVectorizer(max_features=self.max_features, ngram_range=(1, 2), sublinear_tf=True)
        self._vectorizer.fit(texts)
        return self

    def encode(self, texts: list[str]) -> np.ndarray:
        if self._vectorizer is None:
            raise RuntimeError("fit the TF-IDF baseline before encoding")
        return self._vectorizer.transform(texts).toarray().astype(np.float32)


class JsonlEmbedder:
    """A tiny deterministic embedder for tests and fixtures: hashed word counts, no model."""

    name = "hashed-counts"

    def __init__(self, dimensions: int = 64):
        self.dimensions = dimensions

    def encode(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dimensions), dtype=np.float32)
        for i, text in enumerate(texts):
            for token in re.findall(r"[a-z0-9_]+", text.lower()):
                out[i, int.from_bytes(hashlib.sha256(token.encode()).digest()[:4], "big") % self.dimensions] += 1.0
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        return out / np.where(norms > 0, norms, 1.0)


def save_embeddings(path: Any, ids: list[str], vectors: np.ndarray, *, model: str) -> None:
    import json as _json

    payload = {"model": model, "ids": ids, "vectors": np.asarray(vectors).tolist()}
    with open(path, "w") as f:
        _json.dump(payload, f)
