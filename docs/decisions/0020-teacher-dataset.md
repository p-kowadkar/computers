# 0020. Teacher dataset: offline pipeline built, live pass and gold still pending
Date: 2026-12-23. Spec: `.kiro/specs/s13-teacher-dataset/`. Status: **offline build complete and smoke-tested; not a release dataset.** The live teacher pass needs the owner's key and a teacher choice (`0016`), and the artifact class needs the owner's gold labels (S11).
## What is built
- `ml/verdict_distill/`: plain examples (packets as dicts), truth filters, tile splits, the student chat format and a dataset card. It imports neither the crew nor an LLM client; tests enforce this and compare the copied prompt to `agents.judge_spec("v1")`.
- `crew/teacher_data.py`: examples from L3 cases, gold defects and unknown-truth patrol packets. Only named defect types map to a cause; `edge` and `other` are counted and skipped.
- `crew/teacher.py`: Cannon prompt v1 on the packet without block 2 (and without block 5 for lightcurve-only examples), through the existing gateway, cache and budget. Every call is logged, every rejected reply has a reason.
- `computers ml teacher-data`, `crew teacher-run`, `teacher-sample`, `teacher-score`. The hand-check sheet is deterministic, and `teacher-score` refuses to report a measured error rate until a person fills every row.
- The student format is system, user, then one line of verdict JSON (without the rationale) followed by the rationale. Token lengths use a supplied tokenizer or a labelled character estimate.
## Smoke result (offline, no paid calls)
`ml teacher-data --per-family 2` built 60 examples: 23 real (10 planted, 13 known variables) and 37 not real (constant-star false triggers). There are no gold labels, so there are no artifact examples.
`crew teacher-run --offline` replayed the cached Sprint 10 prompt-v1 responses for those packets:

| Outcome | Count |
|---|---|
| accepted | 47 |
| real called artifact | 9 |
| real called inconclusive | 3 |
| not real called real | 1 |

The accepted set is 11 real and 36 not real; 43 train (M44) and 4 validation (T CrB). Cost $0.00, 60 cache hits. The 47-row hand-check sheet is written, and `teacher-score` correctly says the error rate is not measured. The dataset card records all of this.

## What is not done, and why
- **The live teacher pass.** The key is not visible to the agent's shell. The default Haiku pass is estimated at $0.001 per example before the cache ($3.00 for 3,000), under the owner's $5 line; a stronger teacher is the owner's choice (`0016`).
- **A balanced release dataset.** The smoke set has no artifact examples, and 3,000 to 5,000 packets with class balance need the gold labels. Unknown-truth patrol examples can supply `inconclusive`, but they are not truth.
- **Measured teacher error.** It needs 200 human checks. The tooling refuses to invent it.
- **Student training.** S14 and S15 consume `accepted.jsonl`; the accepted file exists for the smoke set only.

## Commands when the blockers clear
```
uv run --group crew computers review serve          # the owner's gold labels (S11)
uv run --group crew computers ml teacher-data --per-family 500 --patrol 600
export OPENROUTER_API_KEY='sk-or-...'
uv run --group crew computers crew teacher-run --yes --cap 4
uv run --group crew computers crew teacher-sample
# fill human_verdict, human_cause and human_note in data/gold/teacher/v1/verify.jsonl
uv run --group crew computers crew teacher-score
```
