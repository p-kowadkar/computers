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
    WORD_LIMIT,
    Claim,
    ContextPacket,
    JudgeReply,
    PolicyEvent,
    RemovedClaim,
    ShapeNote,
    Verdict,
    trim_words,
)  # fmt: skip
from computers.crew.validate import Checks, ValidationResult, validate
from computers.thresholds import THRESHOLDS

__all__ = ["ARMS", "Agents", "DebateResult", "drop_block", "fallback_agents", "headline_for", "nooa_agents", "policy", "run_debate", "shared_ids"]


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


def _spec(name: str, judge_variant: str | None) -> A.MethodSpec:
    return A.judge_spec(judge_variant) if name == "judge" else A.SPECS[name]


def fallback_agents(gateway: Any, judge_variant: str | None = None) -> Agents:
    """`judge_variant` picks one of Cannon's prompt variants (`agents.JUDGE_VARIANTS`); None is the base prompt."""
    from computers.crew.base import FallbackAgent

    A.judge_spec(judge_variant)  # an unknown variant fails here, before any call
    agent = FallbackAgent(gateway)

    async def call(name: str, **inputs: str) -> Any:
        return await agent.call(_spec(name, judge_variant), **inputs)

    return Agents("fallback", call, gateway, lambda: agent.retries_used)


def nooa_agents(client: Any, gateway: Any = None, judge_variant: str | None = None) -> Agents:
    """NOOA's own validation retries happen inside a method; the gateway counts each as a call."""
    from computers.crew.nooa_agents import NOOA_CLASSES

    A.judge_spec(judge_variant)
    instances = {role: cls(llm=client) for role, cls in NOOA_CLASSES.items()}

    async def call(name: str, **inputs: str) -> Any:
        return await getattr(instances[_spec(name, judge_variant).role], name)(**inputs)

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


def _non_blue_event_point(packet: ContextPacket) -> bool:
    """Whether any event measurement in block 3 carries the NON_BLUE tag."""
    return any("NON_BLUE" in (e.payload.get("tags") or []) for e in packet.evidence if e.block == 3 and e.kind == "measurement")


