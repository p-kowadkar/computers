# Design: S15 the real fine-tune, evaluation and confidence router
## Modules
- `student_train.py`: writes MLX `train/valid/test.jsonl` messages; `run_lora_dry_run` attaches LoRA to the last 8 blocks, trains with AdamW, saves the adapter and report. `lora_config()` is the plan's starting point.
- `student.py`: `make_mlx_generator(repo, adapter_path=None)`, `evaluate`, `agreement_with_teacher`, `parse_teacher_verdicts`. The thought channel is disabled for Gemma so the reply is the verdict JSON.
- `evaluate.py`: builds router rows (student correctness, teacher correctness, confidence, costs) and calibrates on `split == "validation"`, then scores validation and test.
- `router.py`: threshold selection and expected calibration error. Ties go to lower cost, then lower escalation.
- `infra/aws/verdict/train_entry.py`: a standalone Hugging Face/PEFT LoRA entry. It reads `train.jsonl` and `valid.jsonl`, applies the tokenizer's chat template, trains with `SFTTrainer` if available or `Trainer`, saves the adapter to `/opt/ml/model`, and writes metrics.
- `infra/aws/verdict/launch.py`: builds the SageMaker request and optionally uploads the code/data. `--go` submits; it imports boto3 only then.
## The student prompt
The student gets Cannon's system and task plus a short JSON-only instruction, because it has no provider-side schema enforcement. The teacher's prompt is unchanged. A test pins both to the crew spec.
## Evaluation boundaries
The zero-shot bake-off uses all 200 L3 case rows (150 unique packets; the constant and known-variable groups are shared by the two sets). An adapter is scored on non-training packets only, and the report says which split. The router calibrates on T CrB and reports Tabby separately when Tabby packets exist; with none, the test row is zero.
## AWS boundaries
The launcher never runs at import. It prints the request, checks that a budget name is supplied, and needs `--go`, a bucket, a role and a model id. The entry script does not create an endpoint. Checkpoints go to the S3 prefix, and the README's teardown list applies.
