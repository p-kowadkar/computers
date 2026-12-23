# Tasks: S10 crew evaluation

- [x] 1. Arms in the debate
  - `arm` and `summary` options on `run_debate`, and `drop_block`. Tests with a scripted model: the calls of each arm, what Cannon sees, a removed block's ids absent and the others unchanged.
  - _R2_

- [x] 2. The case set
  - `l3bench.build_cases` on the dev split: injected (10 per family), constant false triggers, known variables without the VSX hint. Tests on a synthetic tile: labels, no test tile, no "injected" anywhere in a packet, the same set twice.
  - _R1_

- [x] 3. Scoring and the report
  - Recall, specificity, balanced accuracy, cause accuracy, failures, the paired bootstrap, the text report. Tests with known verdicts.
  - _R3_

- [x] 4. The command
  - `computers crew bench build|run|report`. Cost estimate printed before the run; the cap. Test from the cache at zero cost.
  - _R2.5, R5_

- [x] 5. Build the real case set and the estimate (offline)
  - Run `crew bench build` on the dev data; record the counts and the estimated cost.

- [x] 6. The live run (needs the key)
  - Three arms and four block ablations. Commit the responses if under 5 MB.

- [x] 7. Decision, docs and the default arm
  - `0013`, `plan.md` (8.3, 10.5, changelog, S10 row), and the default arm of `crew run` if the debate is cut.
  - _R4_

- [x] 8. Exit test and report
  - The full suite, pre-commit, the container. Report and go on to Sprint 11.

## Follow-up: Cannon's judge prompt and block 2 (record 0017)

- [x] 9. Two prompt variants for the judge alone, on both bases
  - `agents.ROLES["cannon_v1"|"cannon_v2"]`, `judge_spec`, literal NOOA classes, `--judge-variants`. Tests: the texts, the docstrings, the prompt that reaches the model.
- [x] 10. A confirmation set and the rule, fixed before the run
  - `bench-build --cases --exclude` (50 new planted signals), `l3bench.decide`, `bench-decide`. Tests: each branch of the rule, including a failed confirmation and an arm below the specificity floor.
- [x] 11. The live run (owner's terminal, about $0.56)
  - Selection and confirmation reports in `data/reports/l3bench-judge-*.txt`; spent $0.71.
- [x] 12. Record the result in `0017` and `plan.md`; change the default arm of `crew run` only if `decide` says so
  - `decide` chose `judge-v1-no-block-2`; that is the patrol default (`--judge-variant base --full-packet` restores the old setup).
