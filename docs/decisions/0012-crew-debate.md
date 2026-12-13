# 0012. The crew, the debate and the case files

Date: 2026-11-27. Spec: `.kiro/specs/s9-crew-and-debate/`. Status: **in progress.** Filled in at the end of Sprint 9.

## Registered thresholds

| Threshold | Value | Status | Meaning |
|---|---|---|---|
| `debate_max_rebuttals` | 1 per side | start | Plan 8.3 [start]: at most one rebuttal each, and only when the two validated arguments cite the same evidence. |
| `leavitt_unusual_min_triggers` | 3 surviving triggers | start | Leavitt asks the model for a shape note only for long-term, step and disappearance events, or for a star with at least this many surviving triggers. |

## First live run: NOOA, 50 candidates (2026-12-08, run by the owner)

`computers crew run --base nooa --n 50`. Model `anthropic/claude-haiku-5.5` via `anthropic`. 379 calls, 2.73 million tokens in and 0.31 million out, **$0.43**. The report is kept as `data/reports/crew-run-nooa.live-2026-12-08.json`.

- **34 of 50 got a verdict; 16 failed at Cannon and 3 more at Hoffleit's summary.** Every failure was the 80-word limit: Haiku writes long. Of 85 judge replies in the cache, 51 are over 80 words (median 82, longest 106); of 53 summaries, 22 are over (longest 113). The schema rejected them, NOOA's two retries did not shorten them enough, and the candidate failed.
- **Verdicts:** 30 inconclusive, 4 artifact (all `emulsion_colour`), no `real_event`. A rebuttal was written in 98% of debates.
- **The validator removed nothing.** Its report-only checks flagged 121 claims with an ungrounded number, 46 that name the wrong event kind and 25 with a forbidden word.
- **T CrB's 1946 eruption** was one of the failures, so it had no verdict.

## Fix: the code trims, the schema no longer rejects

The 80-word rule is kept for what is stored and shown, but is applied by the code (`schemas.trim_words`) after the reply instead of by rejecting it. The cut is at the last full sentence inside 80 words when that keeps at least half, otherwise at 80 words with an ellipsis, and the case file records `rationale_trimmed` or `summary_trimmed`. The JSON schema the model sees is unchanged (checked by hash), so the prompts and the cache keys are the same.

Replayed from the cache with no key: **50 of 50 get a verdict at no cost** (44 inconclusive, 6 artifact, still no `real_event`); 32 of the 34 earlier verdicts are the same. T CrB's 1946 eruption is now `inconclusive`. 35 summaries need a fresh call (their input now holds the trimmed rationale), which the next keyed run makes for about 3 cents.

## What it says so far (form, not accuracy)

Cannon almost never commits. 44 of 50 inconclusive, including a nova eruption seen on 26 plates of 3 series and 14 catalogued variables. That may be the right answer without images, or a judge that is too cautious to be useful. Sprint 10's benchmark measures it: its real cases score as correct only if Cannon says `real_event`.

## Second live round (2026-12-13, run by the owner)

| | NOOA | In-house fallback |
|---|---|---|
| Verdicts | 50 of 50 | 50 of 50 |
| Failures | 0 | 0 |
| Inconclusive / artifact | 44 / 6 | 45 / 5 |
| Rebuttal written | 98% | 100% |
| Rationale trimmed to 80 words | 35 | 18 |
| Cost | $0.03 (306 of 341 calls from the cache) | $0.42 (fresh) |

- **The two bases agree on 47 of 50 verdicts (94%), and on the cause for the same 47.** A fresh run costs the same on either ($0.43 on 8 Dec for NOOA, $0.42 today for the fallback). Neither base is better on this evidence, which settles the comparison promised in `0010`: NOOA stays, with the in-house base as the tested fallback.
- **T CrB's 1946 eruption is `inconclusive` on both.**
- **The validator removed nothing on either base.** The report-only checks flagged ungrounded numbers (121 and 166 claims), wrong event kinds (46 and 63) and forbidden words (25 and 12). These stay off; Sprint 10 did not test them.
- Fixtures: `tests/golden/llm/s9/` (3.8 MB) and `tests/golden/llm/s10/` (4.4 MB).

