# Data card: verdict-teacher-v1 (smoke build, not a release)
The generated card lives at `data/gold/teacher/v1/data-card.md` after `computers ml teacher-data`. This committed summary records what exists on 2026-12-23.
- **Examples:** 60 from L3 cases (23 real: 10 planted and 13 known variables; 37 not real: constant-star false triggers). No artifact examples, because no gold labels exist.
- **Accepted teacher replies:** 47, replayed from the Sprint 10 prompt-v1 cache at $0. 11 real and 36 not real. Rejections: 9 real called artifact, 3 real called inconclusive, 1 not real called real.
- **Splits:** 43 train (M44), 4 validation (T CrB). No Tabby rows.
- **Truth:** planted signals, VSX-matched variables, constant-star false triggers. Unknown-truth patrol examples are supported but none were in the smoke build.
- **Image evidence:** none. Injected examples omit block 5.
- **Teacher:** `anthropic/claude-haiku-5.5` via `anthropic`, Cannon prompt v1, block 2 removed. The replies are cached, not a new live pass.
- **Verification:** 47 rows written with empty human fields. `teacher-score` refuses to report a measured error rate until a person fills them.
- **Licence and publication:** local only. The packets are derived from DASCH lightcurves; the data contract's derived-data rule applies. No student was trained on this smoke set for release.