def policy(packet: ContextPacket, reply: JudgeReply) -> tuple[JudgeReply, list[PolicyEvent]]:
    """The deterministic rules after Cannon, except the repair call, which `run_debate` makes. Order: (a), (b) check, (c)."""
    events: list[PolicyEvent] = []
    if packet.event.kind == "disappearance" and reply.verdict == "real_event":
        events.append(PolicyEvent(rule="disappearance_cap", detail=(
            "a disappearance cannot be real_event on lightcurve evidence alone (plan 6.6): it needs cutouts from 3 or more "
            "plates, absence from Gaia and a human sign-off. Changed to inconclusive."
        )))  # fmt: skip
        reply = reply.model_copy(update={"verdict": "inconclusive", "cause": "unknown"})
    if reply.verdict == "artifact" and reply.cause == "emulsion_colour" and not _non_blue_event_point(packet):
        events.append(PolicyEvent(rule="emulsion_colour_without_non_blue", detail=(
            "no event point is flagged NON_BLUE, so the emulsion explanation has no evidence in the event itself. "
            "Changed to inconclusive."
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


ARMS = ("full", "skeptic", "judge")
NO_ARGUMENTS = "(no arguments were made in this arm)"
NO_ADVOCATE = "(none: there is no Advocate in this arm)"


def drop_block(packet: ContextPacket, block: int) -> ContextPacket:
    """The packet without the evidence of one block, for the block ablation. The other ids are unchanged."""
    if block == 1:
        raise ValueError("block 1 holds the event itself and is never removed")
    kept = [e for e in packet.evidence if e.block != block]
    return packet.model_copy(update={"evidence": kept, "cuts": [*packet.cuts, f"block {block} removed for the ablation"]})


async def run_debate(
    packet: ContextPacket,
    agents: Agents,
    *,
    n_triggers: int = 1,
    checks: Checks | None = None,
    model_id: str = "",
    arm: str = "full",
    summary: bool = True,
    record_arguments: bool = False,
) -> DebateResult:
    """One candidate through the crew. A failure at any stage is recorded and ends this candidate's debate.

    `arm` is "full" (Sprint 9's debate), "skeptic" (Maury and the validator, then Cannon) or "judge" (Cannon alone on
    the evidence table). `summary=False` skips Hoffleit's summary, which a benchmark does not score.
    """
    if arm not in ARMS:
        raise ValueError(f"arm must be one of {ARMS}")
    leavitt, payne_core, cannon, hoffleit = A.LeavittCore(), A.PayneCore(), A.CannonCore(), A.HoffleitCore()
    desc = leavitt.describe(packet, n_triggers)
    res = DebateResult(packet, desc)
    stage = "leavitt"
    try:
        if arm == "judge":
            return await _judge_only(res, packet, agents, cannon, model_id, summary, hoffleit, record_arguments, checks, payne_core)
        if arm == "full" and leavitt.unusual(desc):
            res.shape_note = await agents.run("describe_shape", packet_text=render(packet, "leavitt"), description=json.dumps(desc, sort_keys=True))
        note = res.shape_note.text if res.shape_note else "(no shape note)"
        from computers.crew.maury import MauryCore, format_hits

        stage = "maury"
        hits = format_hits(MauryCore().known_issue_hits(packet))
        a_m = await agents.run("argue_artifact", packet_text=render(packet, "maury"), known_issues=hits)
        res.maury = validate(packet, a_m, checks=checks)
        table = cannon.evidence_table(packet)
        rebuttal_text = "(no rebuttals: the two sides cite no evidence in common)"
        if arm == "full":
            stage = "payne"
            a_p = await agents.run("argue_real", packet_text=render(packet, "payne"), context=payne_core.context_hits(packet))
            res.payne = validate(packet, a_p, checks=checks)
        else:
            rebuttal_text = "(no rebuttals in this arm)"
        if arm == "full" and int(THRESHOLDS["debate_max_rebuttals"].value) >= 1 and shared_ids(res.maury.argument.claims, res.payne.argument.claims):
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
            "artifact_claims": A.claims_text(res.maury.argument.claims),
            "real_claims": A.claims_text(res.payne.argument.claims) if res.payne is not None else NO_ADVOCATE,
            "rebuttals": rebuttal_text, "note": note,
        }  # fmt: skip
        await _judge(res, packet, agents, judge_inputs, model_id)
        stage = "hoffleit"
        if summary:
            await _summarise(res, packet, agents, hoffleit)
    except Exception as exc:  # noqa: BLE001  any agent failure ends this candidate's debate and is written into its case file
        res.failure = _failure(stage, exc)
    res.calls = list(agents.gateway.records) if agents.gateway is not None else []
    return res


async def _judge_only(
    res: DebateResult, packet: ContextPacket, agents: Agents, cannon: Any, model_id: str, summary: bool, hoffleit: Any,
    record_arguments: bool = False, checks: Checks | None = None, payne_core: Any = None,
) -> DebateResult:
    """Cannon alone on the evidence table. With `record_arguments`, Maury and Payne then argue for the case file only:
    Cannon never sees them, so the verdict is the judge-alone verdict that scored best in Sprint 10 (record 0013)."""
    stage = "cannon"
    try:
        inputs = {
            "evidence_table": cannon.evidence_table(packet), "event": cannon.event_text(packet), "artifact_claims": NO_ARGUMENTS,
            "real_claims": NO_ARGUMENTS, "rebuttals": "(no rebuttals in this arm)", "note": "(no shape note)",
        }  # fmt: skip
        await _judge(res, packet, agents, inputs, model_id)
        if record_arguments:
            from computers.crew.maury import MauryCore, format_hits

            stage = "maury"
            a_m = await agents.run("argue_artifact", packet_text=render(packet, "maury"), known_issues=format_hits(MauryCore().known_issue_hits(packet)))
            res.maury = validate(packet, a_m, checks=checks)
            stage = "payne"
            a_p = await agents.run("argue_real", packet_text=render(packet, "payne"), context=payne_core.context_hits(packet))
            res.payne = validate(packet, a_p, checks=checks)
        stage = "hoffleit"
        if summary:
            await _summarise(res, packet, agents, hoffleit)
    except Exception as exc:  # noqa: BLE001  recorded in the result, as in run_debate
        res.failure = _failure(stage, exc)
    res.calls = list(agents.gateway.records) if agents.gateway is not None else []
    return res


async def _judge(res: DebateResult, packet: ContextPacket, agents: Agents, judge_inputs: dict[str, str], model_id: str) -> None:
    """Cannon, then the policy rules and at most one repair call."""
    note = judge_inputs["note"]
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
    rationale, cut = trim_words(reply.rationale)
    if cut:
        events.append(PolicyEvent(rule="rationale_trimmed", detail=f"Cannon wrote {len(reply.rationale.split())} words; kept the first {WORD_LIMIT} or fewer"))
        reply = reply.model_copy(update={"rationale": rationale})
    res.policy_events = events
    records = agents.gateway.records if agents.gateway is not None else []
    judge_keys = [r["cache_key"] for r in records if r.get("method") == "judge" and r.get("status") == "ok"]
    res.verdict = Verdict(**reply.model_dump(), model_id=model_id, prompt_hash=judge_keys[-1] if judge_keys else "")


async def _summarise(res: DebateResult, packet: ContextPacket, agents: Agents, hoffleit: Any) -> None:
    headline = headline_for(packet, res.verdict, reference=False)
    claims = lambda v: list(v.argument.claims) if v is not None else []
    out = await agents.run("write_summary", case_text=hoffleit.case_text(headline, res.verdict, claims(res.maury), claims(res.payne), list(packet.unavailable)))
    text, cut = trim_words(out.text)
    if cut:
        res.policy_events.append(PolicyEvent(rule="summary_trimmed", detail=f"Hoffleit wrote {len(out.text.split())} words; kept the first {WORD_LIMIT} or fewer"))
    res.summary = text


def headline_for(packet: ContextPacket, verdict: Verdict | None, *, reference: bool) -> str:
    """Built from fields only, never from a model reply, so a headline cannot carry a forbidden word."""
    e = packet.event
    amp = f"{'at least ' if e.lower_limit else ''}{e.amplitude_mag:.2f} mag"
    span = f"{e.epoch_start:.2f}" if abs(e.epoch_end - e.epoch_start) < 0.01 else f"{e.epoch_start:.2f} to {e.epoch_end:.2f}"
    kind = {"long_term": "long-term change", "disappearance": "possible disappearance (not shown by lightcurve alone)"}.get(e.kind, e.kind)
    v = "no verdict (the debate failed)" if verdict is None else f"{verdict.verdict.replace('_', ' ')}, cause {verdict.cause.replace('_', ' ')}, confidence {verdict.confidence:.2f}"
    ref = "Reference, not sent by the budget. " if reference else ""
    return f"{ref}Candidate {kind} in {packet.star.tile} star {packet.star.ref_number}, {span}, {amp}: {v}"

