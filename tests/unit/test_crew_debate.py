"""The full crew: packet v1, prompts, validator extras, the debate and its rules (spec S9 R1 to R4). No network."""
import asyncio
import json

import numpy as np
import pytest

pytest.importorskip("pydantic")
pytest.importorskip("httpx")

from crew_fakes import Scripted, arg
from test_packet import CAND, STAR, make

from computers.crew import agents as A
from computers.crew import debate as D
from computers.crew import llm as L
from computers.crew import packet as P
from computers.crew.schemas import Claim, ContextPacket, JudgeReply
from computers.crew.validate import Checks, kind_mismatch, ungrounded_numbers, validate

CFG = L.ModelConfig("vendor/model-x", "prov", 1.0, 2.0)
ENS = {"pool_size": 25, "colour_cut": True, "detrended": True, "reason": None, "n_plates": 900, "abs_offset_median": 0.03,
       "abs_offset_p95": 0.12, "plates": [{"plate": f"ac{i:05d}e0s0", "offset_mag": 0.01 * i, "comparisons": 20} for i in range(30)]}  # fmt: skip
VSX = {"vsx_name": "RY Cnc", "vsx_type": "EA", "vsx_period_d": 1.09, "vsx_amplitude_mag": 0.8, "sep_arcsec": 1.2}


def pk1(kind="dip", **kw):
    trig, inp = make(kind=kind, **kw)
    return P.build_packet(CAND, STAR, trig, inp, v1=True, ensemble=ENS, vsx=VSX)


def gw(tmp_path, t, **kw):
    return L.Gateway(CFG, cache_dir=tmp_path / "c", log_path=tmp_path / "l.jsonl", transport=t, env={L.KEY_VAR: "k"}, **kw)


def debate(packet, t, tmp_path, base="fallback", **kw):
    g = gw(tmp_path, t)
    if base == "fallback":
        return asyncio.run(D.run_debate(packet, D.fallback_agents(g), model_id=CFG.model, **kw))
    pytest.importorskip("nooa")
    from computers.crew.base import nooa_client

    async def go(url):
        c = nooa_client(url)
        try:
            return await D.run_debate(packet, D.nooa_agents(c, g), model_id=CFG.model, **kw)
        finally:
            await c.aclose()

    with L.Shim(g) as shim:
        return asyncio.run(go(shim.base_url))


# ------------------------------------------------------------------------------ packet v1


def test_packet_v1_adds_blocks_4_and_7_and_lists_what_is_not_available():
    p = pk1()
    assert p.packet_version == "v1" and {e.block for e in p.evidence} == {1, 2, 3, 4, 7, 9}
    ens = next(e for e in p.evidence if e.kind == "ensemble").payload
    assert ens["pool_size"] == 25 and ens["detrended"] is True
    plates = [e for e in p.evidence if e.kind == "plate_offset"]
    assert len(plates) == P.MAX_PLATE_ITEMS and any("of the 30 plates" in c for c in p.cuts)
    assert next(e for e in p.evidence if e.kind == "vsx").payload["name"] == "RY Cnc"
    text = P.render(p, "payne")
    assert "Not available in this packet" in text and "Gaia" in text and p.token_estimate <= P.TOKEN_BUDGET_V1


def test_no_vsx_match_and_no_detrending_are_said_out_loud():
    trig, inp = make()
    ens = {**ENS, "detrended": False, "reason": "few_comparisons", "pool_size": 2, "plates": []}
    p = P.build_packet(CAND, STAR, trig, inp, v1=True, ensemble=ens, vsx=None)
    assert next(e for e in p.evidence if e.kind == "vsx").payload["match"] is False
    assert next(e for e in p.evidence if e.kind == "ensemble").payload["reason"] == "few_comparisons"


