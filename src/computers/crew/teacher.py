"""The teacher pass (plan 9.4, S13): Cannon's current prompt on every example, through the gateway and its cache.

Only this layer calls the model. `ml/verdict_distill` decides what a valid reply is, but it never sees a client.
The run is resumable: a cached reply costs nothing and gives the same verdict. A reply is never invented when the
model fails; the failure is a row with a reason.
"""
from __future__ import annotations

import asyncio
import json
import random
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from computers.crew import llm as L
from computers.crew.debate import drop_block, fallback_agents, nooa_agents, run_debate
from computers.crew.schemas import ContextPacket
from computers.ml.verdict_distill.dataset import Example, check_reply

__all__ = [
    "COST_PER_EXAMPLE",
    "TeacherRow",
    "accepted_examples",
    "estimate_cost",
    "run_teacher",
    "sample_verification",
    "save_rows",
    "score_verification",
]

COST_PER_EXAMPLE = 0.001  # one judge call at the measured Sprint 8 size; a repair call is extra


@dataclass
class TeacherRow:
    example_id: str
    truth: str
    expected_cause: str | None
    reply: dict[str, Any] | None
    accepted: bool
    reason: str
    failure: str | None
    calls: int
    hits: int
    tokens_in: int
    tokens_out: int
    cost_usd: float
    prompt_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {"example_id": self.example_id, "truth": self.truth, "expected_cause": self.expected_cause,
                "reply": self.reply, "accepted": self.accepted, "reason": self.reason, "failure": self.failure,
                "calls": self.calls, "hits": self.hits, "tokens_in": self.tokens_in, "tokens_out": self.tokens_out,
                "cost_usd": self.cost_usd, "prompt_hash": self.prompt_hash}  # fmt: skip


def estimate_cost(n_examples: int) -> float:
    return round(n_examples * COST_PER_EXAMPLE, 2)


def _reply_dict(verdict: Any) -> dict[str, Any]:
    return {"verdict": verdict.verdict, "cause": verdict.cause, "confidence": verdict.confidence,
            "evidence_ids": list(verdict.evidence_ids), "rationale": verdict.rationale}  # fmt: skip


async def _one(e: Example, base: str, cfg: L.ModelConfig, make_gateway: Any, model: str) -> TeacherRow:
    packet = ContextPacket.model_validate(e.packet)
    packet = drop_block(packet, 2)
    if not e.image_evidence and any(ev.block == 5 for ev in packet.evidence):
        packet = drop_block(packet, 5)
    gw = make_gateway(e.example_id)
    if base == "fallback":
        res = await run_debate(packet, fallback_agents(gw, judge_variant="v1"), arm="judge", summary=False, model_id=model)
    else:
        from computers.crew.base import nooa_client

        with L.Shim(gw) as shim:
            client = nooa_client(shim.base_url)
            try:
                res = await run_debate(packet, nooa_agents(client, gw, judge_variant="v1"), arm="judge", summary=False, model_id=model)
            finally:
                await client.aclose()
    reply = _reply_dict(res.verdict) if res.verdict is not None else None
    checked = check_reply(e, reply)
    calls = res.calls
    return TeacherRow(
        e.example_id, e.truth, e.cause, reply, checked.accepted, checked.reason, res.failure, len(calls),
        sum(bool(c.get("hit")) for c in calls), sum(int(c.get("tokens_in") or 0) for c in calls),
        sum(int(c.get("tokens_out") or 0) for c in calls), sum(float(c.get("cost_usd") or 0) for c in calls),
        res.verdict.prompt_hash if res.verdict is not None else "",
    )


