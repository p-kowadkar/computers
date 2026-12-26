"""L3 benchmark v0: the case set, the scoring and the arms (spec S10). No network."""
import json
import re
from collections import Counter

import pytest

pytest.importorskip("pydantic")
pytest.importorskip("httpx")

from crew_fakes import Scripted
from synth_leavitt import write_all
from test_crew_debate import CFG, pk1

from computers.bench import leavitt as LV
from computers.crew import agents as A
from computers.crew import l3bench as B
from computers.crew import llm as L


def case(i, group, real, family="dip", kind="dip"):
    p = pk1(kind=kind, seed=i).model_copy(update={"candidate_id": f"L3-{i:012d}"})
    return B.Case(f"L3-{i:012d}", group, real, family, "m44", i, p)


def synthetic(n_pos=6, n_neg=6):
    return [case(i, "injected", True) for i in range(n_pos)] + [case(100 + i, "constant", False, "outburst", "outburst") for i in range(n_neg)]


def verdicts(cases, said_real):
    return {c.case_id: {"verdict": "real_event" if said_real(c) else "inconclusive", "cause": "real_dip" if said_real(c) else "unknown",
                        "failure": None, "calls": 1, "tokens_in": 10, "tokens_out": 2, "cost_usd": 0.001, "removed": 0} for c in cases}  # fmt: skip


# ------------------------------------------------------------------------------- scoring


def test_a_perfect_arm_scores_one_and_an_arm_that_says_real_to_everything_scores_a_half():
    cs = synthetic()
    perfect = B.score(cs, verdicts(cs, lambda c: c.real))
    assert perfect["balanced_accuracy"] == 1.0 and perfect["recall"] == 1.0 and perfect["specificity"] == 1.0 and perfect["cause_accuracy"] == 1.0
    yes = B.score(cs, verdicts(cs, lambda c: True))
    assert yes["balanced_accuracy"] == 0.5 and yes["recall"] == 1.0 and yes["specificity"] == 0.0
    no = B.score(cs, verdicts(cs, lambda c: False))
    assert no["balanced_accuracy"] == 0.5 and no["inconclusive_share"] == 1.0 and no["cause_accuracy"] is None


def test_a_failure_counts_as_not_real_and_is_reported():
    cs = synthetic()
    v = verdicts(cs, lambda c: c.real)
    v[cs[0].case_id] = {"verdict": None, "cause": None, "failure": "cannon: LLMError: x", "calls": 1}
    s = B.score(cs, v)
    assert s["failures"] == 1 and s["recall"] == pytest.approx(5 / 6, abs=1e-3) and s["verdicts_by_group"]["injected"]["failed"] == 1


def test_a_wrong_cause_lowers_cause_accuracy_only():
    cs = synthetic()
    v = verdicts(cs, lambda c: c.real)
    v[cs[0].case_id]["cause"] = "real_outburst"
    s = B.score(cs, v)
    assert s["balanced_accuracy"] == 1.0 and s["cause_accuracy"] == pytest.approx(5 / 6, abs=1e-3)


def test_the_paired_difference_is_shown_when_one_arm_is_clearly_better_and_not_shown_for_a_tie():
    cs = synthetic(20, 20)
    good, bad = verdicts(cs, lambda c: c.real), verdicts(cs, lambda c: True)
    d = B.paired_difference(cs, good, bad, n_boot=300)
    assert d["difference"] == 0.5 and d["low"] > 0 and d["verdict"] == "better"
    assert B.paired_difference(cs, bad, good, n_boot=300)["verdict"] == "worse"
    tie = B.paired_difference(cs, good, good, n_boot=300)
    assert tie["difference"] == 0 and tie["verdict"] == "not shown"


def test_the_estimate_follows_the_arms_and_blocks():
    assert B.estimate_cost(100, ("judge",), ()) == 0.1
    assert B.estimate_cost(100, ("judge", "skeptic", "full"), B.BLOCKS) == 1.25


# --------------------------------------------------------------------------------- runs


def run(tmp_path, cases, t, **kw):
    return B.run_bench(cases, cfg=CFG, cache_dir=tmp_path / "cache", log_path=tmp_path / "l3.jsonl", transport=t, env={L.KEY_VAR: "k"},
                       base="fallback", n_boot=200, **kw)  # fmt: skip