def test_the_role_orders_follow_the_plan_without_the_missing_blocks():
    p = pk1()
    heads = lambda role: [ln.split(":")[0] for ln in P.render(p, role).splitlines() if ln.startswith("## Block")]
    assert heads("maury") == ["## Block 9", "## Block 4", "## Block 3", "## Block 2", "## Block 1"]
    assert heads("payne")[:2] == ["## Block 3", "## Block 7"]


def test_the_budget_never_cuts_blocks_1_4_7_and_9_and_a_v0_packet_still_loads():
    trig, inp = make(n=2000, evid=range(300), series=np.array([f"s{i % 40}" for i in range(2000)]))
    wide = P.build_packet(CAND, STAR, trig, inp, v1=True, ensemble=ENS, vsx=VSX, budget=100_000)
    tight = P.build_packet(CAND, STAR, trig, inp, v1=True, ensemble=ENS, vsx=VSX, budget=1200)
    for b in P.FIXED_BLOCKS:
        assert [e.payload for e in wide.evidence if e.block == b] == [e.payload for e in tight.evidence if e.block == b]
    v0 = P.build_packet(CAND, STAR, *make())
    assert ContextPacket.model_validate_json(v0.model_dump_json()).packet_version == "v0" and v0.unavailable == []


# ---------------------------------------------------------------------------- the prompts


ALL_SPECS = [*A.SPECS.values(), *(A.judge_spec(v) for v in A.JUDGE_VARIANTS)]


def test_every_prompt_says_candidate_packet_only_and_no_modern_data():
    for spec in ALL_SPECS:
        s = spec.system
        assert "candidate" in s and "Use only the packet" in s and "modern photometry and images are not available" in s, spec.role


def test_the_judge_variants_change_only_cannons_system_text_and_v2_is_v1_plus_one_passage():
    base = A.judge_spec()
    assert base is A.SPECS["judge"]
    for v in A.JUDGE_VARIANTS:
        s = A.judge_spec(v)
        assert (s.name, s.task, s.args, s.returns) == (base.name, base.task, base.args, base.returns) and s.system != base.system
    assert A.ROLES["cannon_v2"].replace(A._MISSING, "") == A.ROLES["cannon_v1"] and A._MISSING not in A.ROLES["cannon_v1"]
    with pytest.raises(ValueError):
        A.judge_spec("v9")
    with pytest.raises(ValueError):
        D.fallback_agents(None, judge_variant="v9")


def test_a_judge_variant_reaches_the_model_on_both_bases_and_the_other_methods_keep_their_prompts(tmp_path):
    for base in ("fallback", "nooa"):
        t = Scripted()
        g = gw(tmp_path / base, t)
        if base == "fallback":
            asyncio.run(D.run_debate(pk1(), D.fallback_agents(g, judge_variant="v2"), model_id=CFG.model, arm="judge", record_arguments=True))
        else:
            pytest.importorskip("nooa")
            from computers.crew.base import nooa_client

            async def go(url, gateway):
                c = nooa_client(url)
                try:
                    agents = D.nooa_agents(c, gateway, judge_variant="v2")
                    return await D.run_debate(pk1(), agents, model_id=CFG.model, arm="judge", record_arguments=True)
                finally:
                    await c.aclose()

            with L.Shim(g) as shim:
                asyncio.run(go(shim.base_url, g))
        by_key = {c["key"]: json.dumps(c["payload"]["messages"]) for c in t.calls}
        assert json.dumps(A.ROLES["cannon_v2"])[1:-1] in by_key["JudgeReply"], base
        assert json.dumps(A.ROLES["cannon"])[1:-1] not in by_key["JudgeReply"], base
        assert json.dumps(A.ROLES["maury"])[1:-1] in by_key["Argument/maury"], base


