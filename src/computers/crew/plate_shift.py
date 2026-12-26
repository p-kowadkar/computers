"""Report the shared-plate-shift check before it rejects anything (plan 6.1, S10 follow-up).

The check is deterministic and lives in `l1.plate_shift`. This module only counts its hits on benchmark cases and
on the patrol's case files, so a decision to turn it into a kill reason can be made from the numbers.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from computers.crew import l3bench as B
from computers.crew.packet import shared_shift_hits
from computers.crew.schemas import CaseFile

__all__ = ["patrol_shift", "report"]


def patrol_shift(data_dir: str | Path, *, base: str = "nooa") -> dict[str, Any]:
    case_dir = Path(data_dir) / "gold" / "case_files" / base
    rows = []
    for p in sorted(case_dir.glob("*.json")):
        case = CaseFile.model_validate_json(p.read_text())
        hits = shared_shift_hits(case.packet) if hasattr(case, "packet") else shared_shift_hits(_packet_of(case))
        rows.append({"candidate_id": case.candidate_id, "ref_number": case.star.ref_number, "tile": case.star.tile,
                     "event_kind": case.event.kind, "verdict": case.verdict.verdict if case.verdict else None,
                     "hits": list(hits)})  # fmt: skip
    hit = [r for r in rows if r["hits"]]
    return {"base": base, "candidates": len(rows), "hit_cases": len(hit),
            "hit_plates": sum(len(r["hits"]) for r in hit), "hits": hit}  # fmt: skip


def _packet_of(case: CaseFile) -> Any:
    """Old case files did not store a ContextPacket; reconstruct the evidence-only view the check needs."""
    from computers.crew.schemas import ContextPacket

    return ContextPacket(candidate_id=case.candidate_id, star=case.star, event=case.event,
                         evidence=list(case.evidence), mode="lightcurve_only", packet_version="v1",
                         unavailable=list(case.unavailable))


def report(data_dir: str | Path, *, case_paths: list[str | Path] | None = None, base: str = "nooa") -> dict[str, Any]:
    data_dir = Path(data_dir)
    if case_paths is None:
        case_paths = [data_dir / "gold" / "l3bench" / B.VERSION / "cases.json"]
        confirm = data_dir / "gold" / "l3bench" / f"{B.VERSION}-seed1" / "cases.json"
        if confirm.is_file():
            case_paths.append(confirm)
    sets = {}
    for p in case_paths:
        p = Path(p)
        if p.is_file():
            sets[str(p)] = B.shift_summary(B.load_cases(p))
    return {"case_sets": sets, "patrol": patrol_shift(data_dir, base=base)}
