"""L3 benchmark v0: the case set, the scoring and the arms (spec S10). No network."""
import json

import pytest

pytest.importorskip("pydantic")
pytest.importorskip("httpx")

from crew_fakes import Scripted
from synth_leavitt import write_all
from test_crew_debate import CFG, pk1

from computers.bench import leavitt as LV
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
    a = B.build_cases(REAL, per_family=2, seed=3)
    b = B.build_cases(REAL, per_family=2, seed=3)
    assert [c.case_id for c in a] == [c.case_id for c in b]
    groups = {c.group for c in a}
    assert groups == {"injected", "constant", "known_variable"} and sum(c.group == "injected" for c in a) == 2 * len(B.FAMILIES)
    assert all(c.real == (c.group != "constant") for c in a) and {c.tile for c in a} <= {"m44", "tcrb"}
    blob = json.dumps([c.packet.model_dump() for c in a]).lower()
    assert "inject" not in blob and all(c.packet.packet_version == "v1" and c.packet.candidate_id == c.case_id for c in a)
    for c in a:
        ev = {e.kind: e.payload for e in c.packet.evidence}
        assert ev["score"]["l2_score"] is None and ev["vsx"]["match"] is False
        assert next(e.payload for e in c.packet.evidence if e.kind == "check" and e.payload["check"] == "known_variable")["status"] == "pass"