def test_the_nooa_docstrings_are_the_specs_and_the_classes_hold_only_ellipsis_methods():
    pytest.importorskip("nooa")
    from computers.crew.nooa_agents import NOOA_CLASSES

    for v in A.JUDGE_VARIANTS:  # each prompt variant is its own literal class, because NOOA reads the source
        spec = A.judge_spec(v)
        assert NOOA_CLASSES[spec.role].__doc__ == spec.system and NOOA_CLASSES[spec.role].judge.__doc__ == spec.task, v
    for name, spec in A.SPECS.items():
        cls = NOOA_CLASSES[spec.role]
        assert cls.__doc__ == spec.system, spec.role
        method = getattr(cls, name)
        assert method.__doc__ == spec.task, name
        assert list(method.__annotations__)[:-1] == list(spec.args) and method.__annotations__["return"] in (spec.returns, spec.returns.__name__)
    for cls in NOOA_CLASSES.values():
        own = [n for n, v in vars(cls).items() if callable(v) and not n.startswith("_")]
        assert own and all(n in A.SPECS for n in own)  # nothing but ellipsis methods, so the prompt carries no extra types


def test_the_fallback_call_refuses_wrong_inputs(tmp_path):
    from computers.crew.base import FallbackAgent

    with pytest.raises(TypeError):
        asyncio.run(FallbackAgent(gw(tmp_path, Scripted())).call(A.SPECS["judge"], evidence_table="x"))


# --------------------------------------------------------------------------- the validator


def claim(text, ids):
    return Claim(text=text, evidence_ids=ids)


def test_forbidden_words_are_reported_by_default_removed_on_request_and_ordinary_words_pass():
    p = pk1()
    a = arg_model("artifact", ("This star has vanished from the plates.", ["E-001"]))
    rep = validate(p, a)
    assert len(rep.argument.claims) == 1 and rep.reported[0].reason == "forbidden_word: vanished"
    hard = validate(p, a, checks=Checks(forbidden_words="remove"))
    assert hard.empty and hard.removed[0].reason == "forbidden_word: vanished"
    ok = validate(p, arg_model("artifact", ("The confirmation would need a cutout.", ["E-001"])))
    assert not ok.removed and not ok.reported  # "confirmation" is not "confirmed"


def test_the_sprint8_validator_has_no_extra_checks():
    from computers.crew.validate import SPRINT8

    p = pk1()
    r = validate(p, arg_model("artifact", ("It vanished, a dip of 9.99 mag.", ["E-001"])), checks=SPRINT8)
    assert len(r.argument.claims) == 1 and r.removed == () and r.reported == ()


def arg_model(side, *claims):
    from computers.crew.schemas import Argument

    return Argument.model_validate(arg(side, *claims))


def test_numeric_grounding_finds_numbers_that_no_cited_item_holds():
    p = pk1()
    e_ens = next(e for e in p.evidence if e.kind == "ensemble").id
    grounded = claim("The comparison pool has 25 stars and a median offset of 0.03 mag.", [e_ens])
    assert ungrounded_numbers(p, grounded) == []
    wrong = claim("The comparison pool has 26 stars.", [e_ens])
    assert ungrounded_numbers(p, wrong) == ["26"]
    single_digit = claim("Only 3 plates.", [e_ens])
    assert ungrounded_numbers(p, single_digit) == []  # one-digit integers are not checked
    sign = claim("The offset reaches 0.29 mag.", [next(e.id for e in p.evidence if e.kind == "plate_offset" and e.payload["offset_mag"] == 0.29)])
    assert ungrounded_numbers(p, sign) == []
    assert ungrounded_numbers(p, claim("Points from E-012 matter.", [e_ens])) == []  # an evidence id is not a number


def test_kind_mismatch_flags_an_outburst_called_a_dip_and_passes_the_right_word():
    p = pk1(kind="outburst")
    assert kind_mismatch(p, claim("The apparent dip is a seam.", ["E-001"])) == "dip"
    assert kind_mismatch(p, claim("The outburst points are soft-rejected.", ["E-001"])) is None
    assert kind_mismatch(p, claim("The rise and the dip after the outburst.", ["E-001"])) is None  # names its own kind too
    assert kind_mismatch(p, claim("Plate offsets vary.", ["E-001"])) is None


