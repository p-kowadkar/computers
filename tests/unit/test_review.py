"""The review UI: PNG, the label log, the app and the server (spec S11 R5). Local only."""
import json
import struct
import threading
import zlib
from urllib.request import Request, urlopen

import numpy as np
import pyarrow as pa
import pytest

from computers.data import schemas, silver
from computers.review import labels as LB
from computers.review import png
from computers.review.server import ReviewApp, make_server

# ------------------------------------------------------------------------------------- png


def decode_png(b):
    assert b[:8] == b"\x89PNG\r\n\x1a\n"
    pos, chunks = 8, {}
    while pos < len(b):
        n = struct.unpack(">I", b[pos : pos + 4])[0]
        kind = b[pos + 4 : pos + 8]
        data = b[pos + 8 : pos + 8 + n]
        assert struct.unpack(">I", b[pos + 8 + n : pos + 12 + n])[0] == zlib.crc32(kind + data) & 0xFFFFFFFF
        chunks.setdefault(kind, b"")
        chunks[kind] += data
        pos += 12 + n
    w, h = struct.unpack(">II", chunks[b"IHDR"][:8])
    raw = zlib.decompress(chunks[b"IDAT"])
    rows = [raw[i * (w + 1) + 1 : (i + 1) * (w + 1)] for i in range(h)]
    return np.frombuffer(b"".join(rows), dtype=np.uint8).reshape(h, w)


def test_a_png_round_trips_exactly():
    a = (np.arange(30 * 17) % 256).astype(np.uint8).reshape(17, 30)
    assert np.array_equal(decode_png(png.encode_png(a)), a)
    with pytest.raises(ValueError):
        png.encode_png(np.zeros((3, 3)))


def test_display_keeps_a_star_bright_zooms_and_survives_a_blank_crop():
    crop = np.full((64, 64), 3800.0)
    crop[32, 32] = 9000.0
    d = png.display(crop, zoom=4)
    assert d.shape == (256, 256) and d[130, 130] == 255 and d[10, 10] < 50
    assert png.display(np.full((4, 4), np.nan), zoom=2).shape == (8, 8)


# --------------------------------------------------------------------------------- the log


def test_labels_append_never_rewrite_and_undo_is_a_retraction(tmp_path):
    log = LB.LabelLog(tmp_path / "labels.jsonl", "pk")
    log.label_crop("C-00000000000001", "real")
    log.label_crop("C-00000000000002", "defect", "dust")
    first = (tmp_path / "labels.jsonl").read_text()
    log.undo()
    text = (tmp_path / "labels.jsonl").read_text()
    assert text.startswith(first) and len(text.splitlines()) == 3  # appended, nothing edited
    assert set(log.labelled()) == {"C-00000000000001"}


def test_bad_labels_are_refused():
    log = LB.LabelLog("/dev/null", "pk")
    with pytest.raises(ValueError):
        log.label_crop("C-1", "maybe")
    with pytest.raises(ValueError):
        log.label_crop("C-1", "defect", None)
    with pytest.raises(ValueError):
        log.label_crop("C-1", "real", "dust")
    with pytest.raises(ValueError):
        log.label_crop("C-1", "empty", "dust")
    assert LB.LabelLog("/dev/null", "pk").label_crop("C-1", "empty")["label"] == "empty"
    with pytest.raises(ValueError):
        log.grade("x", "disagree", "")
    with pytest.raises(ValueError):
        LB.LabelLog("/dev/null", " ")


def test_the_last_standing_label_wins_and_compiles_to_a_valid_table(tmp_path):
    p = tmp_path / "labels.jsonl"
    a, b = LB.LabelLog(p, "pk"), LB.LabelLog(p, "other")
    a.label_crop("C-00000000000001", "real")
    a.label_crop("C-00000000000001", "defect", "scratch")
    b.label_crop("C-00000000000001", "real")
    a.grade("nooa/abc", "disagree", "the rationale ignores block 4")
    with open(p, "a") as f:
        f.write('{"torn": ')  # a crash mid-write
    table, counts = LB.compile_labels(p)
    schemas.validate("labels", table)
    rows = {(r["labeller"], r["target_id"]): r for r in table.to_pylist()}
    assert rows[("pk", "C-00000000000001")]["defect_type"] == "scratch" and rows[("other", "C-00000000000001")]["label"] == "real"
    assert rows[("pk", "nooa/abc")]["target_type"] == "verdict" and rows[("pk", "nooa/abc")]["note"].startswith("the rationale")
    assert counts == {"lines": 5, "torn": 1, "retractions": 0, "labels": 3}


# --------------------------------------------------------------------------------- the app


