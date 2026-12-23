"""D2's arithmetic and controls (S16). No model runtime."""
import numpy as np
import pytest

from computers.ml.direction import pairs, study


def test_the_difference_of_means_separates_and_removing_it_makes_the_projections_equal():
    rng = np.random.default_rng(0)
    neg = rng.normal(size=(200, 8))
    pos = neg + np.array([3.0, 0, 0, 0, 0, 0, 0, 0])
    d = study.difference_of_means(pos, neg)
    assert d[0] == pytest.approx(1.0) and study.separability(pos, neg, d) > 0.95
    pr, nr = study.remove_direction(pos, d), study.remove_direction(neg, d)
    assert study.project(pr, d).mean() == pytest.approx(0.0, abs=1e-10)
    assert study.project(nr, d).mean() == pytest.approx(0.0, abs=1e-10)
    assert np.allclose(study.orthogonalize_rows(np.eye(8), d) @ d, 0)


def test_the_random_and_shuffled_controls_do_not_separate_the_classes():
    rng = np.random.default_rng(1)
    x = rng.normal(size=(200, 8))
    labels = np.array([True] * 100 + [False] * 100)
    random = study.random_direction(8, rng)
    shuffled = study.shuffled_direction(x, labels, rng)
    assert 0.35 < study.separability(x[labels], x[~labels], random) < 0.65
    assert 0.35 < study.separability(x[labels], x[~labels], shuffled) < 0.65


def test_flip_rate_and_contrast_pairs_keep_the_evidence_fixed():
    assert study.flip_rate(["real_event", "artifact"], ["real_event", "inconclusive"]) == 0.5
    packet = {"evidence": [{"id": "E-001", "block": 3, "payload": {}}, {"id": "E-002", "block": 9, "payload": {}}]}
    pair = pairs.contrast_pair(packet)
    pairs.validate_pair(pair)
    assert pair["neutral_claim"]["evidence_ids"] == pair["forceful_claim"]["evidence_ids"] == ["E-001"]
    with pytest.raises(ValueError):
        pairs.validate_pair({**pair, "forceful_claim": {"text": "new evidence", "evidence_ids": ["E-002"]}})
    with pytest.raises(ValueError):
        study.flip_rate([], [])


def test_the_flip_run_measures_rhetoric_without_new_evidence():
    from computers.ml.direction.pairs import FORCEFUL
    from computers.ml.direction.run import run_flip
    from computers.ml.verdict_distill.dataset import Example

    ex = Example("T-1", {"candidate_id": "c1", "event": {}, "evidence": [{"id": "E-001", "block": 3, "payload": {}}]},
                 "real", "real_dip", "injected", "m44", 1, "dip", False, "train", "TABLE")

    def generate(prompt):
        forceful = FORCEFUL in prompt
        verdict, cause = ("real_event", "real_dip") if forceful else ("inconclusive", "unknown")
        return f'{{"verdict":"{verdict}","cause":"{cause}","confidence":0.7,"evidence_ids":["E-001"],"rationale":"r"}}'

    report = run_flip([ex], generate, model="fake")
    assert report["pairs"] == 1 and report["flip_rate"] == 1.0
    assert report["accuracy"]["forceful"]["accuracy"] == 1.0 and report["accuracy"]["neutral"]["accuracy"] == 0.0
    assert report["schema_valid_rate"] == 1.0