def test_report_only_checks_keep_the_claim_and_list_it_and_remove_mode_drops_it():
    p = pk1(kind="outburst")
    a = arg_model("artifact", ("The apparent dip of 9.99 mag.", ["E-001"]), ("Fine claim.", ["E-002"]))
    rep = validate(p, a)
    assert len(rep.argument.claims) == 2 and {r.reason.split(":")[0] for r in rep.reported} == {"ungrounded_number", "kind_mismatch"}
    hard = validate(p, a, checks=Checks(numeric="remove", kind="remove"))
    assert len(hard.argument.claims) == 1 and hard.removed[0].reason.startswith("ungrounded_number")
    kind_only = validate(p, a, checks=Checks(numeric="off", kind="remove"))
    assert len(kind_only.argument.claims) == 1 and kind_only.removed[0].reason.startswith("kind_mismatch")
    sprint8 = validate(p, a, checks=Checks(forbidden_words="off", numeric="off", kind="off"))
    assert len(sprint8.argument.claims) == 2 and not sprint8.reported


# ------------------------------------------------------------------------------ the rules


def jr(**kw):
    base = {"verdict": "artifact", "cause": "blend", "confidence": 0.7, "evidence_ids": ["E-001"], "rationale": "r"}
    return JudgeReply.model_validate({**base, **kw})


def test_a_disappearance_can_never_be_real_and_the_rule_is_recorded():
    p = pk1(kind="disappearance")
    v, ev = D.policy(p, jr(verdict="real_event", cause="real_dip"))
    assert v.verdict == "inconclusive" and v.cause == "unknown" and ev[0].rule == "disappearance_cap"
    v2, ev2 = D.policy(pk1(kind="dip"), jr(verdict="real_event", cause="real_dip"))
    assert v2.verdict == "real_event" and ev2 == []


def test_an_emulsion_verdict_needs_a_non_blue_event_point():
    bad, ev = D.policy(pk1(), jr(verdict="artifact", cause="emulsion_colour"))
    assert (bad.verdict, bad.cause) == ("inconclusive", "unknown") and ev[0].rule == "emulsion_colour_without_non_blue"
    p = pk1()
    tagged = p.model_copy(update={"evidence": [
        e.model_copy(update={"payload": {**e.payload, "tags": ["NON_BLUE"]}}) if e.block == 3 and e.kind == "measurement" else e
        for e in p.evidence]})
    ok, ev2 = D.policy(tagged, jr(verdict="artifact", cause="emulsion_colour"))
    assert (ok.verdict, ok.cause) == ("artifact", "emulsion_colour") and ev2 == []


def test_unknown_ids_are_removed_from_the_verdict():
    v, ev = D.policy(pk1(), jr(evidence_ids=["E-001", "E-999"]))
    assert v.evidence_ids == ["E-001"] and ev[0].rule == "unknown_evidence_id"


@pytest.mark.parametrize(("verdict", "cause", "ok"), [
    ("real_event", "real_dip", True), ("real_event", "blend", False), ("artifact", "dust", True), ("artifact", "real_dip", False),
    ("artifact", "unknown", False), ("inconclusive", "unknown", True), ("inconclusive", "dust", False),
])  # fmt: skip
def test_the_class_and_cause_table_on_both_sides(verdict, cause, ok):
    assert (D._class_cause_error(jr(verdict=verdict, cause=cause)) is None) is ok


def test_shared_ids_trigger_a_rebuttal_and_disjoint_ids_do_not():
    a, b = [claim("x", ["E-001", "E-002"])], [claim("y", ["E-002"])]
    assert D.shared_ids(a, b) == {"E-002"} and D.shared_ids(a, [claim("z", ["E-009"])]) == set()


# ----------------------------------------------------------------------------- the debate


