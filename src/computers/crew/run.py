"""`computers crew run` and `crew compare` (spec S9 R7).

Each candidate gets its own gateway (one shared budget, one cache, one log file), so its calls can be listed in its
case file, and on NOOA its own local shim. At most `concurrency` candidates are judged at once. The report measures
form, cost and reproducibility, not accuracy: there are no gold labels yet.
"""
from __future__ import annotations

import asyncio
import json
import os
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from computers.crew import agents as A
from computers.crew import llm as L
from computers.crew.casefile import append_review_queue, build_case, write_case
from computers.crew.debate import drop_block, fallback_agents, nooa_agents, run_debate
from computers.crew.fleming import Candidate
from computers.crew.schemas import CaseFile
from computers.crew.validate import Checks

__all__ = ["compare", "format_comparison", "format_report", "run_crew"]

NOTE = "This report measures form, cost and reproducibility. It does not measure whether a verdict is right: there are no gold labels yet."


ARM_DEFAULT = "judge"  # Sprint 10: the full debate and the Skeptic arm both scored worse than the judge alone (record 0013)
JUDGE_VARIANT_DEFAULT = A.DEFAULT_JUDGE_VARIANT  # Sprint 10 follow-up: v1 beat the base prompt on both case sets (0017)
DROP_BLOCKS_DEFAULT = A.DEFAULT_JUDGE_DROP_BLOCKS  # block 2, the century summary, also won removal on both sets (0017)


def judge_packet(packet: Any) -> Any:
    """The packet the default judge reads. Block 2 is removed only for the patrol default; the benchmark keeps every block."""
    for block in DROP_BLOCKS_DEFAULT:
        packet = drop_block(packet, block)
    return packet


async def _one(c: Candidate, base: str, make_gateway: Any, checks: Checks, model: str, arm: str = ARM_DEFAULT,
               judge_variant: str | None = JUDGE_VARIANT_DEFAULT, drop_blocks: Sequence[int] = DROP_BLOCKS_DEFAULT) -> Any:  # fmt: skip
    gw = make_gateway(c.packet.candidate_id)
    kw = {"n_triggers": c.n_triggers, "checks": checks, "model_id": model, "arm": arm, "record_arguments": arm == "judge"}
    packet = c.packet
    for block in drop_blocks:
        packet = drop_block(packet, block)
    if base == "fallback":
        return await run_debate(packet, fallback_agents(gw, judge_variant=judge_variant), **kw)
    from computers.crew.base import nooa_client

    with L.Shim(gw) as shim:
        client = nooa_client(shim.base_url)
        try:
            return await run_debate(packet, nooa_agents(client, gw, judge_variant=judge_variant), **kw)
        finally:
            await client.aclose()


def run_crew(
    candidates: Sequence[Candidate],
    *,
    base: str,
    cfg: L.ModelConfig,
    out_dir: str | os.PathLike[str],
    cache_dir: str | os.PathLike[str],
    log_path: str | os.PathLike[str],
    snapshot_digest: str = "",
    budget: L.RunBudget | None = None,
    transport: Any = None,
    env: Any = None,
    concurrency: int = 4,
    checks: Checks | None = None,
    review_queue: str | os.PathLike[str] | None = None,
    arm: str = ARM_DEFAULT,
    judge_variant: str | None = JUDGE_VARIANT_DEFAULT,
    drop_blocks: Sequence[int] = DROP_BLOCKS_DEFAULT,
) -> dict[str, Any]:
    if base not in ("nooa", "fallback"):
        raise ValueError("base must be nooa or fallback")
    budget = budget or L.RunBudget()
    checks = checks or Checks()
    out_dir = Path(out_dir)

    def make_gateway(cid: str) -> L.Gateway:
        return L.Gateway(cfg, cache_dir=cache_dir, log_path=log_path, budget=budget, transport=transport, env=env, run_id=f"{base}-{cid}")

    async def all_() -> list[Any]:
        sem = asyncio.Semaphore(concurrency)

        async def guarded(c: Candidate) -> Any:
            async with sem:
                return await _one(c, base, make_gateway, checks, cfg.model, arm, judge_variant, drop_blocks)

        return await asyncio.gather(*(guarded(c) for c in candidates))

    results = asyncio.run(all_())
    cases: list[CaseFile] = []
    queued = 0
    for c, res in zip(candidates, results, strict=True):
        case = build_case(res, base=base, reference=c.reference, snapshot_digest=snapshot_digest, model=cfg.model, provider=cfg.provider, arm=arm)
        write_case(case, out_dir / base)
        cases.append(case)
        if review_queue is not None:
            queued += append_review_queue(case, review_queue, c.l2_score)
    out = report(cases, candidates, base=base, budget=budget, queued=queued)
    out["arm"] = arm
    out["judge_variant"] = judge_variant
    out["packet_blocks_removed"] = list(drop_blocks)
    return out


