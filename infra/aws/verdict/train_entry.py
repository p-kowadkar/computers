"""SageMaker entry for the verdict student's LoRA/QLoRA run (S15). Runs inside the PyTorch training image.

Input: `train` channel with train.jsonl and valid.jsonl of {"messages": [...]}. Output: the adapter in
`/opt/ml/model`, checkpoints in `/opt/ml/checkpoints`. No endpoint is created.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import torch
from torch.utils.data import Dataset

MODEL_ID = os.environ.get("SM_HP_MODEL_ID", "unsloth/gemma-4-E4B-it")
MAX_LEN = int(os.environ.get("SM_HP_MAX_SEQ_LENGTH", "4096"))
EPOCHS = float(os.environ.get("SM_HP_EPOCHS", "2"))
LR = float(os.environ.get("SM_HP_LEARNING_RATE", "0.0002"))
QLORA = os.environ.get("SM_HP_USE_QLORA", "1") == "1"
DATA = Path(os.environ.get("SM_CHANNEL_TRAIN", "/opt/ml/input/data/train"))
OUT = Path(os.environ.get("SM_MODEL_DIR", "/opt/ml/model"))
CKPT = Path(os.environ.get("SM_CHECKPOINT_DIR", "/opt/ml/checkpoints"))


class Messages(Dataset):
    def __init__(self, path: Path, tokenizer):
        self.rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
        self.tokenizer = tokenizer

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        text = self.tokenizer.apply_chat_template(self.rows[i]["messages"], tokenize=False)
        enc = self.tokenizer(text, truncation=True, max_length=MAX_LEN, add_special_tokens=False)
        return {"input_ids": enc["input_ids"], "attention_mask": enc["attention_mask"], "labels": enc["input_ids"]}


def main() -> None:
    from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
    from transformers import AutoModelForCausalLM, AutoTokenizer, Trainer, TrainingArguments

    tokenizer = AutoTokenizer.from_pretrained(MODEL_ID)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    kwargs = {"torch_dtype": torch.bfloat16, "device_map": "auto"}
    if QLORA:
        from transformers import BitsAndBytesConfig

        kwargs["quantization_config"] = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_compute_dtype=torch.bfloat16)
    model = AutoModelForCausalLM.from_pretrained(MODEL_ID, **kwargs)
    if QLORA:
        model = prepare_model_for_kbit_training(model)
    model = get_peft_model(model, LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05, task_type="CAUSAL_LM",
                                            target_modules="all-linear"))
    train, valid = Messages(DATA / "train.jsonl", tokenizer), Messages(DATA / "valid.jsonl", tokenizer)
    args = TrainingArguments(
        output_dir=str(CKPT), num_train_epochs=EPOCHS, per_device_train_batch_size=1, gradient_accumulation_steps=8,
        learning_rate=LR, logging_steps=10, save_steps=100, eval_steps=100, eval_strategy="steps" if len(valid) else "no",
        bf16=True, report_to=[], save_total_limit=2, remove_unused_columns=False,
    )
    trainer = Trainer(model=model, args=args, train_dataset=train, eval_dataset=valid if len(valid) else None)
    trainer.train()
    OUT.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(OUT)
    tokenizer.save_pretrained(OUT)
    metrics = {"train_examples": len(train), "validation_examples": len(valid), "epochs": EPOCHS,
               "learning_rate": LR, "max_seq_length": MAX_LEN, "qlora": QLORA, "model_id": MODEL_ID,
               "log_history": trainer.state.log_history}
    (OUT / "metrics.json").write_text(json.dumps(metrics, indent=1) + "\n")
    print(json.dumps({k: v for k, v in metrics.items() if k != "log_history"}, indent=1))


if __name__ == "__main__":
    main()
