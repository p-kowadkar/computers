"""S14's MLX data writer: the student's own chat template and the tile split. No model runtime."""
import json

from computers.ml.verdict_distill.dataset import Example
from computers.ml.verdict_distill.student_train import lora_config, write_lora_data


def test_the_writer_splits_by_tile_and_puts_the_verdict_json_then_rationale(tmp_path):
    examples = [
        Example("T-1", {"event": {}, "evidence": []}, "real", "real_dip", "injected", "m44", 1, split="train"),
        Example("T-2", {"event": {}, "evidence": []}, "real", "real_dip", "injected", "tcrb", 2, split="validation"),
        Example("T-3", {"event": {}, "evidence": []}, "real", "real_dip", "injected", "tabby", 3, split="test"),
        Example("T-4", {"event": {}, "evidence": []}, "real", "real_dip", "injected", "m44", 4, split="train"),
    ]
    replies = {f"T-{i}": {"verdict": "real_event", "cause": "real_dip", "confidence": 0.7, "evidence_ids": ["E-001"],
                          "rationale": "Several plates."} for i in range(1, 5)}
    counts = write_lora_data(examples, replies, tmp_path)
    assert counts == {"train": 2, "validation": 1, "test": 1}
    row = json.loads((tmp_path / "train.jsonl").read_text().splitlines()[0])
    assert [m["role"] for m in row["messages"]] == ["system", "user", "assistant"]
    first, rationale = row["messages"][2]["content"].split("\n", 1)
    assert json.loads(first)["cause"] == "real_dip" and rationale == "Several plates."
    assert lora_config() == {"rank": 16, "scale": 32.0, "dropout": 0.05, "num_layers": 8, "learning_rate": 2e-4}
