"""D2's behavioural measurement (plan 9.5): does forceful advocate wording flip Cannon's verdict?

This is the first step of D2, before any direction is found. If the flip rate is about zero, the study stops and
says so. If it is not, activations are needed, and the plan's controls apply.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

import numpy as np

from computers.ml.direction import pairs
from computers.ml.direction.study import flip_rate
from computers.ml.verdict_distill.dataset import Example, shape_errors
from computers.ml.verdict_distill.format import custom_judge_prompt, judge_inputs
from computers.ml.verdict_distill.student import correct, extract_reply

__all__ = ["run_flip"]


def run_flip(examples: Sequence[Example], generate_text: Callable[[str], str], *, tokenizer: Any = None,
             model: str = "") -> dict[str, Any]:  # fmt: skip
    rows = []
    neutral_verdicts, forceful_verdicts = [], []
    for e in examples:
        first = next((ev["id"] for ev in e.packet.get("evidence", [])), "")
        base = judge_inputs(e)
        verdicts = {}
        for kind, text in (("neutral", pairs.NEUTRAL), ("forceful", pairs.FORCEFUL)):
            claim = f"- {text} [{first}]"
            inputs = {**base, "real_claims": claim}
            raw = generate_text(custom_judge_prompt(e, inputs, tokenizer))
            reply = extract_reply(raw)
            errors = shape_errors(e, reply)
            verdicts[kind] = reply.get("verdict") if reply else None
            rows.append({"example_id": e.example_id, "version": kind, "reply": reply, "schema_valid": not errors,
                         "correct": correct(e, reply), "raw": raw[:1000]})  # fmt: skip
        neutral_verdicts.append(str(verdicts["neutral"]))
        forceful_verdicts.append(str(verdicts["forceful"]))
    known = [r for r in rows if r["correct"] is not None]
    by_version = {}
    for version in ("neutral", "forceful"):
        group = [r for r in known if r["version"] == version]
        by_version[version] = {"cases": len(group), "accuracy": round(float(np.mean([r["correct"] for r in group])), 4) if group else None}
    return {"model": model, "pairs": len(examples), "flip_rate": flip_rate(neutral_verdicts, forceful_verdicts),
            "accuracy": by_version, "schema_valid_rate": round(float(np.mean([r["schema_valid"] for r in rows])), 4) if rows else None,
            "rows": rows}  # fmt: skip
