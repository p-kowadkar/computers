"""Case files, the review queue and the run (spec S9 R5 to R8). No network."""
import json

import pytest

pytest.importorskip("pydantic")
pytest.importorskip("httpx")

from crew_fakes import Scripted, arg
from test_crew_debate import CFG, pk1

from computers.crew import agents as A
from computers.crew import casefile as C
from computers.crew import llm as L
from computers.crew import run as R
from computers.crew.fleming import Candidate
from computers.crew.schemas import CaseFile


def cands(kinds=("dip", "outburst", "long_term", "disappearance"), reference=(False, False, True, False)):
    out = []
    for i, (k, ref) in enumerate(zip(kinds, reference, strict=True)):
        p = pk1(kind=k, seed=i)
        p = p.model_copy(update={"candidate_id": f"cand{i}"})
        out.append(Candidate(p, ref, 0.9 - 0.1 * i, 1, i == 1))
    return out


def run(tmp_path, base="fallback", t=None, **kw):
    t = t or Scripted()
    return R.run_crew(cands(), base=base, cfg=CFG, out_dir=tmp_path / "cases", cache_dir=tmp_path / "cache", log_path=tmp_path / f"{base}.jsonl",
                      snapshot_digest="sha256:test", transport=t, env={L.KEY_VAR: "k"}, review_queue=tmp_path / "queue.jsonl", **kw), t  # fmt: skip


def load(tmp_path, base, cid):
    return CaseFile.model_validate_json((tmp_path / "cases" / base / f"{cid}.json").read_text()), (tmp_path / "cases" / base / f"{cid}.md").read_text()


def test_the_patrol_default_is_cannon_v1_without_block_2_and_the_base_prompt_and_full_packet_are_one_option_away(tmp_path):
    rep, t = run(tmp_path)
    assert rep["arm"] == "judge" and rep["judge_variant"] == "v1" and rep["packet_blocks_removed"] == [2]
    case, _ = load(tmp_path, "fallback", "cand0")
    assert 2 not in {e.block for e in case.evidence} and "block 2 removed" in case.provenance["packet_cuts"][-1]
    systems = {c["key"]: json.dumps(c["payload"]["messages"]) for c in t.calls}
    assert json.dumps(A.ROLES["cannon_v1"])[1:-1] in systems["JudgeReply"]
    assert all(json.dumps(A.ROLES[k])[1:-1] not in systems["JudgeReply"] for k in ("cannon", "cannon_v2"))
    assert "Block 2: CENTURY SUMMARY" not in systems["Argument/maury"] and "Block 2: CENTURY SUMMARY" not in systems["Argument/payne"]
    old, t2 = run(tmp_path / "old", judge_variant=None, drop_blocks=())
    assert old["judge_variant"] is None and old["packet_blocks_removed"] == []
    assert "Block 2: CENTURY SUMMARY" in json.dumps(t2.calls[0]["payload"]["messages"])
    assert json.dumps(A.ROLES["cannon"])[1:-1] in json.dumps([c["payload"]["messages"] for c in t2.calls if c["key"] == "JudgeReply"])


def test_every_candidate_gets_a_json_and_a_markdown_case_file_with_every_section(tmp_path):
    rep, _ = run(tmp_path)
    assert rep["judged"] == 4 and rep["failures"] == []
    case, md = load(tmp_path, "fallback", "cand0")
    for section in ("A candidate, not a result", "## The event", "## Not available yet", "## Evidence", "## The argument against: Maury",
                    "## The argument for: Payne", "## Verdict: Cannon", "## Provenance"):  # fmt: skip
        assert section in md, section
    p = case.provenance
    assert p["snapshot_digest"] == "sha256:test" and p["packet_version"] == "v1" and p["base"] == "fallback" and p["model"] == CFG.model
    # the default arm since Sprint 10: Cannon alone, then Maury and Payne for the reader, then the summary
    assert [c["method"] for c in p["calls"]] == ["judge", "argue_artifact", "argue_real", "write_summary"] and p["arm"] == "judge"
    assert case.verdict.prompt_hash and case.maury and case.payne and "Cannon did not see them" in md


def test_removed_claims_are_struck_through_and_report_only_flags_are_listed_as_kept(tmp_path):
    t = Scripted({"Argument/maury": arg("artifact", ("Kept with 9.99 mag.", ["E-001"]), ("Invented.", ["E-999"]))})
    run(tmp_path, t=t)
    case, md = load(tmp_path, "fallback", "cand0")
    assert "~~Invented.~~" in md and "Reason: unknown_evidence_id: E-999" in md
    assert "Flagged by report-only checks (kept)" in md and "Kept with 9.99 mag." in md and case.reported


def test_a_reference_is_marked_in_the_headline_and_takes_no_queue_place(tmp_path):
    rep, _ = run(tmp_path)
    case, _ = load(tmp_path, "fallback", "cand2")
    assert case.reference and case.headline.startswith("Reference, not sent by the budget.")
    queued = [json.loads(x)["candidate_id"] for x in (tmp_path / "queue.jsonl").read_text().splitlines()]
    assert "cand2" not in queued and set(queued) == {"cand0", "cand1", "cand3"} and rep["review_queue_added"] == 3


