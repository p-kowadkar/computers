# Design: S14 student bake-off and local dry run
`student.py` loads an MLX model once, renders the inference prompt, extracts the first JSON object, and scores it against known truth. `format.py` copies Cannon's v1 prompt for `ml/` (a test pins it) and adds a JSON-only instruction; `disable_thinking` clears Gemma's thought channel so the reply is the verdict object.
`student_train.py` writes `{"messages": [...]}` JSONL from accepted replies and runs MLX LoRA with rank 16, scale 32, dropout 0.05, 8 blocks and AdamW at 2e-4. The adapter and a report go to `data/runs/student-v0/`.
`evaluate.py` and `router.py` handle the S15 blend. The zero-shot report also records the raw reply (truncated) for audit.
The candidate list is a set of leads, not a verified availability claim. The only model run so far is the locally cached `unsloth/gemma-4-E4B-it-UD-MLX-4bit`; the other repos and licences must be checked at selection time.
