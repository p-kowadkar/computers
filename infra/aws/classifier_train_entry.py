"""SageMaker entry for classifier A's full fine-tune (S12). Runs in the PyTorch training image.

Input channel: `train/` with `silver/cutouts/tile=train.parquet` and `silver/crops/`. Output: the model and report
in `/opt/ml/model`, checkpoints in `/opt/ml/checkpoints`. No endpoint is created.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

DATA = Path(os.environ.get("SM_CHANNEL_TRAIN", "/opt/ml/input/data/train"))
OUT = Path(os.environ.get("SM_MODEL_DIR", "/opt/ml/model"))
CKPT = Path(os.environ.get("SM_CHECKPOINT_DIR", "/opt/ml/checkpoints"))
EPOCHS = int(os.environ.get("SM_HP_EPOCHS", "20"))


def main() -> None:
    import torch

    from computers.ml.cutout_clf import data as DA
    from computers.ml.cutout_clf.model import ClassifierA, make_encoder
    from computers.ml.cutout_clf.train import fine_tune

    OUT.mkdir(parents=True, exist_ok=True)
    CKPT.mkdir(parents=True, exist_ok=True)
    allc = DA.load_crops(DATA, "train")
    use = allc.subset(allc.y >= 0)
    split = __import__("numpy").array([DA.plate_split(p) for p in use.plate])
    tr, va = use.subset(split == "train"), use.subset(split == "val")
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    enc, dim, _ = make_encoder("convnext_tiny")
    model = ClassifierA(enc, dim).to(device)
    result = fine_tune(model, list(model.encoder.parameters()), tr, va, device=device, run_dir=OUT,
                       epochs=EPOCHS, lr_head=1e-3, lr_stage=1e-4, patience=3,
                       say=lambda m: print(m, flush=True))
    report = {"train_crops": len(tr), "validation_crops": len(va), "epochs": EPOCHS,
              "device": str(device), "result": result, "note": "full fine-tune; gold gate still required"}
    (OUT / "aws-report.json").write_text(json.dumps(report, indent=1, default=float) + "\n")
    print(json.dumps(report, indent=1, default=float))


if __name__ == "__main__":
    main()
