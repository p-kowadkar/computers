"""DASCH cutouts (L2 cutout evidence, plan 7.3 and 9.2): which to pull, the pull, crops around catalog stars, weak labels and the gold pool (spec S11).

A cutout is 835 by 835 pixels of one plate at 1.44 arcsec per pixel around a requested centre. Raw cutouts are
snapshot files like every other pull. Crops are derived from them and can be rebuilt at any time. Weak labels come
from DASCH's own flags and the L1 tags and are never shown in the review UI; gold labels are yours.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

from computers.data import schemas, silver
from computers.data.fits import TanWCS, read_fits
from computers.data.timeconv import jd_to_year

__all__ = [
    "BLEND_BITS",
    "CONTEXT",
    "CROP",
    "DEFECT_BITS",
    "PlanItem",
    "build_crops",
    "build_pool",
    "card_text",
    "load_plan",
    "locate",
    "plan_cutouts",
    "pull_cutouts",
    "save_plan",
    "weak_label",
]

CROP, CONTEXT = 64, 128
MARGIN = CONTEXT // 2  # a crop's centre must be this far inside the cutout, so the context crop fits
SEARCH_RADIUS = 12  # pixels
FOUND_SIGMA = 5.0
SCALE_ARCSEC = 1.44
SIZE = 835
DEV_TILES = ("m44", "tcrb")
# AFLAGS. BAD_PLATE_QUALITY (bit 7) is left out: it describes the whole plate, not the image of one star, and on the
# first crops it alone made 531 of 2,358 detections "defect" (spec S11 build findings).
DEFECT_BITS = {"SUSPECTED_DEFECT": 25, "LARGE_DRAD": 23}
BLEND_BITS = {"CASE_B_BLEND": 20, "CASE_C_BLEND": 21, "SXT_BLEND": 26}  # AFLAGS
GOOD_STAR_BIT = 16  # BFLAGS
_EXPOSURE = re.compile(r"^([a-z]+)(\d{5})e(-?\d+)s(\d+)$")
PLAN_VERSION = 1


@dataclass(frozen=True)
class PlanItem:
    exposure_id: str
    plate_id: str
    solnum: int
    ra: float
    dec: float
    tile: str
    reason: str  # "candidate:<candidate_id>" or "m44_core"
    ref_number: int = 0  # the candidate star a candidate cutout is centred on; 0 for a core cutout


def split_exposure(exposure_id: str) -> tuple[str, int] | None:
    """(plate_id, solution number) of an exposure id such as `ac33494e0s0`, or None when it has no solution."""
    m = _EXPOSURE.match(exposure_id)
    return (f"{m.group(1)}{m.group(2)}", int(m.group(4))) if m else None


# ------------------------------------------------------------------------------ weak labels


def weak_label(detected: bool, aflags: int | None, bflags: int | None, l1_tags: Iterable[str]) -> tuple[str | None, str]:
    """The weak label of one detection and the reason. Order: non-detection, defect bits, blend bits, good star."""
    tags = set(l1_tags)
    if not detected:
        return None, "non-detection"
    a, b = int(aflags or 0), int(bflags or 0)
    hit = [n for n, bit in DEFECT_BITS.items() if a >> bit & 1]
    if hit:
        return "defect", "aflags " + ",".join(hit)
    hit = [n for n, bit in BLEND_BITS.items() if a >> bit & 1] + (["BLEND_SUSPECT"] if "BLEND_SUSPECT" in tags else [])
    if hit:
        return "blend", ",".join(hit)
    rejecting = sorted(tags & {"STD_HARD", "STD_SOFT", "ASTROMETRY", "METEOR_REJECTED"})
    if b >> GOOD_STAR_BIT & 1 and not rejecting:
        return "star", "bflags GOOD_STAR, no rejecting L1 tag"
    return None, "no rule applies" + (f" (rejected by {','.join(rejecting)})" if rejecting else "")


# ----------------------------------------------------------------------------------- the plan


def _read(data_dir: Path, table: str, tile: str, columns: list[str] | None = None) -> pa.Table:
    import pyarrow.parquet as pq

    return pq.read_table(silver.silver_path(data_dir, table, tile), columns=columns)


def _imaging(data_dir: Path, tile: str) -> set[str]:
    t = _read(data_dir, "exposures", tile, ["exposure_id", "has_imaging", "solnum"]).to_pydict()
    return {e for e, h, s in zip(t["exposure_id"], t["has_imaging"], t["solnum"], strict=True) if h and s is not None and split_exposure(e)}


def best_centre(ra: np.ndarray, dec: np.ndarray) -> tuple[float, float, int]:
    """The star position whose usable cutout box holds the most stars, and that count."""
    half = (SIZE / 2 - MARGIN) * SCALE_ARCSEC / 3600.0
    best = (float(ra[0]), float(dec[0]), 0)
    for r0, d0 in zip(ra, dec, strict=True):
        n = int(((np.abs((ra - r0) * np.cos(np.radians(d0))) < half) & (np.abs(dec - d0) < half)).sum())
        if n > best[2]:
            best = (float(r0), float(d0), n)
    return best


def _candidate_items(data_dir: Path, per_candidate: int, imaging: dict[str, set[str]]) -> list[PlanItem]:
    from computers.l1.analyse import analyse_star
    from computers.l1.context import TileContext

    topo_path = data_dir / "reports" / "topology.json"
    wanted: list[tuple[str, str, int, str, float, float]] = []  # tile, candidate id, ref, kind, start, end
    if topo_path.is_file():
        topo = json.loads(topo_path.read_text())
        for tile in DEV_TILES:
            for c in topo["tiles"].get(tile, {}).get("selected", []):
                wanted.append((tile, c["candidate_id"], int(c["ref_number"]), c["event"], c["epoch"][0], c["epoch"][1]))
    wanted.append(("tcrb", "tcrb-1946-eruption", 415593021255513, "outburst", 1946.11, 1946.16))
    out: list[PlanItem] = []
    by_tile: dict[str, list] = defaultdict(list)
    for w in wanted:
        by_tile[w[0]].append(w)
    for tile, items in by_tile.items():
        ctx = TileContext.from_silver(data_dir, tile)
        stars = _read(data_dir, "stars", tile, ["ref_number", "ra_deg", "dec_deg"]).to_pydict()
        pos = dict(zip(stars["ref_number"], zip(stars["ra_deg"], stars["dec_deg"], strict=True), strict=True))
        for _tile, cid, ref, kind, start, end in items:
            res = analyse_star(ctx, ref)
            trig = next((t for t in res.triggers if t.kind == kind and abs(t.epoch_start - start) < 0.01 and abs(t.epoch_end - end) < 0.01), None)
            if trig is None:
                continue
            rows = [i for i in sorted(trig.evidence) if res.curve.detected[i] and str(res.curve.exposure_id[i]) in imaging[tile]]
            seen: set[str] = set()
            pick = []
            for j in np.linspace(0, len(rows) - 1, min(len(rows), per_candidate * 3)).round().astype(int) if rows else []:
                e = str(res.curve.exposure_id[rows[int(j)]])
                if e not in seen:
                    seen.add(e)
                    pick.append(e)
            for e in pick[:per_candidate]:
                plate, sol = split_exposure(e)  # type: ignore[misc]
                out.append(PlanItem(e, plate, sol, pos[ref][0], pos[ref][1], tile, f"candidate:{cid}", ref))
    return out


def plan_cutouts(data_dir: str | os.PathLike[str], *, total: int = 150, per_candidate: int = 3, say: Callable[[str], None] = lambda _: None) -> list[PlanItem]:
    """Event plates of the L3 candidates first, then M44 cluster-core plates across series and decades (decision 1)."""
    data_dir = Path(data_dir)
    imaging = {t: _imaging(data_dir, t) for t in DEV_TILES}
    plan = _candidate_items(data_dir, per_candidate, imaging)[:total]
    say(f"  candidate event plates: {len(plan)}")
    stars = _read(data_dir, "stars", "m44", ["ref_number", "ra_deg", "dec_deg"]).to_pydict()
    ra, dec = np.array(stars["ra_deg"]), np.array(stars["dec_deg"])
    r0, d0, n_core = best_centre(ra, dec)
    say(f"  M44 core centre ({r0:.4f}, {d0:.4f}) holds {n_core} patrol stars in the usable box")
    half = (SIZE / 2 - MARGIN) * SCALE_ARCSEC / 3600.0
    inside = {int(r) for r, a, d in zip(stars["ref_number"], ra, dec, strict=True)
              if abs((a - r0) * np.cos(np.radians(d0))) < half and abs(d - d0) < half}  # fmt: skip
    m = _read(data_dir, "measurements", "m44", ["ref_number", "exposure_id", "magcal_magdep", "series", "time"])
    m = m.filter(pc.is_in(m.column("ref_number"), pa.array(sorted(inside), pa.uint64())))
    d = m.to_pydict()
    count: Counter[str] = Counter()
    meta: dict[str, tuple[str, int]] = {}
    for e, mag, s, t in zip(d["exposure_id"], d["magcal_magdep"], d["series"], d["time"], strict=True):
        if mag is not None and e in imaging["m44"]:
            count[e] += 1
            meta[e] = (s, int(np.floor(float(jd_to_year(t)) / 10) * 10))
    strata: dict[tuple[str, int], list[str]] = defaultdict(list)
    for e, _n in sorted(count.items(), key=lambda kv: (-kv[1], kv[0])):
        if count[e] >= 10:
            strata[meta[e]].append(e)
    used = {p.plate_id for p in plan}
    order = sorted(strata, key=lambda k: (-len(strata[k]), k))
    while len(plan) < total and any(strata[k] for k in order):
        for k in order:
            if len(plan) >= total:
                break
            while strata[k]:
                e = strata[k].pop(0)
                plate, sol = split_exposure(e)  # type: ignore[misc]
                if plate not in used:
                    used.add(plate)
                    plan.append(PlanItem(e, plate, sol, r0, d0, "m44", "m44_core"))
                    break
    say(f"  M44 core plates: {sum(p.reason == 'm44_core' for p in plan)} from {len(order)} series-decade strata")
    return plan


def field_centres(ra: np.ndarray, dec: np.ndarray, k: int, min_stars: int = 8) -> list[tuple[float, float, int]]:
    """Up to `k` cutout centres, greedily: each holds the most stars not yet covered by an earlier one."""
    half = (SIZE / 2 - MARGIN) * SCALE_ARCSEC / 3600.0
    left = np.ones(len(ra), dtype=bool)
    out = []
    for _ in range(k):
        if not left.any():
            break
        r0, d0, n = best_centre(ra[left], dec[left])
        if n < min_stars:
            break
        out.append((r0, d0, n))
        left &= ~((np.abs((ra - r0) * np.cos(np.radians(d0))) < half) & (np.abs(dec - d0) < half))
    return out


def plan_training_cutouts(
    data_dir: str | os.PathLike[str],
    exclude: Sequence[PlanItem],
    *,
    total: int = 300,
    centres: int = 4,
    say: Callable[[str], None] = lambda _: None,
) -> list[PlanItem]:
    """Cutouts for training classifier A on weak labels, on M44 plates that no gold-pool cutout uses (principle 6).

    Fields are chosen greedily over M44's patrol stars; on each, plates with ten or more tile detections inside the
    field, round-robin over series and decades, so the training set spans the archive like the gold set does.
    """
    data_dir = Path(data_dir)
    imaging = _imaging(data_dir, "m44")
    used = {p.plate_id for p in exclude}
    stars = _read(data_dir, "stars", "m44", ["ref_number", "ra_deg", "dec_deg"]).to_pydict()
    ra, dec, refs = np.array(stars["ra_deg"]), np.array(stars["dec_deg"]), np.array(stars["ref_number"])
    fields = field_centres(ra, dec, centres)
    say("  fields: " + "; ".join(f"({r:.3f}, {d:.3f}) {n} stars" for r, d, n in fields))
    m = _read(data_dir, "measurements", "m44", ["ref_number", "exposure_id", "magcal_magdep", "series", "time"]).to_pydict()
    half = (SIZE / 2 - MARGIN) * SCALE_ARCSEC / 3600.0
    plan: list[PlanItem] = []
    per_field = max(1, total // max(len(fields), 1))
    for fi, (r0, d0, _n) in enumerate(fields):
        inside = set(refs[(np.abs((ra - r0) * np.cos(np.radians(d0))) < half) & (np.abs(dec - d0) < half)].tolist())
        count: Counter[str] = Counter()
        meta: dict[str, tuple[str, int]] = {}
        for ref, e, mag, s_, t in zip(m["ref_number"], m["exposure_id"], m["magcal_magdep"], m["series"], m["time"], strict=True):
            if mag is not None and ref in inside and e in imaging:
                count[e] += 1
                meta[e] = (s_, int(np.floor(float(jd_to_year(t)) / 10) * 10))
        strata: dict[tuple[str, int], list[str]] = defaultdict(list)
        for e, n in sorted(count.items(), key=lambda kv: (-kv[1], kv[0])):
            if n >= 10:
                strata[meta[e]].append(e)
        order = sorted(strata, key=lambda k: (-len(strata[k]), k))
        got = 0
        while got < per_field and any(strata[k] for k in order):
            for k in order:
                if got >= per_field:
                    break
                while strata[k]:
                    e = strata[k].pop(0)
                    plate, sol = split_exposure(e)  # type: ignore[misc]
                    if plate not in used:
                        used.add(plate)
                        plan.append(PlanItem(e, plate, sol, r0, d0, "m44", f"train_field_{fi}"))
                        got += 1
                        break
    say(f"  training cutouts: {len(plan)} on {len(fields)} fields, none on a gold-pool plate")
    return plan[:total]


def save_plan(plan: Sequence[PlanItem], path: str | os.PathLike[str]) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps({"version": PLAN_VERSION, "items": [asdict(p) for p in plan]}, indent=1) + "\n")


def load_plan(path: str | os.PathLike[str]) -> list[PlanItem]:
    return [PlanItem(**x) for x in json.loads(Path(path).read_text())["items"]]


# ------------------------------------------------------------------------------------ the pull


def pull_cutouts(plan: Sequence[PlanItem], client: Any, *, say: Callable[[str], None] = lambda _: None) -> dict[str, Any]:
    """Fetch every planned cutout through the client (the store answers what is already there). Failures are recorded."""
    done, failed = 0, []
    for i, p in enumerate(plan):
        try:
            client.cutout(p.plate_id, p.solnum, p.ra, p.dec)
            done += 1
        except Exception as exc:  # noqa: BLE001  one plate failing must not stop the pull; it is reported and retried next run
            failed.append({"exposure_id": p.exposure_id, "error": f"{type(exc).__name__}: {str(exc)[:160]}"})
        if (i + 1) % 10 == 0:
            say(f"  {i + 1}/{len(plan)} cutouts ({len(failed)} failed)")
    return {"planned": len(plan), "ok": done, "failed": failed}


# ----------------------------------------------------------------------------------- the crops


def _smooth3(img: np.ndarray) -> np.ndarray:
    p = np.pad(img, 1, mode="edge")
    c = p.cumsum(0).cumsum(1)
    c = np.pad(c, ((1, 0), (1, 0)))
    return (c[3:, 3:] - c[:-3, 3:] - c[3:, :-3] + c[:-3, :-3]) / 9.0


def sky_stats(img: np.ndarray) -> tuple[float, float]:
    finite = img[np.isfinite(img)]
    med = float(np.median(finite))
    sigma = 1.4826 * float(np.median(np.abs(finite - med))) or 1.0
    return med, sigma


def locate(smooth: np.ndarray, x: float, y: float, med: float, sigma: float, radius: int = SEARCH_RADIUS) -> tuple[float, float, float, bool]:
    """The strongest positive peak within `radius` pixels of (x, y): (x, y, significance, found)."""
    xi, yi = round(x), round(y)
    y0, y1, x0, x1 = max(0, yi - radius), min(smooth.shape[0], yi + radius + 1), max(0, xi - radius), min(smooth.shape[1], xi + radius + 1)
    win = smooth[y0:y1, x0:x1]
    yy, xx = np.mgrid[y0:y1, x0:x1]
    win = np.where((xx - x) ** 2 + (yy - y) ** 2 <= radius**2, win, -np.inf)
    j = int(np.argmax(win))
    py, px = np.unravel_index(j, win.shape)
    sig = (float(win[py, px]) - med) / sigma
    return float(x0 + px), float(y0 + py), sig, sig >= FOUND_SIGMA


def inside(x: float, y: float, shape: tuple[int, ...]) -> bool:
    """True when a prediction is far enough inside the cutout that a context crop fits around any located peak."""
    m = MARGIN + SEARCH_RADIUS
    return bool(np.isfinite(x) and np.isfinite(y) and m <= x <= shape[1] - 1 - m and m <= y <= shape[0] - 1 - m)


def _cut(img: np.ndarray, x: float, y: float, size: int) -> np.ndarray:
    xi, yi, h = round(x), round(y), size // 2
    return np.asarray(img[yi - h : yi + h, xi - h : xi + h], dtype=np.float32)


def _cutout_id(exposure_id: str, ref: int) -> str:
    return "C-" + hashlib.sha256(f"{exposure_id}|{ref}".encode()).hexdigest()[:14]


def _l1_tags(data_dir: Path, tile: str, refs: set[int]) -> dict[tuple[int, str], list[str]]:
    from computers.l1.context import TileContext
    from computers.l1.tags import Tag

    ctx = TileContext.from_silver(data_dir, tile)
    out: dict[tuple[int, str], list[str]] = {}
    for ref in sorted(refs):
        if ref not in ctx.index:
            continue
        c = ctx.curve(ref)
        for e, t in zip(c.exposure_id, c.tags, strict=True):
            out[(ref, str(e))] = [tg.name for tg in Tag if int(t) & int(tg)]
    return out


def build_crops(
    data_dir: str | os.PathLike[str], plan: Sequence[PlanItem], client: Any, *, say: Callable[[str], None] = lambda _: None
) -> pa.Table:
    """Crops of every patrol star in every pulled cutout, one `.npz` per cutout, indexed by a `cutouts` table."""
    from computers.data.dasch_client import SOURCE
    from computers.data.snapshot import Request

    data_dir = Path(data_dir)
    out_dir = data_dir / "silver" / "crops"
    by_tile: dict[str, list[PlanItem]] = defaultdict(list)
    for p in plan:
        by_tile[p.tile].append(p)
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for tile, items in by_tile.items():
        exps = sorted({p.exposure_id for p in items})
        m = _read(data_dir, "measurements", tile, ["ref_number", "exposure_id", "magcal_magdep", "ra_deg", "dec_deg", "aflags", "bflags", "series", "time"])
        m = m.filter(pc.is_in(m.column("exposure_id"), pa.array(exps)))
        md = m.to_pylist()
        per_exp: dict[str, list[dict]] = defaultdict(list)
        for r in md:
            per_exp[r["exposure_id"]].append(r)
        stars = _read(data_dir, "stars", tile, ["ref_number", "ra_deg", "dec_deg"]).to_pydict()
        cat = dict(zip(stars["ref_number"], zip(stars["ra_deg"], stars["dec_deg"], strict=True), strict=True))
        tags = _l1_tags(data_dir, tile, {int(r["ref_number"]) for r in md})
        for p in items:
            try:
                fits_bytes = client.cutout(p.plate_id, p.solnum, p.ra, p.dec)
            except Exception as exc:  # noqa: BLE001  a cutout that was never pulled or did not decode is skipped and said
                say(f"  skip {p.exposure_id}: {type(exc).__name__}: {str(exc)[:100]}")
                continue
            body = {"plate_id": p.plate_id, "solution_number": int(p.solnum), "center_ra_deg": round(float(p.ra), 6), "center_dec_deg": round(float(p.dec), 6)}
            key = Request(SOURCE, "/dasch/dr7/cutout", body, method="POST", api_base=client.api_mode).key
            img = read_fits(fits_bytes)
            wcs = TanWCS.from_header(img.header)
            data = np.asarray(img.data, dtype=np.float64)
            med, sigma = sky_stats(data)
            smooth = _smooth3(data)
            crops, ctxs, meta = [], [], []
            for r in per_exp[p.exposure_id]:
                ref = int(r["ref_number"])
                cid = _cutout_id(p.exposure_id, ref)
                if cid in seen:
                    continue
                det = r["magcal_magdep"] is not None
                ra, dec = (r["ra_deg"], r["dec_deg"]) if det and r["ra_deg"] is not None else cat[ref]
                x, y = (float(v[0]) for v in wcs.world_to_pixel(np.array([ra]), np.array([dec])))
                if not inside(x, y, data.shape):
                    continue
                lx, ly, sig, found = locate(smooth, x, y, med, sigma)
                cx, cy = (lx, ly) if found else (x, y)
                tg = tags.get((ref, p.exposure_id), [])
                wl, why = weak_label(det, r["aflags"], r["bflags"], tg)
                seen.add(cid)
                crops.append(_cut(data, cx, cy, CROP))
                ctxs.append(_cut(data, cx, cy, CONTEXT))
                meta.append({
                    "cutout_id": cid, "ref_number": ref, "tile": tile, "exposure_id": p.exposure_id, "series": r["series"],
                    "year": round(float(jd_to_year(r["time"])), 4), "index": len(meta), "ra_deg": float(ra), "dec_deg": float(dec),
                    "pred_x": x, "pred_y": y, "offset_dx": lx - x if found else None, "offset_dy": ly - y if found else None,
                    "offset_sigma": round(sig, 2), "found": bool(found), "detected": det, "aflags": r["aflags"], "bflags": r["bflags"],
                    "l1_tags": tg, "weak_label": wl, "weak_reason": why, "source_key": key, "classifier_a_score": None,
                    "classifier_version": None,
                })  # fmt: skip
            if not meta:
                continue
            path = out_dir / tile / f"{p.exposure_id}__{key[:10]}.npz"
            path.parent.mkdir(parents=True, exist_ok=True)
            np.savez_compressed(path, crops=np.stack(crops), context=np.stack(ctxs))
            rel = str(path.relative_to(data_dir))
            rows += [{**x, "path": rel} for x in meta]
        say(f"  {tile}: {sum(r['tile'] == tile for r in rows)} crops")
    table = pa.Table.from_pylist(rows, schema=schemas.SCHEMAS["cutouts"].schema)
    schemas.validate("cutouts", table)
    return table


# -------------------------------------------------------------------------------- the gold pool


def build_pool(crops: pa.Table, plan: Sequence[PlanItem] = (), *, target: int = 2000, seed: int = 0) -> list[dict[str, str]]:
    """About `target` crops for gold labelling (decision 4), in a fixed shuffled order, each with why it is in the pool.

    First the candidate star's own crop on each of its event plates; then strata of (series, decade), each with a
    quota in proportion to the square root of its size, filled 40% from weak defect or blend, 40% from weak star and
    20% from crops with no weak label. Only dev-tile crops are used.
    """
    rows = [r for r in crops.to_pylist() if r["tile"] in DEV_TILES]
    rng = np.random.default_rng(seed)
    pool: dict[str, str] = {}
    events = {(p.exposure_id, p.ref_number) for p in plan if p.reason.startswith("candidate:")}
    for r in rows:
        if (r["exposure_id"], r["ref_number"]) in events:
            pool[r["cutout_id"]] = "candidate_event"
    by_stratum: dict[tuple[str, int], list[dict]] = defaultdict(list)
    for r in rows:
        by_stratum[(r["series"], int(r["year"] // 10 * 10))].append(r)
    remaining = max(0, target - len(pool))
    weights = {k: float(np.sqrt(len(v))) for k, v in by_stratum.items()}
    total_w = sum(weights.values()) or 1.0
    shares = {"weak_flagged": 0.4, "weak_star": 0.4, "unlabelled": 0.2}
    for k in sorted(by_stratum):
        quota = remaining * weights[k] / total_w
        groups = {
            "weak_flagged": [r for r in by_stratum[k] if r["weak_label"] in ("defect", "blend")],
            "weak_star": [r for r in by_stratum[k] if r["weak_label"] == "star"],
            "unlabelled": [r for r in by_stratum[k] if r["weak_label"] is None],
        }
        for g, share in shares.items():
            cands = [r for r in groups[g] if r["cutout_id"] not in pool]
            n = min(len(cands), round(quota * share))
            for i in (rng.choice(len(cands), size=n, replace=False) if n else []):
                pool[cands[int(i)]["cutout_id"]] = f"stratum {k[0]} {k[1]}s, {g}"
    if len(pool) > target:  # rounding the strata quotas can overshoot by a few; drop that many at random, never a candidate crop
        extra = sorted(k for k, v in pool.items() if v != "candidate_event")
        for i in rng.permutation(len(extra))[: len(pool) - target]:
            pool.pop(extra[int(i)])
    if len(pool) < target:  # a group ran short in some strata (weak `star` is the scarce one): top up at random, and say so
        rest = [r for r in rows if r["cutout_id"] not in pool]
        for i in rng.permutation(len(rest))[: target - len(pool)]:
            r = rest[int(i)]
            pool[r["cutout_id"]] = f"top-up, weak {r['weak_label'] or 'none'}"
    ids = sorted(pool)
    order = rng.permutation(len(ids))
    return [{"cutout_id": ids[int(i)], "reason": pool[ids[int(i)]]} for i in order]


# ---------------------------------------------------------------------------------- data card


def card_text(crops: pa.Table, pool: Sequence[dict[str, str]], plan: Sequence[PlanItem], labels: pa.Table | None, *, digest: str) -> str:
    """The data card of the crop set (spec S11 R6). Weak-against-gold agreement appears once gold labels exist."""
    rows = crops.to_pylist()
    n = len(rows)
    by_tile = Counter(r["tile"] for r in rows)
    weak = Counter(r["weak_label"] or "none" for r in rows)
    found = sum(r["found"] for r in rows)
    det = sum(r["detected"] for r in rows)
    sig = np.array([r["offset_sigma"] for r in rows if r["found"]], dtype=float)
    off = np.array([np.hypot(r["offset_dx"], r["offset_dy"]) for r in rows if r["found"]], dtype=float)
    decades = Counter(int(r["year"] // 10 * 10) for r in rows)
    series = Counter(r["series"] for r in rows)
    reasons = Counter(x["reason"].split(",")[-1].strip() if x["reason"] != "candidate_event" else "candidate_event" for x in pool)
    lines = [
        "# Data card: crops-v1", "",
        (f"**What it is.** Crops of patrol stars cut from DASCH plate cutouts, for gold labelling and for classifier A (Track A). Snapshot digest `{digest}`. "
        "Built by `computers cutouts plan`, `pull`, `crops` and `pool`. Rebuilt from the raw cutouts at any time."), "",
        ("**Source.** The DASCH DR7 cutout API (`/dasch/dr7/cutout`), 835 by 835 pixels at 1.44 arcsec per pixel (20 by 20 arcmin), a plain TAN WCS. "
        f"{len(plan)} cutouts were planned: {sum(p.reason.startswith('candidate:') for p in plan)} on the event plates of the L3 candidates and T CrB's "
        f"1946 eruption, {sum(p.reason == 'm44_core' for p in plan)} on the M44 cluster core across series and decades. Dev tiles only."), "",
        ("**Licence and publication.** DASCH data, with the acknowledgement in the README. Crops and labels are derived data and are **not published** "
        "until the Harvard terms are read and the DASCH list is asked (data-contracts). They live under `data/` and are git-ignored."), "",
        "## Counts", "",
        f"- Crops: {n} ({', '.join(f'{t} {c}' for t, c in sorted(by_tile.items()))}), each 64 by 64 with a 128 by 128 context crop.",
        f"- DASCH detections: {det} ({100 * det / max(n, 1):.0f}%). The rest are non-detections at the star's catalog position.",
        f"- Located (a peak above 5 sigma within 12 pixels of the WCS prediction): {found} ({100 * found / max(n, 1):.0f}%)."
        + (f" Median offset {np.median(off):.1f} px, 95th percentile {np.percentile(off, 95):.1f} px; median significance {np.median(sig):.0f} sigma." if len(off) else ""),
        f"- Weak labels: {', '.join(f'{k} {v}' for k, v in weak.most_common())}.",
        f"- Series (top 12): {', '.join(f'{k} {v}' for k, v in series.most_common(12))}.",
        f"- Decades: {', '.join(f'{k}s {v}' for k, v in sorted(decades.items()))}.", "",
        "## Weak-label rule", "",
        ("In order: a non-detection has none; `defect` for AFLAGS `SUSPECTED_DEFECT`, `BAD_PLATE_QUALITY` or `LARGE_DRAD`; `blend` for AFLAGS "
        "`CASE_B_BLEND`, `CASE_C_BLEND`, `SXT_BLEND` or the L1 tag `BLEND_SUSPECT`; `star` for BFLAGS `GOOD_STAR` with no rejecting L1 tag; "
        "otherwise none. `BAD_PLATE_QUALITY` is not used: it marks a plate, not an image. On M44 as a whole `SUSPECTED_DEFECT` is set on 15% of detections, so the weak labels are noisy by construction."), "",
        "## The gold pool", "",
        (f"{len(pool)} crops, seed fixed, in a shuffled order: {', '.join(f'{k} {v}' for k, v in reasons.most_common())}. "
        "The review UI never shows the weak label."), "",
    ]  # fmt: skip
    lines += ["## Weak labels against gold", ""]
    gold = [r for r in (labels.to_pylist() if labels is not None else []) if r["target_type"] == "cutout"]
    if not gold:
        lines.append("No gold labels yet. This section fills in when you have labelled crops (`computers review labels`, then rebuild this card).")
    else:
        by_id = {r["cutout_id"]: r for r in rows}
        pairs = [(by_id[g["target_id"]]["weak_label"] or "none", f"defect:{g['defect_type']}" if g["label"] == "defect" else g["label"]) for g in gold if g["target_id"] in by_id]
        table = Counter(pairs)
        weak_kinds = sorted({w for w, _ in pairs})
        gold_kinds = sorted({g for _, g in pairs})
        lines += [f"{len(pairs)} crops have a gold label.", "", "| weak \\ gold | " + " | ".join(gold_kinds) + " |", "|---|" + "---|" * len(gold_kinds)]
        lines += [f"| {w} | " + " | ".join(str(table[(w, g)]) for g in gold_kinds) + " |" for w in weak_kinds]
        star_real = sum(v for (w, g), v in table.items() if w == "star" and g == "real")
        star_all = sum(v for (w, _), v in table.items() if w == "star")
        bad_real = sum(v for (w, g), v in table.items() if w in ("defect", "blend") and g == "real")
        bad_all = sum(v for (w, _), v in table.items() if w in ("defect", "blend"))
        if star_all:
            lines.append(f"\nWeak `star` is a real star in gold for {star_real} of {star_all} ({100 * star_real / star_all:.0f}%).")
        if bad_all:
            lines.append(f"Weak `defect` or `blend` is a real star in gold for {bad_real} of {bad_all} ({100 * bad_real / bad_all:.0f}%): that is the weak-label noise.")
    lines += ["", "## Known limits", "",
              "- Dev tiles only, and mostly the M44 cluster core, so the crops over-represent a crowded field.",
              "- The WCS is DASCH's nominal one; a crop whose image lies more than 12 pixels off is flagged and kept.",
              "- No crop of a source that is not a patrol star, so detections with no catalog match (plan 9.2 weak negatives (b)) are not in the set.", ""]
    return "\n".join(lines)
