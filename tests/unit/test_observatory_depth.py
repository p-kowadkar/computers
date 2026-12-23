"""S19 pages: the weak-label embedding map, the hall of fame and the history page."""
import numpy as np
from test_observatory import case

from computers.bench.history import History, Row
from computers.observatory import depth
from computers.observatory.site import SiteCase


def test_the_embedding_map_is_deterministic_and_says_weak_not_gold():
    rng = np.random.default_rng(0)
    arrays = {"features": rng.normal(size=(8, 4)), "y": np.array([0, 1] * 4), "ids": np.array([f"c{i}" for i in range(8)]),
              "plate": np.array(["ac00001"] * 8)}  # fmt: skip
    a, b = depth.embedding_map_svg(arrays), depth.embedding_map_svg(arrays)
    assert a == b and a.count("<circle") == 8 and "weak defect" in a and "not gold" in a
    assert "first principal component" in a


def test_the_hall_groups_artifacts_by_cause_and_names_the_missing_embedding_command():
    real = case(0)
    artifact = case(1)
    artifact = artifact.model_copy(update={"verdict": artifact.verdict.model_copy(update={"verdict": "artifact", "cause": "emulsion_colour"})})
    cases = [SiteCase(real), SiteCase(artifact)]
    page = depth.hall_html(cases, None, embeddings_path="data/runs/classifier-a-v0/embeddings-v1.npz")
    assert "emulsion colour" in page and "1 candidate(s), not confirmed defects" in page
    assert "computers ml embeddings" in page and artifact.candidate_id in page
    emb = {"features": np.array([[0.0, 1.0], [1.0, 0.0]]), "y": np.array([0, 1]), "ids": np.array(["a", "b"]),
           "plate": np.array(["ac1", "ac2"]), "labels": np.array("weak, not gold"), "run": np.array("classifier-a-v0")}
    mapped = depth.hall_html(cases, emb)
    assert "Classifier A's embedding map" in mapped and "weak, not gold" in mapped


def test_the_history_page_shows_rows_sources_and_negative_results():
    h = History(rows=[Row("2026-12-13", "L3 crew", "judge balanced accuracy", 0.595, "", "l3bench.json", "0013")],
                missing=["bench-l2.json"], notes=["The full debate was cut from the verdict."])
    page = depth.history_html(h)
    assert "judge balanced accuracy" in page and "0.595" in page and "l3bench.json" in page
    assert "The full debate was cut" in page and "bench-l2.json" in page
