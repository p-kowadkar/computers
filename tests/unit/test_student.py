"""S14's zero-shot scoring, teacher agreement and confidence router. No model runtime needed."""
import json

import pytest

from computers.ml.verdict_distill import router
from computers.ml.verdict_distill import student as S
from computers.ml.verdict_distill.dataset import Example


def ex(i, truth, cause=None):
    return Example(f"T-{i}", {"candidate_id": f"c{i}", "evidence": [{"id": "E-001"}]}, truth, cause, "injected",
                   "m44" if i % 2 == 0 else "tcrb", i, "dip", False, "train", "TABLE")  # fmt: skip


def reply(verdict, cause, eid="E-001"):
    return {"verdict": verdict, "cause": cause, "confidence": 0.8, "evidence_ids": [eid], "rationale": "Short."}


def test_extract_reply_takes_the_first_json_object_and_ignores_the_rationale():
    assert S.extract_reply('{"verdict": "real_event"}\nBecause.') == {"verdict": "real_event"}
    assert S.extract_reply("no json") is None and S.extract_reply("{broken") is None


def test_zero_shot_scores_accuracy_schema_citations_and_latency():
    examples = [ex(0, "real", "real_dip"), ex(1, "not_real"), ex(2, "real", "real_dip"), ex(3, "unknown")]
    outputs = iter([
        json.dumps(reply("real_event", "real_dip")),
        json.dumps(reply("inconclusive", "unknown")),
        json.dumps(reply("artifact", "dust", "E-999")),
        "not json",
    ])
    r = S.evaluate(examples, lambda prompt: next(outputs), model="fake")
    assert r["cases"] == 4 and r["known_truth_cases"] == 3
    assert r["verdict_accuracy"] == pytest.approx(2 / 3, abs=1e-4) and r["cause_accuracy"] == 0.5
    assert r["schema_valid_rate"] == 0.5 and r["citation_valid_rate"] == 0.5
    assert r["accuracy_by_tile"]["m44"]["cases"] == 2 and r["cost_usd"] == 0.0


def test_teacher_agreement_uses_the_packet_candidate_id():
    examples = [ex(0, "real", "real_dip"), ex(1, "not_real")]
    report = {"rows": [{"example_id": "T-0", "reply": reply("real_event", "real_dip")},
                       {"example_id": "T-1", "reply": reply("inconclusive", "unknown")}]}
    teacher = {"c0": {"verdict": "real_event", "cause": "real_dip"}, "c1": {"verdict": "artifact", "cause": "dust"}}
    a = S.agreement_with_teacher(report, examples, teacher)
    assert a == {"cases": 2, "same_verdict": 0.5, "same_verdict_and_cause": 0.5}
    reports = [{"runs": {"judge-v1-no-block-2": {"c0": {"verdict": "real_event", "cause": "real_dip"}}}}]
    assert S.parse_teacher_verdicts(*reports)["c0"]["verdict"] == "real_event"


def test_the_blended_router_calibrates_on_validation_and_reports_test():
    from computers.ml.verdict_distill.evaluate import evaluate_with_router

    examples = [
        Example("T-0", {"candidate_id": "c0", "evidence": [{"id": "E-001"}]}, "real", "real_dip", "injected", "m44", 0, "dip", False, "train", "T"),
        Example("T-1", {"candidate_id": "c1", "evidence": [{"id": "E-001"}]}, "not_real", None, "constant", "tcrb", 1, "outburst", False, "validation", "T"),
    ]
    report = {"rows": [{"example_id": "T-0", "correct": True, "reply": reply("real_event", "real_dip")},
                       {"example_id": "T-1", "correct": False, "reply": {**reply("inconclusive", "unknown"), "confidence": 0.2}}]}
    teacher = {"c0": {"verdict": "real_event", "cause": "real_dip"}, "c1": {"verdict": "inconclusive", "cause": "unknown"}}
    out = evaluate_with_router(examples, report, teacher)
    assert out["calibrated"] and out["validation"]["accuracy"] == 1.0 and out["validation"]["escalated_share"] == 1.0
    assert out["test"]["cases"] == 0 and out["train_rows"] == 1


def test_the_router_prefers_the_student_when_it_is_right_and_reports_escalation():
    rows = [
        {"confidence": 0.9, "correct": True, "teacher_correct": True, "student_cost": 0.0, "teacher_cost": 0.001},
        {"confidence": 0.8, "correct": True, "teacher_correct": False, "student_cost": 0.0, "teacher_cost": 0.001},
        {"confidence": 0.2, "correct": False, "teacher_correct": True, "student_cost": 0.0, "teacher_cost": 0.001},
    ]
    r = router.calibrate_router(rows)
    assert r["threshold"] == 0.8 and r["blended_accuracy"] == 1.0 and r["escalated_share"] == pytest.approx(1 / 3, abs=1e-3)
    assert router.route(0.8, 0.8) == "student" and router.route(0.79, 0.8) == "teacher"
    assert router.calibration_error([0.9, 0.8, 0.2], [True, True, False]) >= 0
    with pytest.raises(ValueError):
        router.calibrate_router([])
