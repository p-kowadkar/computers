"""The dataset card for a teacher build (plan 9.4, S13). It states what is missing, not just what exists."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from computers.ml.verdict_distill.dataset import Example, summarise
from computers.ml.verdict_distill.format import length_summary

__all__ = ["card_text"]


def card_text(examples: list[Example], *, teacher: dict[str, Any] | None = None, verification: dict[str, Any] | None = None,
              snapshot_digest: str = "", token_lengths: list[int] | None = None, tokenizer_name: str = "") -> str:  # fmt: skip
    s = summarise(examples)
    lines = [
        "# Data card: verdict distillation v1 (Cannon's teacher dataset)",
        "",
        "Plan 9.4, Sprint 13. Context packets with the truth that is known and the teacher's filtered verdict.",
        f"Snapshot: `{snapshot_digest or 'unknown'}`. Code: see the run report.",
        "",
        "## Composition",
        "",
        f"- {s['examples']} examples: {s['by_truth']}.",
        f"- Sources: {s['by_source']}. Causes: {s['by_cause']}.",
        f"- Splits by tile: {s['by_split']} (M44 train, T CrB validation, Tabby test when packets exist).",
        f"- Image evidence present for {s['with_image_evidence']} examples. Injected examples omit block 5: a planted lightcurve cannot fake a plate image.",
        "",
        "## Truth",
        "",
        "- `real`: planted signals recovered by L1, and VSX-matched variables with the catalog entry removed from the packet.",
        "- `artifact`: a cutout labelled as a defect by a person, mapped to a named schema cause. `edge` and `other` are skipped.",
        "- `not_real`: constant-star false triggers. `artifact` or `inconclusive` is accepted; `real_event` is not.",
        "- `unknown`: patrol candidates. Any schema-valid teacher verdict is accepted, so this class can supply `inconclusive`.",
        "",
    ]
    if teacher:
        lines += [
            "## Teacher pass",
            "",
            (f"- Model `{teacher.get('model')}` via `{teacher.get('provider')}`, base `{teacher.get('base')}`, prompt `{teacher.get('prompt')}`, "
             f"blocks removed {teacher.get('packet_blocks_removed')}."),
            f"- {teacher.get('accepted')} of {teacher.get('examples')} replies accepted. Rejection reasons: {teacher.get('reasons')}.",
            (f"- Calls {teacher.get('calls')}, cache hits {teacher.get('cache_hits')}, tokens {teacher.get('tokens_in')} in and "
             f"{teacher.get('tokens_out')} out, cost ${teacher.get('cost_usd')} of a ${teacher.get('cap_usd')} cap."),
            "",
        ]
    else:
        lines += ["## Teacher pass", "", "Not run in this build.", ""]
    lines += ["## Human verification", ""]
    if verification and verification.get("verified"):
        lines.append(f"A person checked {verification['checked']} examples. Teacher error rate "
                     f"{100 * verification['teacher_error_rate']:.1f}% (verdict), cause agreement when the verdict agreed "
                     f"{verification.get('teacher_cause_agreement_when_verdict_agreed')}. By truth: {verification.get('by_truth')}.")
    else:
        lines.append("Not measured. `teacher-sample` writes 200 rows with empty human fields; `teacher-score` refuses to call the "
                     "error rate measured until a person fills them.")
    if token_lengths is not None:
        summary = length_summary(token_lengths)
        lines += ["", "## Lengths", "", f"{summary}, counted with {tokenizer_name or 'a character estimate, not a tokenizer'}."]
    lines += [
        "",
        "## Limits",
        "",
        "- The dataset is not balanced until the owner's gold labels supply artifact packets.",
        "- `unknown` examples teach the teacher's judgement, not truth. They are not gold.",
        "- The test tile is held out. A student evaluated on validation is not evaluated on Tabby.",
        "- The teacher's confidence is not a calibrated probability.",
        "",
    ]
    return "\n".join(lines)


def write_card(path: str | Path, examples: list[Example], **kwargs: Any) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(card_text(examples, **kwargs))


def verification_json(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text())
