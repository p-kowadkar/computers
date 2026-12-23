# Requirements: S13 the teacher dataset
**Intent.** Build Cannon's distillation dataset: packets at scale, a teacher pass with Cannon's exact prompt, truth and schema filters, a 200-case hand-check sheet, and the student chat format. Plan 9.4 and S13 in section 13.
**Status:** the offline build and the teacher runner are in scope. The live teacher pass needs `OPENROUTER_API_KEY` in the owner's terminal and a teacher choice (record `0016`). Hand-labelled artifact packets arrive only after the owner's gold labels (S11), so a balanced release dataset cannot be claimed yet. No teacher output is fabricated.
## Scope
In:
- `ml/verdict_distill/`: a packet-independent example format, truth filter, split assignment, chat formatting, token-length measurement and dataset card. It imports no crew and no LLM client.
- `crew/teacher_data.py`: builds examples from L3 cases (injected, known variables, constant-star false triggers), gold-labelled artifact packets, and unknown-truth patrol packets. Gold defects map only to a cause the schema names.
- `crew/teacher.py`: runs Cannon prompt v1 on each packet through the existing gateway/cache/budget, records every call, filters the replies, and writes accepted examples. It supports an offline replay.
- CLI: `computers ml teacher-data`, `computers crew teacher-run`, `computers crew teacher-sample`, `computers crew teacher-score`.
- A 200-row verification sheet with the packet, truth and teacher verdict. A human fills `human_verdict`; `teacher-score` computes the teacher error rate against those checks and refuses to call it measured before then.
- A dataset card with counts by truth, cause, source and split, acceptance reasons, token lengths, and limits.
Out:
- Choosing a teacher and spending money. `0016` is the owner's decision; the runner prints its estimate and stops without `--yes`.
- Training a student (S14/S15), and image evidence for injected packets (block 5 stays omitted for them).
## Acceptance criteria (EARS)
**R1. Examples and truth**
1. Every example SHALL carry its packet, truth (`real`, `artifact`, `not_real`, `unknown`), expected cause when known, source, tile and split.
2. An injected example SHALL have `image_evidence=false`; the formatter SHALL omit block 5 for it.
3. A gold artifact SHALL be used only when its defect type maps to a named schema cause; skipped labels SHALL be counted with a reason.
4. THE split SHALL be by tile: M44 trains, T CrB validates, Tabby tests when packets exist, and no test-tile packet SHALL be built before the test split is allowed.
**R2. Teacher run and filter**
1. The teacher SHALL use Cannon's current prompt and the packet without block 2, through the gateway, with a cache and a budget.
2. A reply SHALL be accepted only if it parses, agrees with known truth, cites only packet evidence ids, has a consistent class and cause, and has a rationale of at most 80 words.
3. `not_real` truth SHALL accept `artifact` or `inconclusive`, not `real_event`; `unknown` truth SHALL accept any schema-valid verdict.
4. Every rejected reply SHALL have a reason, and every call SHALL be in the cost report.
**R3. Verification and card**
1. `teacher-sample` SHALL write 200 accepted examples (or all of them) deterministically, with an empty `human_verdict`.
2. `teacher-score` SHALL refuse to report a measured error rate until a person has filled the human verdict, and SHALL report agreement by class.
3. THE dataset card SHALL state the teacher model, prompt version, snapshot, counts, acceptance rate and what is missing.
**R4. Rules**
1. `ml/verdict_distill/` SHALL import neither `computers.crew` nor an LLM client; a test enforces it.
2. TESTS SHALL use scripted model replies and synthetic packets; no test calls a model.
