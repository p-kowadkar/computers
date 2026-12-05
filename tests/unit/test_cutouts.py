"""Cutouts: weak labels, location, crops and the gold pool (spec S11 R3, R4). No network."""
import numpy as np
import pyarrow as pa
import pytest

from computers.data import schemas
from computers.l2 import cutouts as C

# ------------------------------------------------------------------------------ weak labels


@pytest.mark.parametrize("name,bit", list(C.DEFECT_BITS.items()))
def test_each_defect_bit_gives_defect_and_its_absence_does_not(name, bit):
    assert C.weak_label(True, 1 << bit, 1 << C.GOOD_STAR_BIT, []) == ("defect", f"aflags {name}")
    assert C.weak_label(True, 0, 1 << C.GOOD_STAR_BIT, [])[0] == "star"


@pytest.mark.parametrize("name,bit", list(C.BLEND_BITS.items()))
def test_each_blend_bit_gives_blend(name, bit):
    assert C.weak_label(True, 1 << bit, 0, []) == ("blend", name)


def test_the_l1_blend_tag_gives_blend_and_a_defect_bit_wins_over_a_blend():
    assert C.weak_label(True, 0, 1 << C.GOOD_STAR_BIT, ["BLEND_SUSPECT"])[0] == "blend"
    both = (1 << C.DEFECT_BITS["SUSPECTED_DEFECT"]) | (1 << C.BLEND_BITS["CASE_B_BLEND"])
    assert C.weak_label(True, both, 0, ["BLEND_SUSPECT"])[0] == "defect"


def test_bad_plate_quality_alone_is_not_a_defect():
    assert C.weak_label(True, 1 << 7, 1 << C.GOOD_STAR_BIT, [])[0] == "star"


def test_good_star_needs_no_rejecting_tag_and_other_bits_give_no_label():
    assert C.weak_label(True, 0, 1 << C.GOOD_STAR_BIT, ["STD_HARD"]) == (None, "no rule applies (rejected by STD_HARD)")
    assert C.weak_label(True, 0, 1 << C.GOOD_STAR_BIT, ["PLATE_EDGE"])[0] == "star"  # a tag that does not reject
    assert C.weak_label(True, 1 << 13, 0, [])[0] is None  # CLOSE_TO_LIMITING is not a defect rule
    assert C.weak_label(True, None, None, []) == (None, "no rule applies")


def test_a_non_detection_never_gets_a_weak_label():
    assert C.weak_label(False, 1 << C.DEFECT_BITS["SUSPECTED_DEFECT"], 1 << C.GOOD_STAR_BIT, []) == (None, "non-detection")


# ------------------------------------------------------------------------- location and crops


def star_field(stars, sky=3800.0, noise=100.0, seed=0, size=C.SIZE):
    rng = np.random.default_rng(seed)
    img = sky + rng.normal(0, noise, (size, size))
    yy, xx = np.mgrid[0:size, 0:size]
    for x, y, amp in stars:
        img += amp * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * 2.0**2))
    return img


def test_locate_finds_a_star_a_few_pixels_off_and_reports_its_significance():
    img = star_field([(300.0, 400.0, 4000.0)])
    med, sigma = C.sky_stats(img)
    x, y, sig, found = C.locate(C._smooth3(img), 305.0, 397.0, med, sigma)
    assert found and (x, y) == (300.0, 400.0) and sig > 20


def test_locate_does_not_look_beyond_its_radius_and_flags_an_empty_patch():
    img = star_field([(300.0, 400.0, 4000.0)])
    med, sigma = C.sky_stats(img)
    *_, found = C.locate(C._smooth3(img), 300.0 + 30, 400.0, med, sigma)
    assert not found


def test_a_faint_star_below_five_sigma_is_not_found():
    img = star_field([(300.0, 400.0, 150.0)])
    med, sigma = C.sky_stats(img)
    *_, sig, found = C.locate(C._smooth3(img), 300.0, 400.0, med, sigma)
    assert not found and sig < C.FOUND_SIGMA


def test_the_box_filter_matches_a_direct_mean():
    rng = np.random.default_rng(3)
    img = rng.normal(0, 1, (20, 30))
    s = C._smooth3(img)
    assert s.shape == img.shape and s[5, 7] == pytest.approx(img[4:7, 6:9].mean())


def test_crops_are_centred_and_sized():
    img = star_field([(300.0, 400.0, 4000.0)])
    crop, ctx = C._cut(img, 300, 400, C.CROP), C._cut(img, 300, 400, C.CONTEXT)
    assert crop.shape == (64, 64) and ctx.shape == (128, 128)
    assert np.unravel_index(np.argmax(crop), crop.shape) == (32, 32)


def test_the_best_centre_holds_the_most_stars():
    ra = np.r_[np.full(30, 130.0) + np.linspace(-0.05, 0.05, 30), [131.0, 132.0]]
    dec = np.r_[np.full(30, 20.0), [21.0, 22.0]]
    r0, d0, n = C.best_centre(ra, dec)
    assert n == 30 and abs(d0 - 20.0) < 1e-9 and 129.95 <= r0 <= 130.05


def test_exposure_ids_split_into_plate_and_solution():
    assert C.split_exposure("ac33494e0s0") == ("ac33494", 0)
    assert C.split_exposure("i52738e1s2") == ("i52738", 2)
    assert C.split_exposure("ac33494e0") is None  # no solution, so no cutout


