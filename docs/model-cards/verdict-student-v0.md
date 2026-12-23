# Model card: verdict-student-v0 (not released)
**Status.** A bake-off baseline and a failed smoke adapter. Nothing here is used by the crew, published or gated.
## Candidate
`unsloth/gemma-4-E4B-it-UD-MLX-4bit`, a 4-bit MLX build of the 4B-class Gemma candidate on the plan's shortlist. Licence: Gemma terms; verify before release. The repo is cached on the Mac and was not downloaded by the tests.
## Zero-shot (no training)
200 L3 case rows (150 unique packets) with Cannon's v1 prompt and block 2 removed. Schema-valid 1.000, citation validity 1.000, verdict accuracy 0.740, cause accuracy 0.411 on the 126 real cases with a cause, agreement with the teacher 0.725, mean latency 3.45 s per case on the Mac, $0 per case. By truth: real 0.667, not real 0.865. By tile: M44 0.744, T CrB 0.722. Full report: `data/reports/student-bakeoff.json` (local) and decision `0021`.
## Confidence router (zero-shot scores)
Threshold 0.9 on the 36 T CrB validation rows, 44.4% escalated, blended accuracy 0.833, $0.000444 per case. No Tabby test rows.
## Smoke adapter (failed)
MLX LoRA, rank 16, scale 32, dropout 0.05, 8 blocks, AdamW 2e-4, 20 iterations on 43 accepted examples, 4 validation, max length 8,192. It saved `data/runs/student-v0/adapters.safetensors` (27 MB) and an MLX `adapter_config.json`.
On the 36 non-training packets it emitted repeated `E-000` tokens: schema-valid 0.000, verdict accuracy 0.000, no citations. It is not usable, and the cause is not established. Do not deploy it.
## Intended use and limits
The intended use is a local verdict model with a teacher escalation path, after the full teacher dataset and a real training run. It has no image evidence, no Tabby evaluation, no artifact class in training, and no calibrated probability. The confidence is a routing score only.
