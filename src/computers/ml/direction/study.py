"""The arithmetic of directional ablation (plan 9.5): difference of means, projection and controls.

No model here. The study finds a direction on contrast sets, removes it from activations, and compares against a
random direction and a shuffled split. A direction that does not beat both controls is not a finding.
"""
from __future__ import annotations

from collections.abc import Sequence

import numpy as np

__all__ = [
    "auc",
    "difference_of_means",
    "flip_rate",
    "orthogonalize_rows",
    "project",
    "random_direction",
    "remove_direction",
    "separability",
    "shuffled_direction",
]


def _unit(v: np.ndarray) -> np.ndarray:
    v = np.asarray(v, dtype=float)
    n = float(np.linalg.norm(v))
    if n == 0:
        raise ValueError("a zero vector has no direction")
    return v / n


def difference_of_means(positive: np.ndarray, negative: np.ndarray) -> np.ndarray:
    """The normalised direction from the mean of `negative` to the mean of `positive`."""
    p, n = np.asarray(positive, dtype=float), np.asarray(negative, dtype=float)
    if p.ndim != 2 or n.ndim != 2 or p.shape[1] != n.shape[1] or not len(p) or not len(n):
        raise ValueError("positive and negative must be non-empty (examples, dimensions) with the same dimensions")
    return _unit(p.mean(axis=0) - n.mean(axis=0))


def project(x: np.ndarray, direction: np.ndarray) -> np.ndarray:
    """The component of each row of `x` along `direction`."""
    d = _unit(direction)
    return np.asarray(x, dtype=float) @ d


def remove_direction(x: np.ndarray, direction: np.ndarray) -> np.ndarray:
    """`x` with its component along `direction` removed."""
    d = _unit(direction)
    x = np.asarray(x, dtype=float)
    return x - np.outer(x @ d, d)


def orthogonalize_rows(weight: np.ndarray, direction: np.ndarray) -> np.ndarray:
    """Remove a residual-stream direction from every row of a matrix that writes into it."""
    w = np.asarray(weight, dtype=float)
    d = _unit(direction)
    if w.shape[-1] != d.shape[0]:
        raise ValueError(f"weight's last dimension {w.shape[-1]} is not the direction's {d.shape[0]}")
    return w - np.outer(w @ d, d)


def auc(positive_scores: Sequence[float], negative_scores: Sequence[float]) -> float:
    """Probability a random positive scores above a random negative; ties count half."""
    p, n = np.asarray(list(positive_scores), dtype=float), np.asarray(list(negative_scores), dtype=float)
    if not len(p) or not len(n):
        raise ValueError("both classes need scores")
    wins = (p[:, None] > n[None, :]).sum() + 0.5 * (p[:, None] == n[None, :]).sum()
    return float(wins / (len(p) * len(n)))


def separability(positive: np.ndarray, negative: np.ndarray, direction: np.ndarray) -> float:
    return auc(project(positive, direction), project(negative, direction))


def random_direction(dimensions: int, rng: np.random.Generator) -> np.ndarray:
    return _unit(rng.normal(size=dimensions))


def shuffled_direction(x: np.ndarray, labels: Sequence[bool], rng: np.random.Generator) -> np.ndarray:
    """The difference of means after shuffling the contrast labels: the null control."""
    x = np.asarray(x, dtype=float)
    labels = np.asarray(list(labels), dtype=bool)
    if len(x) != len(labels) or not labels.any() or labels.all():
        raise ValueError("labels must be 0/1 with both classes, one per row")
    shuffled = rng.permutation(labels)
    return difference_of_means(x[shuffled], x[~shuffled])


def flip_rate(a: Sequence[str], b: Sequence[str]) -> float:
    """Share of paired packets whose verdict changes between two versions of the advocate text."""
    if len(a) != len(b) or not a:
        raise ValueError("the two verdict lists must be the same non-empty length")
    return float(np.mean([x != y for x, y in zip(a, b, strict=True)]))
