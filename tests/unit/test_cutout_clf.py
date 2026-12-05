"""Classifier A (spec S12): data, baseline metrics, model, training and the gate harness. No download, no network."""
import numpy as np
import pyarrow as pa
import pytest

from computers.data import schemas, silver
from computers.ml.cutout_clf import data as DA
from computers.ml.cutout_clf import evaluate as EV

# ---------------------------------------------------------------------------------- data


def test_weak_classes_and_the_plate_split():
    assert [DA.weak_class(x) for x in ("star", "defect", "blend", None, "other")] == [1, 0, 0, None, None]
    assert DA.plate_of("ac33494e0s0") == "ac33494" and DA.plate_of("i52738e1s2") == "i52738"
    assert DA.plate_of("ee02392e0s0") == "ee02392" and DA.plate_of("dnr01070e0s0") == "dnr01070"  # series names that contain an e
    plates = [f"ac{i:05d}" for i in range(2000)]
    split = [DA.plate_split(p) for p in plates]
    assert 0.15 < split.count("val") / len(split) < 0.25 and split == [DA.plate_split(p) for p in plates]


def test_preprocess_is_robust_to_offset_and_keeps_a_star_brightest():
    crop = np.full((1, 64, 64), 3800.0) + np.random.default_rng(0).normal(0, 100, (1, 64, 64))
    crop[0, 32, 32] += 5000
    a, b = DA.preprocess(crop), DA.preprocess(crop + 1234.0)
    assert np.allclose(a, b, atol=1e-5) and np.unravel_index(np.argmax(a[0]), (64, 64)) == (32, 32) and a.max() <= 1.0 and a.dtype == np.float32


# ------------------------------------------------------------------------------- metrics


def test_recall_at_one_percent_fpr_on_a_perfect_and_a_useless_score():
    y = np.r_[np.ones(200), np.zeros(50)].astype(int)
    perfect = np.r_[np.full(200, 0.9), np.full(50, 0.1)]
    assert EV.recall_at_fpr(y, perfect) == 1.0 and EV.pr_auc_defect(y, perfect) == 1.0
    flat = np.full(250, 0.5)
    assert EV.recall_at_fpr(y, flat) == 0.0  # a tie flags nothing beyond what is allowed


def test_recall_respects_the_false_positive_budget_on_both_sides():
    y = np.r_[np.ones(100), np.zeros(10)].astype(int)
    p = np.r_[np.linspace(0.6, 1.0, 100), np.linspace(0.0, 0.5, 10)]
    p[0] = 0.05  # one real star looks worse than every defect but one
    # 1% of 100 real stars is one: the one bad-looking real star may be flagged, so every defect (all score below 0.5) is caught
    assert EV.recall_at_fpr(y, p, fpr=0.01) == pytest.approx(1.0)
    # no real star may be flagged: the threshold sits at that star's score, and only the one defect scored below 0.05 is caught
    assert EV.recall_at_fpr(y, p, fpr=0.0) == pytest.approx(0.1)


def test_calibration_error_is_zero_for_a_calibrated_score_and_large_for_an_overconfident_one():
    rng = np.random.default_rng(1)
    p = rng.uniform(0, 1, 20000)
    y = (rng.uniform(0, 1, 20000) < p).astype(int)
    assert EV.calibration_error(y, p) < 0.02
    assert EV.calibration_error(y, np.where(p > 0.5, 0.99, 0.01)) > 0.15


def test_the_paired_difference_and_the_summary_resample_plates():
    rng = np.random.default_rng(2)
    plates = np.repeat([f"p{i}" for i in range(40)], 10)
    y = (rng.uniform(size=400) < 0.8).astype(int)
    good = np.where(y == 1, 0.9, 0.1) + rng.normal(0, 0.02, 400)
    bad = rng.uniform(size=400)
    d = EV.paired_recall_difference(y, good, bad, plates, n_boot=200)
    assert d["verdict"] == "better" and d["low"] > 0
    s = EV.summary(y, good, plates, n_boot=100)
    assert s["recall_ci"][0] <= s["recall_at_1pct_fpr"] <= s["recall_ci"][1] and s["n"] == 400


# -------------------------------------------------------------------------- model, run


torch = pytest.importorskip("torch")
from computers.ml.cutout_clf import model as M
from computers.ml.cutout_clf import train as T


def test_the_input_shape_augmentation_and_temperature():
    x = M.to_input(np.zeros((2, 64, 64), np.float32))
    assert x.shape == (2, 3, 128, 128)
    gen = torch.Generator().manual_seed(0)
    img = torch.zeros(1, 64, 64)
    img[0, 10, 20] = 1.0
    out = M.augment(img, gen)
    assert out.shape == (1, 64, 64) and float(out.max()) > 0.9  # rotated or flipped, still one bright pixel
    z = np.r_[np.full(500, 4.0), np.full(500, -4.0)]
    y = np.r_[np.ones(400), np.zeros(100), np.zeros(400), np.ones(100)]  # 80% right at |z| = 4: over-confident
    t = M.fit_temperature(z, y)
    assert t > 1.5  # a temperature above 1 softens it


def test_the_tiny_classifier_gives_a_probability_per_crop():
    enc, d, last = M.make_encoder("tiny")
    m = M.ClassifierA(enc, d)
    p = m(M.to_input(np.zeros((3, 64, 64), np.float32)), torch.zeros(3, dtype=torch.long))
    assert p.shape == (3,) and bool(((p >= 0) & (p <= 1)).all()) and last(m.encoder)
    with pytest.raises(ValueError):
        M.make_encoder("resnet9000")