# --------------------------------------------------------------------------------- the pool


def crops_table(n_per=40):
    rows = []
    i = 0
    for series in ("ac", "mc"):
        for decade in (1900, 1930):
            for k in range(n_per):
                wl = ("defect", "blend", "star", None)[k % 4]
                rows.append({"cutout_id": f"C-{i:014d}", "ref_number": 1000 + k, "tile": "m44", "exposure_id": f"{series}{decade}", "series": series,
                             "year": decade + 3.0, "path": "x.npz", "index": k, "ra_deg": 0.0, "dec_deg": 0.0, "pred_x": 1.0, "pred_y": 1.0,
                             "offset_dx": 0.0, "offset_dy": 0.0, "offset_sigma": 9.0, "found": True, "detected": True, "aflags": 0, "bflags": 0,
                             "l1_tags": [], "weak_label": wl, "weak_reason": "r", "source_key": "k", "classifier_a_score": None,
                             "classifier_version": None})  # fmt: skip
                i += 1
    t = pa.Table.from_pylist(rows, schema=schemas.SCHEMAS["cutouts"].schema)
    schemas.validate("cutouts", t)
    return t


def test_the_pool_takes_candidate_crops_then_fills_every_stratum_and_is_reproducible():
    t = crops_table()
    plan = [C.PlanItem("ac1900", "ac01900", 0, 0.0, 0.0, "m44", "candidate:x", 1003)]
    a = C.build_pool(t, plan, target=60, seed=1)
    b = C.build_pool(t, plan, target=60, seed=1)
    assert a == b and len({r["cutout_id"] for r in a}) == len(a) and len(a) == 60
    reasons = [r["reason"] for r in a]
    assert reasons.count("candidate_event") == 1
    for stratum in ("ac 1900s", "ac 1930s", "mc 1900s", "mc 1930s"):
        assert any(stratum in x for x in reasons), stratum
    flagged = sum("weak_flagged" in x for x in reasons)
    star = sum("weak_star" in x for x in reasons)
    assert flagged >= star > 0  # about 40% each, with defect and blend pooled together


def test_the_pool_never_holds_a_test_tile_crop():
    rows = crops_table().to_pylist()
    rows[0]["tile"] = "tabby"
    t = pa.Table.from_pylist(rows, schema=schemas.SCHEMAS["cutouts"].schema)
    assert rows[0]["cutout_id"] not in {r["cutout_id"] for r in C.build_pool(t, target=500)}


def test_a_plan_round_trips_through_a_file(tmp_path):
    plan = [C.PlanItem("ac1900e0s0", "ac01900", 0, 130.1, 19.6, "m44", "m44_core")]
    C.save_plan(plan, tmp_path / "p.json")
    assert C.load_plan(tmp_path / "p.json") == plan


def test_the_data_card_counts_crops_and_measures_weak_labels_against_gold_once_it_exists():
    from datetime import UTC, datetime

    t = crops_table(4)
    pool = C.build_pool(t, target=10)
    plan = [C.PlanItem("ac1900", "ac01900", 0, 0.0, 0.0, "m44", "m44_core")]
    card = C.card_text(t, pool, plan, None, digest="sha256:x")
    assert "Crops: 16" in card and "No gold labels yet" in card and "not published" in card
    rows = t.to_pylist()
    gold = [{"label_id": f"L{i}", "target_type": "cutout", "target_id": r["cutout_id"], "label": "real", "defect_type": None, "labeller": "pk",
             "labelled_at": datetime(2026, 12, 1, tzinfo=UTC), "note": None} for i, r in enumerate(rows[:8])]  # fmt: skip
    labels = pa.Table.from_pylist(gold, schema=schemas.SCHEMAS["labels"].schema)
    card2 = C.card_text(t, pool, plan, labels, digest="sha256:x")
    assert "8 crops have a gold label" in card2 and "weak-label noise" in card2


def test_a_prediction_near_the_edge_is_not_cropped_so_every_context_crop_fits():
    shape = (C.SIZE, C.SIZE)
    m = C.MARGIN + C.SEARCH_RADIUS
    assert C.inside(m, m, shape) and not C.inside(m - 1, 400, shape) and not C.inside(400, C.SIZE - m, shape)
    assert not C.inside(float("nan"), 400, shape)
    img = star_field([])
    # a peak found SEARCH_RADIUS away from a prediction at the limit still gives a full context crop
    ctx = C._cut(img, m - C.SEARCH_RADIUS, m - C.SEARCH_RADIUS, C.CONTEXT)
    assert ctx.shape == (C.CONTEXT, C.CONTEXT)


def test_the_pool_tops_up_to_the_target_when_a_group_runs_short():
    rows = crops_table(10).to_pylist()
    for r in rows:
        r["weak_label"] = "defect"  # no weak star anywhere
    t = pa.Table.from_pylist(rows, schema=schemas.SCHEMAS["cutouts"].schema)
    pool = C.build_pool(t, target=30, seed=0)
    assert len(pool) == 30 and any(x["reason"].startswith("top-up") for x in pool)
    assert len(C.build_pool(t, target=500)) == 40  # never more than there are crops
