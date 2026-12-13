"""Hoffleit's deterministic part: the case file and the review queue (plan 11.3, spec S9 R5, R6).

A case file is built from the debate's result by code. The only model text in it is the arguments, Cannon's
rationale and the summary, and each of those has passed the validator or a forbidden-word check. The headline is
built from fields.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from computers import __version__
from computers.crew.debate import DebateResult, headline_for
from computers.crew.schemas import CaseFile, PolicyEvent
from computers.crew.validate import FORBIDDEN

__all__ = ["NOT_YET_AVAILABLE", "append_review_queue", "build_case", "to_markdown", "write_case"]

NOT_YET_AVAILABLE = [
    "the century lightcurve plot, raw and detrended (plan 11.3 item 2)",
    "the blink comparator for the event plates (item 3)",
    "the plate jacket photo and handwriting (item 8)",
]


def _clean_summary(text: str) -> tuple[str, PolicyEvent | None]:
    hit = [w for w in FORBIDDEN if re.search(rf"\b{w}\b", text, re.IGNORECASE)]
    if not hit:
        return text, None
    return "(summary withheld: it used a forbidden word)", PolicyEvent(rule="summary_forbidden_word", detail=f"summary used {', '.join(hit)}; withheld")


def build_case(
    res: DebateResult, *, base: str, reference: bool, snapshot_digest: str, model: str, provider: str, arm: str = "full"
) -> CaseFile:
    pk = res.packet
    summary, ev = _clean_summary(res.summary) if res.summary else ("", None)
    events = list(res.policy_events) + ([ev] if ev else [])
    calls = [{k: r.get(k) for k in ("method", "cache_key", "hit", "tokens_in", "tokens_out", "cost_usd", "status", "cost_source")} for r in res.calls]
    prov = {
        "snapshot_digest": snapshot_digest, "code_version": __version__, "packet_version": pk.packet_version, "base": base,
        "model": model, "provider": provider, "arm": arm, "calls": calls, "n_calls": len(calls),
        "tokens_in": sum(int(c["tokens_in"] or 0) for c in calls), "tokens_out": sum(int(c["tokens_out"] or 0) for c in calls),
        "cost_usd": round(sum(float(c["cost_usd"] or 0) for c in calls), 6),
        "rebuttal_written": res.maury_rebuttal is not None, "token_estimate": pk.token_estimate, "packet_cuts": list(pk.cuts),
    }  # fmt: skip

    def claims(v: Any) -> list:
        return list(v.argument.claims) if v is not None else []

    return CaseFile(
        candidate_id=pk.candidate_id, reference=reference, base=base, headline=headline_for(pk, res.verdict, reference=reference),
        star=pk.star, event=pk.event, description=res.description, shape_note=res.shape_note, evidence=list(pk.evidence),
        maury=claims(res.maury), payne=claims(res.payne), maury_rebuttal=claims(res.maury_rebuttal), payne_rebuttal=claims(res.payne_rebuttal),
        rebuttal_written=res.maury_rebuttal is not None, removed=res.removed(), reported=res.reported(), verdict=res.verdict,
        policy_events=events, summary=summary, provenance=prov, unavailable=list(pk.unavailable),
        not_yet_available=list(NOT_YET_AVAILABLE), failure=res.failure,
    )  # fmt: skip


def _claim_lines(claims: list) -> list[str]:
    return [f"- {c.text} [{', '.join(c.evidence_ids)}]" for c in claims] or ["- (none)"]


def to_markdown(case: CaseFile) -> str:
    """The case file for a reader, in the order of plan 11.3. Removed claims are struck through."""
    v = case.verdict
    lines = [
        f"# {case.headline}", "",
        "*A candidate, not a result. The verdict below has not been reviewed by a person, and is not scored against gold labels.*", "",
    ]  # fmt: skip
    if case.failure:
        lines += [f"**The debate did not finish:** {case.failure}", ""]
    if case.summary:
        lines += ["## Summary", "", case.summary, ""]
    d = case.description
    lines += [
        "## The event", "",
        (f"{d['kind']} from {d['epoch_start']} to {d['epoch_end']} ({d['duration_years']} years), amplitude "
         f"{'at least ' if d['amplitude_is_lower_limit'] else ''}{d['amplitude_mag']} mag, on {d['series']} plate series, "
         f"{d['surviving_triggers_on_star']} surviving L1 trigger(s) on this star [{', '.join(d['evidence_ids'])}]."), "",
    ]  # fmt: skip
    if case.shape_note:
        lines += [f"Leavitt's note: {case.shape_note.text} [{', '.join(case.shape_note.evidence_ids)}]", ""]
    lines += ["## Not available yet", ""] + [f"- {x}" for x in case.unavailable + case.not_yet_available] + [""]
    lines += ["## Evidence", "", "| Id | Block | Kind | Fact |", "|---|---|---|---|"]
    lines += [f"| {e.id} | {e.block} | {e.kind} | `{json.dumps(e.payload, sort_keys=True, separators=(',', ':'))}` |" for e in case.evidence]
    if case.provenance.get("arm") == "judge":
        lines += ["", "*The verdict was made by Cannon alone on the evidence table. The two arguments below were written for the reader; Cannon did not see them (Sprint 10, record 0013).*"]
    lines += ["", "## The argument against: Maury, the Skeptic", ""] + _claim_lines(case.maury)
    lines += ["", "## The argument for: Payne, the Advocate", ""] + _claim_lines(case.payne)
    if case.rebuttal_written:
        lines += ["", "## Rebuttals", "", "Maury:"] + _claim_lines(case.maury_rebuttal) + ["", "Payne:"] + _claim_lines(case.payne_rebuttal)
    else:
        lines += ["", "No rebuttals: the two sides cited no evidence in common."]
    if case.removed:
        lines += ["", "## Claims the validator removed", ""]
        lines += [f"- ({r.side}) ~~{r.text}~~ [{', '.join(r.evidence_ids)}]. Reason: {r.reason}" for r in case.removed]
    if case.reported:
        lines += ["", "## Flagged by report-only checks (kept)", ""]
        lines += [f"- ({r.side}) {r.text} [{', '.join(r.evidence_ids)}]. Flag: {r.reason}" for r in case.reported]
    lines += ["", "## Verdict: Cannon, the Judge", ""]
    if v is None:
        lines.append("No verdict.")
    else:
        lines += [f"**{v.verdict}**, cause **{v.cause}**, confidence {v.confidence:.2f}.", "", v.rationale, "", f"Relied on: {', '.join(v.evidence_ids) or '(none)'}"]
    if case.policy_events:
        lines += ["", "## Rules that changed the verdict", ""] + [f"- {p.rule}: {p.detail}" for p in case.policy_events]
    p = case.provenance
    lines += [
        "", "## Provenance", "",
        f"- Snapshot {p['snapshot_digest']}, code {p['code_version']}, packet {p['packet_version']}, base {p['base']}",
        f"- Model {p['model']} via {p['provider']}: {p['n_calls']} calls, {p['tokens_in']} tokens in and {p['tokens_out']} out, ${p['cost_usd']:.4f}",
        "- Calls: " + "; ".join(f"{c['method']} {str(c['cache_key'])[:12]}{' (cache)' if c['hit'] else ''}" for c in p["calls"]),
    ]  # fmt: skip
    return "\n".join(lines) + "\n"


def write_case(case: CaseFile, directory: str | os.PathLike[str]) -> tuple[Path, Path]:
    d = Path(directory)
    d.mkdir(parents=True, exist_ok=True)
    j, m = d / f"{case.candidate_id}.json", d / f"{case.candidate_id}.md"
    j.write_text(case.model_dump_json(indent=1) + "\n")
    m.write_text(to_markdown(case))
    return j, m


def append_review_queue(case: CaseFile, path: str | os.PathLike[str], l2_score: float | None) -> bool:
    """Queue an inconclusive verdict of a budget-selected candidate for the review UI (R6). Returns whether it was queued."""
    if case.reference or case.verdict is None or case.verdict.verdict != "inconclusive":
        return False
    row = {"candidate_id": case.candidate_id, "ref_number": case.star.ref_number, "tile": case.star.tile, "l2_score": l2_score,
           "event": case.event.kind, "verdict": case.verdict.verdict, "rationale": case.verdict.rationale, "base": case.base}  # fmt: skip
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    existing = {json.loads(x)["candidate_id"] + "|" + json.loads(x)["base"] for x in p.read_text().splitlines()} if p.exists() else set()
    if f"{case.candidate_id}|{case.base}" in existing:
        return False
    with open(p, "a") as f:
        f.write(json.dumps(row) + "\n")
    return True