def test_every_arm_and_block_runs_on_every_case_with_the_calls_each_arm_should_make(tmp_path):
    cs = synthetic(3, 3)
    t = Scripted()
    r = run(tmp_path, cs, t)
    assert set(r["arms"]) == {"judge", "skeptic", "full", "judge-no-block-2", "judge-no-block-3", "judge-no-block-4", "judge-no-block-9"}
    assert r["arms"]["judge"]["calls_per_case"] == 1 and r["arms"]["skeptic"]["calls_per_case"] == 2
    assert r["arms"]["full"]["calls_per_case"] >= 3 and all(r["arms"][f"judge-no-block-{b}"]["calls_per_case"] == 1 for b in B.BLOCKS)
    assert set(r["differences"]) >= {"full minus judge", "skeptic minus judge", "judge-no-block-9 minus judge"}
    assert r["spent_usd"] == pytest.approx(0.001 * len(t.calls)) and "Paired differences" in B.format_report(r)


def test_a_block_ablation_really_removes_the_block_from_what_cannon_reads(tmp_path):
    cs = synthetic(1, 1)
    t = Scripted()
    run(tmp_path, cs, t, arms=("judge",), blocks=(9,))
    judge_calls = [c for c in t.calls if c["key"] == "JudgeReply"]
    with_9, without_9 = (json.dumps(c["payload"]["messages"]) for c in judge_calls[:: len(cs)][:2])
    assert "KNOWN-ISSUE CHECKLIST" in with_9 and "KNOWN-ISSUE CHECKLIST" not in without_9 and "block 9 removed for the ablation" in without_9


def test_a_second_run_from_the_cache_gives_the_same_report_at_zero_cost(tmp_path):
    cs = synthetic(3, 3)
    first = run(tmp_path, cs, Scripted())

    class Boom:
        def post(self, *a, **k):
            raise AssertionError("network touched")

    again = B.run_bench(cs, cfg=CFG, cache_dir=tmp_path / "cache", log_path=tmp_path / "again.jsonl", transport=Boom(), env={}, base="fallback", n_boot=200)
    assert again["spent_usd"] == 0.0 and {k: v["balanced_accuracy"] for k, v in again["arms"].items()} == {k: v["balanced_accuracy"] for k, v in first["arms"].items()}


def test_the_estimate_counts_each_judge_variant_alone_and_without_each_block():
    assert B.estimate_cost(100, ("judge",), (2,), ("v1", "v2")) == 0.6  # judge, judge-no-block-2, and 2 x (alone, without 2)


# ------------------------------------------------------------- judge prompt variants (record 0017)

V2_MARK = "inconclusive is not a safe default"
V1_MARK = "You read the evidence table"


def labelled(n_pos, n_neg, offset=0):
    """Case number n is real when n % 1000 < 500, so a scripted judge can read the label from the candidate id."""
    return [case(offset + i, "injected", True) for i in range(n_pos)] + [case(offset + 500 + i, "constant", False, "outburst", "outburst") for i in range(n_neg)]


def judge_by(rule):
    """A scripted Cannon: rule(variant, has_block_2, case_number) -> True for real_event."""
    def reply(payload):
        system = payload["messages"][0]["content"]
        text = json.dumps(payload["messages"])
        variant = "v2" if V2_MARK in system else ("v1" if V1_MARK in system else None)
        n = int(re.search(r"candidate L3-(\d{12})", text).group(1))
        if rule(variant, "Block 2: CENTURY SUMMARY" in text, n):
            return {"verdict": "real_event", "cause": "real_dip", "confidence": 0.7, "evidence_ids": ["E-001"], "rationale": "Several plates agree."}
        return {"verdict": "inconclusive", "cause": "unknown", "confidence": 0.4, "evidence_ids": ["E-001"], "rationale": "Thin."}

    return reply


def variant_reports(tmp_path, rule, n=12):
    out = []
    for name, offset in (("sel", 0), ("conf", 1000)):
        t = Scripted({"JudgeReply": judge_by(rule)})
        out.append(B.run_bench(labelled(n, n, offset), cfg=CFG, cache_dir=tmp_path / "cache", log_path=tmp_path / f"{name}.jsonl", transport=t,
                               env={L.KEY_VAR: "k"}, base="fallback", n_boot=200, arms=("judge",), blocks=(2,), judge_variants=A.JUDGE_VARIANTS))  # fmt: skip
    return out


def is_real(n):
    return n % 1000 < 500


