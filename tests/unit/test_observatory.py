"""The Observatory static site (Sprint 18): charts, snapshot images, renderer and build. No network."""
import base64
import gzip
import json
import re
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

pytest.importorskip("pydantic")

from computers.crew.schemas import (
    CaseFile,
    Claim,
    EventDescription,
    Evidence,
    RemovedClaim,
    StarIdentity,
    Verdict,
)
from computers.data.snapshot import SnapshotStore
from computers.observatory import charts, images, site
from computers.review.png import encode_png

PNG = encode_png(np.full((16, 16), 7, dtype=np.uint8))


def case(i=0, *, headline=None):
    cid = f"L3-{i:012d}"
    return CaseFile(
        candidate_id=cid, reference=False, base="nooa",
        headline=headline or f"Candidate dip in m44 star {1000 + i}, 1925.10 to 1926.20, 0.93 mag: inconclusive, cause unknown, confidence 0.40",
        star=StarIdentity(ref_number=1000 + i, tile="m44", ra_deg=129.5, dec_deg=19.7, apass_b=13.2, color=0.8),
        event=EventDescription(kind="dip", epoch_start=1925.1, epoch_end=1926.2, amplitude_mag=0.93, lower_limit=False, single_plate=False),
        description={"kind": "dip"}, shape_note=None,
        evidence=[
            Evidence(id="E-001", block=1, kind="identity", payload={"ref_number": 1000 + i}),
            Evidence(id="E-040", block=3, kind="measurement", payload={"year": 1925.1, "series": "ac", "plate": "ac00001e0s0", "offset_mag": 0.9, "detection": True}),
            Evidence(id="E-050", block=9, kind="check", payload={"check": "series_count", "status": "pass"}),
        ],
        maury=[Claim(text="A plate edge could explain it.", evidence_ids=["E-040"])],
        payne=[Claim(text="Three plates agree.", evidence_ids=["E-040", "E-050"])],
        removed=[RemovedClaim(side="real", text="This is definitely a discovery.", evidence_ids=["E-999"], reason="unknown_evidence_id")],
        verdict=Verdict(verdict="inconclusive", cause="unknown", confidence=0.4, evidence_ids=["E-040"],
                        rationale="One plate is not enough.", model_id="vendor/model", prompt_hash="abc123"),
        provenance={"snapshot_digest": "sha256:test", "code_version": "0.1", "model": "vendor/model", "provider": "prov",
                    "arm": "judge", "calls": [{"method": "judge", "cache_key": "abc"}], "n_calls": 1, "cost_usd": 0.001},
        unavailable=["block 5 image evidence"], not_yet_available=["block 5 image evidence", "block 6 modern era"],
        summary="A candidate dip.", failure=None,
    )


# ------------------------------------------------------------------------------- charts


def test_brighter_magnitudes_are_higher_and_the_event_band_and_skipped_rows_are_shown():
    svg, skipped = charts.lightcurve_svg([1900, 1925, 1950, 1980], [12.0, 11.0, 13.0, np.nan], [True, True, True, True],
                                         event=(1924, 1926), label="test")
    assert skipped == 1 and "event-band" in svg and "Brighter is up" in svg
    ys = [float(v) for v in re.findall(r'<circle cx="[\d.]+" cy="([\d.]+)"', svg)]
    assert ys[1] < ys[0] < ys[2]  # mag 11 above mag 12 above mag 13
    assert 'role="img"' in svg and "test" in svg


def test_an_empty_curve_says_so_and_a_detrended_panel_is_drawn_when_given():
    svg, skipped = charts.lightcurve_svg([], [], [], detrended=([], [], []), event=None)
    assert "no good detections" in svg and skipped == 0
    svg2, _ = charts.lightcurve_svg([1900, 1950], [10, 11], [True, True], detrended=([1900, 1950], [10.1, 10.9], [True, True]))
    assert "detrended against comparison stars" in svg2 and svg2.count('class="panel"') == 2


