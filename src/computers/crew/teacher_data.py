"""Build the teacher dataset's examples from the pipeline (plan 9.4, S13). No model call here.

Truth comes from three places: planted signals and catalogued variables (real), hand-labelled plate defects
(artifact), and constant-star false triggers (not real). Patrol candidates have unknown truth and are included
only so the teacher's own valid verdicts can teach the inconclusive class. Gold labels are the owner's; without
them the artifact class is empty and the data card says so.
"""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

from computers.crew import l3bench as B
from computers.crew.packet import render
from computers.crew.schemas import ContextPacket
from computers.ml.verdict_distill.dataset import Example, assign_split

__all__ = ["DEFECT_CAUSE", "build_examples", "gold_examples", "l3_examples", "patrol_examples", "write_examples"]

DEFECT_CAUSE = {"dust": "dust", "scratch": "scratch", "annotation": "annotation", "blend": "blend",
                "emulsion_flaw": "emulsion_colour"}  # edge and other have no named schema cause; they are skipped


def _id(source: str, key: str, truth: str, cause: str | None) -> str:
    return "T-" + hashlib.sha256(f"{source}|{key}|{truth}|{cause}".encode()).hexdigest()[:16]


def _packet_dict(packet: ContextPacket) -> dict[str, Any]:
    return packet.model_dump(mode="json")


def _table(packet: ContextPacket, image_evidence: bool) -> str:
    if not image_evidence:
        packet = packet.model_copy(update={"evidence": [e for e in packet.evidence if e.block != 5]})
    return render(packet, "cannon")


def l3_examples(data_dir: str | Path, *, per_family: int = 10, seed: int = 0) -> list[Example]:
    out = []
    for c in B.build_cases(data_dir, per_family=per_family, seed=seed):
        if c.group == "injected":
            truth, cause, source = "real", B.EXPECTED_CAUSE[c.family], "injected"
        elif c.group == "known_variable":
            if not c.real:
                continue  # a variable that cannot explain the event is dropped, never relabelled as not real
            truth, cause, source = "real", B.KIND_CAUSE.get(c.family), "known_variable"
        else:
            truth, cause, source = "not_real", None, "constant"
        out.append(Example(_id(source, c.case_id, truth, cause), _packet_dict(c.packet), truth, cause, source,
                           c.tile, c.ref_number, c.family, image_evidence=False, split=assign_split(c.tile),
                           evidence_table=_table(c.packet, image_evidence=False)))
    return out


def gold_examples(data_dir: str | Path) -> tuple[list[Example], dict[str, int]]:
    """Hand-labelled artifact packets. Returns (examples, counts of labels skipped by reason)."""
    from computers.crew import fleming
    from computers.data import silver

    data_dir = Path(data_dir)
    skipped: Counter[str] = Counter()
    path = silver.silver_path(data_dir, "labels", "gold")
    if not path.is_file():
        return [], {"no_gold_labels": 1}
    labels = [r for r in silver.read_table(path).to_pylist() if r["target_type"] == "cutout"]
    if not labels:
        return [], {"no_gold_labels": 1}
    plan_path = data_dir / "gold" / "review" / "cutout-plan-v1.json"
    cutouts_path = silver.silver_path(data_dir, "cutouts", "dev")
    if not plan_path.is_file() or not cutouts_path.is_file():
        return [], {"gold_without_cutout_plan": len(labels)}
    plan = { (p["exposure_id"], int(p["ref_number"])): p["reason"].split(":", 1)[1]
             for p in json.loads(plan_path.read_text())["items"] if p["reason"].startswith("candidate:") }  # fmt: skip
    by_cutout = {r["cutout_id"]: (r["exposure_id"], int(r["ref_number"])) for r in silver.read_table(cutouts_path).to_pylist()}
    wanted: dict[str, str] = {}
    for r in labels:
        if r["label"] != "defect":
            continue
        cause = DEFECT_CAUSE.get(r.get("defect_type") or "")
        if cause is None:
            skipped[f"defect_type_{r.get('defect_type') or 'missing'}"] += 1
            continue
        key = by_cutout.get(r["target_id"])
        cid = plan.get(key) if key is not None else None
        if cid is None:
            skipped["cutout_without_candidate"] += 1
            continue
        if cid in wanted and wanted[cid] != cause:
            skipped["conflicting_defect_labels"] += 1
            wanted.pop(cid, None)
            continue
        wanted[cid] = cause
    if not wanted:
        return [], dict(skipped)
    candidates = {c.packet.candidate_id: c for c in fleming.select(data_dir, n=1_000_000)}
    out = []
    for cid, cause in sorted(wanted.items()):
        cand = candidates.get(cid)
        if cand is None:
            skipped["candidate_not_in_patrol"] += 1
            continue
        out.append(Example(_id("gold", cid, "artifact", cause), _packet_dict(cand.packet), "artifact", cause, "gold",
                           cand.packet.star.tile, cand.packet.star.ref_number, cand.packet.event.kind,
                           image_evidence=True, split=assign_split(cand.packet.star.tile),
                           evidence_table=_table(cand.packet, image_evidence=True)))
    return out, dict(skipped)


def patrol_examples(data_dir: str | Path, *, limit: int = 0) -> list[Example]:
    if limit <= 0:
        return []
    from computers.crew.fleming import select

    out = []
    for c in select(data_dir, n=limit):
        out.append(Example(_id("patrol", c.packet.candidate_id, "unknown", None), _packet_dict(c.packet), "unknown", None,
                           "patrol", c.packet.star.tile, c.packet.star.ref_number, c.packet.event.kind,
                           image_evidence=False, split=assign_split(c.packet.star.tile),
                           evidence_table=_table(c.packet, image_evidence=False)))
    return out


def build_examples(data_dir: str | Path, *, per_family: int = 10, seed: int = 0, patrol: int = 0,
                   include_gold: bool = True) -> tuple[list[Example], dict[str, int]]:  # fmt: skip
    examples = l3_examples(data_dir, per_family=per_family, seed=seed)
    skipped: dict[str, int] = {}
    if include_gold:
        gold, skipped = gold_examples(data_dir)
        examples += gold
    examples += patrol_examples(data_dir, limit=patrol)
    return examples, skipped


def write_examples(examples: list[Example], path: str | Path) -> None:
    from computers.ml.verdict_distill.dataset import save_examples

    save_examples(examples, path)
