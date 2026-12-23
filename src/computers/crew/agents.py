"""The crew's prompts and deterministic logic, with no framework (plan 8.1 to 8.3, spec S9 R2).

Every LLM method is a `MethodSpec`: a role's system text, the task text, the argument names (all
strings) and the pydantic return type. The NOOA classes in `nooa_agents.py` use these strings as their
docstrings, and the in-house base sends them as they are, so the two bases cannot drift. The NOOA classes
hold only their ellipsis methods, because NOOA puts every public method's signature, and the schema of every
type it names, into the prompt. Deterministic methods therefore live here, on the cores.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, replace
from typing import Any

from pydantic import BaseModel

from computers.crew.packet import render
from computers.crew.schemas import (
    Argument,
    Claim,
    ContextPacket,
    JudgeReply,
    Rebuttal,
    ShapeNote,
    Summary,
)
from computers.thresholds import THRESHOLDS

__all__ = ["DEFAULT_JUDGE_DROP_BLOCKS", "DEFAULT_JUDGE_VARIANT", "JUDGE_VARIANTS", "ROLES", "SPECS", "CannonCore", "HoffleitCore", "LeavittCore", "MethodSpec", "PayneCore", "claims_text", "judge_spec"]

_COMMON = (
    "You work on the Harvard plate patrol (DASCH plates, 1880 to 1990). The event in front of you is a candidate and "
    "never a discovery. Use only the packet: modern photometry and images are not available in this packet, so do not "
    "assume Gaia, ZTF or a cutout says anything. Every claim must cite one or more evidence ids such as E-004 that "
    "appear in the packet. If the evidence is not enough, say what is missing and do not invent evidence."
)

ROLES = {
    "leavitt": "You are Leavitt, who characterises events in century-long lightcurves. " + _COMMON,
    "maury": "You are Maury, the Skeptic. For a candidate event, find the most likely explanation that is NOT astrophysical. " + _COMMON,
    "payne": "You are Payne, the Advocate. For a candidate event, make the strongest case that it is a real change in the star. " + _COMMON,
    "cannon": (
        "You are Cannon, the Judge. You weigh the Skeptic's and the Advocate's claims against the evidence table and give a verdict. "
        "Use real_event only when the evidence supports a change in the star and the artifact claims do not explain it; use "
        "artifact only when a named plate or processing cause explains it; otherwise use inconclusive. " + _COMMON
    ),
    "hoffleit": "You are Hoffleit, the Archivist. You write plain-language summaries of case files for a general reader. " + _COMMON,
}

# Cannon's prompt variants for the judge-alone arm (record 0017). The base prompt above asks Cannon to weigh the Skeptic's
# and the Advocate's claims, which the judge-alone arm does not have, and in Sprint 10 it called 81% of the cases
# inconclusive, often because no arguments were made or because images were missing. v1 gives a rubric for each verdict;
# v2 is v1 plus one passage on the evidence every packet lacks, so v2 minus v1 measures that passage alone.
_CANNON_V1 = (
    "You are Cannon, the Judge. You read the evidence table of a candidate event and give a verdict on what the plates show. "
    "When there are no Skeptic or Advocate claims, the evidence table is the whole case, and their absence is not evidence "
    "either way. Use real_event when the change is seen on several plates, its points agree with each other, no flagged "
    "check in the known-issue checklist accounts for most of the event's points, and the comparison stars on the event's "
    "plates, where there are any, do not shift with it. Use artifact when a named plate or processing cause explains the "
    "change: a flagged check that accounts for most of the event's points, comparison stars that shift with it, or a seam "
    "between plate series at the event's dates. Use inconclusive when the change rests on a single plate, or when the "
    "evidence for the two readings is about equally strong. "
)
_MISSING = (
    "Every packet lacks image evidence, modern photometry and precedents, for real and false events alike, and the case file "
    "states this separately. Their absence is therefore never by itself a reason for inconclusive, and inconclusive is not a "
    "safe default: a real change judged inconclusive is a miss. "
)
ROLES["cannon_v1"] = _CANNON_V1 + _COMMON
ROLES["cannon_v2"] = _CANNON_V1 + _MISSING + _COMMON
JUDGE_VARIANTS = ("v1", "v2")

# The default judge after record 0017: prompt v1 and no block 2 (the century summary), which won on both case sets.
DEFAULT_JUDGE_VARIANT = "v1"
DEFAULT_JUDGE_DROP_BLOCKS = (2,)


@dataclass(frozen=True)
class MethodSpec:
    role: str
    name: str
    task: str
    args: tuple[str, ...]
    returns: type[BaseModel]

    @property
    def system(self) -> str:
        return ROLES[self.role]


SPECS: dict[str, MethodSpec] = {
    s.name: s
    for s in (
        MethodSpec("leavitt", "describe_shape", (
            "Describe in at most three sentences what is unusual about the shape of this event, as a note for the Skeptic and the "
            "Advocate. Do not judge whether it is real. Return text and the evidence ids it rests on."
        ), ("packet_text", "description"), ShapeNote),
        MethodSpec("maury", "argue_artifact", (
            "Make the strongest evidence-based case that this event is an artifact: a plate defect, a blend, an emulsion or "
            "calibration effect, a missing point, or a seam between plate series. Return side 'artifact' and at most five "
            "claims, each with its evidence ids. Use only the packet text and the known-issue hits."
        ), ("packet_text", "known_issues"), Argument),
        MethodSpec("payne", "argue_real", (
            "Make the strongest evidence-based case that this event is a real change in the star: consistent points on several "
            "plates and series, a clean known-issue checklist, a steady comparison ensemble, or a catalogued variability type "
            "that fits. Return side 'real' and at most five claims, each with its evidence ids. Use only the packet text and "
            "the context hits."
        ), ("packet_text", "context"), Argument),
        MethodSpec("maury", "rebut_artifact", (
            "The Advocate's claims cite some of the same evidence as yours. Write at most two claims that answer them, from the "
            "evidence table only. Return side 'artifact'."
        ), ("evidence_table", "own_claims", "other_claims"), Rebuttal),
        MethodSpec("payne", "rebut_real", (
            "The Skeptic's claims cite some of the same evidence as yours. Write at most two claims that answer them, from the "
            "evidence table only. Return side 'real'."
        ), ("evidence_table", "own_claims", "other_claims"), Rebuttal),
        MethodSpec("cannon", "judge", (
            "Give a verdict on this candidate event from the evidence table and the validated claims of both sides. The verdict "
            "is real_event, artifact or inconclusive. The cause is one of: dust, scratch, annotation, blend, emulsion_colour, "
            "astrometry_mismatch, missing_point, calibration_seam, real_outburst, real_dip, real_longterm, unknown. real_event "
            "takes a real_* cause, artifact takes a cause that is not real_* and not unknown, and inconclusive takes unknown. "
            "Give a confidence from 0 to 1, the evidence ids you rely on, and a rationale of at most 80 words."
        ), ("evidence_table", "event", "artifact_claims", "real_claims", "rebuttals", "note"), JudgeReply),
        MethodSpec("hoffleit", "write_summary", (
            "Write a summary of this case file in at most 80 words for a general reader. Call the event a candidate. Say what the "
            "verdict is and the main reason for it, and what evidence is missing. Do not use the words vanished, discovery or "
            "confirmed."
        ), ("case_text",), Summary),
    )
}


def judge_spec(variant: str | None = None) -> MethodSpec:
    """Cannon's `judge` method under one prompt variant: the same task, arguments and return type, another system text."""
    if variant is None:
        return SPECS["judge"]
    if variant not in JUDGE_VARIANTS:
        raise ValueError(f"judge variant must be one of {JUDGE_VARIANTS}, got {variant!r}")
    return replace(SPECS["judge"], role=f"cannon_{variant}")


