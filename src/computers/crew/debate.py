"""The debate (plan 8.3, spec S9 R3): plain Python that calls the agents in order.

Leavitt describes the event, Maury and Payne argue, the validator strips what is not grounded in the packet,
each side rebuts once when the two cite the same evidence, Cannon judges from the validated claims only, the
policy rules check the verdict, and Hoffleit writes the case file. The debate does not know which base runs
the agents: `Agents` has the same methods on NOOA and on the in-house base.
"""
from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from computers.crew import agents as A
from computers.crew.packet import render
from computers.crew.schemas import (
    REAL_CAUSES,
    Claim,
    ContextPacket,
    JudgeReply,
    PolicyEvent,
    RemovedClaim,
    ShapeNote,
    Verdict,
)  # fmt: skip
from computers.crew.validate import Checks, ValidationResult, validate
from computers.thresholds import THRESHOLDS

__all__ = ["Agents", "DebateResult", "fallback_agents", "headline_for", "nooa_agents", "policy", "run_debate", "shared_ids"]


# --------------------------------------------------------------------------- the agents


@dataclass
class Agents:
    """One coroutine per LLM method, by name. `base` is "nooa" or "fallback"."""

    base: str
    call: Callable[..., Awaitable[Any]]  # call(method_name, **string_inputs) -> the spec's return type
    gateway: Any = None  # the candidate's own gateway, so each call can be attributed to its method
    retries: Callable[[], int] = lambda: 0

    async def run(self, name: str, **inputs: str) -> Any:
        A.as_dict(A.SPECS[name], **inputs)  # the same inputs on both bases
        records = self.gateway.records if self.gateway is not None else []
        n0 = len(records)
        try:
            return await self.call(name, **inputs)
        finally:
            for r in records[n0:]:
                r["method"] = name


def fallback_agents(gateway: Any) -> Agents:
    from computers.crew.base import FallbackAgent

    agent = FallbackAgent(gateway)

    async def call(name: str, **inputs: str) -> Any:
        return await agent.call(A.SPECS[name], **inputs)

    return Agents("fallback", call, gateway, lambda: agent.retries_used)


def nooa_agents(client: Any, gateway: Any = None) -> Agents:
    """NOOA's own validation retries happen inside a method; the gateway counts each as a call."""
    from computers.crew.nooa_agents import NOOA_CLASSES

    instances = {role: cls(llm=client) for role, cls in NOOA_CLASSES.items()}

    async def call(name: str, **inputs: str) -> Any:
        return await getattr(instances[A.SPECS[name].role], name)(**inputs)

    return Agents("nooa", call, gateway)


# ------------------------------------------------------------------------- the rules


def shared_ids(a: list[Claim], b: list[Claim]) -> set[str]:
    """Evidence ids both sides cite. The deterministic test for a rebuttal (decision 3)."""
    return {i for c in a for i in c.evidence_ids} & {i for c in b for i in c.evidence_ids}


def _class_cause_error(v: JudgeReply) -> str | None:
    if v.verdict == "real_event" and v.cause not in REAL_CAUSES:
        return f"real_event needs a real_* cause, got {v.cause}"
    if v.verdict == "artifact" and (v.cause in REAL_CAUSES or v.cause == "unknown"):
        return f"artifact needs a named non-real cause, got {v.cause}"
    if v.verdict == "inconclusive" and v.cause != "unknown":
        return f"inconclusive takes the cause unknown, got {v.cause}"
    return None


def policy(packet: ContextPacket, reply: JudgeReply) -> tuple[JudgeReply, list[PolicyEvent]]:
    """The deterministic rules after Cannon, except the repair call, which `run_debate` makes. Order: (a), (b) check, (c)."""
    events: list[PolicyEvent] = []
    if packet.event.kind == "disappearance" and reply.verdict == "real_event":
        events.append(PolicyEvent(rule="disappearance_cap", detail=(
            "a disappearance cannot be real_event on lightcurve evidence alone (plan 6.6): it needs cutouts from 3 or more "
            "plates, absence from Gaia and a human sign-off. Changed to inconclusive."
        )))  # fmt: skip
        reply = reply.model_copy(update={"verdict": "inconclusive", "cause": "unknown"})
    known = packet.ids()
    unknown = [i for i in reply.evidence_ids if i not in known]
    if unknown:
        events.append(PolicyEvent(rule="unknown_evidence_id", detail=f"removed from the verdict: {', '.join(unknown)}"))
        reply = reply.model_copy(update={"evidence_ids": [i for i in reply.evidence_ids if i in known]})
    return reply, events


# ------------------------------------------------------------------------- the debate


@dataclass
class DebateResult:
    packet: ContextPacket
    description: dict[str, Any]
    shape_note: ShapeNote | None = None
    maury: ValidationResult | None = None
    payne: ValidationResult | None = None
    maury_rebuttal: ValidationResult | None = None
    payne_rebuttal: ValidationResult | None = None
    verdict: Verdict | None = None
    policy_events: list[PolicyEvent] = field(default_factory=list)
    summary: str = ""
    failure: str | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)

    def removed(self) -> list[RemovedClaim]:
        return self._list("removed")

    def reported(self) -> list[RemovedClaim]:
        return self._list("reported")

    def _list(self, attr: str) -> list[RemovedClaim]:
        out = []
        for side, v in (("artifact", self.maury), ("real", self.payne), ("artifact_rebuttal", self.maury_rebuttal), ("real_rebuttal", self.payne_rebuttal)):
            if v is None:
                continue
            out += [RemovedClaim(side=side, text=r.claim.text, evidence_ids=list(r.claim.evidence_ids), reason=r.reason) for r in getattr(v, attr)]
        return out


