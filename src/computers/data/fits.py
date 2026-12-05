"""A minimal FITS reader and the TAN projection, for DASCH cutouts (spec S11 R2).

DASCH cutouts are a single primary HDU (835 by 835, BITPIX -32) with a plain TAN WCS: `CRVAL`, `CRPIX` and a CD
matrix, no distortion terms. That is small enough to read with numpy, so the pipeline does not need astropy at run
time. astropy is the reference in the tests. A header with any other projection or a distortion keyword is refused,
because this code would map it wrongly.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

__all__ = ["FitsError", "Image", "TanWCS", "read_fits"]

BLOCK = 2880
CARD = 80
_DTYPES = {8: ">u1", 16: ">i2", 32: ">i4", -32: ">f4", -64: ">f8"}
_DISTORTION = ("PV1_", "PV2_", "A_ORDER", "B_ORDER", "AP_ORDER", "BP_ORDER", "WAT0_", "WAT1_", "WAT2_", "DP1", "DQ1")


class FitsError(ValueError):
    pass


def _value(raw: str) -> object:
    raw = raw.split(" /")[0].strip() if not raw.lstrip().startswith("'") else raw.strip()
    if raw.startswith("'"):
        end = raw.find("'", 1)
        while end != -1 and end + 1 < len(raw) and raw[end + 1] == "'":  # '' is an escaped quote
            end = raw.find("'", end + 2)
        return raw[1:end].replace("''", "'").rstrip()
    if raw in ("T", "F"):
        return raw == "T"
    try:
        return int(raw)
    except ValueError:
        try:
            return float(raw.replace("D", "E"))
        except ValueError:
            return raw


def _header(buf: bytes) -> tuple[dict[str, object], int]:
    head: dict[str, object] = {}
    pos = 0
    while True:
        if pos + BLOCK > len(buf):
            raise FitsError("the header has no END card")
        block = buf[pos : pos + BLOCK].decode("ascii", errors="replace")
        pos += BLOCK
        for i in range(0, BLOCK, CARD):
            card = block[i : i + CARD]
            key = card[:8].strip()
            if key == "END":
                return head, pos
            if card[8:10] == "= " and key:
                head[key] = _value(card[10:])


@dataclass(frozen=True)
class Image:
    header: dict[str, object]
    data: np.ndarray  # float32 or the native type converted to float64 after BSCALE and BZERO, shape (NAXIS2, NAXIS1)


def read_fits(buf: bytes) -> Image:
    if not buf.startswith(b"SIMPLE  ="):
        raise FitsError("not a FITS file (no SIMPLE card)")
    head, pos = _header(buf)
    bitpix = int(head.get("BITPIX", 0))
    if int(head.get("NAXIS", 0)) != 2:
        raise FitsError(f"expected a 2-dimensional primary image, NAXIS is {head.get('NAXIS')}")
    if bitpix not in _DTYPES:
        raise FitsError(f"unsupported BITPIX {bitpix}")
    nx, ny = int(head["NAXIS1"]), int(head["NAXIS2"])
    n = nx * ny * abs(bitpix) // 8
    if pos + n > len(buf):
        raise FitsError("the data unit is shorter than NAXIS1 x NAXIS2")
    data = np.frombuffer(buf, dtype=_DTYPES[bitpix], count=nx * ny, offset=pos).reshape(ny, nx)
    scale, zero = float(head.get("BSCALE", 1.0)), float(head.get("BZERO", 0.0))
    if bitpix == -32 and scale == 1.0 and zero == 0.0:
        data = data.astype(np.float32)
    else:
        data = data.astype(np.float64) * scale + zero
    return Image(head, data)


@dataclass(frozen=True)
class TanWCS:
    """World (degrees) to pixel (0-based, x along NAXIS1) for a TAN projection with a CD matrix."""

    crval: tuple[float, float]
    crpix: tuple[float, float]  # 1-based, as in the header
    cd: np.ndarray  # 2 by 2, degrees per pixel

    @classmethod
    def from_header(cls, h: dict[str, object]) -> TanWCS:
        c1, c2 = str(h.get("CTYPE1", "")), str(h.get("CTYPE2", ""))
        if c1 != "RA---TAN" or c2 != "DEC--TAN":
            raise FitsError(f"only a plain TAN projection is supported, got {c1!r}, {c2!r}")
        bad = [k for k in h if any(k.startswith(p) for p in _DISTORTION)]
        if bad:
            raise FitsError(f"distortion keywords are not supported: {bad[:4]}")
        if "CD1_1" in h:
            cd = np.array([[float(h.get("CD1_1", 0.0)), float(h.get("CD1_2", 0.0))], [float(h.get("CD2_1", 0.0)), float(h.get("CD2_2", 0.0))]])
        elif "CDELT1" in h:
            if any(k.startswith(("PC", "CROTA")) for k in h):
                raise FitsError("PC or CROTA rotation is not supported; expected a CD matrix")
            cd = np.diag([float(h["CDELT1"]), float(h["CDELT2"])])
        else:
            raise FitsError("no CD matrix and no CDELT")
        return cls((float(h["CRVAL1"]), float(h["CRVAL2"])), (float(h["CRPIX1"]), float(h["CRPIX2"])), cd)

    def world_to_pixel(self, ra: np.ndarray, dec: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        ra, dec = np.radians(np.asarray(ra, dtype=float)), np.radians(np.asarray(dec, dtype=float))
        a0, d0 = np.radians(self.crval[0]), np.radians(self.crval[1])
        cos_c = np.sin(d0) * np.sin(dec) + np.cos(d0) * np.cos(dec) * np.cos(ra - a0)
        xi = np.cos(dec) * np.sin(ra - a0) / cos_c  # standard coordinates, radians
        eta = (np.cos(d0) * np.sin(dec) - np.sin(d0) * np.cos(dec) * np.cos(ra - a0)) / cos_c
        xi, eta = np.degrees(xi), np.degrees(eta)
        inv = np.linalg.inv(self.cd)
        dx = inv[0, 0] * xi + inv[0, 1] * eta
        dy = inv[1, 0] * xi + inv[1, 1] * eta
        behind = cos_c <= 0  # the far side of the sky has no projection
        x = np.where(behind, np.nan, dx + self.crpix[0] - 1.0)
        y = np.where(behind, np.nan, dy + self.crpix[1] - 1.0)
        return x, y

    @property
    def scale_arcsec(self) -> float:
        return float(np.sqrt(abs(np.linalg.det(self.cd)))) * 3600.0
