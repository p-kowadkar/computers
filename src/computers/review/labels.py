"""The append-only label log and its compilation to the `labels` table (spec S11 R5.3, R5.6).

Every label, grade and undo is one JSON line in `data/gold/labels.jsonl`. A line is never edited or removed: an undo
appends a retraction of an earlier line. The table keeps the last standing label per (target type, target, labeller).
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa

from computers.data import schemas

__all__ = ["CROP_LABELS", "DEFECT_TYPES", "GRADES", "LabelLog", "compile_labels"]

DEFECT_TYPES = ("dust", "scratch", "annotation", "blend", "edge", "emulsion_flaw", "other")  # plan 9.2
CROP_LABELS = ("real", "defect", "empty")  # empty: no image at the centre (a non-detection, or the star is not there)
GRADES = ("agree", "disagree")
_LOCK = threading.Lock()


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


class LabelLog:
    def __init__(self, path: str | os.PathLike[str], labeller: str, pool_version: int = 1) -> None:
        if not labeller.strip():
            raise ValueError("a labeller name is required")
        self.path = Path(path)
        self.labeller = labeller.strip()
        self.pool_version = pool_version

    def lines(self) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        out = []
        for raw in self.path.read_text().splitlines():
            try:
                out.append(json.loads(raw))
            except ValueError:
                continue  # a torn last line from a crash; compile_labels reports how many
        return out

    def _append(self, row: dict[str, Any]) -> dict[str, Any]:
        row = {"line_id": hashlib.sha256(f"{row}|{_now()}".encode()).hexdigest()[:16], "labeller": self.labeller,
               "labelled_at": _now(), "pool_version": self.pool_version, **row}  # fmt: skip
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with _LOCK, open(self.path, "a") as f:
            f.write(json.dumps(row, sort_keys=True) + "\n")
        return row

    def label_crop(self, cutout_id: str, label: str, defect_type: str | None = None, note: str | None = None) -> dict[str, Any]:
        if label not in CROP_LABELS:
            raise ValueError(f"label must be one of {CROP_LABELS}")
        if label == "defect" and defect_type not in DEFECT_TYPES:
            raise ValueError(f"a defect needs a type from {DEFECT_TYPES}")
        if label in ("real", "empty") and defect_type is not None:
            raise ValueError(f"a {label} label has no defect type")
        return self._append({"kind": "label", "target_type": "cutout", "target_id": cutout_id, "label": label, "defect_type": defect_type, "note": note})

    def grade(self, case_id: str, grade: str, reason: str | None = None) -> dict[str, Any]:
        if grade not in GRADES:
            raise ValueError(f"grade must be one of {GRADES}")
        if grade == "disagree" and not (reason or "").strip():
            raise ValueError("a disagreement needs a reason")
        return self._append({"kind": "label", "target_type": "verdict", "target_id": case_id, "label": grade, "defect_type": None, "note": reason})

    def undo(self) -> dict[str, Any] | None:
        """Retract this labeller's latest standing line. Returns the retraction, or None when there is nothing to undo."""
        standing = [r for r in _standing(self.lines()) if r["labeller"] == self.labeller]
        if not standing:
            return None
        last = max(standing, key=lambda r: r["labelled_at"])
        return self._append({"kind": "retract", "retracts": last["line_id"], "target_type": last["target_type"], "target_id": last["target_id"]})

    def labelled(self, target_type: str = "cutout") -> dict[str, dict[str, Any]]:
        """The current label of each target by this labeller."""
        out: dict[str, dict[str, Any]] = {}
        for r in sorted(_standing(self.lines()), key=lambda r: r["labelled_at"]):
            if r["labeller"] == self.labeller and r["target_type"] == target_type:
                out[r["target_id"]] = r
        return out


def _standing(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    retracted = {r["retracts"] for r in lines if r.get("kind") == "retract"}
    return [r for r in lines if r.get("kind") == "label" and r["line_id"] not in retracted]


def compile_labels(path: str | os.PathLike[str]) -> tuple[pa.Table, dict[str, int]]:
    """The `labels` table: the last standing label per (target type, target, labeller), and counts for a report."""
    p = Path(path)
    raw = p.read_text().splitlines() if p.is_file() else []
    lines, torn = [], 0
    for x in raw:
        try:
            lines.append(json.loads(x))
        except ValueError:
            torn += 1
    last: dict[tuple[str, str, str], dict[str, Any]] = {}
    for r in sorted(_standing(lines), key=lambda r: r["labelled_at"]):
        last[(r["target_type"], r["target_id"], r["labeller"])] = r
    rows = [{
        "label_id": r["line_id"], "target_type": r["target_type"], "target_id": r["target_id"], "label": r["label"],
        "defect_type": r.get("defect_type"), "labeller": r["labeller"], "labelled_at": datetime.fromisoformat(r["labelled_at"]),
        "note": r.get("note"),
    } for r in last.values()]  # fmt: skip
    table = pa.Table.from_pylist(rows, schema=schemas.SCHEMAS["labels"].schema)
    schemas.validate("labels", table)
    return table, {"lines": len(raw), "torn": torn, "retractions": sum(r.get("kind") == "retract" for r in lines), "labels": len(rows)}
