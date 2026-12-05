"""The FITS reader and the TAN projection (spec S11 R2)."""
import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from computers.data import fits as F


def card(key, value):
    if isinstance(value, str):
        v = f"'{value:<8}'"
        return f"{key:<8}= {v:<70}"[:80]
    if isinstance(value, bool):
        return f"{key:<8}= {'T' if value else 'F':>20}{'':50}"[:80]
    return f"{key:<8}= {value!r:>20}{'':50}"[:80]


def make_fits(data, extra=(), bitpix=-32):
    ny, nx = data.shape
    cards = [card("SIMPLE", True), card("BITPIX", bitpix), card("NAXIS", 2), card("NAXIS1", nx), card("NAXIS2", ny), *(card(k, v) for k, v in extra), "END".ljust(80)]
    head = "".join(cards)
    head += " " * (-len(head) % 2880)
    dt = {-32: ">f4", 16: ">i2"}[bitpix]
    body = np.asarray(data, dtype=dt).tobytes()
    body += b"\0" * (-len(body) % 2880)
    return head.encode("ascii") + body


TAN = [("CTYPE1", "RA---TAN"), ("CTYPE2", "DEC--TAN"), ("CRVAL1", 239.875665), ("CRVAL2", 25.920231),
       ("CRPIX1", 418.0), ("CRPIX2", 418.0), ("CD1_1", -0.0004), ("CD2_2", 0.0004)]  # fmt: skip


def test_a_float_image_and_its_header_read_back():
    d = np.arange(12, dtype=np.float32).reshape(3, 4) * 1.5
    img = F.read_fits(make_fits(d, TAN))
    assert img.data.shape == (3, 4) and np.array_equal(img.data, d) and img.header["CTYPE1"] == "RA---TAN" and img.header["CRPIX1"] == 418.0


def test_an_integer_image_applies_bscale_and_bzero():
    d = np.array([[0, 1], [2, 3]], dtype=np.int16)
    img = F.read_fits(make_fits(d, [("BSCALE", 2.0), ("BZERO", 32768.0)], bitpix=16))
    assert np.array_equal(img.data, d * 2.0 + 32768.0)


@pytest.mark.parametrize("bad", [b"NOT FITS", make_fits(np.zeros((2, 2)))[:2000], make_fits(np.zeros((40, 40)))[:3000]])  # no END card; a short data unit
def test_a_broken_file_is_refused(bad):
    with pytest.raises(F.FitsError):
        F.read_fits(bad)


def test_the_centre_maps_to_crpix_and_a_degree_east_moves_x_the_right_way():
    w = F.TanWCS.from_header(dict(TAN))
    x, y = w.world_to_pixel(np.array([239.875665]), np.array([25.920231]))
    assert x[0] == pytest.approx(417.0) and y[0] == pytest.approx(417.0)
    xe, _ = w.world_to_pixel(np.array([239.875665 + 0.01]), np.array([25.920231]))
    assert xe[0] < 417.0  # CD1_1 is negative: east is to the left, as on the sky
    _, yn = w.world_to_pixel(np.array([239.875665]), np.array([25.920231 + 0.01]))
    assert yn[0] == pytest.approx(417.0 + 0.01 / 0.0004, rel=1e-4)
    assert w.scale_arcsec == pytest.approx(1.44)


@pytest.mark.parametrize("extra", [[("CTYPE1", "RA---TPV")], [("PV1_1", 1.0)], [("A_ORDER", 2)]])
def test_other_projections_and_distortion_are_refused(extra):
    h = dict(TAN)
    h.update(dict(extra))
    with pytest.raises(F.FitsError):
        F.TanWCS.from_header(h)


def test_the_far_side_of_the_sky_has_no_pixel():
    w = F.TanWCS.from_header(dict(TAN))
    x, _ = w.world_to_pixel(np.array([239.875665 + 180]), np.array([-25.9]))
    assert np.isnan(x[0])


@settings(max_examples=30, deadline=None)
@given(ra0=st.floats(0, 359.9), dec0=st.floats(-80, 80), rot=st.floats(-0.3, 0.3))
def test_the_projection_agrees_with_astropy(ra0, dec0, rot):
    wcs_mod = pytest.importorskip("astropy.wcs")
    s = 0.0004
    cd = np.array([[-s * np.cos(rot), s * np.sin(rot)], [s * np.sin(rot), s * np.cos(rot)]])
    h = {"CTYPE1": "RA---TAN", "CTYPE2": "DEC--TAN", "CRVAL1": ra0, "CRVAL2": dec0, "CRPIX1": 418.0, "CRPIX2": 418.0,
         "CD1_1": cd[0, 0], "CD1_2": cd[0, 1], "CD2_1": cd[1, 0], "CD2_2": cd[1, 1]}  # fmt: skip
    ours = F.TanWCS.from_header(h)
    ref = wcs_mod.WCS(h)
    rng = np.random.default_rng(1)
    px, py = rng.uniform(0, 835, 50), rng.uniform(0, 835, 50)
    world = ref.all_pix2world(np.c_[px, py], 0)
    x, y = ours.world_to_pixel(world[:, 0], world[:, 1])
    assert np.max(np.abs(x - px)) < 0.01 and np.max(np.abs(y - py)) < 0.01


def test_the_real_spike_cutout_reads_and_matches_astropy():
    from pathlib import Path

    p = Path(__file__).resolve().parents[2] / "data" / "spike" / "s11" / "ee02392.fits"
    if not p.is_file():
        pytest.skip("needs the Sprint 11 spike cutout")
    fits_mod = pytest.importorskip("astropy.io.fits")
    wcs_mod = pytest.importorskip("astropy.wcs")
    img = F.read_fits(p.read_bytes())
    ref = fits_mod.open(p)[0]
    assert np.array_equal(img.data, ref.data)
    w = F.TanWCS.from_header(img.header)
    x, y = w.world_to_pixel(np.array([239.875665, 240.0]), np.array([25.920231, 25.8]))
    rx, ry = wcs_mod.WCS(ref.header).all_world2pix(np.c_[[239.875665, 240.0], [25.920231, 25.8]], 0).T
    assert np.allclose(x, rx, atol=0.01) and np.allclose(y, ry, atol=0.01)
