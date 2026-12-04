"""The deterministic claim validator (plan 8.3 step 4, spec S8 R4).

A claim stays only if it cites at least one evidence id and every id it cites is in the
packet. The text of a kept claim is never changed. An argument with nothing left is an empty
argument, not an error: it is information about the path that produced it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal

from computers.crew.schemas import Argument, Claim, ContextPacket, Rebuttal

__all__ = ["FORBIDDEN", "KIND_WORDS", "SPRINT8", "Checks", "Removed", "ValidationResult", "kind_mismatch", "ungrounded_numbers", "validate"]

FORBIDDEN = ("vanished", "discovery", "discovered", "confirmed")  # plan 11.5: a candidate until an astronomer says otherwise
# Words that name an event kind, mapped to the trigger kinds of L1.
KIND_WORDS = {
    "outburst": "outburst", "flare": "outburst", "brightening": "outburst", "nova": "outburst",
    "dip": "dip", "fade": "long_term", "fading": "long_term", "long-term": "long_term", "long term": "long_term",
    "step": "step", "disappearance": "disappearance", "disappears": "disappearance",
}  # fmt: skip
_NUMBER = re.compile(r"(?<![\w.])(?<!E-)[-+]?\d+(?:\.\d+)?(?![\w.])")
Mode = Literal["off", "report", "remove"]


@dataclass(frozen=True)
class Checks:
    """Which extra checks run, and whether they remove claims or only report them (decision 6).

    `forbidden_words` reports by default: on the 105 claims of the Sprint 8 live run all 5 hits were careful
    negations ("cannot be confirmed", "a candidate, not a discovery"), so removing them would cost good claims and
    catch nothing (record 0012). Public text is protected elsewhere: headlines are built from fields, and a summary
    that uses one of the words is withheld.
    """

    forbidden_words: Mode = "report"
    numeric: Mode = "report"
    kind: Mode = "report"


SPRINT8 = Checks(forbidden_words="off", numeric="off", kind="off")


def _numbers_in(obj: Any) -> list[float]:
    if isinstance(obj, bool) or obj is None:
        return []
    if isinstance(obj, int | float):
        return [float(obj)]
    if isinstance(obj, str):
        return [float(m) for m in _NUMBER.findall(obj)]
    if isinstance(obj, dict):
        return [x for v in obj.values() for x in _numbers_in(v)]
    if isinstance(obj, list | tuple):
        return [x for v in obj for x in _numbers_in(v)]
    return []


def ungrounded_numbers(packet: ContextPacket, claim: Claim) -> list[str]:
    """Numbers in a claim (two or more digits, or with a decimal point) that no cited evidence item holds at the precision written.

    A number is grounded by a value of the same size, rounded to the decimals written, or by its absolute value
    ("0.5 mag fainter" is grounded by an offset of -0.5).
    """
    cited = [e for e in packet.evidence if e.id in claim.evidence_ids]
    values = [v for e in cited for v in _numbers_in(e.payload)]
    out = []
    for tok in _NUMBER.findall(claim.text.replace(",", "")):
        digits = tok.lstrip("+-")
        if "." not in digits and len(digits) < 2:
            continue
        dec = len(digits.split(".")[1]) if "." in digits else 0
        x = float(tok)
        if not any(round(v, dec) == round(x, dec) or round(abs(v), dec) == round(abs(x), dec) for v in values):
            out.append(tok)
    return out


def kind_mismatch(packet: ContextPacket, claim: Claim) -> str | None:
    """The event kind a claim names when it names a different one from the packet's and not the packet's own."""
    text = claim.text.lower()
    named = {k for w, k in KIND_WORDS.items() if re.search(rf"\b{re.escape(w)}\b", text)}
    own = packet.event.kind
    if named and own not in named:
        return min(named)
    return None


@dataclass(frozen=True)
class Removed:
    claim: Claim
    reason: str  # "no_evidence_ids" or "unknown_evidence_id: E-999"


@dataclass(frozen=True)
class ValidationResult:
    argument: Argument | Rebuttal
    removed: tuple[Removed, ...]
    reported: tuple[Removed, ...] = field(default=())  # what a report-only check would have removed

    @property
    def empty(self) -> bool:
        return not self.argument.claims

    @property
    def clean(self) -> bool:
        """True when nothing had to be removed and something is left."""
        return not self.removed and not self.empty


def validate(packet: ContextPacket, argument: Argument | Rebuttal, *, checks: Checks | None = None) -> ValidationResult:
    """Keep the claims that cite only packet ids and pass the checks; report what report-only checks would remove.

    The default (`Checks()`) is the Sprint 9 default: unknown or missing ids remove; forbidden words, numbers and event
    kind only report. `SPRINT8` is the Sprint 8 validator.
    """
    checks = checks or Checks()
    known = packet.ids()
    kept: list[Claim] = []
    removed: list[Removed] = []
    reported: list[Removed] = []
    for c in argument.claims:
        if not c.evidence_ids:
            removed.append(Removed(c, "no_evidence_ids"))
            continue
        bad = [i for i in c.evidence_ids if i not in known]
        if bad:
            removed.append(Removed(c, f"unknown_evidence_id: {', '.join(bad)}"))
            continue
        drop = False
        if checks.forbidden_words != "off":
            hit = [w for w in FORBIDDEN if re.search(rf"\b{w}\b", c.text, re.IGNORECASE)]
            if hit:
                r = Removed(c, f"forbidden_word: {', '.join(hit)}")
                (removed if checks.forbidden_words == "remove" else reported).append(r)
                drop = checks.forbidden_words == "remove"
        if checks.numeric != "off" and not drop:
            nums = ungrounded_numbers(packet, c)
            if nums:
                r = Removed(c, f"ungrounded_number: {', '.join(nums)}")
                (removed if checks.numeric == "remove" else reported).append(r)
                drop = drop or checks.numeric == "remove"
        if checks.kind != "off" and not drop:
            k = kind_mismatch(packet, c)
            if k:
                r = Removed(c, f"kind_mismatch: claim says {k}, the event is {packet.event.kind}")
                (removed if checks.kind == "remove" else reported).append(r)
                drop = checks.kind == "remove"
        if not drop:
            kept.append(c)
    return ValidationResult(type(argument)(side=argument.side, claims=kept), tuple(removed), tuple(reported))
