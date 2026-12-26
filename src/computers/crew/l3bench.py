"""L3 benchmark v1: the crew scored on cases whose answer is known (plan 10.3 b, 10.5; spec S10).

Three groups, all from the dev split:

* `injected` (real): a planted signal on a constant star that L1 recovers under its registry settings.
* `constant` (not real): the strongest surviving trigger of a dev constant when L1's series rule is relaxed to 1.
* `known_variable` (real): a candidate of a VSX-matched star, with the VSX entry and the `known_variable` check removed.

Every case gets a packet v1 built the way a real candidate's is, under an id that does not reveal its group. The arms
(judge alone, judge and Skeptic, full debate) and the block ablations run through the same gateway, cache and cap as
`crew run`. Correct means `real_event` for a real case and anything else for a not-real case.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
from collections import Counter
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from computers.bench.variables import classify, explains_event
from computers.crew import agents as A
from computers.crew import llm as L
from computers.crew.debate import drop_block, fallback_agents, nooa_agents, run_debate
from computers.crew.fleming import ensemble_for
from computers.crew.packet import build_packet, shared_shift_hits
from computers.crew.schemas import ContextPacket

__all__ = [
    "ARM_CALLS",
    "BLOCKS",
    "FAMILIES",
    "SPEC_FLOOR",
    "Case",
    "arm_name",
    "build_cases",
    "decide",
    "estimate_cost",
    "format_report",
    "load_cases",
    "paired_difference",
    "run_bench",
    "save_cases",
    "score",
    "shift_summary",
]

FAMILIES = ("outburst", "dip", "step", "linear", "wave")
EXPECTED_CAUSE = {"outburst": "real_outburst", "dip": "real_dip", "step": "real_longterm", "linear": "real_longterm", "wave": "real_longterm"}
KIND_CAUSE = {"outburst": "real_outburst", "dip": "real_dip", "step": "real_longterm", "long_term": "real_longterm"}
BLOCKS = (2, 3, 4, 9)  # block 1 holds the event; block 7 is withheld for known variables and a true no-match otherwise
ARM_CALLS = {"judge": 1.0, "skeptic": 2.0, "full": 5.5}  # expected model calls per case, for the estimate
COST_PER_CALL = 0.001  # US dollars: about 6,000 tokens in and 700 out on the Sprint 8 model (0010)
VERSION = "v1"
NOTE = (
    "Scored on known answers from the dev split. The not-real group is mostly single-series outbursts that block 9 flags. "
    "The real group is planted signals and catalogued variables whose type and amplitude explain the event. "
    "No hand-labelled plate defect is in the set (Sprint 11)."
)


@dataclass(frozen=True)
class Case:
    case_id: str
    group: str  # injected, constant, known_variable
    real: bool
    family: str  # the planted family for an injected case; the trigger kind otherwise
    tile: str
    ref_number: int
    packet: ContextPacket
    shared_shift: tuple[dict[str, Any], ...] = ()  # report-only L1 check; not a kill reason

    def to_dict(self) -> dict[str, Any]:
        return {"case_id": self.case_id, "group": self.group, "real": self.real, "family": self.family, "tile": self.tile,
                "ref_number": self.ref_number, "packet": self.packet.model_dump(), "shared_shift": list(self.shared_shift)}  # fmt: skip


def _case_id(*parts: Any) -> str:
    return "L3-" + hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:12]


def _packet(case_id: str, star: dict, trig: Any, inp: Any, ens: dict, *, vsx_withheld: bool = False) -> ContextPacket:
    cand = {"candidate_id": case_id, "l2_score": None, "l1_flags": []}  # no L2 score and no flags: they would tell groups apart
    return build_packet(cand, star, trig, inp, v1=True, ensemble=ens, vsx=None, vsx_withheld=vsx_withheld)


# ---------------------------------------------------------------------------- the case set


def build_cases(data_dir: str | os.PathLike[str], *, per_family: int = 10, seed: int = 0, exclude: Collection[str] = (),
                info: dict[str, Any] | None = None, say: Callable[[str], None] = lambda _: None) -> list[Case]:  # fmt: skip
    """The labelled case set of the dev split, fixed by the seed.

    `exclude` holds case ids an injected case may not take, so a confirmation set gets planted signals that no earlier
    set used. The constant and known-variable groups are deterministic and are the same in every set.
    """
    import pyarrow.parquet as pq

    from computers.bench.inject import inject
    from computers.bench.recovery import FAMILY_TYPE, analyse_host, host_input, matches, signal_span
    from computers.bench.trigger_bench import DEV_TILES, load_dev
    from computers.data import silver
    from computers.data.timeconv import jd_to_year
    from computers.l1.analyse import analyse_curve, analyse_star
    from computers.l1.context import TileContext
    from computers.l1.triggers import TriggerParams

    data_dir = Path(data_dir)
    dev = load_dev(data_dir)
    strict = TriggerParams.from_registry()
    relaxed = strict.but(trigger_min_series=1)
    stars = {t: {int(r["ref_number"]): r for r in pq.read_table(silver.silver_path(data_dir, "stars", t)).to_pylist()} for t in DEV_TILES}
    tile_of = {hid: dev.contexts[hid].tile for hid in dev.hosts}
    cols: dict[int, Any] = {}
    base: dict[int, Any] = {}

    def host_base(hid: int) -> Any:
        if hid not in base:
            h, ctx = dev.hosts[hid], dev.contexts[hid]
            cols[hid] = ctx.columns_of(h.curve)
            base[hid] = analyse_host(ctx, h, h.mag, strict, columns=cols[hid])
        return base[hid]

    cases: list[Case] = []
    rng = np.random.default_rng(seed)
    for fam in FAMILIES:
        specs = [s for s in dev.specs(families=(fam,)) if not s.expected_missed]
        order = rng.permutation(len(specs))
        got = 0
        for j in order:
            spec = specs[int(j)]
            hid = spec.host_id
            h, ctx = dev.hosts[hid], dev.contexts[hid]
            old = host_base(hid)
            span = signal_span(spec.signal, float(jd_to_year(h.time[0])), float(jd_to_year(h.time[-1])))
            mag = inject(h.time, h.mag, h.limit, spec.signal).mag
            built = host_input(ctx, h, mag, strict, columns=cols[hid])
            if built is None:
                continue
            curve, inp = built
            hit = matches(analyse_curve(curve, inp, None, strict).triggers, old, span, fam)
            if not hit:
                continue
            trig = next((t for t in hit if t.kind == FAMILY_TYPE[fam]), hit[0])
            cid = _case_id("injected", hid, fam, spec.amplitude_index, spec.replicate, round(trig.epoch_start, 2))
            if cid in exclude:
                continue
            pk = _packet(cid, stars[tile_of[hid]][hid], trig, inp, ensemble_for(ctx, hid, curve, trig.evidence))
            cases.append(Case(cid, "injected", True, fam, tile_of[hid], hid, pk, shared_shift_hits(pk)))
            got += 1
            if got >= per_family:
                break
        say(f"  injected {fam}: {got}")
    n_const = 0
    for hid in sorted(dev.hosts):
        h, ctx = dev.hosts[hid], dev.contexts[hid]
        host_base(hid)
        built = host_input(ctx, h, h.mag, relaxed, columns=cols[hid])
        if built is None:
            continue
        curve, inp = built
        surv = [t for t in analyse_curve(curve, inp, None, relaxed).triggers if t.survives]
        if not surv:
            continue
        trig = max(surv, key=lambda t: (t.amplitude_mag, -t.epoch_start))
        cid = _case_id("constant", hid, trig.kind, round(trig.epoch_start, 2))
        pk = _packet(cid, stars[tile_of[hid]][hid], trig, inp, ensemble_for(ctx, hid, curve, trig.evidence))
        cases.append(Case(cid, "constant", False, trig.kind, tile_of[hid], hid, pk, shared_shift_hits(pk)))
        n_const += 1
    say(f"  constant false triggers: {n_const}")
    n_kv = 0
    skipped: Counter[str] = Counter()
    dropped: list[dict[str, Any]] = []
    for tile in DEV_TILES:
        cpath = silver.silver_path(data_dir, "candidates", tile)
        if not cpath.is_file():
            say(f"  known variables: no candidates for {tile}; run `computers l1 run --tile {tile}` first")
            continue
        rows = [r for r in pq.read_table(cpath).to_pylist() if "known_variable" in (r["l1_flags"] or [])]
        best: dict[int, dict] = {}
        for r in sorted(rows, key=lambda r: (-(r["l2_score"] or 0.0), r["candidate_id"])):
            best.setdefault(int(r["ref_number"]), r)
        if not best:
            continue
        vpath = silver.silver_path(data_dir, "vsx_match", tile)
        vsx_rows = {int(v["ref_number"]): v for v in pq.read_table(vpath).to_pylist()} if vpath.is_file() else {}
        ctx = TileContext.from_silver(data_dir, tile)
        for ref, r in sorted(best.items()):
            res = analyse_star(ctx, ref)
            trig = next(t for t in res.triggers if t.kind == r["event_type"] and round(t.epoch_start, 2) == round(r["epoch_start"], 2))
            v = vsx_rows.get(ref, {})
            vtype, vamp = v.get("vsx_type"), v.get("vsx_amplitude_mag")
            if not explains_event(vtype, vamp, trig.kind, trig.amplitude_mag):
                if classify(vtype, vamp) is None:
                    reason = "classify"
                elif vamp is None or not math.isfinite(vamp) or vamp < 0 or vamp < trig.amplitude_mag:
                    reason = "amplitude"
                else:
                    reason = "event_type"
                skipped[reason] += 1
                dropped.append({"ref_number": ref, "tile": tile, "event_kind": trig.kind,
                                "event_amplitude_mag": round(float(trig.amplitude_mag), 3), "vsx_name": v.get("vsx_name"),
                                "vsx_type": vtype, "vsx_amplitude_mag": vamp, "reason": reason})
                continue
            cid = _case_id("known_variable", tile, ref, trig.kind, round(trig.epoch_start, 2))
            pk = _packet(cid, stars[tile][ref], trig, res.inp, ensemble_for(ctx, ref, res.curve, trig.evidence), vsx_withheld=True)
            cases.append(Case(cid, "known_variable", True, trig.kind, tile, ref, pk, shared_shift_hits(pk)))
            n_kv += 1
    say(f"  known variables: {n_kv} kept, {sum(skipped.values())} dropped {dict(skipped)}")
    if info is not None:
        info.update({"known_variables_kept": n_kv, "known_variables_dropped": sum(skipped.values()),
                     "known_variable_drop_reasons": dict(skipped), "dropped_known_variables": dropped})
    return sorted(cases, key=lambda c: c.case_id)


def save_cases(cases: Sequence[Case], path: str | os.PathLike[str], *, seed: int, per_family: int, snapshot_digest: str,
               excluded_from: str | None = None, build_info: dict[str, Any] | None = None) -> None:  # fmt: skip
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    head = {"version": VERSION, "seed": seed, "per_family": per_family, "snapshot_digest": snapshot_digest}
    if excluded_from:
        head["injected_cases_excluded_from"] = excluded_from
    if build_info:
        head["build"] = build_info
    p.write_text(json.dumps({**head, "counts": dict(Counter(c.group for c in cases)), "cases": [c.to_dict() for c in cases]}, indent=1) + "\n")


def load_cases(path: str | os.PathLike[str]) -> list[Case]:
    d = json.loads(Path(path).read_text())
    return [Case(c["case_id"], c["group"], c["real"], c["family"], c["tile"], c["ref_number"], ContextPacket.model_validate(c["packet"]),
                 tuple(c.get("shared_shift", ()))) for c in d["cases"]]


def shift_summary(cases: Sequence[Case]) -> dict[str, Any]:
    """How many cases the report-only shared-plate-shift check hits, by group. No trigger is rejected here."""
    out: dict[str, Any] = {}
    for group in ("injected", "constant", "known_variable"):
        rows = [c for c in cases if c.group == group]
        live = {c.case_id: shared_shift_hits(c.packet) for c in rows}
        hit = [c for c in rows if live[c.case_id]]
        out[group] = {"cases": len(rows), "hit_cases": len(hit), "hit_plates": sum(len(live[c.case_id]) for c in hit),
                      "examples": [{"case_id": c.case_id, "ref_number": c.ref_number, "family": c.family,
                                    "plates": [h["plate"] for h in live[c.case_id]]} for c in hit[:5]]}
    return out


# ------------------------------------------------------------------------------- the runs


def estimate_cost(n_cases: int, arms: Sequence[str], blocks: Sequence[int], judge_variants: Sequence[str] = ()) -> float:
    """Before the cache. Each judge variant runs alone and once per removed block."""
    per_case = sum(ARM_CALLS[a] for a in arms) + (1 + len(judge_variants)) * len(blocks) * ARM_CALLS["judge"]
    per_case += len(judge_variants) * ARM_CALLS["judge"]
    return round(n_cases * per_case * COST_PER_CALL, 2)


def arm_name(arm: str, block: int | None = None, variant: str | None = None) -> str:
    """'judge', 'judge-no-block-2', 'judge-v1', 'judge-v1-no-block-2', 'full', ..."""
    return arm + (f"-{variant}" if variant else "") + (f"-no-block-{block}" if block is not None else "")


def _run_arm(cases: Sequence[Case], arm: str, block: int | None, make_gateway: Callable[[str], L.Gateway], base: str, model: str,
             concurrency: int, variant: str | None = None) -> dict[str, dict[str, Any]]:  # fmt: skip
    async def one(c: Case) -> tuple[str, dict[str, Any]]:
        pk = drop_block(c.packet, block) if block is not None else c.packet
        gw = make_gateway(f"{arm}{'-' + variant if variant else ''}-{block}-{c.case_id}")
        if base == "fallback":
            res = await run_debate(pk, fallback_agents(gw, judge_variant=variant), arm=arm, summary=False, model_id=model)
        else:
            from computers.crew.base import nooa_client

            with L.Shim(gw) as shim:
                client = nooa_client(shim.base_url)
                try:
                    res = await run_debate(pk, nooa_agents(client, gw, judge_variant=variant), arm=arm, summary=False, model_id=model)
                finally:
                    await client.aclose()
        calls = res.calls
        return c.case_id, {
            "verdict": res.verdict.verdict if res.verdict else None, "cause": res.verdict.cause if res.verdict else None,
            "failure": res.failure, "calls": len(calls), "hits": sum(bool(x["hit"]) for x in calls),
            "tokens_in": sum(int(x["tokens_in"] or 0) for x in calls), "tokens_out": sum(int(x["tokens_out"] or 0) for x in calls),
            "cost_usd": sum(float(x["cost_usd"] or 0) for x in calls), "removed": len(res.removed()),
        }  # fmt: skip

    async def all_() -> list[tuple[str, dict[str, Any]]]:
        sem = asyncio.Semaphore(concurrency)

        async def guarded(c: Case) -> tuple[str, dict[str, Any]]:
            async with sem:
                return await one(c)

        return await asyncio.gather(*(guarded(c) for c in cases))

    return dict(asyncio.run(all_()))


def run_bench(
    cases: Sequence[Case],
    *,
    cfg: L.ModelConfig,
    cache_dir: str | os.PathLike[str],
    log_path: str | os.PathLike[str],
    arms: Sequence[str] = ("judge", "skeptic", "full"),
    blocks: Sequence[int] = BLOCKS,
    judge_variants: Sequence[str] = (),
    base: str = "nooa",
    budget: L.RunBudget | None = None,
    transport: Any = None,
    env: Any = None,
    concurrency: int = 4,
    n_boot: int = 2000,
    say: Callable[[str], None] = lambda _: None,
) -> dict[str, Any]:
    budget = budget or L.RunBudget()

    def make_gateway(tag: str) -> L.Gateway:
        return L.Gateway(cfg, cache_dir=cache_dir, log_path=log_path, budget=budget, transport=transport, env=env, run_id=f"l3-{tag}")

    runs: dict[str, dict[str, dict[str, Any]]] = {}
    for arm in arms:
        say(f"arm {arm} ...")
        runs[arm] = _run_arm(cases, arm, None, make_gateway, base, cfg.model, concurrency)
    for b in blocks:
        say(f"judge without block {b} ...")
        runs[arm_name("judge", b)] = _run_arm(cases, "judge", b, make_gateway, base, cfg.model, concurrency)
    for v in judge_variants:
        A.judge_spec(v)  # an unknown variant fails before any call
        say(f"judge, prompt {v} ...")
        runs[arm_name("judge", None, v)] = _run_arm(cases, "judge", None, make_gateway, base, cfg.model, concurrency, v)
        for b in blocks:
            say(f"judge, prompt {v}, without block {b} ...")
            runs[arm_name("judge", b, v)] = _run_arm(cases, "judge", b, make_gateway, base, cfg.model, concurrency, v)
    scored = {name: score(cases, r) for name, r in runs.items()}
    diffs = {}
    pairs = [("full", "judge"), ("skeptic", "judge"), ("full", "skeptic")] + [(arm_name("judge", b), "judge") for b in blocks]
    for i, v in enumerate(judge_variants):
        pairs.append((arm_name("judge", None, v), "judge"))  # the prompt, on the same packet
        for b in blocks:
            nb = arm_name("judge", b, v)
            pairs.append((nb, arm_name("judge", b)))  # the prompt, both without block b
            pairs.append((nb, arm_name("judge", None, v)))  # the block, under this prompt
            pairs.append((nb, "judge"))  # both changes against the current default
        for w in judge_variants[:i]:
            pairs.append((arm_name("judge", None, v), arm_name("judge", None, w)))
    for a, b in pairs:
        if a in runs and b in runs:
            diffs[f"{a} minus {b}"] = paired_difference(cases, runs[a], runs[b], n_boot=n_boot)
    return {"note": NOTE, "version": VERSION, "base": base, "model": cfg.model, "provider": cfg.provider, "cases": len(cases),
            "case_ids": sorted(c.case_id for c in cases), "judge_variants": list(judge_variants),
            "groups": dict(Counter(c.group for c in cases)), "arms": scored, "differences": diffs,
            "spent_usd": round(budget.spent, 4), "cap_usd": budget.cap_usd, "runs": runs}  # fmt: skip


# -------------------------------------------------------------------------------- scoring


def _said_real(r: dict[str, Any] | None) -> bool:
    return bool(r) and r.get("verdict") == "real_event"


def _balanced(cases: Sequence[Case], run: dict[str, dict[str, Any]], idx: np.ndarray | None = None) -> float:
    sel = list(cases) if idx is None else [cases[i] for i in idx]
    pos = [c for c in sel if c.real]
    neg = [c for c in sel if not c.real]
    rec = np.mean([_said_real(run.get(c.case_id)) for c in pos]) if pos else float("nan")
    spec = np.mean([not _said_real(run.get(c.case_id)) for c in neg]) if neg else float("nan")
    return float((rec + spec) / 2)


def score(cases: Sequence[Case], run: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Recall, specificity, balanced accuracy, per-group verdicts, cause accuracy, failures and cost of one arm."""
    pos = [c for c in cases if c.real]
    neg = [c for c in cases if not c.real]
    by_group: dict[str, dict[str, int]] = {}
    for c in cases:
        r = run.get(c.case_id) or {}
        by_group.setdefault(c.group, Counter())[r.get("verdict") or "failed"] += 1
    judged_real = [c for c in pos if _said_real(run.get(c.case_id))]
    cause_ok = [c for c in judged_real if run[c.case_id]["cause"] == (EXPECTED_CAUSE[c.family] if c.group == "injected" else KIND_CAUSE.get(c.family))]
    rs = [run.get(c.case_id) or {} for c in cases]
    n = max(len(cases), 1)
    return {
        "recall": round(float(np.mean([_said_real(run.get(c.case_id)) for c in pos])), 3) if pos else None,
        "specificity": round(float(np.mean([not _said_real(run.get(c.case_id)) for c in neg])), 3) if neg else None,
        "balanced_accuracy": round(_balanced(cases, run), 3),
        "inconclusive_share": round(sum(r.get("verdict") == "inconclusive" for r in rs) / n, 3),
        "cause_accuracy": round(len(cause_ok) / len(judged_real), 3) if judged_real else None,
        "verdicts_by_group": {g: dict(v) for g, v in sorted(by_group.items())},
        "failures": sum(bool(r.get("failure")) for r in rs),
        "calls_per_case": round(sum(r.get("calls", 0) for r in rs) / n, 2),
        "tokens_in_per_case": round(sum(r.get("tokens_in", 0) for r in rs) / n),
        "cost_usd": round(sum(r.get("cost_usd", 0.0) for r in rs), 4),
        "claims_removed": sum(r.get("removed", 0) for r in rs),
    }  # fmt: skip