def test_each_judge_variant_runs_alone_and_without_the_block_and_sends_its_own_prompt(tmp_path):
    cs = labelled(2, 2)
    t = Scripted()
    r = run(tmp_path, cs, t, arms=("judge",), blocks=(2,), judge_variants=("v1", "v2"))
    assert set(r["arms"]) == {"judge", "judge-no-block-2", "judge-v1", "judge-v1-no-block-2", "judge-v2", "judge-v2-no-block-2"}
    assert {"judge-v1 minus judge", "judge-v1-no-block-2 minus judge-no-block-2", "judge-v1-no-block-2 minus judge-v1",
            "judge-v2-no-block-2 minus judge", "judge-v2 minus judge-v1"} <= set(r["differences"])  # fmt: skip
    systems = Counter(c["payload"]["messages"][0]["content"] for c in t.calls if c["key"] == "JudgeReply")
    assert systems == {A.ROLES["cannon"]: 8, A.ROLES["cannon_v1"]: 8, A.ROLES["cannon_v2"]: 8}  # 4 cases x 2 packets per prompt
    assert r["judge_variants"] == ["v1", "v2"] and len(r["case_ids"]) == 4
    with pytest.raises(ValueError):
        run(tmp_path, cs, Scripted(), arms=(), blocks=(), judge_variants=("v9",))


def test_the_decision_adopts_a_prompt_and_removes_the_block_only_when_each_change_wins_on_both_sets(tmp_path):
    # Only prompt v1 without block 2 finds the real cases: both changes are needed, and each shows its own gain.
    sel, conf = variant_reports(tmp_path, lambda v, b2, n: v == "v1" and not b2 and is_real(n))
    d = B.decide(sel, conf)
    assert d["winner"] == "judge-v1-no-block-2" and d["prompt"] == "v1" and d["remove_block"] == 2 and d["default_arm"] == "judge-v1-no-block-2"


def test_the_decision_skips_an_arm_below_the_specificity_floor_and_keeps_the_base_when_the_confirmation_fails(tmp_path):
    def rule(v, b2, n):
        if v == "v1":  # the best balanced accuracy, but one false real in 12 not-real cases
            return is_real(n) or n % 1000 == 500
        if v == "v2":  # finds 9 of 12 real cases on the selection set and none on the confirmation set
            return is_real(n) and n < 1000 and n % 1000 < 9
        return False

    sel, conf = variant_reports(tmp_path, rule)
    assert sel["arms"]["judge-v1"]["balanced_accuracy"] > sel["arms"]["judge-v2"]["balanced_accuracy"]
    assert sel["arms"]["judge-v1"]["specificity"] < B.SPEC_FLOOR
    d = B.decide(sel, conf)
    assert d["winner"] == "judge-v2" and d["prompt"] is None and d["remove_block"] is None and d["default_arm"] == "judge"
    assert any("below 0.97" in x for x in d["reasons"]) and any("not adopted" in x for x in d["reasons"])


def test_a_tie_goes_to_the_arm_that_keeps_the_block_and_the_block_stays_without_its_own_gain(tmp_path):
    sel, conf = variant_reports(tmp_path, lambda v, b2, n: v is not None and is_real(n))
    d = B.decide(sel, conf)
    assert d["winner"] == "judge-v1" and d["prompt"] == "v1" and d["remove_block"] is None and d["default_arm"] == "judge-v1"


def test_the_decision_refuses_one_case_set_twice_and_a_report_without_the_variant_arms(tmp_path):
    sel, conf = variant_reports(tmp_path, lambda v, b2, n: False, n=2)
    with pytest.raises(ValueError):
        B.decide(sel, sel)
    short = {**conf, "arms": {k: v for k, v in conf["arms"].items() if k != "judge-v2-no-block-2"}}
    with pytest.raises(KeyError):
        B.decide(sel, short)