def table(rows):
    t = pa.Table.from_pylist(rows, schema=schemas.SCHEMAS["cutouts"].schema)
    schemas.validate("cutouts", t)
    return t


def synthetic(tmp_path, n=240, label="train", plate_prefix="ac", gold=False):
    """Crops with a star (weak star) or a long streak (weak defect), on many plates, and the measurements they need."""
    d = tmp_path / "data"
    rng = np.random.default_rng(0 if label == "train" else 1)
    crops = np.full((n, 64, 64), 3800.0) + rng.normal(0, 100, (n, 64, 64))
    yy, xx = np.mgrid[0:64, 0:64]
    rows, meas = [], []
    for i in range(n):
        star = i % 3 != 0
        if star:
            crops[i] += 3000 * np.exp(-((xx - 32) ** 2 + (yy - 32) ** 2) / 8.0)
        else:
            crops[i, 31:33, :] += 3000  # a scratch across the crop
        e = f"{plate_prefix}{i // 4:05d}e0s0"
        rows.append({"cutout_id": f"C-{(i + (10**6 if label == 'dev' else 0)):014x}", "ref_number": 1000 + i % 4, "tile": "m44", "exposure_id": e,
                     "series": "ac" if i % 2 else "mc", "year": 1900.0 + i % 80, "path": f"silver/crops/{label}.npz", "index": i, "ra_deg": 0.0,
                     "dec_deg": 0.0, "pred_x": 0.0, "pred_y": 0.0, "offset_dx": 0.0, "offset_dy": 0.0, "offset_sigma": 9.0, "found": True,
                     "detected": True, "aflags": 0, "bflags": 0, "l1_tags": [], "weak_label": "star" if star else "defect",
                     "weak_reason": "r", "source_key": "k", "classifier_a_score": None, "classifier_version": None})  # fmt: skip
        meas.append({"ref_number": 1000 + i % 4, "exposure_id": e, "magcal_magdep": 11.0 + 0.1 * (i % 4), "fwhm_image": 3.0 if star else 6.0,
                     "ellipticity": 0.1 if star else 0.8})  # fmt: skip
    p = d / "silver" / "crops" / f"{label}.npz"
    p.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(p, crops=crops.astype(np.float32), context=np.zeros((n, 128, 128), np.float32))
    silver.write_table("cutouts", table(rows), silver.silver_path(d, "cutouts", label), snapshot_digest="t")
    mp = silver.silver_path(d, "measurements", "m44")
    old = pa.parquet.read_table(mp).to_pylist() if mp.is_file() else []
    import pyarrow.parquet as pq

    mp.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(old + meas), mp)
    return d


def test_training_refuses_a_plate_that_also_holds_gold_crops(tmp_path):
    d = synthetic(tmp_path, label="train", plate_prefix="ac")
    synthetic(tmp_path, n=40, label="dev", plate_prefix="ac")  # the same plates: a leak
    with pytest.raises(ValueError, match="principle 6"):
        T.run(d, encoder="tiny", epochs=1, device="cpu", say=lambda _: None)


def test_a_run_without_gold_scores_weak_validation_and_says_it_is_not_the_gate(tmp_path):
    d = synthetic(tmp_path, label="train", plate_prefix="ac")
    synthetic(tmp_path, n=40, label="dev", plate_prefix="zz")
    r = T.run(d, encoder="tiny", epochs=2, device="cpu", say=lambda _: None)
    assert r["gold"] is None and "not judged" in r["gate"] and "NOT the gate" in r["weak_validation_note"]
    w = r["weak_validation"]["overall"]
    assert set(w) == {"shape_baseline", "probe", "fine_tuned"}
    assert w["shape_baseline"]["pr_auc_defect"] > 0.9  # the synthetic defects are wide and elongated, so the columns see them
    assert (d / "runs" / "classifier-a-v0" / "best.pt").is_file() and (d / "runs" / "classifier-a-v0" / "report.json").is_file()
    assert r["fine_tune"]["temperature"] > 0


def test_with_gold_labels_the_gate_and_the_held_out_series_are_scored(tmp_path):
    from datetime import UTC, datetime

    d = synthetic(tmp_path, label="train", plate_prefix="ac")
    synthetic(tmp_path, n=60, label="dev", plate_prefix="zz")
    dev = silver.read_table(silver.silver_path(d, "cutouts", "dev")).to_pylist()
    gold = [{"label_id": f"L{i}", "target_type": "cutout", "target_id": r["cutout_id"], "label": "real" if r["weak_label"] == "star" else "defect",
             "defect_type": None if r["weak_label"] == "star" else "scratch", "labeller": "pk", "labelled_at": datetime(2026, 12, 1, tzinfo=UTC),
             "note": None} for i, r in enumerate(dev)]  # fmt: skip
    silver.write_table("labels", pa.Table.from_pylist(gold, schema=schemas.SCHEMAS["labels"].schema), silver.silver_path(d, "labels", "gold"), snapshot_digest="t")
    r = T.run(d, encoder="tiny", epochs=1, device="cpu", say=lambda _: None)
    assert r["gold"]["overall"]["shape_baseline"]["n"] == 60
    assert set(r["gate"]) == {"fine_tuned_minus_baseline", "probe_minus_baseline"}
    assert r["held_out_series"]["series"] in ("ac", "mc")


def test_the_last_stage_rate_rule_is_enforced(tmp_path):
    enc, d, last = M.make_encoder("tiny")
    m = M.ClassifierA(enc, d)
    with pytest.raises(ValueError, match="tenth"):
        T.fine_tune(m, last(m.encoder), None, None, device=torch.device("cpu"), run_dir=tmp_path, lr_head=1e-3, lr_stage=5e-4)
