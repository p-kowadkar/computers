"""Scoring classifier A and its baseline (spec S12 R4). Numpy and scikit-learn only.

The detector's job is to catch defects, so a defect is the event: recall at 1% false-positive rate is the share of
defects flagged when at most 1% of real stars are flagged. Scores are P(real star); a defect score is 1 minus that.
Intervals come from resampling plates, because crops of one plate share its quality.
"""
from __future__ import annotations

import itertools
from collections import defaultdict
from collections.abc import Sequence
from typing import Any

import numpy as np

__all__ = ["calibration_error", "recall_at_fpr", "score_all", "summary"]


def recall_at_fpr(y_real: np.ndarray, p_real: np.ndarray, fpr: float = 0.01) -> float:
    """Share of defects (y=0) caught at the threshold that flags at most `fpr` of real stars (y=1)."""
    y, d = np.asarray(y_real, dtype=int), 1.0 - np.asarray(p_real, dtype=float)
    real, bad = d[y == 1], d[y == 0]
    if len(real) == 0 or len(bad) == 0:
        return float("nan")
    k = int(np.floor(fpr * len(real)))  # how many real stars may be flagged
    thr = np.sort(real)[::-1][k] if k < len(real) else -np.inf  # flag only scores strictly above the (k+1)th highest real
    return float(np.mean(bad > thr))


def pr_auc_defect(y_real: np.ndarray, p_real: np.ndarray) -> float:
    from sklearn.metrics import average_precision_score

    y = 1 - np.asarray(y_real, dtype=int)
    return float(average_precision_score(y, 1.0 - np.asarray(p_real))) if 0 < y.sum() < len(y) else float("nan")


def calibration_error(y_real: np.ndarray, p_real: np.ndarray, bins: int = 10) -> float:
    """Expected calibration error with equal-width bins."""
    y, p = np.asarray(y_real, dtype=float), np.asarray(p_real, dtype=float)
    edges = np.linspace(0, 1, bins + 1)
    err = 0.0
    for a, b in itertools.pairwise(edges):
        m = (p >= a) & ((p < b) if b < 1 else (p <= b))
        if m.any():
            err += m.mean() * abs(p[m].mean() - y[m].mean())
    return float(err)


def summary(y: np.ndarray, p: np.ndarray, plates: np.ndarray, *, n_boot: int = 1000, seed: int = 0) -> dict[str, Any]:
    """PR-AUC for defects and recall at 1% FPR, each with a 95% interval over plates, and the calibration error."""
    rng = np.random.default_rng(seed)
    groups: dict[str, list[int]] = defaultdict(list)
    for i, pl in enumerate(plates):
        groups[str(pl)].append(i)
    keys = sorted(groups)
    boots_auc, boots_rec = [], []
    for _ in range(n_boot):
        idx = np.concatenate([groups[keys[j]] for j in rng.integers(0, len(keys), len(keys))])
        boots_auc.append(pr_auc_defect(y[idx], p[idx]))
        boots_rec.append(recall_at_fpr(y[idx], p[idx]))

    def ci(v: list[float]) -> list[float]:
        v = [x for x in v if np.isfinite(x)]
        return [round(float(np.percentile(v, 2.5)), 3), round(float(np.percentile(v, 97.5)), 3)] if v else [float("nan")] * 2

    return {"n": len(y), "real": int((y == 1).sum()), "defect": int((y == 0).sum()),
            "pr_auc_defect": round(pr_auc_defect(y, p), 3), "pr_auc_ci": ci(boots_auc),
            "recall_at_1pct_fpr": round(recall_at_fpr(y, p), 3), "recall_ci": ci(boots_rec),
            "calibration_error": round(calibration_error(y, p), 3)}  # fmt: skip


def score_all(y: np.ndarray, scores: dict[str, np.ndarray], plates: np.ndarray, series: np.ndarray, decade: np.ndarray, *,
              n_boot: int = 1000, min_group: int = 30) -> dict[str, Any]:  # fmt: skip
    """Every method on the same crops, overall and per series and per decade (groups with at least `min_group` crops)."""
    out: dict[str, Any] = {"overall": {k: summary(y, s, plates, n_boot=n_boot) for k, s in scores.items()}, "by_series": {}, "by_decade": {}}
    for name, key in (("by_series", series), ("by_decade", decade)):
        for g in sorted(set(key.tolist())):
            m = key == g
            if m.sum() >= min_group and 0 < y[m].sum() < m.sum():
                out[name][str(g)] = {k: summary(y[m], s[m], plates[m], n_boot=200) for k, s in scores.items()}
    return out


def paired_recall_difference(y: np.ndarray, a: np.ndarray, b: np.ndarray, plates: Sequence[str], *, n_boot: int = 1000, seed: int = 0) -> dict[str, Any]:
    """Recall at 1% FPR of method a minus method b, on the same plates of each resample."""
    rng = np.random.default_rng(seed)
    groups: dict[str, list[int]] = defaultdict(list)
    for i, pl in enumerate(plates):
        groups[str(pl)].append(i)
    keys = sorted(groups)
    d = []
    for _ in range(n_boot):
        idx = np.concatenate([groups[keys[j]] for j in rng.integers(0, len(keys), len(keys))])
        d.append(recall_at_fpr(y[idx], a[idx]) - recall_at_fpr(y[idx], b[idx]))
    d = [x for x in d if np.isfinite(x)]
    lo, hi = (np.percentile(d, [2.5, 97.5]) if d else (np.nan, np.nan))
    diff = recall_at_fpr(y, a) - recall_at_fpr(y, b)
    return {"difference": round(diff, 3), "low": round(float(lo), 3), "high": round(float(hi), 3),
            "verdict": "better" if lo > 0 else ("worse" if hi < 0 else "not shown")}  # fmt: skip


__all__ += ["paired_recall_difference", "pr_auc_defect"]