def report(cases: Sequence[CaseFile], candidates: Sequence[Candidate], *, base: str, budget: L.RunBudget, queued: int) -> dict[str, Any]:
    judged = [c for c in cases if c.verdict is not None]
    calls = [x for c in cases for x in c.provenance["calls"]]
    reasons = Counter(r.reason.split(":")[0] for c in cases for r in c.removed)
    flagged = Counter(r.reason.split(":")[0] for c in cases for r in c.reported)
    reading = []
    for c, cand in zip(cases, candidates, strict=True):
        if cand.known_variable or (c.star.ref_number == 415593021255513 and c.event.kind == "outburst" and 1946.0 <= c.event.epoch_start <= 1946.3):
            reading.append({"candidate_id": c.candidate_id, "star": c.star.ref_number, "event": c.event.kind, "epoch": round(c.event.epoch_start, 2),
                            "known_variable": cand.known_variable, "verdict": c.verdict.verdict if c.verdict else None,
                            "cause": c.verdict.cause if c.verdict else None})  # fmt: skip
    return {
        "note": NOTE, "base": base, "candidates": len(cases), "judged": len(judged), "reference": sum(c.reference for c in cases),
        "failures": [{"candidate_id": c.candidate_id, "failure": c.failure} for c in cases if c.failure],
        "verdicts": dict(Counter(c.verdict.verdict for c in judged)), "causes": dict(Counter(c.verdict.cause for c in judged)),
        "rebuttal_share": round(sum(c.rebuttal_written for c in cases) / max(len(cases), 1), 3),
        "claims_kept": sum(len(c.maury) + len(c.payne) + len(c.maury_rebuttal) + len(c.payne_rebuttal) for c in cases),
        "claims_removed": dict(reasons), "claims_flagged_report_only": dict(flagged),
        "policy_events": dict(Counter(p.rule for c in cases for p in c.policy_events)),
        "calls": len(calls), "cache_hits": sum(bool(x["hit"]) for x in calls),
        "tokens_in": sum(int(x["tokens_in"] or 0) for x in calls), "tokens_out": sum(int(x["tokens_out"] or 0) for x in calls),
        "cost_usd": round(sum(float(x["cost_usd"] or 0) for x in calls), 6), "cap_usd": budget.cap_usd, "review_queue_added": queued,
        "reading_aid_known_variables": reading,
        "by_candidate": {c.candidate_id: {"verdict": c.verdict.verdict if c.verdict else None, "cause": c.verdict.cause if c.verdict else None,
                                          "reference": c.reference, "failure": c.failure} for c in cases},
    }  # fmt: skip


def compare(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    """The same candidates on two bases: agreement of the verdict class, and of class and cause."""
    common = sorted(set(a["by_candidate"]) & set(b["by_candidate"]))
    both = [c for c in common if a["by_candidate"][c]["verdict"] and b["by_candidate"][c]["verdict"]]
    same = [c for c in both if a["by_candidate"][c]["verdict"] == b["by_candidate"][c]["verdict"]]
    same_cause = [c for c in same if a["by_candidate"][c]["cause"] == b["by_candidate"][c]["cause"]]
    n = max(len(both), 1)
    return {
        "note": NOTE, "bases": [a["base"], b["base"]], "common": len(common), "both_judged": len(both),
        "same_verdict": len(same), "same_verdict_share": round(len(same) / n, 3),
        "same_verdict_and_cause": len(same_cause), "same_verdict_and_cause_share": round(len(same_cause) / n, 3),
        "cost_usd": {a["base"]: a["cost_usd"], b["base"]: b["cost_usd"]}, "calls": {a["base"]: a["calls"], b["base"]: b["calls"]},
        "failures": {a["base"]: len(a["failures"]), b["base"]: len(b["failures"])},
        "disagreements": [{"candidate_id": c, a["base"]: a["by_candidate"][c]["verdict"], b["base"]: b["by_candidate"][c]["verdict"]}
                          for c in both if c not in same],
    }  # fmt: skip


def format_report(r: dict[str, Any]) -> str:
    lines = [
        f"Crew run on {r['base']}: {r['judged']} of {r['candidates']} candidates judged ({r['reference']} references). {r['note']}",
        f"  arm {r.get('arm', 'judge')}, Cannon prompt {r.get('judge_variant') or 'base'}, packet blocks removed {r.get('packet_blocks_removed', [])}",
        f"  verdicts {r['verdicts']}",
        f"  causes {r['causes']}",
        f"  rebuttal in {100 * r['rebuttal_share']:.0f}% of debates; claims kept {r['claims_kept']}, removed {r['claims_removed'] or 'none'}, flagged by report-only checks {r['claims_flagged_report_only'] or 'none'}",
        f"  policy rules fired {r['policy_events'] or 'none'}; review queue +{r['review_queue_added']}",
        f"  calls {r['calls']} ({r['cache_hits']} from the cache), tokens {r['tokens_in']} in and {r['tokens_out']} out, cost ${r['cost_usd']:.4f} of a ${r['cap_usd']:.2f} cap",
    ]  # fmt: skip
    lines += [f"  failed {f['candidate_id']}: {f['failure']}" for f in r["failures"]]
    if r["reading_aid_known_variables"]:
        lines.append("  Known variables and T CrB's 1946 eruption (a reading aid, not a score):")
        lines += [f"    {x['star']} {x['event']} {x['epoch']}: {x['verdict']} ({x['cause']})" for x in r["reading_aid_known_variables"]]
    return "\n".join(lines)


def format_comparison(c: dict[str, Any]) -> str:
    a, b = c["bases"]
    return (
        f"{a} against {b} on {c['both_judged']} candidates judged by both: same verdict {c['same_verdict']} "
        f"({100 * c['same_verdict_share']:.0f}%), same verdict and cause {c['same_verdict_and_cause']} "
        f"({100 * c['same_verdict_and_cause_share']:.0f}%). Cost {c['cost_usd']}. Failures {c['failures']}.\n{c['note']}"
    )


def load_report(path: str | os.PathLike[str]) -> dict[str, Any]:
    return json.loads(Path(path).read_text())


__all__ += ["NOTE", "load_report", "report"]
