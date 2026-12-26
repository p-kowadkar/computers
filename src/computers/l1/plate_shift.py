"""A report-only check for a shift that other stars show on the same plate.

If a star's event offset and the comparison ensemble's plate offset have the same sign and nearly the same size,
the plate is a likely explanation, not the star. This is a deterministic L1 check; it does not kill a trigger
until its hit rate has been measured on patrol candidates and planted signals.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from statistics import median
from typing import Any

__all__ = ["ShiftHit", "shared_plate_shift"]


@dataclass(frozen=True)
class ShiftHit:
    plate: str
    event_offset_mag: float
    plate_offset_mag: float
    comparisons: int
    event_points: int

    def to_dict(self) -> dict[str, Any]:
        return {"plate": self.plate, "event_offset_mag": round(self.event_offset_mag, 3),
                "plate_offset_mag": round(self.plate_offset_mag, 3), "comparisons": self.comparisons,
                "event_points": self.event_points}  # fmt: skip


def shared_plate_shift(event_points: Sequence[Mapping[str, Any]], plate_offsets: Sequence[Mapping[str, Any]], *,
                       min_comparisons: int, tolerance_mag: float, floor_mag: float) -> tuple[ShiftHit, ...]:  # fmt: skip
    """Plates where the event's shift is also present in the comparison stars.

    `event_points` are block-3-style measurements; `plate_offsets` are block-4-style rows. A hit needs enough
    comparison stars, the same sign, an event shift of at least `floor_mag`, and agreement within `tolerance_mag`.
    """
    offsets = {str(p.get("plate")): p for p in plate_offsets if p.get("plate") is not None and p.get("offset_mag") is not None}
    by_plate: dict[str, list[float]] = defaultdict(list)
    for e in event_points:
        if not e.get("detection") or e.get("offset_mag") is None or e.get("plate") is None:
            continue
        by_plate[str(e["plate"])].append(float(e["offset_mag"]))
    hits = []
    for plate in sorted(by_plate):
        p = offsets.get(plate)
        if p is None:
            continue
        comparisons = int(p.get("comparisons") or 0)
        if comparisons < min_comparisons:
            continue
        event = float(median(by_plate[plate]))
        other = float(p["offset_mag"])
        if event * other <= 0 or abs(event) < floor_mag:
            continue
        if abs(event - other) <= tolerance_mag:
            hits.append(ShiftHit(plate, event, other, comparisons, len(by_plate[plate])))
    return tuple(hits)
