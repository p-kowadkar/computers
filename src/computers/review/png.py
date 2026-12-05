"""A greyscale PNG encoder and display scaling for plate crops, with numpy and zlib only."""
from __future__ import annotations

import struct
import zlib

import numpy as np

__all__ = ["display", "encode_png"]


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)


def encode_png(img: np.ndarray) -> bytes:
    """An 8-bit greyscale PNG of a 2-D uint8 array."""
    a = np.asarray(img)
    if a.ndim != 2 or a.dtype != np.uint8:
        raise ValueError("encode_png takes a 2-D uint8 array")
    h, w = a.shape
    raw = b"".join(b"\x00" + a[i].tobytes() for i in range(h))  # filter type 0 on every row
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw, 6)) + _chunk(b"IEND", b"")


def display(crop: np.ndarray, *, zoom: int = 4, lo: float = 1.0, hi: float = 99.5, asinh: bool = True) -> np.ndarray:
    """Scale a crop for the eye: robust percentiles to 0..255, an asinh stretch, nearest-neighbour zoom. Stars stay bright."""
    x = np.asarray(crop, dtype=float)
    finite = x[np.isfinite(x)]
    if finite.size == 0:
        return np.zeros((x.shape[0] * zoom, x.shape[1] * zoom), dtype=np.uint8)
    a, b = np.percentile(finite, [lo, hi])
    t = np.clip((np.nan_to_num(x, nan=a) - a) / ((b - a) or 1.0), 0.0, 1.0)
    if asinh:
        t = np.arcsinh(10 * t) / np.arcsinh(10)
    out = (t * 255).round().astype(np.uint8)
    return np.repeat(np.repeat(out, zoom, axis=0), zoom, axis=1)