# ------------------------------------------------------------------------------- images


def fits_bytes(size=80, star_x=40.0, star_y=40.0, scale=1.44 / 3600.0):
    cards = [
        "SIMPLE  =                    T", "BITPIX  =                  -32", "NAXIS   =                    2",
        f"NAXIS1  = {size:20d}", f"NAXIS2  = {size:20d}", "CTYPE1  = 'RA---TAN'", "CTYPE2  = 'DEC--TAN'",
        "CRVAL1  =                129.5", "CRVAL2  =                 19.7", f"CRPIX1  = {size / 2 + 0.5:20.6f}",
        f"CRPIX2  = {size / 2 + 0.5:20.6f}", f"CDELT1  = {-scale:20.10E}", f"CDELT2  = {scale:20.10E}", "END",
    ]
    header = "".join(c.ljust(80) for c in cards).ljust(2880)
    yy, xx = np.mgrid[:size, :size]
    data = (100 * np.exp(-((xx - star_x) ** 2 + (yy - star_y) ** 2) / (2 * 2.0**2))).astype(">f4")
    return header.encode("ascii") + data.tobytes()


def test_the_plate_cutout_is_read_from_the_snapshot_and_centred_on_the_image(tmp_path):
    store = SnapshotStore(tmp_path)
    req = images.plate_request("ac00001e0s0", 129.5, 19.7)
    body = json.dumps(base64.b64encode(gzip.compress(fits_bytes())).decode())
    store.put(req, body.encode())
    out = images.cutout_png(store, "ac00001e0s0", 129.5, 19.7)
    assert out.png.startswith(b"\x89PNG") and out.found and out.plate == "ac00001e0s0"
    assert out.offset_pixels == pytest.approx(0.0, abs=1.0)
    with pytest.raises(images.ImageMiss):
        images.cutout_png(store, "ac00002e0s0", 129.5, 19.7)


class FakeResponse:
    status_code = 200
    content = PNG


def test_the_modern_image_is_fetched_once_and_replayed_from_the_snapshot(tmp_path):
    store = SnapshotStore(tmp_path)
    calls = []

    def get(url, params, timeout):
        calls.append((url, params, timeout))
        return FakeResponse()

    first, fetched = images.modern_png(store, 129.5, 19.7, pull=True, transport=get)
    assert first == PNG and fetched and len(calls) == 1 and calls[0][1]["hips"] == images.MODERN_SURVEY
    assert store.lookup(images.modern_request(129.5, 19.7)) is not None
    second, fetched_again = images.modern_png(store, 129.5, 19.7, pull=False, transport=lambda *a, **k: pytest.fail("network"))
    assert second == PNG and not fetched_again and len(calls) == 1
    with pytest.raises(images.ImageMiss):
        images.modern_png(SnapshotStore(tmp_path / "empty"), 129.5, 19.7, pull=False)


# ------------------------------------------------------------------------------- the build


def fake_analysis(year, mag, good, detrended=True):
    return SimpleNamespace(curve=SimpleNamespace(mag=mag, good=good),
                           inp=SimpleNamespace(year=year, mag=mag, good=good, detrended=detrended))  # fmt: skip


def a_case(tile, ref):
    year = np.linspace(1890, 1980, 20)
    mag = 12 + 0.2 * np.sin(year)
    return fake_analysis(year, mag, np.ones(len(year), dtype=bool))


def write_case(dirpath, c):
    dirpath.mkdir(parents=True, exist_ok=True)
    (dirpath / f"{c.candidate_id}.json").write_text(c.model_dump_json(indent=1))


