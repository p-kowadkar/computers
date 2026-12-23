"""Precedent retrieval metrics and block 8 (plan 9.3, S17).

Relevance is the same human-confirmed cause code. Retrieval quality and downstream usefulness are different
measurements: `block8` only assembles the evidence, and the packet ablation decides whether it stays.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np

__all__ = ["block8", "cosine", "ndcg_at_k", "recall_at_k", "retrieval_report"]


def cosine(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    an = a / np.where(np.linalg.norm(a, axis=1, keepdims=True) > 0, np.linalg.norm(a, axis=1, keepdims=True), 1.0)
    bn = b / np.where(np.linalg.norm(b, axis=1, keepdims=True) > 0, np.linalg.norm(b, axis=1, keepdims=True), 1.0)
    return an @ bn.T


def recall_at_k(relevant: np.ndarray, k: int = 3) -> float:
    """Mean over queries with at least one relevant item: was a relevant item in the top k?"""
    rel = np.asarray(relevant, dtype=bool)
    if rel.ndim != 2:
        raise ValueError("relevant is a queries by corpus boolean matrix")
    hits = []
    for row in rel:
        if row.any():
            hits.append(bool(row[:k].any()))
    return round(float(np.mean(hits)), 4) if hits else 0.0


def ndcg_at_k(relevant: np.ndarray, k: int = 3) -> float:
    rel = np.asarray(relevant, dtype=bool)
    scores = []
    for row in rel:
        gains = row[:k].astype(float)
        if not row.any():
            continue
        dcg = float((gains / np.log2(np.arange(2, len(gains) + 2))).sum())
        ideal = np.sort(row.astype(float))[::-1][:k]
        idcg = float((ideal / np.log2(np.arange(2, len(ideal) + 2))).sum())
        scores.append(dcg / idcg if idcg else 0.0)
    return round(float(np.mean(scores)), 4) if scores else 0.0


def retrieval_report(ids: Sequence[str], causes: Sequence[str], vectors: np.ndarray, *, k: int = 3) -> dict[str, Any]:
    """Recall@k and nDCG@k, with the query itself excluded from its own ranking."""
    if len(ids) != len(causes) or len(ids) != len(vectors):
        raise ValueError("ids, causes and vectors must align")
    sim = cosine(vectors, vectors)
    np.fill_diagonal(sim, -np.inf)
    order = np.argsort(-sim, axis=1)
    rel = np.zeros((len(ids), len(ids)), dtype=bool)
    for i in range(len(ids)):
        for j in order[i]:
            if i != j and causes[j] == causes[i]:
                rel[i, j] = True
    ranked = np.take_along_axis(rel, order, axis=1)
    return {"cases": len(ids), "k": k, "recall_at_k": recall_at_k(ranked, k), "ndcg_at_k": ndcg_at_k(ranked, k),
            "queries_with_a_match": int(sum(rel.any(axis=1)))}  # fmt: skip


def block8(query_text: str, corpus_texts: Sequence[str], corpus_cases: Sequence[dict[str, Any]], embedder: Any,
           *, k: int = 3, exclude_id: str | None = None) -> list[dict[str, Any]]:  # fmt: skip
    """The top-k precedents for packet block 8, each with its similarity and source case id."""
    if len(corpus_texts) != len(corpus_cases):
        raise ValueError("corpus texts and cases must align")
    q = embedder.encode([query_text])
    c = embedder.encode(list(corpus_texts))
    scores = cosine(q, c)[0]
    order = [int(j) for j in np.argsort(-scores) if corpus_cases[j].get("candidate_id") != exclude_id][:k]
    return [{"case_id": corpus_cases[j].get("candidate_id"), "similarity": round(float(scores[j]), 4),
             "verdict": (corpus_cases[j].get("verdict") or {}).get("verdict"),
             "cause": (corpus_cases[j].get("verdict") or {}).get("cause")} for j in order]  # fmt: skip