def test_the_cli_runs_variants_on_a_named_case_file_writes_named_reports_and_decides(monkeypatch, capsys, tmp_path):
    from computers.cli import main

    monkeypatch.delenv(L.KEY_VAR, raising=False)
    for name, offset in (("sel", 0), ("conf", 1000)):
        B.save_cases(labelled(2, 2, offset), tmp_path / f"{name}.json", seed=0, per_family=2, snapshot_digest="sha256:x")
        argv = ["crew", "bench-run", "--offline", "--yes", "--base", "fallback", "--arms", "judge", "--blocks", "2", "--judge-variants", "v1,v2",
                "--cases", str(tmp_path / f"{name}.json"), "--report", f"l3-{name}", "--data-dir", str(tmp_path / "data")]  # fmt: skip
        assert main(argv) == 0
    r = json.loads((tmp_path / "data" / "reports" / "l3-sel.json").read_text())
    assert r["cases_path"].endswith("sel.json") and "judge-v2-no-block-2" in r["arms"] and not (tmp_path / "data" / "reports" / "l3bench.json").exists()
    capsys.readouterr()
    assert main(["crew", "bench-decide", "--report", "l3-sel", "--confirm-report", "l3-conf", "--data-dir", str(tmp_path / "data")]) == 0
    assert "default arm after this decision: judge" in capsys.readouterr().out  # every call was refused offline, so nothing wins
    assert json.loads((tmp_path / "data" / "reports" / "l3-sel-decision.json").read_text())["default_arm"] == "judge"


def test_bench_build_will_not_replace_a_case_file_without_yes(capsys, tmp_path):
    from computers.cli import main

    p = tmp_path / "cases.json"
    p.write_text("frozen\n")
    assert main(["crew", "bench-build", "--cases", str(p), "--data-dir", str(tmp_path / "data")]) == 1
    assert p.read_text() == "frozen\n" and "add --yes" in capsys.readouterr().out


def test_cases_round_trip_through_a_file(tmp_path):
    cs = synthetic(2, 2)
    B.save_cases(cs, tmp_path / "c.json", seed=0, per_family=2, snapshot_digest="sha256:x")
    back = B.load_cases(tmp_path / "c.json")
    assert [c.case_id for c in back] == [c.case_id for c in cs] and back[0].packet == cs[0].packet and json.loads((tmp_path / "c.json").read_text())["counts"] == {"injected": 2, "constant": 2}


# ------------------------------------------------------------------------------ the set

REAL = __import__("pathlib").Path(__file__).resolve().parents[2] / "data"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    d = tmp_path_factory.mktemp("l3") / "data"
    write_all(d)
    LV.build_set(d, say=lambda _: None)
    return d


def test_on_a_set_where_nothing_is_recovered_the_builder_returns_no_cases_and_says_why(built):
    lines = []
    assert B.build_cases(built, per_family=2, seed=3, say=lines.append) == []  # the synthetic Leavitt set recovers no planted signal
    assert any("no candidates for m44" in x for x in lines) and any("injected outburst: 0" in x for x in lines)


@pytest.mark.slow
@pytest.mark.skipif(not (REAL / "silver" / "leavitt").exists() and not (REAL / "gold").exists(), reason="needs the local dev data")
def test_the_real_case_set_has_labelled_groups_no_hint_and_is_reproducible():
    assert B.VERSION == "v1"
    info = {}
    a = B.build_cases(REAL, per_family=2, seed=3, info=info)
    b = B.build_cases(REAL, per_family=2, seed=3)
    assert [c.case_id for c in a] == [c.case_id for c in b]
    assert info["known_variables_kept"] == 2 and info["known_variables_dropped"] == 11
    assert info["known_variable_drop_reasons"] == {"classify": 9, "amplitude": 1, "event_type": 1}
    assert all(c.real for c in a if c.group == "known_variable")
    planted = {c.case_id for c in a if c.group == "injected"}
    other = B.build_cases(REAL, per_family=2, seed=3, exclude=planted)  # a confirmation set: new planted signals, same others
    assert not planted & {c.case_id for c in other} and sum(c.group == "injected" for c in other) == len(planted)
    assert {c.case_id for c in other if c.group != "injected"} == {c.case_id for c in a if c.group != "injected"}
    groups = {c.group for c in a}
    assert groups == {"injected", "constant", "known_variable"} and sum(c.group == "injected" for c in a) == 2 * len(B.FAMILIES)
    assert all(c.real == (c.group != "constant") for c in a) and {c.tile for c in a} <= {"m44", "tcrb"}
    blob = json.dumps([c.packet.model_dump() for c in a]).lower()
    assert "inject" not in blob and all(c.packet.packet_version == "v1" and c.packet.candidate_id == c.case_id for c in a)
    for c in a:
        ev = {e.kind: e.payload for e in c.packet.evidence}
        assert ev["score"]["l2_score"] is None
        if c.group == "known_variable":
            assert ev["vsx"].get("withheld") is True and "match" not in ev["vsx"]
        else:
            assert ev["vsx"]["match"] is False
        assert next(e.payload for e in c.packet.evidence if e.kind == "check" and e.payload["check"] == "known_variable")["status"] == "pass"
