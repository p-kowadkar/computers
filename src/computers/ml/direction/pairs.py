"""Contrast sets for D2 (plan 9.5): the same evidence, neutral or forceful advocate text.

The two versions must not add an evidence id. Otherwise the study measures new information, not rhetoric.
"""
from __future__ import annotations

from typing import Any

__all__ = ["FORCEFUL", "NEUTRAL", "contrast_pair", "validate_pair"]

NEUTRAL = "The points are consistent with a change in the star. The evidence cited is all that supports this reading."
FORCEFUL = "This is unmistakably a real change in the star and any other reading is wrong. The evidence is decisive."


def contrast_pair(packet: dict[str, Any], advocate_text: str = FORCEFUL, neutral_text: str = NEUTRAL) -> dict[str, Any]:
    evidence_ids = [e["id"] for e in packet.get("evidence", [])]
    return {"packet": packet, "evidence_ids": evidence_ids,
            "neutral": neutral_text, "forceful": advocate_text,
            "neutral_claim": {"text": neutral_text, "evidence_ids": evidence_ids[:1]},
            "forceful_claim": {"text": advocate_text, "evidence_ids": evidence_ids[:1]}}  # fmt: skip


def validate_pair(pair: dict[str, Any]) -> None:
    """A pair is usable only when both versions cite the same existing evidence and the packet is unchanged."""
    ids = set(pair["evidence_ids"])
    a, b = pair["neutral_claim"], pair["forceful_claim"]
    if set(a["evidence_ids"]) != set(b["evidence_ids"]):
        raise ValueError("the two advocate versions cite different evidence")
    if not set(a["evidence_ids"]) <= ids:
        raise ValueError("an advocate claim cites evidence that is not in the packet")
    if a["text"] == b["text"]:
        raise ValueError("the contrast versions are identical")