def paired_difference(cases: Sequence[Case], a: dict, b: dict, *, n_boot: int = 2000, seed: int = 0) -> dict[str, float]:
    """Balanced accuracy of `a` minus `b` on the same cases, with a 95% bootstrap interval (cases drawn within each label)."""
    rng = np.random.default_rng(seed)
    pos = np.array([i for i, c in enumerate(cases) if c.real])
    neg = np.array([i for i, c in enumerate(cases) if not c.real])
    d = []
    for _ in range(n_boot):
        idx = np.concatenate([rng.choice(pos, len(pos)) if len(pos) else pos, rng.choice(neg, len(neg)) if len(neg) else neg]).astype(int)
        d.append(_balanced(cases, a, idx) - _balanced(cases, b, idx))
    lo, hi = np.percentile(d, [2.5, 97.5])
    diff = _balanced(cases, a) - _balanced(cases, b)
    verdict = "better" if lo > 0 else ("worse" if hi < 0 else "not shown")
    return {"difference": round(diff, 3), "low": round(float(lo), 3), "high": round(float(hi), 3), "verdict": verdict}


def format_report(r: dict[str, Any]) -> str:
    lines = [f"L3 benchmark {r['version']} on {r['base']} ({r['model']} via {r['provider']}): {r['cases']} cases {r['groups']}", r["note"], ""]
    lines.append(f"{'arm':<20} {'bal.acc':>7} {'recall':>7} {'specif':>7} {'inconc':>7} {'cause':>6} {'fail':>5} {'calls':>6} {'tok/case':>9} {'cost':>8}")
    for name, s in r["arms"].items():
        cause = "-" if s["cause_accuracy"] is None else f"{s['cause_accuracy']:.2f}"
        lines.append(f"{name:<20} {s['balanced_accuracy']:>7.3f} {s['recall']:>7.3f} {s['specificity']:>7.3f} {s['inconclusive_share']:>7.3f} "
                     f"{cause:>6} {s['failures']:>5} {s['calls_per_case']:>6.2f} {s['tokens_in_per_case']:>9} ${s['cost_usd']:>7.4f}")  # fmt: skip
    lines += ["", "Verdicts by group:"]
    for name, s in r["arms"].items():
        lines.append(f"  {name:<20} {s['verdicts_by_group']}")
    lines += ["", "Paired differences in balanced accuracy (95% bootstrap interval):"]
    for k, d in r["differences"].items():
        lines.append(f"  {k:<44} {d['difference']:+.3f} ({d['low']:+.3f} to {d['high']:+.3f})  {d['verdict']}")
    lines.append(f"\nSpent ${r['spent_usd']:.4f} of a ${r['cap_usd']:.2f} cap.")
    return "\n".join(lines)


