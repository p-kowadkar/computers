"""Training and the report of classifier A (spec S12 R3, R4).

`run` does the whole Mac-side sprint in the plan's order: the shape-column baseline, the linear probe on frozen
features, the last-stage fine-tune, temperature scaling, then scores on gold if gold labels exist, and otherwise on
the weak labels of the validation plates (which is not the gate). Everything goes to a run directory.
"""
from __future__ import annotations

import copy
import json
import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import torch
from torch import nn

from computers import __version__
from computers.data import silver
from computers.ml.cutout_clf import baseline as BL
from computers.ml.cutout_clf import data as DA
from computers.ml.cutout_clf import evaluate as EV
from computers.ml.cutout_clf.model import (
    ClassifierA,
    augment,
    fit_temperature,
    make_encoder,
    to_input,
)

__all__ = ["extract_features", "fine_tune", "gold_set", "probe", "run"]


def pick_device(name: str = "auto") -> torch.device:
    if name == "auto":
        return torch.device("mps" if torch.backends.mps.is_available() else "cpu")
    return torch.device(name)


@torch.no_grad()
def extract_features(model: ClassifierA, images: np.ndarray, device: torch.device, batch: int = 128) -> np.ndarray:
    model.eval()
    out = []
    for a in range(0, len(images), batch):
        out.append(model.features(to_input(images[a : a + batch]).to(device)).float().cpu().numpy())
    return np.concatenate(out) if out else np.zeros((0, model.head.in_features - 8))


def _kind_onehot(kind: np.ndarray) -> np.ndarray:
    return np.eye(4)[np.asarray(kind, dtype=int)]


def probe(f_train: np.ndarray, k_train: np.ndarray, y_train: np.ndarray, seed: int = 0) -> Any:
    """A logistic head on frozen features and the series kind: the floor (plan 9.2 step 1)."""
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    x = np.hstack([f_train, _kind_onehot(k_train)])
    return make_pipeline(StandardScaler(), LogisticRegression(C=0.5, class_weight="balanced", max_iter=3000, random_state=seed)).fit(x, y_train)


def probe_logits(clf: Any, f: np.ndarray, k: np.ndarray) -> np.ndarray:
    return clf.decision_function(np.hstack([f, _kind_onehot(k)]))


def fine_tune(
    model: ClassifierA,
    last_stage: list[nn.Parameter],
    train: DA.Crops,
    val: DA.Crops,
    *,
    device: torch.device,
    run_dir: Path,
    epochs: int = 8,
    lr_head: float = 1e-3,
    lr_stage: float = 1e-4,
    batch: int = 64,
    patience: int = 3,
    seed: int = 0,
    say: Callable[[str], None] = lambda _: None,
) -> dict[str, Any]:
    """Unfreeze the last stage (at a tenth of the head's rate or less), train with augmentation, keep the best epoch."""
    if lr_stage > lr_head / 10 + 1e-12:
        raise ValueError("the last stage must learn at a tenth of the head's rate or less")
    torch.manual_seed(seed)
    gen = torch.Generator().manual_seed(seed)
    for p in model.encoder.parameters():
        p.requires_grad = False
    for p in last_stage:
        p.requires_grad = True
    opt = torch.optim.AdamW([{"params": list(model.head.parameters()) + list(model.kind.parameters()), "lr": lr_head},
                             {"params": last_stage, "lr": lr_stage}], weight_decay=0.01)  # fmt: skip
    pos = max(int((train.y == 1).sum()), 1)
    neg = max(int((train.y == 0).sum()), 1)
    loss_fn = nn.BCEWithLogitsLoss(pos_weight=torch.tensor(neg / pos, device=device))
    x_tr, y_tr, k_tr = torch.as_tensor(train.images), torch.as_tensor(train.y, dtype=torch.float32), torch.as_tensor(train.kind)
    best, bad, log = float("inf"), 0, run_dir / "metrics.jsonl"
    for ep in range(epochs):
        t0 = time.perf_counter()
        model.train()
        order = torch.randperm(len(x_tr), generator=gen)
        total = 0.0
        for a in range(0, len(order), batch):
            idx = order[a : a + batch]
            xb = to_input(augment(x_tr[idx], gen)).to(device)
            loss = loss_fn(model.logits(xb, k_tr[idx].to(device)), y_tr[idx].to(device))
            opt.zero_grad()
            loss.backward()
            opt.step()
            total += loss.item() * len(idx)
        vl = val_logits(model, val, device)
        vloss = float(nn.functional.binary_cross_entropy_with_logits(torch.as_tensor(vl), torch.as_tensor(val.y, dtype=torch.float64)))
        row = {"epoch": ep, "train_loss": total / len(order), "val_loss": vloss, "seconds": round(time.perf_counter() - t0, 1)}
        with open(log, "a") as f:
            f.write(json.dumps(row) + "\n")
        say(f"  epoch {ep}: train {row['train_loss']:.4f} val {vloss:.4f} ({row['seconds']} s)")
        if vloss < best:
            best, bad = vloss, 0
            torch.save(model.state_dict(), run_dir / "best.pt")
        else:
            bad += 1
            if bad >= patience:
                break
    model.load_state_dict(torch.load(run_dir / "best.pt", map_location=device, weights_only=True))
    t = fit_temperature(val_logits(model, val, device), val.y)
    model.temperature.fill_(t)
    torch.save(model.state_dict(), run_dir / "best.pt")
    return {"best_val_loss": best, "temperature": t}