def test_the_queue_is_not_written_twice_for_the_same_candidate_and_base(tmp_path):
    run(tmp_path)
    run(tmp_path)
    assert len((tmp_path / "queue.jsonl").read_text().splitlines()) == 3


def test_a_disappearance_headline_never_says_vanished_and_a_real_verdict_is_capped(tmp_path):
    t = Scripted({"JudgeReply": {"verdict": "real_event", "cause": "real_dip", "confidence": 0.9, "evidence_ids": ["E-001"], "rationale": "r"},
                  "Summary": {"text": "The star vanished from the plates."}})  # fmt: skip
    run(tmp_path, t=t)
    case, _ = load(tmp_path, "fallback", "cand3")
    assert case.verdict.verdict == "inconclusive" and "disappearance_cap" in [e.rule for e in case.policy_events]
    assert "possible disappearance (not shown by lightcurve alone)" in case.headline
    assert case.summary.startswith("(summary withheld") and "summary_forbidden_word" in [e.rule for e in case.policy_events]
    for f in (tmp_path / "cases").rglob("*.json"):
        case_json = json.loads(f.read_text())
        assert "vanish" not in case_json["headline"].lower() and "vanished" not in case_json["summary"].lower()
    for f in (tmp_path / "cases").rglob("*.md"):
        assert "vanish" not in f.read_text().splitlines()[0].lower()


def test_the_report_counts_verdicts_causes_rebuttals_and_cost_and_lists_known_variables(tmp_path):
    rep, t = run(tmp_path)
    assert rep["verdicts"] == {"inconclusive": 4} and rep["calls"] == len(t.calls) and rep["cost_usd"] == pytest.approx(0.001 * len(t.calls))
    assert rep["rebuttal_share"] == 0 and rep["arm"] == "judge" and rep["note"].startswith("This report measures form")
    assert [x["candidate_id"] for x in rep["reading_aid_known_variables"]] == ["cand1"]
    assert "not a score" in R.format_report(rep)


def test_a_second_run_from_the_cache_gives_the_same_case_files_at_zero_cost(tmp_path):
    first, _ = run(tmp_path)
    before = {f.name: json.loads(f.read_text())["verdict"] for f in (tmp_path / "cases" / "fallback").glob("*.json")}

    class Boom:
        def post(self, *a, **k):
            raise AssertionError("network touched on a cached run")

    second = R.run_crew(cands(), base="fallback", cfg=CFG, out_dir=tmp_path / "cases", cache_dir=tmp_path / "cache",
                        log_path=tmp_path / "again.jsonl", snapshot_digest="sha256:test", transport=Boom(), env={})  # fmt: skip
    after = {f.name: json.loads(f.read_text())["verdict"] for f in (tmp_path / "cases" / "fallback").glob("*.json")}
    assert before == after and second["cost_usd"] == 0.0 and second["cache_hits"] == second["calls"] == first["calls"]


def test_a_failed_candidate_is_written_with_its_failure_and_the_others_go_on(tmp_path):
    def judge(payload):
        return (500, {"error": {"message": "down"}}) if "cand1" in json.dumps(payload) else {"verdict": "inconclusive", "cause": "unknown", "confidence": 0.3, "evidence_ids": ["E-001"], "rationale": "r"}

    rep, _ = run(tmp_path, t=Scripted({"JudgeReply": judge}))
    case, md = load(tmp_path, "fallback", "cand1")
    assert case.failure and case.failure.startswith("cannon:") and "The debate did not finish" in md
    assert rep["judged"] == 3 and len(rep["failures"]) == 1


def test_both_bases_compare_on_the_same_candidates(tmp_path):
    a, _ = run(tmp_path, base="fallback")
    pytest.importorskip("nooa")
    def judge(payload):
        v = "artifact" if "cand0" in json.dumps(payload) else "inconclusive"
        return {"verdict": v, "cause": "dust" if v == "artifact" else "unknown", "confidence": 0.5, "evidence_ids": ["E-001"], "rationale": "r"}

    b, _ = run(tmp_path, base="nooa", t=Scripted({"JudgeReply": judge}))
    c = R.compare(a, b)
    assert c["both_judged"] == 4 and c["same_verdict"] == 3 and c["disagreements"] == [{"candidate_id": "cand0", "fallback": "inconclusive", "nooa": "artifact"}]
    assert "same verdict 3 (75%)" in R.format_comparison(c)


def test_no_planted_key_reaches_any_file_of_a_run(tmp_path):
    secret = "sk" + "-or-PLANTED-S9-424242"  # built at runtime so the secret scan does not flag the test
    t = Scripted()
    R.run_crew(cands(), base="fallback", cfg=CFG, out_dir=tmp_path / "cases", cache_dir=tmp_path / "cache", log_path=tmp_path / "l.jsonl",
               transport=t, env={L.KEY_VAR: secret}, review_queue=tmp_path / "q.jsonl")  # fmt: skip
    files = [f for f in tmp_path.rglob("*") if f.is_file()]
    assert files and not [f for f in files if secret in f.read_text()]