def test_the_debate_runs_in_order_with_a_rebuttal_when_the_sides_share_evidence(tmp_path):
    t = Scripted()
    res = debate(pk1(kind="long_term"), t, tmp_path)
    assert res.failure is None
    assert t.order() == ["ShapeNote", "Argument/maury", "Argument/payne", "Rebuttal/maury", "Rebuttal/payne", "JudgeReply", "Summary"]
    assert res.verdict.verdict == "inconclusive" and res.verdict.prompt_hash and res.maury_rebuttal is not None
    assert [r["method"] for r in res.calls] == ["describe_shape", "argue_artifact", "argue_real", "rebut_artifact", "rebut_real", "judge", "write_summary"]


def test_no_shape_note_for_an_ordinary_dip_and_no_rebuttal_when_the_sides_cite_different_evidence(tmp_path):
    t = Scripted({"Argument/payne": arg("real", ("Several series.", ["E-003"]))})
    res = debate(pk1(kind="dip"), t, tmp_path)
    assert "ShapeNote" not in t.order() and "Rebuttal/maury" not in t.order() and res.maury_rebuttal is None


def test_many_triggers_on_a_star_make_a_dip_unusual(tmp_path):
    t = Scripted()
    debate(pk1(kind="dip"), t, tmp_path, n_triggers=3)
    assert t.order()[0] == "ShapeNote"


def test_cannon_never_sees_a_removed_claim(tmp_path):
    t = Scripted({"Argument/maury": arg("artifact", ("A real point.", ["E-001"]), ("An invented point.", ["E-999"]))})
    res = debate(pk1(), t, tmp_path)
    judge = next(c for c in t.calls if c["key"] == "JudgeReply")
    blob = json.dumps(judge["payload"]["messages"])
    assert "An invented point" not in blob and "A real point" in blob
    assert [r.reason for r in res.removed()] == ["unknown_evidence_id: E-999"]


def test_an_inconsistent_verdict_is_repaired_once_then_falls_back(tmp_path):
    t = Scripted({"JudgeReply": [{"verdict": "real_event", "cause": "blend", "confidence": 0.9, "evidence_ids": ["E-001"], "rationale": "r"},
                                 {"verdict": "artifact", "cause": "blend", "confidence": 0.8, "evidence_ids": ["E-001"], "rationale": "r"}]})  # fmt: skip
    res = debate(pk1(), t, tmp_path)
    assert t.order().count("JudgeReply") == 2 and res.verdict.verdict == "artifact"
    assert [e.rule for e in res.policy_events] == ["class_cause_repair"]
    t2 = Scripted({"JudgeReply": {"verdict": "real_event", "cause": "blend", "confidence": 0.9, "evidence_ids": ["E-001"], "rationale": "r"}})
    res2 = debate(pk1(), t2, tmp_path / "b")
    assert t2.order().count("JudgeReply") == 2 and res2.verdict.verdict == "inconclusive" and res2.verdict.cause == "unknown"
    assert [e.rule for e in res2.policy_events] == ["class_cause_repair", "class_cause_fallback"]


def test_a_failing_agent_ends_the_debate_with_a_recorded_failure(tmp_path):
    t = Scripted({"Argument/payne": (500, {"error": {"message": "down"}})})
    res = debate(pk1(), t, tmp_path)
    assert res.failure.startswith("payne: LLMError") and res.verdict is None and res.payne is None
    assert res.maury is not None  # Maury's validated argument is kept in the case file even when Payne fails


def test_the_cap_mid_debate_is_a_recorded_failure(tmp_path):
    t = Scripted(cost=1.5)
    g = L.Gateway(CFG, cache_dir=tmp_path / "c", log_path=tmp_path / "l.jsonl", transport=t, env={L.KEY_VAR: "k"}, budget=L.RunBudget(cap_usd=2.0))
    res = asyncio.run(D.run_debate(pk1(), D.fallback_agents(g)))
    assert "CapReached" in res.failure and len(t.calls) == 2