@torch.no_grad()
def val_logits(model: ClassifierA, crops: DA.Crops, device: torch.device, batch: int = 128) -> np.ndarray:
    model.eval()
    out = []
    for a in range(0, len(crops), batch):
        out.append(model.logits(to_input(crops.images[a : a + batch]).to(device), torch.as_tensor(crops.kind[a : a + batch]).to(device)).float().cpu().numpy())
    return np.concatenate(out) if out else np.zeros(0)


def gold_set(data_dir: Path) -> DA.Crops | None:
    """Gold-labelled crops of the dev table: y 1 for real, 0 for defect; `empty` is not scored by the gate."""
    p = silver.silver_path(data_dir, "labels", "gold")
    if not p.is_file():
        return None
    labels = [r for r in silver.read_table(p).to_pylist() if r["target_type"] == "cutout" and r["label"] in ("real", "defect")]
    if not labels:
        return None
    by_id = {r["target_id"]: r for r in labels}
    crops = DA.load_crops(data_dir, "dev", only=set(by_id))
    crops.y = np.array([1 if by_id[i]["label"] == "real" else 0 for i in crops.ids], dtype=int)
    return crops


def _sigmoid(z: np.ndarray, t: float = 1.0) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.asarray(z) / t))


def _shape(data_dir: Path, crops: DA.Crops) -> np.ndarray:
    out = np.zeros((len(crops), len(BL.FEATURES)))
    for tile in sorted({r["tile"] for r in crops.rows}):
        m = np.array([r["tile"] == tile for r in crops.rows])
        out[m] = BL.shape_features(data_dir, [r for r in crops.rows if r["tile"] == tile], tile)
    return out