def test_fleming_refuses_the_test_tile(tmp_path):
    from computers.crew import fleming

    with pytest.raises(ValueError, match="held out"):
        fleming.select(tmp_path, 5, tiles=("m44", "tabby"))


def test_markdown_shows_the_argument_against_even_for_a_real_verdict(tmp_path):
    t = Scripted({"JudgeReply": {"verdict": "real_event", "cause": "real_dip", "confidence": 0.8, "evidence_ids": ["E-001"], "rationale": "Steady ensemble."}})
    run(tmp_path, t=t)
    _, md = load(tmp_path, "fallback", "cand0")
    assert "## The argument against: Maury, the Skeptic" in md and "Plate offsets vary" in md and "**real_event**" in md


def test_case_files_build_from_a_debate_with_no_verdict():
    from computers.crew.debate import DebateResult

    res = DebateResult(pk1(), {"kind": "dip", "epoch_start": 1, "epoch_end": 2, "duration_years": 1, "amplitude_mag": 0.5,
                               "amplitude_is_lower_limit": False, "single_plate": False, "series": 2, "surviving_triggers_on_star": 1,
                               "evidence_ids": []}, failure="maury: LLMError: x")  # fmt: skip
    case = C.build_case(res, base="fallback", reference=False, snapshot_digest="", model="m", provider="p")
    assert case.verdict is None and "no verdict" in case.headline and "No verdict." in C.to_markdown(case)


# ------------------------------------------------------------------ the key check (S9 live runs)


def test_a_keyless_run_is_refused_before_any_work_and_offline_is_allowed(monkeypatch, capsys, tmp_path):
    from computers.cli import main

    monkeypatch.delenv(L.KEY_VAR, raising=False)
    for argv in (["crew", "run", "--base", "fallback", "--yes"], ["crew", "bench-run", "--yes"]):
        assert main([*argv, "--data-dir", str(tmp_path)]) == 1
        out = capsys.readouterr().out
        assert "nothing was run" in out and "export OPENROUTER_API_KEY" in out and "--offline" in out
    assert not (tmp_path / "reports").exists() and not (tmp_path / "gold").exists()  # no report or case file was written


def test_crew_key_reports_visibility_and_what_openrouter_says_without_printing_the_key(monkeypatch, capsys):
    from computers.cli import main

    monkeypatch.delenv(L.KEY_VAR, raising=False)
    assert main(["crew", "key"]) == 1 and "NOT visible" in capsys.readouterr().out
    secret = "sk" + "-or-v1-PLANTED-0123456789abcdef"  # built at runtime for the secret scan
    monkeypatch.setenv(L.KEY_VAR, secret)
    monkeypatch.setattr(L, "key_info", lambda key: (200, {"data": {"label": "computers", "usage": 0.43, "limit": 5.0, "limit_remaining": 4.57}}))
    assert main(["crew", "key"]) == 0
    out = capsys.readouterr().out
    assert "accepts it" in out and "'computers'" in out and "$4.57" in out and secret not in out and secret[6:] not in out
    monkeypatch.setattr(L, "key_info", lambda key: (401, {"error": "bad"}))
    assert main(["crew", "key"]) == 1 and "refused it (HTTP 401)" in capsys.readouterr().out


def test_key_info_sends_the_key_only_in_the_authorization_header():
    seen = []

    class T:
        def post(self, url, headers, payload, timeout):
            seen.append((url, dict(headers), payload))
            return 200, {"data": {"label": "x"}}

    assert L.key_info("k-123", transport=T()) == (200, {"data": {"label": "x"}})
    url, headers, payload = seen[0]
    assert url == L.KEY_URL and headers == {"Authorization": "Bearer k-123"} and payload == {}


def test_the_full_debate_is_still_available_as_an_arm_and_cannon_then_sees_the_arguments(tmp_path):
    t = Scripted()
    rep, _ = run(tmp_path, t=t, arm="full")
    assert rep["arm"] == "full" and rep["rebuttal_share"] > 0
    judge = next(c for c in t.calls if c["key"] == "JudgeReply")
    assert "Plate offsets vary" in json.dumps(judge["payload"]["messages"])  # Maury's claim reached Cannon


def test_under_the_judge_arm_cannon_never_sees_the_arguments(tmp_path):
    t = Scripted()
    run(tmp_path, t=t)
    for c in (c for c in t.calls if c["key"] == "JudgeReply"):
        blob = json.dumps(c["payload"]["messages"])
        assert "Plate offsets vary" not in blob and "The points span several series" not in blob
    first = [c["key"] for c in t.calls][:1]
    assert first == ["JudgeReply"]  # the verdict comes before either argument is written
