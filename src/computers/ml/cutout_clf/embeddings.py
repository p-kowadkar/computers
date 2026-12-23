"""Classifier A embeddings for the review UI and the Observatory's hall of fame (plan 9.2, S19).

Reads a finished run and exports the penultimate features of the validation crops, with their weak labels and
plates. It does not train and it does not touch gold. The output is a plain NPZ written with fixed zip metadata,
so the same checkpoint and data give the same bytes.
"""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from typing import Any

import numpy as np

from computers import __version__
from computers.ml.cutout_clf import data as DA
from computers.ml.cutout_clf.model import ClassifierA, make_encoder

__all__ = ["EMBEDDINGS_VERSION", "export_embeddings", "load_embeddings", "write_npz"]

EMBEDDINGS_VERSION = "embeddings-v1"


def write_npz(path: str | Path, arrays: dict[str, Any]) -> None:
    """A deterministic NPZ: sorted names and a fixed timestamp, so repeated exports are byte-identical."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name in sorted(arrays):
            buf = io.BytesIO()
            np.lib.format.write_array(buf, np.asarray(arrays[name]), allow_pickle=False)
            info = zipfile.ZipInfo(f"{name}.npy", date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, buf.getvalue())


def load_embeddings(path: str | Path) -> dict[str, np.ndarray]:
    with np.load(Path(path), allow_pickle=False) as z:
        return {k: z[k] for k in z.files}


def export_embeddings(data_dir: str | Path, *, run_name: str = "classifier-a-v0", device: str = "auto",
                      out: str | Path | None = None) -> dict[str, Any]:  # fmt: skip
    """Load the run's `best.pt`, rebuild its validation plates, and write the features. Returns a summary."""
    import torch

    from computers.ml.cutout_clf.train import extract_features, pick_device

    data_dir = Path(data_dir)
    run_dir = data_dir / "runs" / run_name
    report_path = run_dir / "report.json"
    if not report_path.is_file():
        raise FileNotFoundError(f"{run_dir} has no report.json; train classifier A first")
    report = json.loads(report_path.read_text())
    encoder = str(report.get("encoder", "convnext_tiny"))
    dev = pick_device(device)
    enc, dim, _ = make_encoder(encoder, pretrained=False)
    model = ClassifierA(enc, dim).to(dev)
    state = torch.load(run_dir / "best.pt", map_location=dev, weights_only=True)
    model.load_state_dict(state)
    model.eval()
    allc = DA.load_crops(data_dir, "train")
    use = allc.subset(allc.y >= 0)
    split = np.array([DA.plate_split(p) for p in use.plate])
    val = use.subset(split == "val")
    features = extract_features(model, val.images, dev)
    arrays = {
        "ids": val.ids, "features": features.astype(np.float32), "y": val.y.astype(np.int8),
        "plate": val.plate, "series": val.series, "year": val.year.astype(np.float64), "kind": val.kind.astype(np.int8),
        "run": np.array(run_name), "encoder": np.array(encoder), "code_version": np.array(__version__),
        "split": np.array("validation plates"), "labels": np.array("weak, not gold"),
    }
    out = Path(out) if out is not None else run_dir / f"{EMBEDDINGS_VERSION}.npz"
    write_npz(out, arrays)
    return {"path": str(out), "crops": len(val), "plates": len(set(val.plate)), "dimensions": int(features.shape[1]),
            "run": run_name, "encoder": encoder, "labels": "weak, not gold", "bytes": out.stat().st_size}  # fmt: skip
