"""S20's release bundle: cases, cached responses and expected metrics, without publishing derived data."""
import json

import pytest

pytest.importorskip("pydantic")
from test_crew_debate import pk1

from computers import release as R
from computers.crew import l3bench as B


def a_case(i=0):
    return B.Case(f"L3-{i:012d}", "constant", False, "outburst", "m44", i, pk1(seed=i))


def test_prepare_copies_cases_cache_and_expected_metrics(tmp_path):
    data = tmp_path / "data"
    for version in ("v0", "v0-seed1"):
        B.save_cases([a_case()], data / "gold" / "l3bench" / version / "cases.json", seed=0, per_family=1, snapshot_digest="sha256:x")
    key = "a" * 64
    (data / "llm_cache" / key[:2]).mkdir(parents=True)
    (data / "llm_cache" / key[:2] / f"{key}.json").write_text("{}")
    (data / "llm_log").mkdir(parents=True)
    (data / "llm_log" / "l3bench-nooa.jsonl").write_text(json.dumps({"run_id": "l3-judge-v1-2-L3-0", "status": "ok", "cache_key": key}) + "\n")
    arm = {m: 0 for m in R.METRICS}
    for name in ("l3bench-judge-v0.json", "l3bench-judge-confirm.json"):
        (data / "reports").mkdir(exist_ok=True)
        (data / "reports" / name).write_text(json.dumps({"arms": {"judge-v1-no-block-2": arm}, "differences": {}, "case_ids": ["L3-000000000000"]}))
    (data / "reports" / "l3bench-judge-v0-decision.json").write_text(json.dumps({"default_arm": "judge-v1-no-block-2"}))
    r = R.prepare(data)
    assert r["cache_entries"] == 1 and r["cases"] == {"v0": 1, "v0-seed1": 1} and r["decision"] == "judge-v1-no-block-2"
    assert (data / "gold" / "release" / "cache" / key[:2] / f"{key}.json").is_file()
    with pytest.raises(FileNotFoundError):
        R.reproduce(tmp_path / "empty")


def test_the_summary_keeps_only_the_recorded_metrics():
    arm = {m: 1 for m in R.METRICS}
    arm["cost_usd"] = 0.1
    r = {"arms": {"judge": arm}, "differences": {"x": 1}, "case_ids": ["c"]}
    s = R.summarise_report(r)
    assert "cost_usd" not in s["arms"]["judge"] and s["case_ids"] == ["c"] and s["differences"] == {"x": 1}
