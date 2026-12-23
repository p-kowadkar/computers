"""Snapshot-backed images for the blink comparator (plan 11.1, 11.3).

The plate is a DASCH cutout read from the immutable snapshot; the modern image is a CDS HiPS cutout of
Pan-STARRS DR1, fetched once into the same snapshot store as source `cds-hips`. Both use the star's measured
position and the same 0.1024 degree field, so the comparator does not change scale between epochs.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import requests

from computers.data.dasch_client import SOURCE as DASCH_SOURCE
from computers.data.dasch_client import decode_cutout
from computers.data.fits import TanWCS, read_fits
from computers.data.snapshot import Request, SnapshotStore
from computers.l2.cutouts import _smooth3, locate, sky_stats, split_exposure
from computers.review.png import display, encode_png

__all__ = [
    "CDS_BASE",
    "CDS_SOURCE",
    "FIELD_DEG",
    "MODERN_SURVEY",
    "ImageMiss",
    "cutout_png",
    "event_plates",
    "modern_png",
    "modern_request",
    "plate_request",
]

CDS_BASE = "https://alasky.cds.unistra.fr"
CDS_SOURCE = "cds-hips"
MODERN_SURVEY = "CDS/P/PanSTARRS/DR1/color"
PIXELS = 256  # 256 x 1.44 arcsec = 368.64 arcsec
FIELD_DEG = PIXELS * 1.44 / 3600.0
SIZE = 512


class ImageMiss(LookupError):
    """An image is not in the snapshot and the build is offline."""


@dataclass(frozen=True)
class PlateImage:
    png: bytes
    plate: str
    found: bool
    offset_pixels: float
    ra_deg: float
    dec_deg: float


def event_plates(case: Any) -> list[dict[str, Any]]:
    """Block-3 event measurements, detections first, as candidate plates for the comparator."""
    rows = [e.payload for e in case.evidence if e.block == 3 and e.kind == "measurement" and e.payload.get("plate")]
    rows = [r for r in rows if split_exposure(str(r["plate"])) is not None]
    rows.sort(key=lambda r: (not bool(r.get("detection")), float(r.get("year") or 0.0)))
    return rows


def plate_request(plate: str, ra: float, dec: float) -> Request | None:
    parsed = split_exposure(plate)
    if parsed is None:
        return None
    plate_id, solnum = parsed
    body = {"plate_id": plate_id, "solution_number": solnum, "center_ra_deg": round(float(ra), 6),
            "center_dec_deg": round(float(dec), 6)}  # fmt: skip
    return Request(DASCH_SOURCE, "/dasch/dr7/cutout", body, method="POST")


def _crop(img: np.ndarray, x: float, y: float, size: int) -> np.ndarray:
    half = size // 2
    out = np.full((size, size), np.nan, dtype=float)
    xi, yi = round(x), round(y)
    x0, x1, y0, y1 = xi - half, xi + half, yi - half, yi + half
    sx0, sy0 = max(0, -x0), max(0, -y0)
    src = img[max(0, y0):min(img.shape[0], y1), max(0, x0):min(img.shape[1], x1)]
    if src.size:
        out[sy0:sy0 + src.shape[0], sx0:sx0 + src.shape[1]] = src
    return out


def cutout_png(store: SnapshotStore, plate: str, ra: float, dec: float, *, fetch: Any = None) -> PlateImage:
    """The event-plate cutout as a PNG, centred on the star's image. `fetch(plate, ra, dec)` pulls on a miss."""
    request = plate_request(plate, ra, dec)
    if request is None:
        raise ImageMiss(f"{plate} has no solution number")
    row = store.lookup(request)
    if row is None:
        if fetch is None:
            raise ImageMiss(f"{plate} is not in the snapshot; run `computers site build --pull`")
        try:
            fetch(plate, ra, dec)
        except Exception as exc:
            raise ImageMiss(f"{plate}: {type(exc).__name__}: {str(exc)[:120]}") from exc
        row = store.lookup(request)
    if row is None:
        raise ImageMiss(f"{plate} could not be pulled")
    try:
        image = read_fits(decode_cutout(store.read(row)))
        wcs = TanWCS.from_header(image.header)
    except Exception as exc:
        raise ImageMiss(f"{plate}: unreadable cutout: {type(exc).__name__}: {str(exc)[:100]}") from exc
    px, py = (float(v[0]) for v in wcs.world_to_pixel(np.array([ra]), np.array([dec])))
    med, sigma = sky_stats(image.data)
    found_x, found_y, _, found = locate(_smooth3(image.data), px, py, med, sigma)
    offset = float(np.hypot(found_x - px, found_y - py)) if found else float("nan")
    if found:
        px, py = found_x, found_y
    crop = _crop(image.data, px, py, PIXELS)
    if not np.isfinite(crop).any():
        raise ImageMiss(f"{plate} has no image at the star's position")
    return PlateImage(encode_png(display(crop, zoom=SIZE // PIXELS)), plate, bool(found), offset, float(ra), float(dec))


def modern_request(ra: float, dec: float, *, size: int = SIZE) -> Request:
    body = {"hips": MODERN_SURVEY, "width": str(size), "height": str(size), "fov": f"{FIELD_DEG:.6f}",
            "ra": f"{float(ra):.6f}", "dec": f"{float(dec):.6f}", "projection": "TAN", "format": "png"}  # fmt: skip
    return Request(CDS_SOURCE, "/hips-image-services/hips2fits", body, method="GET")


def modern_png(store: SnapshotStore, ra: float, dec: float, *, pull: bool = False,
               transport: Any = None, size: int = SIZE) -> tuple[bytes, bool]:  # fmt: skip
    """The modern image and whether it was fetched now. A miss is replayed from the snapshot, never refetched."""
    request = modern_request(ra, dec, size=size)
    row = store.lookup(request)
    if row is not None:
        return store.read(row), False
    if not pull:
        raise ImageMiss("the modern image is not in the snapshot; run `computers site build --pull`")
    get = transport or requests.get
    try:
        response = get(CDS_BASE + request.endpoint, params=dict(request.body or {}), timeout=60)
    except Exception as exc:  # a network failure is recorded in the build manifest, not hidden
        raise ImageMiss(f"CDS HiPS: {type(exc).__name__}: {str(exc)[:120]}") from exc
    status = getattr(response, "status_code", None)
    content = getattr(response, "content", b"")
    if status != 200 or not content.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ImageMiss(f"CDS HiPS returned HTTP {status}, {len(content)} bytes")
    store.put(request, content, status=200)
    return content, True


def image_credit() -> dict[str, str]:
    return {"plate": "DASCH, Harvard College Observatory (acknowledgement required)",
            "modern": "CDS HiPS, Pan-STARRS DR1 colour (Pan-STARRS1 and the STScI/CDS image services)"}  # fmt: skip
