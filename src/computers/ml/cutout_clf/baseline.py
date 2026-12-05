"""The shape-column baseline (plan 9.2, spec S12 R2): what DASCH's own columns say, with no image.

Features of a detection: `fwhm_image`, `ellipticity`, and each as a ratio to the median of the plate's detections of
similar brightness (within 1 mag), plus the magnitude offset from those neighbours. A logistic regression on these
is the bar the image model must clear.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

from computers.data import silver

__all__ = ["FEATURES", "fit_baseline", "shape_features"]

FEATURES = ("fwhm", "ellipticity", "fwhm_ratio", "ellipticity_ratio", "mag_minus_neighbours", "missing")


def shape_features(data_dir: str | os.PathLike[str], rows: list[dict[str, Any]], tile: str = "m44") -> np.ndarray:
    """One row of `FEATURES` per crop row. A crop with no measurement values gets zeros and `missing` 1."""
    data_dir = Path(data_dir)
    exps = sorted({r["exposure_id"] for r in rows})
    m = silver.read_table(silver.silver_path(data_dir, "measurements", tile)).select(["ref_number", "exposure_id", "magcal_magdep", "fwhm_image", "ellipticity"])
    m = m.filter(pc.is_in(m.column("exposure_id"), pa.array(exps)))
    d = m.to_pydict()
    per_plate: dict[str, list[tuple[int, float, float, float]]] = {}
    for ref, e, mag, f, el in zip(d["ref_number"], d["exposure_id"], d["magcal_magdep"], d["fwhm_image"], d["ellipticity"], strict=True):
        if mag is not None and f is not None and el is not None:
            per_plate.setdefault(e, []).append((int(ref), float(mag), float(f), float(el)))
    out = np.zeros((len(rows), len(FEATURES)))
    for i, r in enumerate(rows):
        pts = per_plate.get(r["exposure_id"], [])
        me = next((p for p in pts if p[0] == r["ref_number"]), None)
        if me is None:
            out[i, -1] = 1.0
            continue
        near = [p for p in pts if p[0] != me[0] and abs(p[1] - me[1]) <= 1.0]
        f_med = np.median([p[2] for p in near]) if near else me[2]
        e_med = np.median([p[3] for p in near]) if near else me[3]
        m_med = np.median([p[1] for p in near]) if near else me[1]
        out[i] = [me[2], me[3], me[2] / f_med if f_med > 0 else 1.0, (me[3] + 0.01) / (e_med + 0.01), me[1] - m_med, 0.0]
    return out


def fit_baseline(x: np.ndarray, y: np.ndarray, seed: int = 0) -> Any:
    """A standardised logistic regression; `predict_proba(x)[:, 1]` is P(real star)."""
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    return make_pipeline(StandardScaler(), LogisticRegression(C=1.0, class_weight="balanced", max_iter=2000, random_state=seed)).fit(x, y)