def make_data(tmp_path, n=5):
    d = tmp_path / "data"
    rows = []
    stack = np.stack([np.full((64, 64), 3800.0 + i) for i in range(n)]).astype(np.float32)
    ctx = np.stack([np.full((128, 128), 3800.0 + i) for i in range(n)]).astype(np.float32)
    npz = d / "silver" / "crops" / "m44" / "x.npz"
    npz.parent.mkdir(parents=True)
    np.savez_compressed(npz, crops=stack, context=ctx)
    for i in range(n):
        rows.append({"cutout_id": f"C-{i:014x}", "ref_number": 7, "tile": "m44", "exposure_id": "ac00001e0s0", "series": "ac", "year": 1930.5,
                     "path": "silver/crops/m44/x.npz", "index": i, "ra_deg": 1.0, "dec_deg": 2.0, "pred_x": 1.0, "pred_y": 1.0, "offset_dx": 0.0,
                     "offset_dy": 0.0, "offset_sigma": 9.0, "found": True, "detected": True, "aflags": 1 << 25, "bflags": 0, "l1_tags": [],
                     "weak_label": "defect", "weak_reason": "aflags SUSPECTED_DEFECT", "source_key": "k", "classifier_a_score": None,
                     "classifier_version": None})  # fmt: skip
    silver.write_table("cutouts", pa.Table.from_pylist(rows, schema=schemas.SCHEMAS["cutouts"].schema), silver.silver_path(d, "cutouts", "dev"), snapshot_digest="t")
    pool = d / "gold" / "review" / "pool-v1.json"
    pool.parent.mkdir(parents=True)
    pool.write_text(json.dumps({"version": 1, "items": [{"cutout_id": r["cutout_id"], "reason": "r"} for r in rows]}))
    cases = d / "gold" / "case_files" / "nooa"
    cases.mkdir(parents=True)
    (cases / "abc.json").write_text(json.dumps({"candidate_id": "abc", "headline": "Candidate dip ...", "verdict": {"verdict": "artifact", "cause": "dust", "rationale": "r"}}))
    (cases / "abc.md").write_text("# Candidate dip\n")
    return d


def test_the_app_serves_the_pool_in_order_never_shows_the_weak_label_and_resumes(tmp_path):
    d = make_data(tmp_path)
    app = ReviewApp(d, "pk")
    first = app.next_item()
    assert first["cutout_id"] == "C-00000000000000" and first["left"] == 5
    assert "weak" not in json.dumps(first) and "SUSPECTED" not in json.dumps(first) and "aflags" not in first
    assert "detected" not in first and "found" not in first  # hints wait until after the label
    result = app.label({"target_id": first["cutout_id"], "label": "real"})
    assert result["hints"] == {"detected": True, "found": True}
    assert app.next_item()["cutout_id"] == "C-00000000000001" and app.next_item(skip=2)["cutout_id"] == "C-00000000000003"
    again = ReviewApp(d, "pk")  # a new session picks up where the last stopped
    assert again.next_item()["cutout_id"] == "C-00000000000001" and again.progress() == {"pool": 5, "labelled": 1, "counts": {"real": 1}}
    assert ReviewApp(d, "someone_else").next_item()["cutout_id"] == "C-00000000000000"


def test_crop_pngs_are_served_and_unknown_or_malformed_ids_are_refused(tmp_path):
    app = ReviewApp(make_data(tmp_path), "pk")
    assert decode_png(app.crop_png("C-00000000000002")).shape == (320, 320)
    assert decode_png(app.crop_png("C-00000000000002", context=True)).shape == (384, 384)
    for bad in ("C-ffffffffffffff", "../../etc/passwd", "C-1"):
        with pytest.raises(KeyError):
            app.crop_png(bad)


def test_verdicts_are_listed_graded_and_case_files_cannot_be_read_outside_their_folder(tmp_path):
    app = ReviewApp(make_data(tmp_path), "pk")
    [v] = app.verdicts()
    assert v["case_id"] == "nooa/abc" and v["grade"] is None and app.case_markdown(v["markdown"]).startswith("# Candidate")
    app.grade({"case_id": "nooa/abc", "grade": "agree"})
    assert app.verdicts()[0]["grade"] == "agree"
    with pytest.raises(KeyError):
        app.case_markdown("../../labels.jsonl")
    with pytest.raises(KeyError):
        app.grade({"case_id": "nooa/zzz", "grade": "agree"})


# ------------------------------------------------------------------------------ the server


def test_the_server_listens_on_localhost_and_round_trips_a_label(tmp_path):
    app = ReviewApp(make_data(tmp_path), "pk")
    srv = make_server(app, 0)
    host, port = srv.server_address
    assert host == "127.0.0.1"
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        base = f"http://127.0.0.1:{port}"
        nxt = json.loads(urlopen(base + "/api/next").read())
        assert nxt["item"]["cutout_id"] == "C-00000000000000" and "dust" in nxt["defect_types"]
        assert urlopen(base + f"/api/crop/{nxt['item']['cutout_id']}.png").read()[:4] == b"\x89PNG"
        req = Request(base + "/api/label", data=json.dumps({"target_id": "C-00000000000000", "label": "defect", "defect_type": "dust"}).encode(),
                      headers={"content-type": "application/json"}, method="POST")  # fmt: skip
        assert json.loads(urlopen(req).read())["progress"]["counts"] == {"defect:dust": 1}
        bad = Request(base + "/api/label", data=json.dumps({"target_id": "C-00000000000001", "label": "defect"}).encode(), method="POST")
        with pytest.raises(Exception) as e:
            urlopen(bad)
        assert "400" in str(e.value)
        assert b"<title>" in urlopen(base + "/").read()
    finally:
        srv.shutdown()
        srv.server_close()
