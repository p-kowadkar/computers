# Data card: verdict-teacher-v1 (smoke build, not a release)
The generated card lives at `data/gold/teacher/v1/data-card.md` after `computers ml teacher-data`. This committed summary records what exists on 2026-12-23.
- **Examples:** 49 from L3 v1 cases (12 real: 10 planted and 2 known variables whose type and amplitude explain the event; 37 not real: constant-star false triggers). No artifact examples, because no gold labels exist. 11 matched variables that cannot explain the event were dropped, not relabelled.
- **Accepted teacher replies:** 44, replayed from the Sprint 10 prompt-v1 cache at $0. 8 real and 36 not real. Rejections: 2 real called artifact, 1 not real called real, and 2 kept known-variable packets have no cached reply after block 7 was withheld.
- **Splits:** 44 train (M44), 5 validation (T CrB). No Tabby rows.
- **Truth:** planted signals, VSX-matched variables, constant-star false triggers. Unknown-truth patrol examples are supported but none were in the smoke build.
- **Image evidence:** none. Injected examples omit block 5.
- **Teacher:** `anthropic/claude-haiku-5.5` via `anthropic`, Cannon prompt v1, block 2 removed. The replies are cached, not a new live pass.
- **Verification:** 44 rows written with empty human fields. `teacher-score` refuses to report a measured error rate until a person fills them.
- **Licence and publication:** local only. The packets are derived from DASCH lightcurves; the data contract's derived-data rule applies. No student was trained on this smoke set for release.
