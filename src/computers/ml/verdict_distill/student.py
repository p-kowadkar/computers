"""The student bake-off (plan 9.4, S14): zero-shot local models on held-out packets, then a LoRA dry run.

The model runtime is optional (`student` dependency group). Everything else is plain data: prompt rendering,
reply parsing, accuracy, citation validity, latency and the comparison with the teacher. No API key is used.
"""
from __future__ import annotations

import json
import time
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from computers.ml.verdict_distill.dataset import Example, shape_errors
from computers.ml.verdict_distill.format import (
    disable_thinking,
    render_inference_prompt,
    token_lengths,
)

__all__ = [
    "CANDIDATES",
    "Candidate",
    "agreement_with_teacher",
    "correct",
    "evaluate",
    "extract_reply",
    "make_mlx_generator",
    "parse_teacher_verdicts",
]


@dataclass(frozen=True)
class Candidate:
    name: str
    repo: str
    size_b: float
    licence: str
    note: str


CANDIDATES = (
    Candidate("gemma-4-e4b", "unsloth/gemma-4-E4B-it-UD-MLX-4bit", 4.0, "gemma", "cached on the Mac; plan shortlist"),
    Candidate("qwen3.5-9b", "mlx-community/Qwen3.5-9B-Instruct-4bit", 9.0, "verify", "plan shortlist; verify the repo and licence"),
    Candidate("granite-4.1-8b", "mlx-community/granite-4.1-8b-instruct-4bit", 8.0, "apache-2.0", "plan shortlist; verify the repo"),
    Candidate("phi-4", "mlx-community/phi-4-4bit", 14.0, "mit", "plan shortlist; likely too large for activation caching"),
)


def extract_reply(text: str) -> dict[str, Any] | None:
    """The first JSON object in a reply, or None. A rationale may follow it, as in the training format."""
    start = text.find("{")
    if start < 0:
        return None
    try:
        obj, _ = json.JSONDecoder().raw_decode(text[start:])
    except ValueError:
        return None
    return obj if isinstance(obj, dict) else None


def make_mlx_generator(repo: str, *, max_tokens: int = 512, adapter_path: str | None = None) -> tuple[Callable[[str], str], Any]:
    """Load an MLX model once and return (generate(prompt) -> text, tokenizer)."""
    from mlx_lm import generate, load
    from mlx_lm.sample_utils import make_sampler

    model, tokenizer = load(repo, adapter_path=adapter_path)
    sampler = make_sampler(temp=0.0)
    disable_thinking(tokenizer)

    def generate_text(prompt: str) -> str:
        return str(generate(model, tokenizer, prompt=prompt, max_tokens=max_tokens, sampler=sampler, verbose=False))

    return generate_text, tokenizer


def _correct(e: Example, reply: dict[str, Any] | None) -> bool | None:
    if e.truth == "unknown":
        return None
    if reply is None:
        return False
    if e.truth == "real":
        return reply.get("verdict") == "real_event"
    if e.truth == "artifact":
        return reply.get("verdict") == "artifact" and (e.cause is None or reply.get("cause") == e.cause)
    return reply.get("verdict") != "real_event"  # not_real


def correct(example: Example, reply: dict[str, Any] | None) -> bool | None:
    """Whether a reply agrees with known truth; None for unknown truth."""
    return _correct(example, reply)


