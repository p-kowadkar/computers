"""Classifier A's embedding export (S19): the validation plates, weak labels, and deterministic bytes."""
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

pytest.importorskip("torch")
import torch

from computers.data import silver
from computers.ml.cutout_clf import data as DA
from computers.ml.cutout_clf import embeddings as E
from computers.ml.cutout_clf.model import ClassifierA, make_encoder


def make_run(data, n_plates=12):
    rng = np.random.default_rng(0)
    rows = []
    for p in range(n_plates):
        plate = f"ac{p:05d}"
        path = f"silver/crops/test/{plate}.npz"
        arr = rng.normal(size=(2, 64, 64)).astype(np.float32)
        full = data / path
        full.parent.mkdir(parents=True, exist_ok=True)
        np.savez(full, crops=arr)
        for j in range(2):
            rows.append({"cutout_id": f"{plate}-{j}", "path": path, "index": j, "exposure_id": f"{plate}e0s0",
                         "series": "ac", "year": 1920.0 + p, "weak_label": "star" if j == 0 else "defect"})
    table = pa.Table.from_pylist(rows)
    path = silver.silver_path(data, "cutouts", "train")
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, path)
    run = data / "runs" / "classifier-a-v0"
    run.mkdir(parents=True)
    enc, dim, _ = make_encoder("tiny")
    torch.save(ClassifierA(enc, dim).state_dict(), run / "best.pt")
    (run / "report.json").write_text('{"encoder": "tiny"}')
    return run


def test_the_export_uses_only_validation_plates_and_is_byte_identical(tmp_path):
    run = make_run(tmp_path)
    a = E.export_embeddings(tmp_path, device="cpu")
    first = (run / "embeddings-v1.npz").read_bytes()
    b = E.export_embeddings(tmp_path, device="cpu")
    assert first == (run / "embeddings-v1.npz").read_bytes()
    z = E.load_embeddings(run / "embeddings-v1.npz")
    assert a["dimensions"] == 16 and len(z["ids"]) == a["crops"] == b["crops"]
    assert set(z["y"].tolist()) <= {0, 1} and str(z["labels"]) == "weak, not gold"
    assert all(DA.plate_split(str(p)) == "val" for p in z["plate"])
    assert len(set(z["plate"].tolist())) == a["plates"] and a["crops"] > 0
    assert z["features"].dtype == np.float32


def test_missing_run_is_an_error_not_an_empty_map(tmp_path):
    with pytest.raises(FileNotFoundError):
        E.export_embeddings(tmp_path, device="cpu")
