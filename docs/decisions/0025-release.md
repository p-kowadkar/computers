# 0025. Release: local replay passes, public release remains gated
Date: 2026-12-23. Spec: `.kiro/specs/s20-release/`. Status: **local release check and L3 replay pass; no public model, dataset or site release.**
## What is reproducible
`computers release prepare` copies the two 100-case sets, 900 cached responses for the 0017 arms, and the recorded metrics into `data/gold/release` (git-ignored). `computers release reproduce` then runs both benchmarks with no key and no network and compares every arm's recall, specificity, balanced accuracy, inconclusive share, cause accuracy, verdicts by group, failures, paired differences, case ids, and the final decision.
Result on this checkout:

| Set | judge | no block 2 | v1 | v1, no block 2 | v2 | v2, no block 2 |
|---|---|---|---|---|---|---|
| v0 | 0.595 | 0.675 | 0.740 | 0.836 | 0.840 | 0.851 |
| seed 1 | 0.563 | 0.643 | 0.733 | 0.828 | 0.769 | 0.859 |

The decision reproduces as `judge-v1-no-block-2`, and the replay spends $0.00. `computers release check` passes schema, thresholds and the benchmark set. `scripts/reproduce.sh` runs the optional-group install, the test suite, the checks, prepare and reproduce.
## The gap to a fresh public clone
The bundle is local because the data contract forbids publishing derived labelled packets before the DASCH terms question is answered. A fresh clone has the code and the committed DASCH excerpts, but not the case packets or the 0017 response cache. It must rebuild them from the manifests and a live run, then `release prepare`. So the one-command replay works on a prepared checkout; a public one-command release is not claimed.
## Cards and publication
- `docs/model-cards/verdict-student-v0.md` records the zero-shot candidate and the failed smoke adapter.
- `docs/data-cards/verdict-teacher-v1.md` records the 60-example, 47-accepted smoke dataset and its missing artifact class.
- The existing E1, ranker, anomaly and classifier A cards are unchanged. No student model, dataset or Hugging Face release is made.
- The Observatory builds locally (50 pages, 50 comparators) but is not deployed. The DASCH derived-data question and the host are the remaining gates.
## Unmet gates, stated plainly
Gold labels (S11) and classifier A's gate; the live teacher pass and 200 human checks (S13); a full student dataset and a usable trained student (S14/S15); the AWS jobs (S12 and S15, credentials expired); E3's 200 human-resolved cases (S17); public deployment (S18).