def evaluate(examples: Sequence[Example], generate_text: Callable[[str], str], *, tokenizer: Any = None,
             model: str = "", say: Callable[[str], None] = lambda _: None) -> dict[str, Any]:  # fmt: skip
    """Zero-shot verdicts on known-truth packets: accuracy, schema validity, citations, latency and tokens."""
    rows = []
    for i, e in enumerate(examples, 1):
        prompt = render_inference_prompt(e, tokenizer)
        t0 = time.perf_counter()
        text = generate_text(prompt)
        latency = time.perf_counter() - t0
        reply = extract_reply(text)
        errors = shape_errors(e, reply)
        correct = _correct(e, reply)
        cause_ok = None
        if e.truth in ("real", "artifact") and e.cause:
            cause_ok = bool(reply) and reply.get("cause") == e.cause
        rows.append({
            "example_id": e.example_id, "candidate_id": e.packet.get("candidate_id"), "tile": e.tile, "truth": e.truth,
            "expected_cause": e.cause, "reply": reply, "schema_valid": not errors, "errors": errors,
            "correct": correct, "cause_correct": cause_ok, "latency_s": round(latency, 3),
            "tokens_out": token_lengths([text], tokenizer)[0], "raw": text[:4000],
        })
        if i % 20 == 0:
            say(f"  {i}/{len(examples)} cases")
    known = [r for r in rows if r["correct"] is not None]
    causes = [r for r in rows if r["cause_correct"] is not None]
    valid = [r for r in rows if r["schema_valid"]]
    by_truth = {}
    for truth in ("real", "artifact", "not_real"):
        group = [r for r in known if r["truth"] == truth]
        if group:
            by_truth[truth] = {"cases": len(group), "accuracy": round(float(np.mean([r["correct"] for r in group])), 4)}
    by_tile = {}
    for tile in sorted({r["tile"] for r in known}):
        group = [r for r in known if r["tile"] == tile]
        by_tile[tile] = {"cases": len(group), "accuracy": round(float(np.mean([r["correct"] for r in group])), 4)}
    return {
        "model": model, "cases": len(rows), "known_truth_cases": len(known),
        "schema_valid_rate": round(len(valid) / max(len(rows), 1), 4),
        "verdict_accuracy": round(float(np.mean([r["correct"] for r in known])), 4) if known else None,
        "cause_accuracy": round(float(np.mean([r["cause_correct"] for r in causes])), 4) if causes else None,
        "citation_valid_rate": round(float(np.mean([r["reply"] is not None and not any("evidence" in e for e in r["errors"]) for r in rows])), 4),
        "accuracy_by_truth": by_truth, "accuracy_by_tile": by_tile,
        "mean_latency_s": round(float(np.mean([r["latency_s"] for r in rows])), 3) if rows else None,
        "p95_latency_s": round(float(np.percentile([r["latency_s"] for r in rows], 95)), 3) if rows else None,
        "tokens_out_per_case": round(float(np.mean([r["tokens_out"] for r in rows])), 1) if rows else None,
        "cost_usd": 0.0, "confusion": dict(Counter(str((r["truth"], (r["reply"] or {}).get("verdict"))) for r in rows)),
        "rows": rows,
    }


def parse_teacher_verdicts(*reports: dict[str, Any], arm: str = "judge-v1-no-block-2") -> dict[str, dict[str, Any]]:
    """Candidate id -> the teacher's verdict in a benchmark report's run map."""
    out: dict[str, dict[str, Any]] = {}
    for report in reports:
        run = report.get("runs", {}).get(arm, {})
        for cid, row in run.items():
            out[cid] = {"verdict": row.get("verdict"), "cause": row.get("cause")}
    return out


def agreement_with_teacher(report: dict[str, Any], examples: Sequence[Example],
                           teacher: dict[str, dict[str, Any]]) -> dict[str, Any]:
    by_id = {e.example_id: e for e in examples}
    pairs = []
    for row in report["rows"]:
        e = by_id.get(row["example_id"])
        cid = e.packet.get("candidate_id") if e else None
        t = teacher.get(cid or "")
        if t and row["reply"]:
            pairs.append((row["reply"], t))
    if not pairs:
        return {"cases": 0, "same_verdict": None, "same_verdict_and_cause": None}
    same = [r for r, t in pairs if r.get("verdict") == t["verdict"]]
    same_cause = [r for r, t in pairs if r.get("verdict") == t["verdict"] and r.get("cause") == t["cause"]]
    return {"cases": len(pairs), "same_verdict": round(len(same) / len(pairs), 4),
            "same_verdict_and_cause": round(len(same_cause) / len(pairs), 4)}


def save_report(report: dict[str, Any], path: str | Path) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(report, indent=1) + "\n")