def test_the_nooa_base_runs_the_same_debate_through_the_shim(tmp_path):
    t = Scripted()
    res = debate(pk1(kind="long_term"), t, tmp_path, base="nooa")
    assert res.failure is None and res.verdict.verdict == "inconclusive"
    assert t.order() == ["ShapeNote", "Argument/maury", "Argument/payne", "Rebuttal/maury", "Rebuttal/payne", "JudgeReply", "Summary"]
    assert all(c["payload"]["provider"]["allow_fallbacks"] is False for c in t.calls)



# --------------------------------------------------------------------------- the arms (S10)


def test_the_judge_arm_makes_one_call_and_tells_cannon_no_arguments_were_made(tmp_path):
    t = Scripted()
    res = debate(pk1(kind="long_term"), t, tmp_path, arm="judge", summary=False)
    assert t.order() == ["JudgeReply"] and res.verdict is not None and res.maury is None and res.payne is None
    blob = json.dumps(t.calls[0]["payload"]["messages"])
    assert D.NO_ARGUMENTS in blob


def test_the_skeptic_arm_runs_maury_and_cannon_and_no_advocate(tmp_path):
    t = Scripted()
    res = debate(pk1(kind="long_term"), t, tmp_path, arm="skeptic", summary=False)
    assert t.order() == ["Argument/maury", "JudgeReply"] and res.payne is None and res.maury_rebuttal is None
    assert D.NO_ADVOCATE in json.dumps(t.calls[-1]["payload"]["messages"])


def test_the_full_arm_without_a_summary_is_sprint_9_minus_hoffleit(tmp_path):
    t = Scripted()
    debate(pk1(kind="long_term"), t, tmp_path, arm="full", summary=False)
    assert t.order() == ["ShapeNote", "Argument/maury", "Argument/payne", "Rebuttal/maury", "Rebuttal/payne", "JudgeReply"]


def test_an_unknown_arm_is_refused(tmp_path):
    with pytest.raises(ValueError, match="arm"):
        debate(pk1(), Scripted(), tmp_path, arm="jury")


def test_drop_block_removes_one_blocks_evidence_and_keeps_the_other_ids():
    p = pk1()
    q = D.drop_block(p, 9)
    assert {e.block for e in q.evidence} == {1, 2, 3, 4, 7} and q.cuts[-1] == "block 9 removed for the ablation"
    assert [e.id for e in q.evidence] == [e.id for e in p.evidence if e.block != 9]
    with pytest.raises(ValueError):
        D.drop_block(p, 1)


# ------------------------------------------------------------------- 80-word limit (S9 live run)


def test_trim_words_cuts_at_a_sentence_end_or_the_word_limit_and_never_adds_words():
    from computers.crew.schemas import trim_words

    short = "A short rationale."
    assert trim_words(short) == (short, False)
    long_sentences = " ".join(["This sentence has exactly ten words in it, all fine."] * 9)  # 90 words
    out, cut = trim_words(long_sentences)
    assert cut and out.endswith("fine.") and len(out.split()) <= 80
    one_run = " ".join(f"w{i}" for i in range(120))
    out, cut = trim_words(one_run)
    assert cut and out.endswith(" ...") and len(out.split()) == 81  # 80 words and the ellipsis
    assert set(out.split()[:-1]) <= set(one_run.split())


def test_a_long_rationale_and_summary_are_trimmed_and_recorded_not_failed(tmp_path):
    long = " ".join(["The ensemble is steady on these plates, so a seam is unlikely."] * 9)  # 108 words
    t = Scripted({"JudgeReply": {"verdict": "inconclusive", "cause": "unknown", "confidence": 0.4, "evidence_ids": ["E-001"], "rationale": long},
                  "Summary": {"text": long}})  # fmt: skip
    res = debate(pk1(), t, tmp_path)
    assert res.failure is None and len(res.verdict.rationale.split()) <= 80 and len(res.summary.split()) <= 80
    assert [e.rule for e in res.policy_events] == ["rationale_trimmed", "summary_trimmed"]
    assert t.order().count("JudgeReply") == 1  # no retry was spent on the length
