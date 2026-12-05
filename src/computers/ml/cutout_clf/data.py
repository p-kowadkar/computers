"""The data of classifier A (spec S12 R1): weak classes, the plate split, the image pipeline. Numpy only.

Training crops come from the training cutouts only, on plates that hold no gold-pool crop. Positive (1) is a weak
`star`, negative (0) a weak `defect` or `blend`. Gold labels, when they exist, are read for evaluation only.
"""
from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from computers.data import silver
from computers.data.series import KIND_CODES, kind_of

__all__ = ["PIPELINE", "Crops", "gold_plates", "load_crops", "plate_split", "preprocess", "weak_class"]

PIPELINE = {
    "version": 1,
    "input": "the 64 by 64 crop, float32 sky-subtracted plate density as DASCH gives it",
    "scale": "z = (x - median) / (1.4826 * MAD) of the crop; t = asinh(clip(z, -5, 200) / 3) / asinh(200 / 3)",
    "channels": "one channel repeated to three",
    "resize": "bilinear to 128 by 128 in the model",
    "normalise": "ImageNet mean and standard deviation, after the scale",
    "side_input": "series kind (unknown, narrow, patrol, meteor) as an integer",
}


def weak_class(weak_label: str | None) -> int | None:
    """1 for a weak star, 0 for a weak defect or blend, None otherwise (decision 1)."""
    return {"star": 1, "defect": 0, "blend": 0}.get(weak_label or "")


_PLATE = re.compile(r"^([a-z]+\d{5})e")


def plate_of(exposure_id: str) -> str:
    """The plate of an exposure id (`ac33494e0s0` -> `ac33494`, `ee02392e0s0` -> `ee02392`): the unit of every split."""
    m = _PLATE.match(exposure_id)
    return m.group(1) if m else exposure_id


def plate_split(plate: str, val_share: float = 0.2) -> str:
    """`train` or `val`, fixed by a hash of the plate id."""
    h = int(hashlib.sha256(plate.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    return "val" if h < val_share else "train"


def preprocess(crops: np.ndarray) -> np.ndarray:
    """Robust per-crop scaling to about 0..1, shape (n, 64, 64), float32. Deterministic."""
    x = np.asarray(crops, dtype=np.float64)
    med = np.median(x, axis=(1, 2), keepdims=True)
    mad = 1.4826 * np.median(np.abs(x - med), axis=(1, 2), keepdims=True)
    z = (x - med) / np.where(mad > 0, mad, 1.0)
    return (np.arcsinh(np.clip(z, -5.0, 200.0) / 3.0) / np.arcsinh(200.0 / 3.0)).astype(np.float32)


@dataclass
class Crops:
    ids: np.ndarray  # cutout ids
    images: np.ndarray  # (n, 64, 64) preprocessed
    kind: np.ndarray  # series kind code
    series: np.ndarray
    plate: np.ndarray
    year: np.ndarray
    y: np.ndarray  # class, -1 when not a training class
    rows: list[dict[str, Any]]

    def subset(self, mask: np.ndarray) -> Crops:
        idx = np.flatnonzero(mask)
        return Crops(self.ids[idx], self.images[idx], self.kind[idx], self.series[idx], self.plate[idx], self.year[idx], self.y[idx],
                     [self.rows[i] for i in idx])  # fmt: skip

    def __len__(self) -> int:
        return len(self.ids)


def load_crops(data_dir: str | os.PathLike[str], label: str, *, only: set[str] | None = None) -> Crops:
    """The crops of one cutouts table (`train` or `dev`), optionally only the given ids."""
    data_dir = Path(data_dir)
    rows = silver.read_table(silver.silver_path(data_dir, "cutouts", label)).to_pylist()
    if only is not None:
        rows = [r for r in rows if r["cutout_id"] in only]
    cache: dict[str, np.ndarray] = {}
    imgs = []
    for r in rows:
        if r["path"] not in cache:
            cache[r["path"]] = np.load(data_dir / r["path"])["crops"]
        imgs.append(cache[r["path"]][int(r["index"])])
    images = preprocess(np.stack(imgs)) if imgs else np.zeros((0, 64, 64), np.float32)
    y = np.array([c if (c := weak_class(r["weak_label"])) is not None else -1 for r in rows], dtype=int)
    return Crops(
        np.array([r["cutout_id"] for r in rows]), images,
        np.array([KIND_CODES.get(kind_of(r["series"]), 0) for r in rows], dtype=int), np.array([r["series"] for r in rows]),
        np.array([plate_of(r["exposure_id"]) for r in rows]), np.array([r["year"] for r in rows], dtype=float), y, rows,
    )  # fmt: skip


def gold_plates(data_dir: str | os.PathLike[str]) -> set[str]:
    """Every plate of the gold cutouts (the dev table, of which the pool is a subset): none may be trained on."""
    dev = silver.silver_path(Path(data_dir), "cutouts", "dev")
    return {plate_of(e) for e in silver.read_table(dev).column("exposure_id").to_pylist()} if dev.is_file() else set()
