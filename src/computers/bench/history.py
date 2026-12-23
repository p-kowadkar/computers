"""Bench history: the numbers in `data/reports/`, one row per metric, with the source named (plan 10.6, S19).

The report files are the record. This module reads them and never invents a missing one. Dates are fixed to the
sprint that produced them, so the generated page is reproducible from the same reports.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

__all__ = ["DATES", "History", "Row", "collect", "render_markdown"]

DATES = {
    "bench-l1.json": "2026-11-26",
    "bench-triggers-chosen.json": "2026-11-26",
    "bench-l2.json": "2026-11-27",
    "topology.json": "2026-11-27",
    "l3bench.json": "2026-12-13",
    "l3bench-judge-v0.json": "2026-12-13",
    "student-bakeoff.json": "2026-12-23",
    "direction-flip.json": "2026-12-23",
}


@dataclass(frozen=True)
class Row:
    date: str
    section: str
    metric: str
    value: float | int | str
    unit: str
    source: str
    note: str = ""


@dataclass
class History:
    rows: list[Row] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _load(data_dir: Path, name: str, h: History) -> Any:
    path = data_dir / "reports" / name
    if not path.is_file():
        h.missing.append(name)
        return None
    return json.loads(path.read_text())


def _add(h: History, name: str, section: str, metric: str, value: Any, unit: str, note: str = "") -> None:
    if isinstance(value, float):
        value = round(value, 4)
    h.rows.append(Row(DATES.get(name, "undated"), section, metric, value, unit, name, note))


def collect(data_dir: str | Path) -> History:
    """Every number the site shows, read from the reports. Missing files are named, not replaced."""
    data_dir = Path(data_dir)
    h = History()
    d = _load(data_dir, "bench-l1.json", h)
    if d:
        for config in ("raw", "l1_reject_clean", "l1_reject_detrended", "l1_keep_detrended"):
            c = d.get("configs", {}).get(config)
            if not c:
                continue
            _add(h, "bench-l1.json", "L1", f"{config} within-star scatter", c["scatter"]["within"], "mag")
            _add(h, "bench-l1.json", "L1", f"{config} false alarms at 0.3 mag", c["false_alarms"]["0.3"]["per_1000"],
                 "per 1,000 constant stars")
            for cross in c.get("crossings", []):
                if cross["level"] == 0.5 and cross["family"] in ("outburst", "dip", "step"):
                    _add(h, "bench-l1.json", "L1 completeness", f"{config} {cross['family']} amplitude at 50% recovery",
                         "not reached" if cross["estimate"] is None else cross["estimate"], "mag")
    d = _load(data_dir, "bench-triggers-chosen.json", h)
    if d:
        for kind in ("outburst", "dip", "step", "long_term", "disappearance", "any"):
            fa = d["default"]["false_alarms"].get(kind)
            if fa:
                _add(h, "bench-triggers-chosen.json", "L1 triggers", f"{kind} false alarms that survive",
                     fa["per_1000"], "per 1,000 constant stars",
                     f"{fa['survive']} of {fa.get('hosts', d['default']['false_alarms'].get('hosts', 0))} hosts")
        for kind, counts in d["default"].get("completeness", {}).get("right_type", {}).items():
            if kind in ("outburst", "dip", "step", "linear", "wave"):
                _add(h, "bench-triggers-chosen.json", "L1 completeness", f"{kind} recovered at the registry settings",
                     f"{counts[0]}/{counts[1]}", "injected signals", f"{100 * counts[0] / counts[1]:.1f}%")
        _add(h, "bench-triggers-chosen.json", "L1 triggers", "return rule", f"{d['parameters']['return_points']:g} points, "
             f"{d['parameters']['return_recovery']:g} recovery", "rule", "decision 0007")
    d = _load(data_dir, "bench-l2.json", h)
    if d:
        for name, v in d.get("variants", {}).items():
            _add(h, "bench-l2.json", "L2 ranker", f"{name} AUC", v["auc"], "AUC", "orders candidates; it does not filter (0008)")
        if "outburst_gain" in d:
            _add(h, "bench-l2.json", "L2 ranker", "outburst gain", d["outburst_gain"], "", "")
    d = _load(data_dir, "topology.json", h)
    if d:
        for tile, v in d.get("tiles", {}).items():
            _add(h, "topology.json", "Topology", f"{tile} stars entering L1", v.get("stars_in", 0), "stars")
            _add(h, "topology.json", "Topology", f"{tile} reached L2", v.get("reached_l2", 0), "stars")
            _add(h, "topology.json", "Topology", f"{tile} L1 stops", json.dumps(v.get("l1_stops", {}), sort_keys=True), "counts")
        _add(h, "topology.json", "Topology", "selected for L3", d.get("budget", {}).get("selected", 0), "stars")
    d = _load(data_dir, "l3bench.json", h)
    if d:
        for arm in ("judge", "skeptic", "full"):
            if arm in d.get("arms", {}):
                for metric in ("balanced_accuracy", "recall", "specificity"):
                    _add(h, "l3bench.json", "L3 crew", f"{arm} {metric.replace('_', ' ')}", d["arms"][arm][metric], "", "0013")
    d = _load(data_dir, "l3bench-judge-v0.json", h)
    if d:
        for arm, scores in d.get("arms", {}).items():
            if arm in ("judge", "judge-v1", "judge-v1-no-block-2", "judge-v2", "judge-v2-no-block-2"):
                for metric in ("balanced_accuracy", "recall", "specificity"):
                    _add(h, "l3bench-judge-v0.json", "L3 judge prompt", f"{arm} {metric.replace('_', ' ')}", scores[metric], "", "0017")
        _add(h, "l3bench-judge-v0.json", "L3 judge prompt", "cost of the selection run", d.get("spent_usd", 0), "US dollars")
    d = _load(data_dir, "student-bakeoff.json", h)
    if d:
        for metric, key in (("schema valid rate", "schema_valid_rate"), ("verdict accuracy", "verdict_accuracy"),
                            ("cause accuracy", "cause_accuracy"), ("citation valid rate", "citation_valid_rate"),
                            ("mean latency", "mean_latency_s")):
            if key in d:
                _add(h, "student-bakeoff.json", "Student bake-off", metric, d[key],
                     "seconds" if key == "mean_latency_s" else "", "zero-shot local Gemma 4 E4B, not a trained student")
        if d.get("teacher_agreement"):
            _add(h, "student-bakeoff.json", "Student bake-off", "agreement with the teacher verdict",
                 d["teacher_agreement"].get("same_verdict"), "", "")
        if d.get("router", {}).get("calibrated"):
            r = d["router"]
            _add(h, "student-bakeoff.json", "Student bake-off", "router blended accuracy on validation",
                 r["validation"]["accuracy"], "", f"threshold {r['router']['threshold']}")
            _add(h, "student-bakeoff.json", "Student bake-off", "router escalated share on validation",
                 r["validation"]["escalated_share"], "", "")
            _add(h, "student-bakeoff.json", "Student bake-off", "router blended cost on validation",
                 f"${r['validation']['cost_usd']:.6f}", "per case", "")
    d = _load(data_dir, "direction-flip.json", h)
    if d:
        _add(h, "direction-flip.json", "D2 rhetoric", "verdict flip rate", d.get("flip_rate"), "", "neutral against forceful advocate text")
        _add(h, "direction-flip.json", "D2 rhetoric", "schema valid rate", d.get("schema_valid_rate"), "", "")
    h.notes.append("Track B's zero-shot candidate is measured, but no student has been trained on the release dataset. The S14/S15 rows are not a model release.")
    h.notes.append("E1 was cut: it did not beat the star median on a held-out tile (0009). D1 is moot with it.")
    h.notes.append("The full debate was cut from the verdict: balanced accuracy 0.508 against 0.595 for the judge alone (0013).")
    h.notes.append("Track B's release training and the student gate have not run. Zero-shot bake-off rows appear when the report exists.")
    return h


def render_markdown(h: History) -> str:
    """A stable table for `docs/bench-history.md`."""
    lines = [
        "# Benchmark history",
        "",
        "Generated by `computers bench history` from `data/reports/`. Every row names its source. Do not edit by hand.",
        "Missing means the report is not in this checkout, not that the number is zero.",
        "",
        "| Date | Section | Metric | Value | Unit | Source | Note |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in h.rows:
        value = f"{r.value:.3f}" if isinstance(r.value, float) else str(r.value)
        lines.append(f"| {r.date} | {r.section} | {r.metric} | {value} | {r.unit} | `{r.source}` | {r.note} |")
    lines += ["", "## Notes and negative results", ""]
    lines += [f"- {n}" for n in h.notes]
    if h.missing:
        lines += ["", "Reports not present: " + ", ".join(f"`{m}`" for m in h.missing) + "."]
    return "\n".join(lines) + "\n"
