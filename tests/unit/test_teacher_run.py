"""S13's teacher pass: cached Cannon calls, filters, and the hand-check sheet. No network."""
import json

import pytest

pytest.importorskip("pydantic")
pytest.importorskip("httpx")
from crew_fakes import Scripted
from test_crew_debate import CFG, pk1

from computers.crew import teacher as T
from computers.crew.schemas import Evidence
from computers.ml.verdict_distill.dataset import Example


def reply(**kw):
    r = {"verdict": "real_event", "cause": "real_dip", "confidence": 0.7, "evidence_ids": ["E-001"],
         "rationale": "Several plates agree."}
    r.update(kw)
    return r


def an_example(i=0, truth="real"):
    p = pk1(seed=i)
    p = p.model_copy(update={"candidate_id": f"cand{i}", "evidence": [*p.evidence, Evidence(id="E-900", block=5, kind="cutout", payload={"x": 1})]})
    return Example(f"T-{i}", p.model_dump(mode="json"), truth, "real_dip" if truth == "real" else None, "injected",
                   "m44", i, "dip", image_evidence=False, split="train", evidence_table="TABLE")


def run(tmp_path, examples, transport, name="run"):
    return T.run_teacher(examples, cfg=CFG, cache_dir=tmp_path / "cache", log_path=tmp_path / f"{name}.jsonl",
                         base="fallback", transport=transport, env={"OPENROUTER_API_KEY": "k"}, concurrency=2)  # fmt: skip


def test_the_teacher_uses_the_current_prompt_without_blocks_2_and_5_and_filters_replies(tmp_path):
    t = Scripted({"JudgeReply": reply()})
    r = run(tmp_path, [an_example()], t)
    assert r["accepted"] == 1 and r["reasons"] == {"accepted": 1} and r["cost_usd"] > 0
    text = json.dumps(t.calls[0]["payload"]["messages"])
    assert "You read the evidence table" in text and "CENTURY SUMMARY" not in text and "E-900" not in text
    row = r["rows"][0]
    assert row["truth"] == "real" and row["reply"]["verdict"] == "real_event" and row["prompt_hash"]


def test_a_rejected_reply_is_kept_with_its_reason_and_a_replay_costs_nothing(tmp_path):
    bad = reply(evidence_ids=["E-999"])
    first = run(tmp_path, [an_example()], Scripted({"JudgeReply": bad}))
    assert first["accepted"] == 0 and first["rows"][0]["reason"] in ("unknown_evidence_ids: E-999", "no_evidence_ids")

    class Boom:
        def post(self, *a, **k):
            raise AssertionError("network touched")

    again = run(tmp_path, [an_example()], Boom(), "again")
    assert again["cost_usd"] == 0.0 and again["cache_hits"] == again["calls"] and again["rows"][0]["reason"] == first["rows"][0]["reason"]


def test_the_verification_sheet_is_deterministic_and_refuses_an_unmeasured_error_rate(tmp_path):
    t = Scripted({"JudgeReply": reply()})
    examples = [an_example(i, "unknown") for i in range(5)]
    r = run(tmp_path, examples, t)
    a = T.sample_verification(examples, r, n=3, seed=7)
    b = T.sample_verification(examples, r, n=3, seed=7)
    assert [x["example_id"] for x in a] == [x["example_id"] for x in b] and len(a) == 3
    assert all(x["human_verdict"] is None for x in a)
    assert T.score_verification(a)["verified"] is False
    for row in a:
        row["human_verdict"] = "real_event"
        row["human_cause"] = "real_dip"
    scored = T.score_verification(a)
    assert scored["verified"] and scored["teacher_error_rate"] == 0.0 and scored["cause_checked"] == 3
