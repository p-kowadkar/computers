"""The teacher dataset's plain format and filters (plan 9.4, S13).

An example is a context packet (a plain dict) plus what is known about its truth. This module deliberately knows
nothing about the crew's classes, so `ml/` imports only `data` and `l1` at runtime. The teacher runner in
`crew/teacher.py` converts the dict back to a `ContextPacket` and calls the model.
"""
from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

__all__ = [
    "CAUSES",
    "REAL_CAUSES",
    "TRUTHS",
    "Example",
    "FilterResult",
    "assign_split",
    "check_reply",
    "load_examples",
    "save_examples",
    "shape_errors",
    "summarise",
]

TRUTHS = ("real", "artifact", "not_real", "unknown")
REAL_CAUSES = frozenset({"real_outburst", "real_dip", "real_longterm"})
CAUSES = frozenset({"dust", "scratch", "annotation", "blend", "emulsion_colour", "astrometry_mismatch", "missing_point",
                    "calibration_seam", "real_outburst", "real_dip", "real_longterm", "unknown"})  # fmt: skip
Truth = Literal["real", "artifact", "not_real", "unknown"]


@dataclass(frozen=True)
class Example:
    example_id: str
    packet: dict[str, Any]
    truth: Truth
    cause: str | None
    source: str  # injected, known_variable, constant, gold, patrol
    tile: str
    ref_number: int
    family: str = ""
    image_evidence: bool = False
    split: str = "train"
    evidence_table: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"example_id": self.example_id, "packet": self.packet, "truth": self.truth, "cause": self.cause,
                "source": self.source, "tile": self.tile, "ref_number": self.ref_number, "family": self.family,
                "image_evidence": self.image_evidence, "split": self.split, "evidence_table": self.evidence_table}  # fmt: skip

    @classmethod
    def from_dict(cls, row: dict[str, Any]) -> Example:
        return cls(row["example_id"], row["packet"], row["truth"], row.get("cause"), row["source"], row["tile"],
                   int(row["ref_number"]), row.get("family", ""), bool(row.get("image_evidence", False)), row["split"],
                   row.get("evidence_table", ""))


@dataclass(frozen=True)
class FilterResult:
    accepted: bool
    reason: str


def assign_split(tile: str) -> str:
    """By tile, never by star: M44 trains, T CrB validates, Tabby tests. Unknown tiles are refused."""
    if tile == "m44":
        return "train"
    if tile == "tcrb":
        return "validation"
    if tile == "tabby":
        return "test"
    raise ValueError(f"unknown tile {tile!r}: the split is by tile and only m44, tcrb and tabby exist")


def packet_ids(packet: dict[str, Any]) -> set[str]:
    return {str(e["id"]) for e in packet.get("evidence", [])}


def shape_errors(example: Example, reply: dict[str, Any] | None) -> list[str]:
    """Schema, evidence and rationale problems, independent of the truth. Empty means a usable reply."""
    if not isinstance(reply, dict):
        return ["no_reply"]
    verdict, cause = reply.get("verdict"), reply.get("cause")
    if verdict not in ("real_event", "artifact", "inconclusive"):
        return [f"bad_verdict: {verdict}"]
    if cause not in CAUSES:
        return [f"bad_cause: {cause}"]
    if verdict == "real_event" and cause not in REAL_CAUSES:
        return ["class_cause: real_event needs a real_* cause"]
    if verdict == "artifact" and (cause in REAL_CAUSES or cause == "unknown"):
        return ["class_cause: artifact needs a named non-real cause"]
    if verdict == "inconclusive" and cause != "unknown":
        return ["class_cause: inconclusive takes unknown"]
    ids = reply.get("evidence_ids")
    if not isinstance(ids, list) or not ids:
        return ["no_evidence_ids"]
    unknown = [i for i in ids if i not in packet_ids(example.packet)]
    if unknown:
        return [f"unknown_evidence_ids: {','.join(map(str, unknown[:4]))}"]
    rationale = str(reply.get("rationale", ""))
    if len(rationale.split()) > 80:
        return ["rationale_over_80_words"]
    try:
        confidence = float(reply.get("confidence"))
    except (TypeError, ValueError):
        return ["confidence_not_a_number"]
    if not 0.0 <= confidence <= 1.0:
        return ["confidence_out_of_range"]
    return []


def check_reply(example: Example, reply: dict[str, Any] | None) -> FilterResult:
    """Why a teacher reply may enter the dataset. Every rejection has a named reason."""
    problems = shape_errors(example, reply)
    if problems:
        return FilterResult(False, problems[0])
    assert isinstance(reply, dict)  # shape_errors returned none
    verdict, cause = reply.get("verdict"), reply.get("cause")
    if example.truth == "real" and verdict != "real_event":
        return FilterResult(False, f"truth: real but teacher said {verdict}")
    if example.truth == "artifact" and (verdict != "artifact" or (example.cause and cause != example.cause)):
        return FilterResult(False, f"truth: artifact {example.cause} but teacher said {verdict}/{cause}")
    if example.truth == "not_real" and verdict == "real_event":
        return FilterResult(False, "truth: not real but teacher said real_event")
    return FilterResult(True, "accepted")


def save_examples(examples: Sequence[Example], path: str | Path) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w") as f:
        for e in examples:
            f.write(json.dumps(e.to_dict(), sort_keys=True, separators=(",", ":")) + "\n")


def load_examples(path: str | Path) -> list[Example]:
    return [Example.from_dict(json.loads(line)) for line in Path(path).read_text().splitlines() if line.strip()]


def summarise(examples: Iterable[Example]) -> dict[str, Any]:
    examples = list(examples)
    return {
        "examples": len(examples),
        "by_truth": dict(Counter(e.truth for e in examples)),
        "by_cause": dict(Counter(e.cause or "none" for e in examples)),
        "by_source": dict(Counter(e.source for e in examples)),
        "by_split": dict(Counter(e.split for e in examples)),
        "with_image_evidence": sum(e.image_evidence for e in examples),
    }
