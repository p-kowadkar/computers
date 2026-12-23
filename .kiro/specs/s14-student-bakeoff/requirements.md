# Requirements: S14 student bake-off and local dry run
**Intent.** Choose a small local student for Cannon, measure zero-shot accuracy on held-out packets, and prove one clean local training loop. Plan 9.4 and S14 in section 13.
**Status:** the harness is built and the cached Gemma 4 E4B candidate has run zero-shot on 200 L3 case rows. The LoRA dry run uses the 47 accepted smoke examples, not the plan's 500; it tests the loop and is not a model selection.
## Scope
In:
- `ml/verdict_distill/student.py`: candidate configs, MLX loading, JSON extraction, zero-shot metrics, teacher agreement.
- `ml/verdict_distill/format.py`: Cannon's prompt plus a JSON-only instruction for the student, with the thought channel disabled where supported.
- `ml/verdict_distill/student_train.py`: MLX LoRA data, config and dry run.
- `computers ml bakeoff [--limit] [--adapter]`, `student-dry-run`.
- The `student` dependency group (`mlx-lm==0.32.2`), optional and imported only by the commands that need it.
Out:
- A final student choice. It needs the full teacher dataset, the other candidates and the owner's gate.
- AWS training (S15) and activation studies (S16).
## Acceptance criteria (EARS)
**R1. Zero-shot evaluation**
1. Evaluation SHALL report schema-valid rate, verdict accuracy, cause accuracy, citation validity, latency, tokens, per-truth and per-tile results.
2. THE evaluator SHALL compare the student's verdicts with the cached teacher on the same packets.
3. The report SHALL state the case count and that duplicate packets across the two L3 sets are case rows.
**R2. Local dry run**
1. The data writer SHALL use the student's chat template and the tile split.
2. The dry run SHALL write the adapter, config and run report, and SHALL state the example count.
**R3. Rules**
1. TESTS SHALL use fake generators and SHALL NOT download a model.
2. The student group SHALL be optional; the fast suite SHALL pass without it.
