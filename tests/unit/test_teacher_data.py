"""S13's example builder: L3 cases, gold defects, and unknown-truth patrol packets. No model."""
import json

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

pytest.importorskip("pydantic")
from test_crew_debate import pk1

from computers.crew import teacher_data as TD
from computers.crew.fleming import Candidate
from computers.crew.schemas import Evidence
from computers.data import schemas, silver
from computers.ml.verdict_distill.dataset import load_examples


def a_case(case_id, group, real, family, tile="m44", ref=1):
    from computers.crew.l3bench import Case

    return Case(case_id, group, real, family, tile, ref,
                pk1(seed=ref).model_copy(update={"candidate_id": case_id,
                                                 "evidence": [*pk1(seed=ref).evidence, Evidence(id="E-900", block=5, kind="cutout", payload={})]}))


def test_l3_examples_carry_truth_cause_and_a_tile_split(monkeypatch):
    cases = [a_case("i1", "injected", True, "dip"), a_case("k1", "known_variable", True, "step", tile="tcrb", ref=2),
             a_case("k2", "known_variable", False, "dip", ref=4),  # dropped upstream, never relabelled as not real
             a_case("c1", "constant", False, "outburst", tile="tabby", ref=3)]
    monkeypatch.setattr(TD.B, "build_cases", lambda *a, **k: cases)
    out = TD.l3_examples("unused", per_family=1)
    by_id = {e.example_id: e for e in out}
    vals = list(by_id.values())
    assert len(out) == 3
    assert [(e.truth, e.cause, e.split) for e in vals] == [
        ("real", "real_dip", "train"), ("real", "real_longterm", "validation"), ("not_real", None, "test")]
    assert all(e.evidence_table.startswith("PACKET") for e in out) and all(not e.image_evidence for e in out)
    assert all("Block 5" not in e.evidence_table for e in out)


def labels_table(rows):
    return pa.Table.from_pylist(rows, schema=schemas.SCHEMAS["labels"].schema)


def test_gold_defects_map_to_named_causes_and_other_labels_are_counted(tmp_path, monkeypatch):
    data = tmp_path
    plan = {"items": [{"exposure_id": "ac00001e0s0", "ref_number": 1, "reason": "candidate:cand1"},
                      {"exposure_id": "ac00002e0s0", "ref_number": 2, "reason": "candidate:cand2"}]}
    (data / "gold" / "review").mkdir(parents=True)
    (data / "gold" / "review" / "cutout-plan-v1.json").write_text(json.dumps(plan))
    rows = [
        {"cutout_id": "x1", "ref_number": 1, "exposure_id": "ac00001e0s0"},
        {"cutout_id": "x2", "ref_number": 2, "exposure_id": "ac00002e0s0"},
    ]
    path = silver.silver_path(data, "cutouts", "dev")
    path.parent.mkdir(parents=True)
    pq.write_table(pa.Table.from_pylist(rows), path)
    from datetime import UTC, datetime

    lab = [
        {"label_id": "a", "target_type": "cutout", "target_id": "x1", "label": "defect", "defect_type": "dust",
         "labeller": "me", "labelled_at": datetime(2026, 1, 1, tzinfo=UTC), "note": None},
        {"label_id": "b", "target_type": "cutout", "target_id": "x2", "label": "defect", "defect_type": "edge",
         "labeller": "me", "labelled_at": datetime(2026, 1, 2, tzinfo=UTC), "note": None},
    ]
    lpath = silver.silver_path(data, "labels", "gold")
    lpath.parent.mkdir(parents=True)
    silver.write_table("labels", labels_table(lab), lpath, snapshot_digest="x")
    cand = Candidate(pk1(seed=1).model_copy(update={"candidate_id": "cand1"}), False, 0.9, 1, False)
    monkeypatch.setattr("computers.crew.fleming.select", lambda *a, **k: [cand])
    out, skipped = TD.gold_examples(data)
    assert len(out) == 1 and out[0].truth == "artifact" and out[0].cause == "dust" and out[0].image_evidence
    assert skipped == {"defect_type_edge": 1}


def test_no_gold_labels_is_an_honest_empty_result(tmp_path):
    out, skipped = TD.gold_examples(tmp_path)
    assert out == [] and skipped == {"no_gold_labels": 1}


def test_write_examples_round_trips(tmp_path):
    from computers.ml.verdict_distill.dataset import Example

    e = Example("T-1", {"evidence": []}, "unknown", None, "patrol", "m44", 1)
    p = tmp_path / "e.jsonl"
    TD.write_examples([e], p)
    assert load_examples(p) == [e]
