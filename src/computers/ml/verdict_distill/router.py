"""The confidence router (plan 9.4, S15): student when sure, teacher when not, calibrated on validation.

The student's confidence is a routing score until it is calibrated. This module measures the blend; it does not
call either model.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np

__all__ = ["calibrate_router", "calibration_error", "route"]


def route(confidence: float, threshold: float) -> str:
    return "student" if float(confidence) >= float(threshold) else "teacher"


def calibrate_router(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Pick the threshold on validation rows with `confidence`, `correct`, `teacher_correct`, `student_cost`, `teacher_cost`.

    Highest blended accuracy wins; a tie goes to the lower cost, then to the smaller escalation share.
    """
    if not rows:
        raise ValueError("no validation rows to calibrate the router")
    candidates = sorted({0.0, 1.0, *(round(float(r["confidence"]), 4) for r in rows)})
    best = None
    for t in candidates:
        student = [route(r["confidence"], t) == "student" for r in rows]
        correct = [bool(r["correct"]) if s else bool(r["teacher_correct"]) for r, s in zip(rows, student, strict=True)]
        cost = [float(r.get("student_cost", 0.0)) if s else float(r.get("teacher_cost", 0.001)) for r, s in zip(rows, student, strict=True)]
        escalated = 1 - float(np.mean(student))
        key = (round(float(np.mean(correct)), 6), -round(float(np.mean(cost)), 8), -round(escalated, 6))
        if best is None or key > best[0]:
            best = (key, t, float(np.mean(correct)), float(np.mean(cost)), escalated)
    assert best is not None
    _, threshold, accuracy, cost, escalated = best
    return {"threshold": threshold, "blended_accuracy": round(accuracy, 4), "blended_cost_usd": round(cost, 6),
            "escalated_share": round(escalated, 4), "student_share": round(1 - escalated, 4),
            "validation_rows": len(rows)}  # fmt: skip


def calibration_error(confidences: Sequence[float], correct: Sequence[bool], *, bins: int = 10) -> float:
    """Expected calibration error: mean gap between confidence and accuracy in equal-width bins."""
    if len(confidences) != len(correct) or not confidences:
        raise ValueError("confidences and correct must be the same non-empty length")
    c, y = np.asarray(confidences, dtype=float), np.asarray(correct, dtype=float)
    total = 0.0
    for i in range(bins):
        lo, hi = i / bins, (i + 1) / bins
        mask = (c >= lo) & (c < hi if i < bins - 1 else c <= hi)
        if mask.any():
            total += float(mask.mean()) * abs(float(c[mask].mean()) - float(y[mask].mean()))
    return round(total, 4)
