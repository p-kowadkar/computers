"""Cannon's prompt and the student's chat format (plan 9.4, S13).

The system and task strings are copies of `crew.agents.judge_spec("v1")` because `ml/` may not import the crew.
A test compares them to the crew spec, so a prompt change cannot silently make the student's format stale.
"""
from __future__ import annotations

import json
from typing import Any

import numpy as np

from computers.ml.verdict_distill.dataset import Example

__all__ = [
    "CANNON_SYSTEM",
    "JUDGE_TASK",
    "NO_ARGUMENTS",
    "STUDENT_JSON_INSTRUCTION",
    "chat_messages",
    "custom_judge_prompt",
    "disable_thinking",
    "judge_inputs",
    "length_summary",
    "render_inference_prompt",
    "render_training_example",
    "token_lengths",
]

CANNON_SYSTEM = (
    "You are Cannon, the Judge. You read the evidence table of a candidate event and give a verdict on what the plates show. "
    "When there are no Skeptic or Advocate claims, the evidence table is the whole case, and their absence is not evidence "
    "either way. Use real_event when the change is seen on several plates, its points agree with each other, no flagged "
    "check in the known-issue checklist accounts for most of the event's points, and the comparison stars on the event's "
    "plates, where there are any, do not shift with it. Use artifact when a named plate or processing cause explains the "
    "change: a flagged check that accounts for most of the event's points, comparison stars that shift with it, or a seam "
    "between plate series at the event's dates. Use inconclusive when the change rests on a single plate, or when the "
    "evidence for the two readings is about equally strong. "
    "You work on the Harvard plate patrol (DASCH plates, 1880 to 1990). The event in front of you is a candidate and "
    "never a discovery. Use only the packet: modern photometry and images are not available in this packet, so do not "
    "assume Gaia, ZTF or a cutout says anything. Every claim must cite one or more evidence ids such as E-004 that "
    "appear in the packet. If the evidence is not enough, say what is missing and do not invent evidence."
)
JUDGE_TASK = (
    "Give a verdict on this candidate event from the evidence table and the validated claims of both sides. The verdict "
    "is real_event, artifact or inconclusive. The cause is one of: dust, scratch, annotation, blend, emulsion_colour, "
    "astrometry_mismatch, missing_point, calibration_seam, real_outburst, real_dip, real_longterm, unknown. real_event "
    "takes a real_* cause, artifact takes a cause that is not real_* and not unknown, and inconclusive takes unknown. "
    "Give a confidence from 0 to 1, the evidence ids you rely on, and a rationale of at most 80 words."
)
NO_ARGUMENTS = "(no arguments were made in this arm)"
STUDENT_JSON_INSTRUCTION = (
    "\n\nReturn only one JSON object, with no markdown and no text before or after it. The keys are verdict, cause, "
    "confidence, evidence_ids and rationale. Example shape: "
    '{"verdict":"real_event","cause":"real_dip","confidence":0.7,"evidence_ids":["E-004"],"rationale":"Two plates agree."}'
)


def judge_inputs(example: Example) -> dict[str, str]:
    table = example.evidence_table or "\n".join(
        f"[{e.get('id')}] {e.get('kind')} {json.dumps(e.get('payload', {}), sort_keys=True)}" for e in example.packet.get("evidence", []))
    return {
        "evidence_table": table,
        "event": json.dumps(example.packet.get("event", {}), sort_keys=True),
        "artifact_claims": NO_ARGUMENTS,
        "real_claims": NO_ARGUMENTS,
        "rebuttals": "(no rebuttals in this arm)",
        "note": "(no shape note)",
    }


def _user(inputs: dict[str, str]) -> str:
    return JUDGE_TASK + STUDENT_JSON_INSTRUCTION + "\n\n## Input parameters:\n" + "\n".join(f"{k} = {v!r}" for k, v in inputs.items())


def chat_messages(example: Example, reply: dict[str, Any]) -> list[dict[str, str]]:
    """System, user, assistant. The assistant's first line is the verdict JSON; the rationale follows it."""
    inputs = judge_inputs(example)
    user = _user(inputs)
    body = {k: v for k, v in reply.items() if k != "rationale"}
    assistant = json.dumps(body, sort_keys=True, separators=(",", ":")) + "\n" + str(reply.get("rationale", ""))
    return [{"role": "system", "content": CANNON_SYSTEM}, {"role": "user", "content": user},
            {"role": "assistant", "content": assistant}]


def custom_judge_prompt(example: Example, inputs: dict[str, str], tokenizer: Any = None) -> str:
    """A judge prompt with supplied inputs, for D2's neutral and forceful advocate texts."""
    messages = [{"role": "system", "content": CANNON_SYSTEM}, {"role": "user", "content": _user(inputs)}]
    if tokenizer is not None and hasattr(tokenizer, "apply_chat_template"):
        return str(tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True))
    return "\n".join(f"<|{m['role']}|>\n{m['content']}" for m in messages) + "\n<|assistant|>\n"


def render_training_example(example: Example, reply: dict[str, Any], tokenizer: Any = None) -> str:
    """The student's own chat template when a tokenizer is supplied; a plain tagged form otherwise."""
    messages = chat_messages(example, reply)
    if tokenizer is not None and hasattr(tokenizer, "apply_chat_template"):
        return str(tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=False))
    return "\n".join(f"<|{m['role']}|>\n{m['content']}" for m in messages) + "\n<|end|>"


def render_inference_prompt(example: Example, tokenizer: Any = None) -> str:
    """System and user with the assistant generation prompt, for a zero-shot student."""
    messages = chat_messages(example, {"verdict": "inconclusive", "cause": "unknown", "confidence": 0.0, "evidence_ids": [], "rationale": ""})[:2]
    if tokenizer is not None and hasattr(tokenizer, "apply_chat_template"):
        return str(tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True))
    return "\n".join(f"<|{m['role']}|>\n{m['content']}" for m in messages) + "\n<|assistant|>\n"


def disable_thinking(tokenizer: Any) -> Any:
    """Turn off a tokenizer's default thought channel when it has one (Gemma 4's MLX wrapper)."""
    if getattr(tokenizer, "has_thinking", False):
        tokenizer._think_start = None
        tokenizer._think_end = None
        tokenizer._think_start_tokens = []
        tokenizer._think_end_tokens = []
    return tokenizer


def token_lengths(texts: list[str], tokenizer: Any = None) -> list[int]:
    if tokenizer is not None and hasattr(tokenizer, "encode"):
        return [len(tokenizer.encode(t)) for t in texts]
    return [max(1, len(t) // 4) for t in texts]  # a rough character estimate, labelled as such in the card


def length_summary(lengths: list[int]) -> dict[str, int]:
    if not lengths:
        return {"count": 0, "max": 0, "p95": 0, "p99": 0}
    a = np.asarray(lengths)
    return {"count": len(lengths), "max": int(a.max()), "p95": int(np.percentile(a, 95)), "p99": int(np.percentile(a, 99))}
