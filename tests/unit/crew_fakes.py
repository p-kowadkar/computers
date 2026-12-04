"""A scripted model for crew tests: it answers each request by the schema it asks for and the role in the system prompt."""
from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any


def arg(side: str, *claims: tuple[str, list[str]]) -> dict:
    return {"side": side, "claims": [{"text": t, "evidence_ids": ids} for t, ids in claims]}


DEFAULT = {
    "ShapeNote": {"text": "A slow change across several decades.", "evidence_ids": ["E-002"]},
    "Argument/maury": arg("artifact", ("Plate offsets vary on the event's plates.", ["E-001", "E-002"])),
    "Argument/payne": arg("real", ("The points span several series.", ["E-002"])),
    "Rebuttal/maury": arg("artifact", ("The series overlap does not rule out a seam.", ["E-002"])),
    "Rebuttal/payne": arg("real", ("The ensemble is steady on these plates.", ["E-001"])),
    "JudgeReply": {"verdict": "inconclusive", "cause": "unknown", "confidence": 0.4, "evidence_ids": ["E-001"], "rationale": "Both sides are thin."},
    "Summary": {"text": "A candidate dip; the crew could not decide, and image evidence is missing."},
}


def key_of(payload: dict) -> str:
    name = ((payload.get("response_format") or {}).get("json_schema") or {}).get("name", "")
    system = next((m["content"] for m in payload["messages"] if m["role"] == "system"), "")
    if name in ("Argument", "Rebuttal"):
        return f"{name}/{'maury' if 'Maury' in system else 'payne'}"
    return name


class Scripted:
    """`replies` maps a key (see `key_of`) to a reply dict, a list of reply dicts (used in turn), or a callable(payload) -> dict."""

    def __init__(self, replies: dict[str, Any] | None = None, cost: float = 0.001) -> None:
        self.replies = {**DEFAULT, **(replies or {})}
        self.calls: list[dict] = []
        self.cost = cost

    def post(self, url: str, headers: Any, payload: Any, timeout: float) -> tuple[int, Any]:
        payload = json.loads(json.dumps(payload))
        k = key_of(payload)
        self.calls.append({"key": k, "payload": payload})
        r = self.replies.get(k)
        if isinstance(r, list):
            r = r.pop(0) if len(r) > 1 else r[0]
        if callable(r):
            r = r(payload)
        if isinstance(r, Exception):
            raise r
        if isinstance(r, tuple):  # a raw (status, body)
            return r
        text = r if isinstance(r, str) else json.dumps(r)
        return 200, {"choices": [{"message": {"content": text}}], "usage": {"prompt_tokens": 500, "completion_tokens": 60, "cost": self.cost}}

    def order(self) -> list[str]:
        return [c["key"] for c in self.calls]


Reply = Callable[[dict], dict]