def test_the_build_writes_case_pages_comparators_and_a_manifest_and_is_deterministic(tmp_path, monkeypatch):
    data = tmp_path / "data"
    case_dir = data / "gold" / "case_files" / "nooa"
    cases = [case(i) for i in range(20)]
    for c in cases:
        write_case(case_dir, c)
    stars = data / "silver" / "stars"
    stars.mkdir(parents=True)
    pq.write_table(pa.table({"ref_number": list(range(1000, 1020))}), stars / "tile=m44.parquet")
    reports = data / "reports"
    reports.mkdir(parents=True)
    (reports / "l3bench-judge-v0.json").write_text(json.dumps({
        "cases": 100, "groups": {"constant": 37}, "spent_usd": 0.38,
        "arms": {"judge-v1-no-block-2": {"balanced_accuracy": 0.836, "recall": 0.698, "specificity": 0.973}}}))
    monkeypatch.setattr(site, "cutout_png", lambda *a, **k: images.PlateImage(PNG, "ac00001e0s0", True, 0.5, 129.5, 19.7))
    monkeypatch.setattr(site, "modern_png", lambda *a, **k: (PNG, False))
    out = tmp_path / "site"
    r = site.build_site(data, out, analysis=a_case)
    assert r.cases == 20 and r.comparators == 20 and len(list((out / "case").glob("*.html"))) == 20
    page = (out / "case" / f"{cases[0].candidate_id}.html").read_text()
    for text in ("The argument against: Maury", "The argument for: Payne", "Blink comparator", "data-blink", "Cannon's verdict",
                 "unknown_evidence_id", "snapshot_digest", "plate.png", "modern.png", "Brighter is up"):
        assert text in page, text
    assert "Vanished" not in page and "discovery" not in page.split("<h1>")[1].split("</h1>")[0]
    home = (out / "index.html").read_text()
    assert "20 stars patrolled" in home and "No case files built for this tile yet" in home  # tabby and tcrb
    assert 'href="methods.html#false-alarms"' in home and "1 of 37 not-real cases" in home
    methods = (out / "methods.html").read_text()
    assert 'id="false-alarms"' in methods and "judge-v1-no-block-2" in methods
    assert "Benchmark history" in (out / "history.html").read_text() and "Hall of fame" in (out / "hall.html").read_text()
    manifest = json.loads((out / "manifest.json").read_text())
    assert manifest["cases"] == 20 and manifest["comparators"] == 20 and manifest["missing_images"] == {}
    before = {p.relative_to(out): p.read_bytes() for p in out.rglob("*") if p.is_file()}
    site.build_site(data, out, analysis=a_case)
    after = {p.relative_to(out): p.read_bytes() for p in out.rglob("*") if p.is_file()}
    assert before == after


def test_a_missing_image_is_reported_and_a_forbidden_headline_is_refused(tmp_path, monkeypatch):
    data = tmp_path / "data"
    write_case(data / "gold" / "case_files" / "nooa", case(0))
    out = tmp_path / "site"
    r = site.build_site(data, out, analysis=a_case)  # no cached images and no network
    assert r.comparators == 0 and r.missing_images
    page = (out / "case" / f"{case(0).candidate_id}.html").read_text()
    assert "is not in the snapshot" in page and "the modern image is not in the snapshot" in page
    bad = case(1, headline="Candidate vanished star: confirmed discovery")
    with pytest.raises(ValueError, match="claims policy"):
        site.render_case(site.SiteCase(bad))


def test_the_cli_builds_a_site(tmp_path, capsys):
    from computers.cli import main

    assert main(["site", "build", "--data-dir", str(tmp_path / "data"), "--out", str(tmp_path / "out")]) == 0
    assert (tmp_path / "out" / "index.html").is_file() and "0 case pages" in capsys.readouterr().out


def test_the_observatory_code_imports_no_llm_client_or_agent_framework():
    root = Path(__file__).resolve().parents[2] / "src" / "computers" / "observatory"
    for p in root.glob("*.py"):
        text = p.read_text()
        assert not re.search(r"^\s*(import|from)\s+(nooa|litellm|openai|anthropic)\b", text, re.MULTILINE), p
