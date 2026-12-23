# 0022. Verdict fine-tune: harness and AWS request prepared, no real run
Date: 2026-12-23. Spec: `.kiro/specs/s15-verdict-finetune/`. Status: **prepared, not run.** The AWS session token was expired, the full teacher dataset does not exist, and the smoke adapter failed its evaluation (`0021`).
## Built
- `student_train.py`: the MLX data writer and LoRA dry run, with the plan's rank 16, scale 32, dropout 0.05 and learning rate 2e-4. `adapter_config.json` is MLX-compatible and `run_report.json` records the run.
- `student.py` / `evaluate.py` / `router.py`: zero-shot and adapter evaluation, validation-calibrated confidence routing and the blended accuracy/cost table. An adapter is scored on non-training packets only.
- `infra/aws/verdict/`: a standalone Hugging Face/PEFT LoRA entry (4-bit QLoRA, checkpoints, adapter to `/opt/ml/model`, no endpoint), a launcher that prints the request and stops without `--go`, a budget check, a code bundle, and a teardown README.
- The launcher test checks managed spot, the 2-hour stop, the checkpoint prefix, the code bundle, and that no endpoint appears in the request.
## Not run
- No SageMaker job. The owner's AWS session token expired before this sprint, and the full dataset, student choice and budget setup are prerequisites.
- No real adapter evaluation. The smoke adapter is schema-invalid on every held-out packet (`0021`), so it is not a candidate for the crew.
- No model release. `docs/model-cards/verdict-student-v0.md` records the candidate and the failed smoke adapter.
## What the next run needs
Gold labels, the live teacher pass and its measured error rate, a student chosen from the bake-off, refreshed AWS credentials, the budget alarm, and then `infra/aws/verdict/launch.py ... --go`. The router is already calibrated on T CrB and reports Tabby separately when Tabby packets exist.
