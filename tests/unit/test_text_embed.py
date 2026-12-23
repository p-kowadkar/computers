"""S17's canonical text, chunking, retrieval metrics and the human-resolved gate. No model."""
import json

import pytest

from computers.ml.text_embed import embed, resolved, retrieval


def case(cid, cause, text="same evidence"):
    return {"candidate_id": cid, "event": {"kind": "dip", "epoch_start": 1920.0, "epoch_end": 1921.0, "amplitude_mag": 1.0},
            "verdict": {"verdict": "artifact", "cause": cause, "confidence": 0.6, "rationale": "A plate."},
            "maury": [{"text": text, "evidence_ids": ["E-001"]}], "payne": [], "evidence": [{"id": "E-001", "kind": "check"}]}


def test_canonical_text_is_fixed_and_chunks_keep_overlap():
    c = case("c1", "dust")
    assert embed.canonical_text(c) == embed.canonical_text(c)
    assert "verdict artifact cause dust" in embed.canonical_text(c) and "maury: same evidence" in embed.canonical_text(c)
    chunks = embed.chunk_text("one two three four five six", max_chars=12, overlap=4)
    assert len(chunks) >= 2 and all(len(c) <= 12 for c in chunks)
    with pytest.raises(ValueError):
        embed.chunk_text("x", max_chars=4, overlap=4)


def test_tfidf_retrieval_and_metrics_find_the_same_cause():
    cases = [case("a", "dust"), case("b", "dust"), case("c", "scratch", "a scratch on the plate"), case("d", "dust")]
    texts = [embed.canonical_text(c) for c in cases]
    emb = embed.TfidfEmbedder().fit(texts)
    vectors = emb.encode(texts)
    report = retrieval.retrieval_report([c["candidate_id"] for c in cases], [c["verdict"]["cause"] for c in cases], vectors, k=2)
    assert report["recall_at_k"] == 1.0 and report["ndcg_at_k"] == 1.0 and report["queries_with_a_match"] == 3
    top = retrieval.block8(texts[0], texts, cases, emb, k=2, exclude_id="a")
    assert len(top) == 2 and top[0]["case_id"] != "a"


def test_the_gate_refuses_to_call_teacher_or_benchmark_cases_human_resolved(tmp_path):
    p = tmp_path / "resolved.jsonl"
    p.write_text(json.dumps({"candidate_id": "c1", "human_verdict": "artifact", "human_cause": "dust"}) + "\n")
    with pytest.raises(resolved.NotEnoughResolved, match="0 human-confirmed"):
        resolved.load_resolved(p)
    rows = [{"candidate_id": f"c{i}", "human_confirmed": True, "human_verdict": "artifact", "human_cause": "dust"} for i in range(200)]
    p.write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert len(resolved.load_resolved(p)) == 200
