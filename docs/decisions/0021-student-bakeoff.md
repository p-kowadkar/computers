# 0021. Student bake-off: one zero-shot candidate, and a smoke adapter that does not work
Date: 2026-12-23. Spec: `.kiro/specs/s14-student-bakeoff/`. Status: **harness built and one candidate measured; no student chosen.** The LoRA dry run completes and saves an adapter, but the adapter's output is degenerate. It is a negative result, not a model.
## What ran
- `unsloth/gemma-4-E4B-it-UD-MLX-4bit`, the cached 4B-class candidate from the plan's shortlist, through MLX on the Mac. No API key and no per-call cost.
- 200 L3 case rows: 100 from the selection set and 100 from the confirmation set. They are 150 unique packets, because the 50 constant-star and known-variable cases are shared. The report calls them case rows, not 200 independent cases.
- Cannon's v1 prompt, block 2 removed, plus a JSON-only instruction. Gemma's thought channel is disabled so the reply is the verdict object.
## Zero-shot result
| Metric | Value |
|---|---|
| Schema-valid rate | 1.000 |
| Citation validity | 1.000 |
| Verdict accuracy | 0.740 (148/200) |
| Cause accuracy | 0.411 (52/126 real cases with a cause) |
| Agreement with the teacher verdict | 0.725 |
| Agreement with the teacher verdict and cause | 0.670 |
| Mean / p95 latency | 3.45 s / 5.74 s per case |
| Output tokens per case | 133 |
| Cost | $0 local |
Accuracy by truth: real 0.667 (84/126), not real 0.865 (64/74). By tile: M44 0.744, T CrB 0.722. The student called 10 of 74 not-real cases real and 42 of 126 real cases inconclusive.
The zero-shot student is worse than the teacher (teacher balanced accuracy 0.836 on the selection set) but it is cheap, schema-valid and local. It is a baseline, not a replacement.
## The confidence router on the zero-shot scores
Calibrated on the 36 T CrB validation rows: threshold 0.9, 44.4% escalated to the teacher, blended accuracy 0.833 against 0.722 for the student alone on those rows, at $0.000444 per case against $0.001 for the teacher alone. No Tabby row exists, so there is no test-tile result. This is a routing measurement on the zero-shot scores, not on a trained adapter.
## The LoRA dry run
- 43 accepted training examples, 4 validation, 20 iterations, rank 16, scale 32, dropout 0.05, 8 blocks, AdamW at 2e-4, max length 8,192. It finished in 99.4 s and saved a 27 MB adapter plus the MLX adapter config.
- **The adapter does not work.** Evaluated on the 36 non-training T CrB packets, it produced repeated `E-000` tokens instead of JSON: schema-valid 0.000, verdict accuracy 0.000, no citations. The router therefore escalates everything.
- This is consistent with 43 examples and 20 iterations at a learning rate meant for a larger run, but the cause is not established here. The loop is proven; the model is not usable. No further tuning was done on the smoke set, because tuning it would fit noise.
## Limits and next step
- No artifact class, no full teacher dataset, no second candidate, no licence verification of the other shortlist repos, and no Tabby test.
- The other candidates (Qwen3.5-9B, Granite 4.1 8B, Phi-4) remain leads, not verified repos.
- S15 uses the same data writer and router on the full dataset, with a real training run. The smoke adapter is not integrated into the crew.
