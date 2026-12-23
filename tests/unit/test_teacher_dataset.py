"""S13's plain teacher examples, truth filters, split and student format. No model."""
import json

import pytest

from computers.ml.verdict_distill import dataset as D
from computers.ml.verdict_distill import format as F


def packet(evidence=None):
    return {"candidate_id": "c1", "star": {"tile": "m44", "ref_number": 7}, "event": {"kind": "dip", "epoch_start": 1920.0},
            "evidence": evidence if evidence is not None else [{"id": "E-001", "block": 1, "kind": "identity", "payload": {}}]}  # fmt: skip


def example(**kw):
    base = {"example_id": "T-1", "packet": packet(), "truth": "real", "cause": "real_dip", "source": "injected", "tile": "m44",
            "ref_number": 7, "family": "dip", "image_evidence": False, "split": "train", "evidence_table": "TABLE"}
    base.update(kw)
    return D.Example(**base)


def reply(**kw):
    r = {"verdict": "real_event", "cause": "real_dip", "confidence": 0.7, "evidence_ids": ["E-001"],
         "rationale": "Several plates agree."}
    r.update(kw)
    return r


def test_examples_round_trip_and_split_by_tile(tmp_path):
    p = tmp_path / "examples.jsonl"
    D.save_examples([example()], p)
    assert D.load_examples(p) == [example()]
    assert D.assign_split("m44") == "train" and D.assign_split("tcrb") == "validation" and D.assign_split("tabby") == "test"
    with pytest.raises(ValueError):
        D.assign_split("elsewhere")
    assert D.summarise([example()])["by_truth"] == {"real": 1}


def test_the_filter_accepts_truth_and_rejects_each_failure_by_name():
    assert D.check_reply(example(), reply()).accepted
    assert D.check_reply(example(truth="real"), reply(verdict="inconclusive", cause="unknown")).reason.startswith("truth")
    assert D.check_reply(example(truth="artifact", cause="dust"), reply(verdict="artifact", cause="scratch")).reason.startswith("truth")
    assert D.check_reply(example(truth="not_real", cause=None), reply()).reason.startswith("truth")
    assert D.check_reply(example(truth="unknown", cause=None), reply(verdict="inconclusive", cause="unknown")).accepted
    assert D.check_reply(example(truth="unknown", cause=None), reply(verdict="artifact", cause="unknown")).reason.startswith("class_cause")
    assert D.check_reply(example(truth="unknown", cause=None), reply(verdict="real_event", cause="dust")).reason.startswith("class_cause")
    assert D.check_reply(example(), reply(evidence_ids=[])).reason == "no_evidence_ids"
    assert D.check_reply(example(), reply(evidence_ids=["E-999"])).reason.startswith("unknown_evidence_ids")
    assert D.check_reply(example(), reply(rationale="word " * 81)).reason == "rationale_over_80_words"
    assert D.check_reply(example(), None).reason == "no_reply"


def test_the_real_causes_match_the_crew_schema():
    from computers.crew.schemas import REAL_CAUSES

    assert D.REAL_CAUSES == frozenset(REAL_CAUSES)


def test_the_ml_track_imports_neither_the_crew_nor_an_llm_client():
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[2] / "src" / "computers" / "ml" / "verdict_distill"
    for p in root.glob("*.py"):
        text = p.read_text()
        assert not re.search(r"^\s*(import|from)\s+(computers\.crew|nooa|litellm|openai|anthropic)\b", text, re.MULTILINE), p


def test_the_student_format_uses_the_current_cannon_prompt_and_puts_the_rationale_after_json():
    from computers.crew import agents as A

    assert F.CANNON_SYSTEM == A.judge_spec("v1").system and F.JUDGE_TASK == A.SPECS["judge"].task
    msgs = F.chat_messages(example(), reply())
    assert [m["role"] for m in msgs] == ["system", "user", "assistant"]
    first, rationale = msgs[2]["content"].split("\n", 1)
    assert json.loads(first)["verdict"] == "real_event" and "rationale" not in json.loads(first) and rationale == "Several plates agree."
    assert "TABLE" in msgs[1]["content"] and F.NO_ARGUMENTS in msgs[1]["content"]
    text = F.render_training_example(example(), reply())
    assert "<|assistant|>" in text and F.token_lengths([text]) == [max(1, len(text) // 4)]
    assert F.length_summary([1, 2, 3]) == {"count": 3, "max": 3, "p95": 2, "p99": 2}
