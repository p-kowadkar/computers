"""Release checks and offline reproduction of the L3 benchmark (plan S20).

The public repository cannot carry derived labelled case sets under the data contract's DASCH rule. The release
therefore prepares a git-ignored local bundle from this checkout's cases and response cache, and reproduces the
Sprint 10/0017 numbers from it. A fresh clone rebuilds that bundle from the manifests and a live run; the command
says exactly what is missing rather than pretending the numbers are self-contained.
"""
from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path
from typing import Any

from computers.crew import l3bench as B
from computers.crew import llm as L

__all__ = ["ARMS", "prepare", "reproduce", "summarise_report"]

ARMS = ("judge", "judge-no-block-2", "judge-v1", "judge-v1-no-block-2", "judge-v2", "judge-v2-no-block-2")
METRICS = ("recall", "specificity", "balanced_accuracy", "inconclusive_share", "cause_accuracy", "verdicts_by_group", "failures")
RUN_PREFIXES = ("l3-judge-None-", "l3-judge-2-", "l3-judge-v1-None-", "l3-judge-v1-2-", "l3-judge-v2-None-", "l3-judge-v2-2-")


def summarise_report(r: dict[str, Any]) -> dict[str, Any]:
    return {"arms": {name: {m: r["arms"][name][m] for m in METRICS} for name in ARMS if name in r["arms"]},
            "differences": r.get("differences", {}), "case_ids": r.get("case_ids", [])}  # fmt: skip


def _copy_cases(data_dir: Path, dest: Path) -> None:
    for version in ("v0", "v0-seed1"):
        src = data_dir / "gold" / "l3bench" / version / "cases.json"
        if not src.is_file():
            raise FileNotFoundError(f"{src} is missing; build it with `computers crew bench-build`")
        out = dest / "cases" / version / "cases.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, out)


def _copy_cache(data_dir: Path, dest: Path) -> int:
    log = data_dir / "llm_log" / "l3bench-nooa.jsonl"
    if not log.is_file():
        raise FileNotFoundError(f"{log} is missing; run the L3 benchmark once with the key")
    keys = set()
    for line in log.read_text().splitlines():
        row = json.loads(line)
        if row.get("status") == "ok" and any(row["run_id"].startswith(p) for p in RUN_PREFIXES):
            keys.add(row["cache_key"])
    n = 0
    for key in sorted(keys):
        src = data_dir / "llm_cache" / key[:2] / f"{key}.json"
        if not src.is_file():
            continue
        out = dest / "cache" / key[:2] / f"{key}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, out)
        n += 1
    if n == 0:
        raise FileNotFoundError("no cached judge responses for the 0017 arms; run the live benchmark first")
    return n


def prepare(data_dir: str | Path) -> dict[str, Any]:
    """Copy the local cases, the 0017 response cache and the expected metrics into `data/gold/release`."""
    data_dir = Path(data_dir)
    dest = data_dir / "gold" / "release"
    _copy_cases(data_dir, dest)
    n = _copy_cache(data_dir, dest)
    expected = {}
    for name, version in (("v0", "v0"), ("confirm", "v0-seed1")):
        path = data_dir / "reports" / ("l3bench-judge-v0.json" if name == "v0" else "l3bench-judge-confirm.json")
        if not path.is_file():
            raise FileNotFoundError(f"{path} is missing; run the 0017 benchmark")
        expected[version] = summarise_report(json.loads(path.read_text()))
    decision_path = data_dir / "reports" / "l3bench-judge-v0-decision.json"
    expected["decision"] = json.loads(decision_path.read_text()) if decision_path.is_file() else None
    (dest / "expected.json").write_text(json.dumps(expected, indent=1, sort_keys=True) + "\n")
    return {"path": str(dest), "cache_entries": n, "cases": {v: len(expected[v]["case_ids"]) for v in ("v0", "v0-seed1")},
            "decision": expected["decision"]["default_arm"] if expected["decision"] else None}  # fmt: skip


def _compare(got: dict[str, Any], want: dict[str, Any], label: str) -> list[str]:
    problems = []
    if set(got["arms"]) != set(want["arms"]):
        problems.append(f"{label}: arms differ: {sorted(got['arms'])} vs {sorted(want['arms'])}")
    for arm in sorted(set(got["arms"]) & set(want["arms"])):
        for metric in METRICS:
            if got["arms"][arm][metric] != want["arms"][arm][metric]:
                problems.append(f"{label}/{arm}/{metric}: {got['arms'][arm][metric]} != {want['arms'][arm][metric]}")
    if got["differences"] != want["differences"]:
        problems.append(f"{label}: paired differences differ")
    if got["case_ids"] != want["case_ids"]:
        problems.append(f"{label}: case ids differ")
    return problems


def reproduce(data_dir: str | Path, *, work_dir: str | Path | None = None) -> dict[str, Any]:
    """Replay the 0017 benchmark from the prepared bundle, with no key and no network."""
    data_dir = Path(data_dir)
    bundle = data_dir / "gold" / "release"
    if not (bundle / "expected.json").is_file():
        raise FileNotFoundError(f"{bundle} is missing; run `computers release prepare` on a checkout with the live runs")
    expected = json.loads((bundle / "expected.json").read_text())
    tmp = Path(work_dir) if work_dir else Path(tempfile.mkdtemp(prefix="computers-release-"))
    (tmp / "gold" / "l3bench").mkdir(parents=True, exist_ok=True)
    shutil.copytree(bundle / "cache", tmp / "cache", dirs_exist_ok=True)
    cfg = L.ModelConfig("anthropic/claude-haiku-5.5", "anthropic", 0.10, 0.50, max_tokens=4000, reasoning=None)
    reports = {}
    problems = []
    for version in ("v0", "v0-seed1"):
        shutil.copytree(bundle / "cases" / version, tmp / "gold" / "l3bench" / version, dirs_exist_ok=True)
        cases = B.load_cases(tmp / "gold" / "l3bench" / version / "cases.json")
        r = B.run_bench(cases, cfg=cfg, cache_dir=tmp / "cache", log_path=tmp / f"{version}.jsonl", arms=("judge",),
                        blocks=(2,), judge_variants=("v1", "v2"), base="nooa", env={}, concurrency=4, n_boot=2000)
        reports[version] = r
        problems += _compare(summarise_report(r), expected[version], version)
    decision = B.decide(reports["v0"], reports["v0-seed1"])
    if expected.get("decision") and decision["default_arm"] != expected["decision"]["default_arm"]:
        problems.append(f"decision: {decision['default_arm']} != {expected['decision']['default_arm']}")
    out = {"reproduced": not problems, "problems": problems, "decision": decision,
           "arms": {v: {a: reports[v]["arms"][a]["balanced_accuracy"] for a in ARMS if a in reports[v]["arms"]} for v in reports},
           "spent_usd": sum(r["spent_usd"] for r in reports.values()), "work_dir": str(tmp)}  # fmt: skip
    (tmp / "reproduced.json").write_text(json.dumps(out, indent=1) + "\n")
    return out
