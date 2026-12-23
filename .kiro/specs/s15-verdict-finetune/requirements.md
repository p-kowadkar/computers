# Requirements: S15 the real fine-tune, evaluation and confidence router
**Intent.** Take the accepted teacher dataset, fine-tune the chosen student with LoRA, evaluate it against the teacher and zero-shot student, and route low-confidence verdicts to the teacher. Plan 9.4 and S15 in section 13.
**Status:** the local data writer, LoRA dry-run harness, evaluation and router are built. The real AWS job needs the owner's refreshed AWS credentials, a student choice and the full teacher dataset. No AWS job is launched by this spec.
## Scope
In:
- `ml/verdict_distill/student_train.py`: MLX LoRA data and a local dry run, with the plan's rank 16, scale 32, dropout 0.05 and learning rate 2e-4.
- `ml/verdict_distill/student.py`: zero-shot and adapter evaluation: schema validity, verdict and cause accuracy, citations, latency, tokens, per-tile and per-truth results.
- `ml/verdict_distill/router.py` and `evaluate.py`: validation-calibrated confidence routing and the blended accuracy/cost table.
- `infra/aws/verdict/`: the SageMaker entry script, launch request, IAM and budget notes, and a code-bundle builder. `--go` is required to submit.
- `computers ml bakeoff [--adapter]`, `student-dry-run`, `direction-flip`, `text-embed`.
Out:
- Launching AWS without the owner's credentials and go.
- Calling a student "trained" on the smoke set. The accepted smoke set has 47 examples, not the plan's 500-example dry run or 3,000 to 5,000 release set.
- An always-on endpoint.
## Acceptance criteria (EARS)
**R1. Data and dry run**
1. THE training data SHALL use the student's chat template and the tile split, and SHALL include only accepted teacher replies.
2. THE dry run SHALL write its config, data counts, adapter and a run report.
3. THE report SHALL state when the example count is below the plan's 500.
**R2. Evaluation and router**
1. Evaluation SHALL report schema-valid rate, verdict and cause accuracy, citation validity, latency, tokens, and per-tile results.
2. THE router threshold SHALL be chosen on validation (T CrB) only, and the blended accuracy, cost and escalation share SHALL be reported on validation and test separately.
3. An adapter SHALL be evaluated only on non-training packets.
**R3. AWS**
1. The launcher SHALL print the request and stop without `--go`.
2. The request SHALL use managed spot, an S3 checkpoint prefix, a maximum runtime and a budget-alarm prerequisite.
3. The entry script SHALL save the adapter to `/opt/ml/model` and SHALL NOT create an endpoint.
**R4. Rules**
1. `ml/` SHALL NOT import an LLM client; local generation is in the `student` group.
2. TESTS SHALL NOT download a model or call the network.