def _failure(stage: str, exc: Exception) -> str:
    return f"{stage}: {type(exc).__name__}: {str(exc)[:160]}"


async def run_debate(
    packet: ContextPacket,
    agents: Agents,
    *,
    n_triggers: int = 1,
    checks: Checks | None = None,
    model_id: str = "",
) -> DebateResult:
    """One candidate through the crew. A failure at any stage is recorded and ends this candidate's debate."""
    leavitt, payne_core, cannon, hoffleit = A.LeavittCore(), A.PayneCore(), A.CannonCore(), A.HoffleitCore()
    desc = leavitt.describe(packet, n_triggers)
    res = DebateResult(packet, desc)
    stage = "leavitt"
    try:
        if leavitt.unusual(desc):
            res.shape_note = await agents.run("describe_shape", packet_text=render(packet, "leavitt"), description=json.dumps(desc, sort_keys=True))
        note = res.shape_note.text if res.shape_note else "(no shape note)"
        from computers.crew.maury import MauryCore, format_hits

        stage = "maury"
        hits = format_hits(MauryCore().known_issue_hits(packet))
        a_m = await agents.run("argue_artifact", packet_text=render(packet, "maury"), known_issues=hits)
        stage = "payne"
        a_p = await agents.run("argue_real", packet_text=render(packet, "payne"), context=payne_core.context_hits(packet))
        res.maury, res.payne = validate(packet, a_m, checks=checks), validate(packet, a_p, checks=checks)
        table = cannon.evidence_table(packet)
        rebuttal_text = "(no rebuttals: the two sides cite no evidence in common)"
        if int(THRESHOLDS["debate_max_rebuttals"].value) >= 1 and shared_ids(res.maury.argument.claims, res.payne.argument.claims):
            stage = "rebuttal"
            m_txt, p_txt = A.claims_text(res.maury.argument.claims), A.claims_text(res.payne.argument.claims)
            r_m = await agents.run("rebut_artifact", evidence_table=table, own_claims=m_txt, other_claims=p_txt)
            r_p = await agents.run("rebut_real", evidence_table=table, own_claims=p_txt, other_claims=m_txt)
            res.maury_rebuttal, res.payne_rebuttal = validate(packet, r_m, checks=checks), validate(packet, r_p, checks=checks)
            rebuttal_text = ("Skeptic's rebuttal:\n" + A.claims_text(res.maury_rebuttal.argument.claims)
                             + "\nAdvocate's rebuttal:\n" + A.claims_text(res.payne_rebuttal.argument.claims))  # fmt: skip
        stage = "cannon"
        judge_inputs = {
            "evidence_table": table, "event": cannon.event_text(packet),
            "artifact_claims": A.claims_text(res.maury.argument.claims), "real_claims": A.claims_text(res.payne.argument.claims),
            "rebuttals": rebuttal_text, "note": note,
        }  # fmt: skip
        reply: JudgeReply = await agents.run("judge", **judge_inputs)
        reply, events = policy(packet, reply)
        err = _class_cause_error(reply)
        if err:
            events.append(PolicyEvent(rule="class_cause_repair", detail=f"asked Cannon again: {err}"))
            repaired: JudgeReply = await agents.run("judge", **{**judge_inputs, "note": f"{note}\nYour previous verdict was not usable: {err}. Answer again."})
            repaired, more = policy(packet, repaired)
            events += more
            err2 = _class_cause_error(repaired)
            if err2:
                events.append(PolicyEvent(rule="class_cause_fallback", detail=f"still inconsistent ({err2}); set to inconclusive and unknown"))
                repaired = repaired.model_copy(update={"verdict": "inconclusive", "cause": "unknown"})
            reply = repaired
        res.policy_events = events
        judge_keys = [r["cache_key"] for r in (agents.gateway.records if agents.gateway is not None else []) if r.get("method") == "judge" and r.get("status") == "ok"]
        res.verdict = Verdict(**reply.model_dump(), model_id=model_id, prompt_hash=judge_keys[-1] if judge_keys else "")
        stage = "hoffleit"
        headline = headline_for(packet, res.verdict, reference=False)
        summary = await agents.run("write_summary", case_text=hoffleit.case_text(
            headline, res.verdict, res.maury.argument.claims, res.payne.argument.claims, list(packet.unavailable)))
        res.summary = summary.text
    except Exception as exc:  # noqa: BLE001  any agent failure ends this candidate's debate and is written into its case file
        res.failure = _failure(stage, exc)
    res.calls = list(agents.gateway.records) if agents.gateway is not None else []
    return res


def headline_for(packet: ContextPacket, verdict: Verdict | None, *, reference: bool) -> str:
    """Built from fields only, never from a model reply, so a headline cannot carry a forbidden word."""
    e = packet.event
    amp = f"{'at least ' if e.lower_limit else ''}{e.amplitude_mag:.2f} mag"
    span = f"{e.epoch_start:.2f}" if abs(e.epoch_end - e.epoch_start) < 0.01 else f"{e.epoch_start:.2f} to {e.epoch_end:.2f}"
    kind = {"long_term": "long-term change", "disappearance": "possible disappearance (not shown by lightcurve alone)"}.get(e.kind, e.kind)
    v = "no verdict (the debate failed)" if verdict is None else f"{verdict.verdict.replace('_', ' ')}, cause {verdict.cause.replace('_', ' ')}, confidence {verdict.confidence:.2f}"
    ref = "Reference, not sent by the budget. " if reference else ""
    return f"{ref}Candidate {kind} in {packet.star.tile} star {packet.star.ref_number}, {span}, {amp}: {v}"