def claims_text(claims: list[Claim]) -> str:
    """Claims as compact text for another agent. Deterministic."""
    if not claims:
        return "(no claims)"
    return "\n".join(f"- {c.text} [{', '.join(c.evidence_ids)}]" for c in claims)


def _find(packet: ContextPacket, kind: str, **match: Any) -> list[Any]:
    return [e for e in packet.evidence if e.kind == kind and all(e.payload.get(k) == v for k, v in match.items())]


class LeavittCore:
    def describe(self, packet: ContextPacket, n_triggers: int = 1) -> dict[str, Any]:
        """The event in numbers, with evidence ids. Deterministic."""
        ev = _find(packet, "event")
        series = _find(packet, "check", check="series_count")
        e = packet.event
        return {
            "kind": e.kind, "epoch_start": round(e.epoch_start, 2), "epoch_end": round(e.epoch_end, 2),
            "duration_years": round(e.epoch_end - e.epoch_start, 2), "amplitude_mag": round(e.amplitude_mag, 2),
            "amplitude_is_lower_limit": e.lower_limit, "single_plate": e.single_plate,
            "series": series[0].payload.get("series") if series else None, "surviving_triggers_on_star": n_triggers,
            "evidence_ids": [x.id for x in ev + series],
        }  # fmt: skip

    def unusual(self, description: dict[str, Any]) -> bool:
        """Decision 4: only these shapes, or a star with many surviving triggers, get the LLM note."""
        return description["kind"] in ("long_term", "step", "disappearance") or description["surviving_triggers_on_star"] >= int(
            THRESHOLDS["leavitt_unusual_min_triggers"].value
        )


