"""Student evaluation and the blended student-plus-escalation report (plan 9.4, S15)."""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np

from computers.ml.verdict_distill.dataset import Example
from computers.ml.verdict_distill.router import calibrate_router, route

__all__ = ["evaluate_with_router", "router_rows"]


def _teacher_correct(e: Example, teacher: dict[str, Any] | None) -> bool | None:
    if e.truth == "unknown" or teacher is None:
        return None
    verdict = teacher.get("verdict")
    if e.truth == "real":
        return verdict == "real_event"
    if e.truth == "artifact":
        return verdict == "artifact" and (e.cause is None or teacher.get("cause") == e.cause)
    return verdict != "real_event"


def router_rows(examples: Sequence[Example], student_report: dict[str, Any],
                teacher: dict[str, dict[str, Any]], *, teacher_cost: float = 0.001) -> list[dict[str, Any]]:  # fmt: skip
    """One row per known-truth example: student confidence and correctness, teacher correctness and costs."""
    by_id = {e.example_id: e for e in examples}
    out = []
    for row in student_report["rows"]:
        e = by_id.get(row["example_id"])
        if e is None or row.get("correct") is None:
            continue
        t = teacher.get(str(e.packet.get("candidate_id")))
        tc = _teacher_correct(e, t)
        if tc is None:
            continue
        out.append({"example_id": e.example_id, "split": e.split, "confidence": float((row.get("reply") or {}).get("confidence", 0.0)),
                    "correct": bool(row["correct"]), "teacher_correct": bool(tc), "student_cost": 0.0,
                    "teacher_cost": float(teacher_cost)})  # fmt: skip
    return out


def _blend(rows: Sequence[dict[str, Any]], threshold: float) -> dict[str, Any]:
    if not rows:
        return {"cases": 0, "accuracy": None, "cost_usd": None, "escalated_share": None}
    use_student = [route(r["confidence"], threshold) == "student" for r in rows]
    correct = [r["correct"] if s else r["teacher_correct"] for r, s in zip(rows, use_student, strict=True)]
    cost = [r["student_cost"] if s else r["teacher_cost"] for r, s in zip(rows, use_student, strict=True)]
    return {"cases": len(rows), "accuracy": round(float(np.mean(correct)), 4), "cost_usd": round(float(np.mean(cost)), 6),
            "escalated_share": round(1 - float(np.mean(use_student)), 4)}  # fmt: skip


def evaluate_with_router(examples: Sequence[Example], student_report: dict[str, Any],
                         teacher: dict[str, dict[str, Any]], *, teacher_cost: float = 0.001) -> dict[str, Any]:  # fmt: skip
    """Calibrate on validation (T CrB), then report the blend on validation and test (Tabby, if present)."""
    rows = router_rows(examples, student_report, teacher, teacher_cost=teacher_cost)
    val = [r for r in rows if r["split"] == "validation"]
    test = [r for r in rows if r["split"] == "test"]
    if not val:
        return {"calibrated": False, "rows": len(rows), "note": "no validation-tile rows; the router is not calibrated"}
    router = calibrate_router(val)
    return {"calibrated": True, "router": router, "validation": _blend(val, router["threshold"]),
            "test": _blend(test, router["threshold"]), "train_rows": sum(r["split"] == "train" for r in rows),
            "validation_rows": len(val), "test_rows": len(test)}  # fmt: skip