# ------------------------------------------------------------- the judge-prompt decision

SPEC_FLOOR = 0.97  # record 0017: a winning arm calls at most 1 of the 37 not-real cases of v0 real


def decide(v0: dict[str, Any], confirm: dict[str, Any], block: int = 2) -> dict[str, Any]:
    """Record 0017's rule, fixed before the run, applied to two benchmark reports (the selection set and a confirmation
    set with new planted signals). Each change is adopted only on its own paired difference, on both sets.

    1. The winner is the variant arm (prompt v, with or without `block`) with the highest balanced accuracy on `v0`
       among those with specificity at least SPEC_FLOOR. Ties go to the arm that keeps the block, then to the earlier
       variant.
    2. Its prompt is adopted if it beats the base prompt on the same packet with an interval above zero on both sets,
       and its specificity on the confirmation set is at least SPEC_FLOOR.
    3. The block is removed if, under the prompt in use after step 2, the arm without it beats the arm with it with an
       interval above zero on both sets, and its specificity is at least SPEC_FLOOR on both.
    """
    if set(v0.get("case_ids", [])) == set(confirm.get("case_ids", [None])):
        raise ValueError("the confirmation report was run on the same cases as the selection report")
    names = [arm_name("judge", b, v) for v in A.JUDGE_VARIANTS for b in (None, block)]
    need = {"judge", arm_name("judge", block), *names}
    for label, r in (("selection", v0), ("confirmation", confirm)):
        missing = sorted(need - set(r["arms"]))
        if missing:
            raise KeyError(f"the {label} report lacks the arms {missing}; run bench-run with --arms judge --blocks {block} "
                           f"--judge-variants {','.join(A.JUDGE_VARIANTS)}")  # fmt: skip
    reasons: list[str] = []

    def ok(r: dict[str, Any], a: str, b: str) -> bool:
        return r["differences"][f"{a} minus {b}"]["low"] > 0

    def spec(r: dict[str, Any], a: str) -> float:
        return float(r["arms"][a]["specificity"])

    eligible = [a for a in names if spec(v0, a) >= SPEC_FLOOR]
    for a in names:
        if a not in eligible:
            reasons.append(f"{a}: specificity {spec(v0, a):.3f} on the selection set is below {SPEC_FLOOR}")
    winner = min(eligible, key=lambda a: (-v0["arms"][a]["balanced_accuracy"], "-no-block-" in a, names.index(a)), default=None)
    variant = None
    adopt = False
    if winner is None:
        reasons.append("no variant arm is eligible, so the base prompt stays")
    else:
        variant = winner.split("-")[1]
        same_packet = arm_name("judge", block if "-no-block-" in winner else None)
        adopt = ok(v0, winner, same_packet) and ok(confirm, winner, same_packet) and spec(confirm, winner) >= SPEC_FLOOR
        d0, d1 = (r["differences"][f"{winner} minus {same_packet}"] for r in (v0, confirm))
        reasons.append(f"winner {winner}; against {same_packet}: {d0['difference']:+.3f} ({d0['low']:+.3f} to {d0['high']:+.3f}) on the "
                       f"selection set, {d1['difference']:+.3f} ({d1['low']:+.3f} to {d1['high']:+.3f}) on the confirmation set; "
                       f"specificity {spec(confirm, winner):.3f} on the confirmation set: prompt {'adopted' if adopt else 'not adopted'}")  # fmt: skip
    use = variant if adopt else None
    with_b, without_b = arm_name("judge", None, use), arm_name("judge", block, use)
    remove = all(ok(r, without_b, with_b) and spec(r, without_b) >= SPEC_FLOOR for r in (v0, confirm))
    e0, e1 = (r["differences"][f"{without_b} minus {with_b}"] for r in (v0, confirm))
    reasons.append(f"block {block} under the {'prompt ' + use if use else 'base prompt'}: {e0['difference']:+.3f} ({e0['low']:+.3f} to "
                   f"{e0['high']:+.3f}) and {e1['difference']:+.3f} ({e1['low']:+.3f} to {e1['high']:+.3f}): "
                   f"{'removed' if remove else 'kept'}")  # fmt: skip
    return {"winner": winner, "prompt": use, "remove_block": block if remove else None, "default_arm": arm_name("judge", block if remove else None, use),
            "spec_floor": SPEC_FLOOR, "reasons": reasons}  # fmt: skip
