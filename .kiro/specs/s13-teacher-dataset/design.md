# Design: S13 the teacher dataset
## Modules
- `ml/verdict_distill/dataset.py`: `Example` (packet as a plain dict), `save_examples`, `load_examples`, `assign_split`, `check_reply`, `FilterResult`, `summarise`. The only packet knowledge is `packet["evidence"][*]["id"]` and `packet["star"]["tile"]`, so it never imports crew.
- `ml/verdict_distill/format.py`: `render_prompt` (the same task text and inputs Cannon sees) and `render_training_example` (system, user, assistant: one line of verdict JSON without the rationale, then the rationale). `token_lengths` uses a supplied tokenizer or a character count.
- `ml/verdict_distill/card.py`: the dataset card from the examples, teacher report and verification report.
- `crew/teacher_data.py`: builds examples with `l3bench.build_cases`, `fleming.select` and the gold labels table, and writes `data/gold/teacher/v1/examples.jsonl`.
- `crew/teacher.py`: the only LLM caller. It validates each example packet with `ContextPacket`, removes block 2 with `drop_block`, and calls `run_debate(..., arm="judge", summary=False)` on the chosen base. `run_debate` supplies the same policy rules and repair call as patrol. Replies are written with their call and cost records.
Layering: `ml` stays below `crew`; `crew` imports `ml` only for the plain example/filter functions. Tests check both directions.
## Truth and filters
`real` accepts `real_event`; `artifact` accepts `artifact` with the expected cause; `not_real` accepts anything but `real_event`; `unknown` accepts any valid reply. Class/cause consistency is checked locally, with a test that compares the local real-cause set to `crew.schemas.REAL_CAUSES` so the two cannot drift. Evidence ids must be non-empty and in the packet. Rationale must be at most 80 words. The teacher's confidence is not used as a truth filter.
## Gold artifacts
`review labels` writes `labels/gold.parquet`. The cutout plan maps a cutout to `candidate:<id>`. `fleming.select(n=all)` builds that candidate's packet. Only `dust`, `scratch`, `annotation`, `blend` and `emulsion_flaw` (to `emulsion_colour`) map to a named cause. `edge` and `other` are counted and skipped rather than given a false cause. Multiple labels for one candidate keep the most recent standing label; a disagreement is skipped and counted.
## Verification
`teacher-sample` takes the first 200 accepted examples after a fixed seed shuffle. The JSONL row keeps `human_verdict` and `human_cause` empty. `teacher-score` requires those fields on every row and reports accuracy, per-class agreement and the error rate. It also writes a `verified` block into the dataset card.
## Cost
The estimate is the measured Sprint 8 cost per judge call, printed before any call. `--yes` is required, `--offline` replays the cache, and the gateway's hard cap applies. A model stronger than Haiku is a decision for the owner (`0016`); the CLI's default is Haiku because it is the current crew model and a 3,000-packet pass is under the owner's $5 line.
