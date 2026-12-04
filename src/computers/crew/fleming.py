"""Fleming, the patrol (plan 8.1): choose the candidates of a run and build their packets. No model is called.

The candidates are the stars the budget selected for L3 (one trigger each) and then the best-scored remaining candidate
rows of the dev tiles, which are marked `reference` because the budget would not have sent them (decision 1).
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from computers.crew.packet import build_packet
from computers.crew.schemas import ContextPacket

__all__ = ["DEV_TILES", "Candidate", "ensemble_for", "select"]

DEV_TILES = ("m44", "tcrb")


@dataclass(frozen=True)
class Candidate:
    packet: ContextPacket
    reference: bool
    l2_score: float | None
    n_triggers: int
    known_variable: bool


def ensemble_for(ctx: Any, ref: int, curve: Any, evidence_rows: tuple[int, ...]) -> dict[str, Any]:
    """Block 4's input: how the comparison ensemble behaved, from the detrending offsets of the star."""
    from computers.l1.detrend import offsets_for

    off = offsets_for(ctx, ref)
    cols = ctx.columns_of(curve)
    finite = np.isfinite(off.offset[cols]) if off.kill_reason is None else np.zeros(len(cols), dtype=bool)
    abs_off = np.abs(off.offset[cols][finite]) if finite.any() else np.array([])
    plates = []
    seen: set[str] = set()
    for i in sorted(evidence_rows):
        plate = str(curve.exposure_id[i])
        if plate in seen:
            continue
        seen.add(plate)
        o = float(off.offset[cols[i]]) if off.kill_reason is None and np.isfinite(off.offset[cols[i]]) else None
        plates.append({"plate": plate, "offset_mag": o, "comparisons": int(off.count[cols[i]]) if off.kill_reason is None else 0})
    return {
        "pool_size": off.pool_size, "colour_cut": off.colour_cut, "detrended": off.kill_reason is None, "reason": off.kill_reason,
        "n_plates": int(finite.sum()),
        "abs_offset_median": float(np.median(abs_off)) if len(abs_off) else None,
        "abs_offset_p95": float(np.percentile(abs_off, 95)) if len(abs_off) else None,
        "plates": plates,
    }  # fmt: skip


def select(data_dir: str | os.PathLike[str], n: int = 50, tiles: tuple[str, ...] = DEV_TILES) -> list[Candidate]:
    """The first `n` candidates: the budget's selection by L2 score, then the rest of the candidate rows by L2 score."""
    import pyarrow.parquet as pq

    from computers.data import silver
    from computers.l1.analyse import analyse_star
    from computers.l1.candidates import TEST_TILES
    from computers.l1.context import TileContext

    if set(tiles) & set(TEST_TILES):
        raise ValueError("Fleming judges the dev tiles only; the test tile is held out")
    data_dir = Path(data_dir)
    topo = json.loads((data_dir / "reports" / "topology.json").read_text())
    selected = {c["candidate_id"] for t in tiles for c in topo["tiles"].get(t, {}).get("selected", [])}
    rows = [r for tile in tiles for r in pq.read_table(silver.silver_path(data_dir, "candidates", tile)).to_pylist()]
    rows.sort(key=lambda r: (r["candidate_id"] not in selected, -(r["l2_score"] or 0.0), r["candidate_id"]))
    chosen = rows[:n]
    by_tile: dict[str, list[dict]] = {}
    for r in chosen:
        by_tile.setdefault(r["tile"], []).append(r)
    built: dict[str, Candidate] = {}
    for tile, items in by_tile.items():
        ctx = TileContext.from_silver(data_dir, tile)
        stars = {int(s["ref_number"]): s for s in pq.read_table(silver.silver_path(data_dir, "stars", tile)).to_pylist()}
        vsx = {int(v["ref_number"]): v for v in pq.read_table(silver.silver_path(data_dir, "vsx_match", tile)).to_pylist() if v.get("vsx_name")}
        cache: dict[int, Any] = {}
        for r in items:
            ref = int(r["ref_number"])
            res = cache.get(ref) or analyse_star(ctx, ref, vsx_sep_arcsec=(vsx.get(ref) or {}).get("sep_arcsec"))
            cache[ref] = res
            trig = next(t for t in res.survivors if t.kind == r["event_type"] and round(t.epoch_start, 2) == round(r["epoch_start"], 2)
                        and round(t.epoch_end, 2) == round(r["epoch_end"], 2))  # fmt: skip
            ens = ensemble_for(ctx, ref, res.curve, trig.evidence)
            pk = build_packet(r, stars[ref], trig, res.inp, v1=True, ensemble=ens, vsx=vsx.get(ref))
            built[r["candidate_id"]] = Candidate(pk, r["candidate_id"] not in selected, r["l2_score"], len(res.survivors),
                                                 "known_variable" in (r["l1_flags"] or []))  # fmt: skip
    return [built[r["candidate_id"]] for r in chosen]
