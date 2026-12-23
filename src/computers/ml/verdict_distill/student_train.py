"""The local LoRA dry run (plan 9.4, S14): a small adapter on the student's own chat template.

This is a smoke test of the training loop, not the S15 run. It uses the accepted examples it is given, writes the
MLX data and config, trains, and saves the adapter. The caller states how many examples were used; the plan's
500-example dry run needs the full teacher dataset.
"""
from __future__ import annotations

import json
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from computers.ml.verdict_distill.dataset import Example
from computers.ml.verdict_distill.format import chat_messages, disable_thinking

__all__ = ["lora_config", "run_lora_dry_run", "write_lora_data"]


def lora_config() -> dict[str, Any]:
    """The plan's starting point, adapted to MLX's names: rank 16, scale (alpha) 32, dropout 0.05."""
    return {"rank": 16, "scale": 32.0, "dropout": 0.05, "num_layers": 8, "learning_rate": 2e-4}


def write_lora_data(examples: Sequence[Example], replies: dict[str, dict[str, Any]], out_dir: str | Path) -> dict[str, int]:
    """Write MLX `train.jsonl`, `valid.jsonl` and `test.jsonl` from examples with an accepted teacher reply."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    counts = {"train": 0, "validation": 0, "test": 0}
    files = {"train": (out / "train.jsonl").open("w"), "validation": (out / "valid.jsonl").open("w"),
             "test": (out / "test.jsonl").open("w")}
    try:
        for e in examples:
            reply = replies.get(e.example_id)
            if reply is None:
                continue
            split = e.split if e.split in files else "train"
            files[split].write(json.dumps({"messages": chat_messages(e, reply)}) + "\n")
            counts[split] += 1
    finally:
        for f in files.values():
            f.close()
    return counts


def run_lora_dry_run(model_repo: str, data_dir: str | Path, out_dir: str | Path, *, iters: int = 50,
                     batch_size: int = 1, max_seq_length: int = 8192, seed: int = 0,
                     say: Any = print) -> dict[str, Any]:  # fmt: skip
    """Load an MLX student, attach LoRA, train on the written data, save the adapter and a run report."""
    import mlx.optimizers as optim
    from mlx_lm import load
    from mlx_lm.tuner.datasets import CacheDataset, ChatDataset
    from mlx_lm.tuner.trainer import TrainingArgs, train
    from mlx_lm.tuner.utils import linear_to_lora_layers

    data_dir, out_dir = Path(data_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cfg = lora_config()
    t0 = time.perf_counter()
    model, tokenizer = load(model_repo)
    disable_thinking(tokenizer)
    train_rows = [json.loads(line) for line in (data_dir / "train.jsonl").read_text().splitlines() if line.strip()]
    valid_path = data_dir / "valid.jsonl"
    valid_rows = [json.loads(line) for line in valid_path.read_text().splitlines() if line.strip()] if valid_path.is_file() else []
    if not train_rows:
        raise ValueError(f"{data_dir} has no training rows")
    model.freeze()
    linear_to_lora_layers(model, cfg["num_layers"], {"rank": cfg["rank"], "scale": cfg["scale"], "dropout": cfg["dropout"]})
    train_ds = CacheDataset(ChatDataset(train_rows, tokenizer, mask_prompt=True))
    val_ds = CacheDataset(ChatDataset(valid_rows, tokenizer, mask_prompt=True)) if valid_rows else None
    args = TrainingArgs(batch_size=batch_size, iters=iters, val_batches=max(1, len(valid_rows)) if valid_rows else 0,
                        steps_per_report=max(1, iters // 10), steps_per_eval=max(10, iters // 2),
                        steps_per_save=max(10, iters // 2), max_seq_length=max_seq_length,
                        adapter_file=str(out_dir / "adapters.safetensors"), grad_checkpoint=True)  # fmt: skip
    opt = optim.AdamW(learning_rate=cfg["learning_rate"])
    say(f"LoRA dry run: {len(train_rows)} train, {len(valid_rows)} validation, {iters} iterations, max length {max_seq_length}")
    train(model, opt, train_ds, val_ds, args=args)
    # `train` saves only the LoRA weights to `args.adapter_file`; saving the whole model would be gigabytes.
    report = {"model": model_repo, "config": cfg, "train_examples": len(train_rows), "validation_examples": len(valid_rows),
              "iters": iters, "batch_size": batch_size, "max_seq_length": max_seq_length, "seed": seed,
              "seconds": round(time.perf_counter() - t0, 1), "adapter": str(out_dir),
              "note": "A training-loop smoke test, not the S15 run and not a gated model."}  # fmt: skip
    adapter_config = {"fine_tune_type": "lora", "num_layers": cfg["num_layers"],
                      "lora_parameters": {"rank": cfg["rank"], "scale": cfg["scale"], "dropout": cfg["dropout"]}}
    (out_dir / "adapter_config.json").write_text(json.dumps(adapter_config, indent=1) + "\n")
    (out_dir / "run_report.json").write_text(json.dumps(report, indent=1) + "\n")
    return report