def run_teacher(examples: Sequence[Example], *, cfg: L.ModelConfig, cache_dir: str | Path, log_path: str | Path,
                base: str = "nooa", budget: L.RunBudget | None = None, transport: Any = None, env: Any = None,
                concurrency: int = 4) -> dict[str, Any]:  # fmt: skip
    """Every example through Cannon, filtered and costed. Returns the report and the rows."""
    budget = budget or L.RunBudget()

    def make_gateway(eid: str) -> L.Gateway:
        return L.Gateway(cfg, cache_dir=cache_dir, log_path=log_path, budget=budget, transport=transport, env=env,
                         run_id=f"teacher-{eid}")  # fmt: skip

    async def all_() -> list[TeacherRow]:
        sem = asyncio.Semaphore(concurrency)

        async def guarded(e: Example) -> TeacherRow:
            async with sem:
                return await _one(e, base, cfg, make_gateway, cfg.model)

        return await asyncio.gather(*(guarded(e) for e in examples))

    rows = asyncio.run(all_())
    return {
        "model": cfg.model, "provider": cfg.provider, "base": base, "prompt": "cannon_v1", "packet_blocks_removed": [2],
        "examples": len(rows), "accepted": sum(r.accepted for r in rows), "rejected": sum(not r.accepted for r in rows),
        "reasons": dict(Counter(r.reason for r in rows)), "failures": sum(bool(r.failure) for r in rows),
        "calls": sum(r.calls for r in rows), "cache_hits": sum(r.hits for r in rows),
        "tokens_in": sum(r.tokens_in for r in rows), "tokens_out": sum(r.tokens_out for r in rows),
        "cost_usd": round(sum(r.cost_usd for r in rows), 6), "cap_usd": budget.cap_usd,
        "rows": [r.to_dict() for r in rows],
    }


def save_rows(rows: Sequence[TeacherRow] | Sequence[dict[str, Any]], path: str | Path) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w") as f:
        for r in rows:
            f.write(json.dumps(r.to_dict() if isinstance(r, TeacherRow) else r, sort_keys=True, separators=(",", ":")) + "\n")


def accepted_examples(examples: Sequence[Example], report: dict[str, Any]) -> list[Example]:
    ok = {r["example_id"] for r in report["rows"] if r["accepted"]}
    return [e for e in examples if e.example_id in ok]


def sample_verification(examples: Sequence[Example], report: dict[str, Any], *, n: int = 200, seed: int = 0) -> list[dict[str, Any]]:
    """A deterministic hand-check sheet of accepted examples, with the human fields empty."""
    by_id = {r["example_id"]: r for r in report["rows"]}
    accepted = [e for e in examples if e.example_id in by_id and by_id[e.example_id]["accepted"]]
    order = list(range(len(accepted)))
    random.Random(seed).shuffle(order)
    out = []
    for i in order[: min(n, len(accepted))]:
        e = accepted[i]
        r = by_id[e.example_id]
        out.append({"example_id": e.example_id, "truth": e.truth, "expected_cause": e.cause, "source": e.source,
                    "teacher_reply": r["reply"], "packet": e.packet, "human_verdict": None, "human_cause": None,
                    "human_note": None})  # fmt: skip
    return out


def score_verification(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """The teacher's error rate against a person's checks. Refuses to call itself measured until all are filled."""
    missing = [r["example_id"] for r in rows if not r.get("human_verdict")]
    if missing:
        return {"verified": False, "checked": len(rows) - len(missing), "of": len(rows),
                "missing": missing[:10], "note": "a person must fill human_verdict on every row before the error rate is measured"}  # fmt: skip
    bad = [r for r in rows if r["human_verdict"] not in ("real_event", "artifact", "inconclusive")]
    if bad:
        return {"verified": False, "error": f"{len(bad)} human verdicts are not real_event, artifact or inconclusive"}
    same = [r for r in rows if r["teacher_reply"] and r["teacher_reply"]["verdict"] == r["human_verdict"]]
    with_cause = [r for r in same if r.get("human_cause")]
    same_cause = [r for r in with_cause if r["teacher_reply"]["cause"] == r["human_cause"]]
    by_truth: dict[str, dict[str, int]] = {}
    for r in rows:
        d = by_truth.setdefault(r["truth"], {"checked": 0, "teacher_agreed": 0})
        d["checked"] += 1
        d["teacher_agreed"] += r["teacher_reply"] is not None and r["teacher_reply"]["verdict"] == r["human_verdict"]
    return {"verified": True, "checked": len(rows), "teacher_agreed": len(same),
            "teacher_error_rate": round(1 - len(same) / max(len(rows), 1), 4),
            "teacher_cause_agreement_when_verdict_agreed": round(len(same_cause) / len(with_cause), 4) if with_cause else None,
            "cause_checked": len(with_cause),
            "by_truth": by_truth}  # fmt: skip