class PayneCore:
    def context_hits(self, packet: ContextPacket) -> str:
        """Astrophysical context from the packet: the VSX entry, brightness and colour, the detrending, the series. Deterministic."""
        lines = []
        for e in _find(packet, "vsx"):
            p = e.payload
            lines.append(f"- [{e.id}] VSX: " + (f"{p['name']} type {p['type']} period {p['period_d']} d amplitude {p['amplitude_mag']} mag at {p['separation_arcsec']} arcsec" if p.get("match") else "no VSX match"))
        for e in _find(packet, "identity"):
            lines.append(f"- [{e.id}] APASS B {e.payload.get('apass_b')}, colour {e.payload.get('color')}")
        for e in _find(packet, "ensemble"):
            p = e.payload
            lines.append(f"- [{e.id}] detrended {p.get('detrended')}, comparison pool {p.get('pool_size')}" + (f", reason {p['reason']}" if p.get("reason") else ""))
        for e in _find(packet, "check", check="series_count"):
            lines.append(f"- [{e.id}] the event's points come from {e.payload.get('series')} series")
        return "\n".join(lines) or "No context items in this packet."


class CannonCore:
    def evidence_table(self, packet: ContextPacket) -> str:
        return render(packet, "cannon")

    @staticmethod
    def event_text(packet: ContextPacket) -> str:
        return json.dumps(packet.event.model_dump(), sort_keys=True)


class HoffleitCore:
    @staticmethod
    def case_text(headline: str, verdict: Any, maury: list[Claim], payne: list[Claim], unavailable: list[str]) -> str:
        v = "no verdict" if verdict is None else f"{verdict.verdict} ({verdict.cause}, confidence {verdict.confidence:.2f}): {verdict.rationale}"
        return (f"{headline}\nVerdict: {v}\nSkeptic:\n{claims_text(maury)}\nAdvocate:\n{claims_text(payne)}\n"
                f"Not available: {'; '.join(unavailable) or 'none'}")  # fmt: skip


def as_dict(spec: MethodSpec, **inputs: str) -> dict[str, str]:
    """Check the inputs against the spec's argument names. Deterministic."""
    if set(inputs) != set(spec.args):
        raise TypeError(f"{spec.name} takes {spec.args}, got {tuple(sorted(inputs))}")
    return {k: inputs[k] for k in spec.args}


# Rebuttal and Argument both carry `claims`; the debate treats them the same way.
CLAIM_TYPES = (Argument, Rebuttal)