def run(
    data_dir: str | os.PathLike[str],
    *,
    run_name: str = "classifier-a-v0",
    encoder: str = "convnext_tiny",
    epochs: int = 8,
    seed: int = 0,
    device: str = "auto",
    max_train: int | None = None,
    say: Callable[[str], None] = print,
) -> dict[str, Any]:
    data_dir = Path(data_dir)
    run_dir = data_dir / "runs" / run_name
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "metrics.jsonl").write_text("")
    dev = pick_device(device)
    gold_pl = DA.gold_plates(data_dir)
    allc = DA.load_crops(data_dir, "train")
    leak = sorted(set(allc.plate.tolist()) & gold_pl)
    if leak:
        raise ValueError(f"{len(leak)} training plates also hold gold crops (for example {leak[:3]}); principle 6 forbids it")
    use = allc.subset(allc.y >= 0)
    if max_train is not None and len(use) > max_train:
        use = use.subset(np.random.default_rng(seed).permutation(len(use)) < max_train)
    split = np.array([DA.plate_split(p) for p in use.plate])
    tr, va = use.subset(split == "train"), use.subset(split == "val")
    say(f"training crops {len(tr)} (real {int((tr.y == 1).sum())}, defect {int((tr.y == 0).sum())}) on {len(set(tr.plate))} plates; "
        f"validation {len(va)} on {len(set(va.plate))} plates; device {dev}")  # fmt: skip

    say("baseline: shape columns")
    s_tr, s_va = _shape(data_dir, tr), _shape(data_dir, va)
    base = BL.fit_baseline(s_tr, tr.y, seed)

    say(f"encoder {encoder}: frozen features")
    torch.manual_seed(seed)
    enc, d, last = make_encoder(encoder)
    model = ClassifierA(enc, d).to(dev)
    frozen = copy.deepcopy(model).eval()  # the pretrained encoder as it was, for the probe on any later data
    f_tr, f_va = extract_features(frozen, tr.images, dev), extract_features(frozen, va.images, dev)
    clf = probe(f_tr, tr.kind, tr.y, seed)
    t_probe = fit_temperature(probe_logits(clf, f_va, va.kind), va.y)

    say("fine-tune: last stage and head")
    ft = fine_tune(model, last(model.encoder), tr, va, device=dev, run_dir=run_dir, epochs=epochs, seed=seed, say=say)

    sc_va = {
        "shape_baseline": base.predict_proba(s_va)[:, 1],
        "probe": _sigmoid(probe_logits(clf, f_va, va.kind), t_probe),
        "fine_tuned": _sigmoid(val_logits(model, va, dev), ft["temperature"]),
    }
    decade_va = (va.year // 10 * 10).astype(int)
    report: dict[str, Any] = {
        "run": run_name, "code_version": __version__, "encoder": encoder, "pipeline": DA.PIPELINE, "device": str(dev), "seed": seed,
        "train": {"crops": len(tr), "plates": len(set(tr.plate)), "real": int((tr.y == 1).sum()), "defect": int((tr.y == 0).sum())},
        "val": {"crops": len(va), "plates": len(set(va.plate))}, "fine_tune": ft, "probe_temperature": t_probe,
        "weak_validation": EV.score_all(va.y, sc_va, va.plate, va.series, decade_va, n_boot=500),
        "weak_validation_note": "Scored on the weak labels of validation plates. This is NOT the gate: the gate is scored on gold.",
    }  # fmt: skip
    gold = gold_set(data_dir)
    if gold is not None and len(set(gold.y.tolist())) == 2:
        say(f"gold: {len(gold)} crops (real {int((gold.y == 1).sum())}, defect {int((gold.y == 0).sum())})")
        f_g = extract_features(frozen, gold.images, dev)
        sc_g = {
            "shape_baseline": base.predict_proba(_shape(data_dir, gold))[:, 1],
            "probe": _sigmoid(probe_logits(clf, f_g, gold.kind), t_probe),
            "fine_tuned": _sigmoid(val_logits(model, gold, dev), ft["temperature"]),
        }
        report["gold"] = EV.score_all(gold.y, sc_g, gold.plate, gold.series, (gold.year // 10 * 10).astype(int), n_boot=1000)
        report["gate"] = {
            "fine_tuned_minus_baseline": EV.paired_recall_difference(gold.y, sc_g["fine_tuned"], sc_g["shape_baseline"], gold.plate),
            "probe_minus_baseline": EV.paired_recall_difference(gold.y, sc_g["probe"], sc_g["shape_baseline"], gold.plate),
        }
        report["held_out_series"] = held_out_series(tr, f_tr, gold, f_g, seed)
    else:
        report["gold"] = None
        report["gate"] = "not judged: no gold labels with both classes yet (Sprint 11)"
    (run_dir / "report.json").write_text(json.dumps(report, indent=1, default=float) + "\n")
    return report


def held_out_series(tr: DA.Crops, f_tr: np.ndarray, gold: DA.Crops, f_g: np.ndarray, seed: int) -> dict[str, Any]:
    """Train the probe without the series with the most gold crops, and score on that series only (plan 9.2)."""
    series, counts = np.unique(gold.series, return_counts=True)
    for s in series[np.argsort(-counts)]:
        m = gold.series == s
        if 0 < gold.y[m].sum() < m.sum() and (tr.series != s).sum() > 50:
            keep = tr.series != s
            clf = probe(f_tr[keep], tr.kind[keep], tr.y[keep], seed)
            p = _sigmoid(probe_logits(clf, f_g[m], gold.kind[m]))
            return {"series": str(s), "gold_crops": int(m.sum()), **EV.summary(gold.y[m], p, gold.plate[m], n_boot=500)}
    return {"series": None, "note": "no series has both classes in gold"}


def format_report(r: dict[str, Any]) -> str:
    def row(name: str, x: dict[str, Any]) -> str:
        return (f"  {name:<15} PR-AUC(defect) {x['pr_auc_defect']:.3f} {x['pr_auc_ci']}  recall@1%FPR {x['recall_at_1pct_fpr']:.3f} {x['recall_ci']}"
                f"  ECE {x['calibration_error']:.3f}  (n {x['n']}: real {x['real']}, defect {x['defect']})")  # fmt: skip

    t, v = r["train"], r["val"]
    lines = [(f"Classifier A {r['run']} ({r['encoder']} on {r['device']}): trained on {t['crops']} crops from {t['plates']} plates "
             f"(real {t['real']}, defect {t['defect']}); validation {v['crops']} crops on {v['plates']} plates.")]  # fmt: skip
    lines += ["", r["weak_validation_note"]] + [row(k, x) for k, x in r["weak_validation"]["overall"].items()]
    if r.get("gold"):
        lines += ["", "On gold (the gate):"] + [row(k, x) for k, x in r["gold"]["overall"].items()]
        for k, d in r["gate"].items():
            lines.append(f"  {k}: recall@1%FPR {d['difference']:+.3f} ({d['low']:+.3f} to {d['high']:+.3f}) {d['verdict']}")
        h = r["held_out_series"]
        lines.append(f"  held-out series {h.get('series')}: " + (f"recall@1%FPR {h['recall_at_1pct_fpr']:.3f} {h['recall_ci']} on {h['gold_crops']} gold crops" if h.get("series") else h.get("note", "")))
    else:
        lines += ["", f"Gate: {r['gate']}"]
    return "\n".join(lines)
