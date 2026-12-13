# 0017. Cannon's judge prompt: two variants, with and without block 2

Date: 2026-12-13. Follows record `0013` (Sprint 10). Status: **rule fixed before the run; the live run is pending (owner's terminal).** Nothing is adopted yet: `crew run` still uses the base prompt and the full packet.

## Why

In Sprint 10 the judge alone scored balanced accuracy 0.595 with specificity 1.000 and recall 0.190. It called 81% of the 100 cases inconclusive. Its rationales in the response cache give two recurring reasons:

- "No artifact or real arguments were made." The base prompt tells Cannon to weigh the Skeptic's and the Advocate's claims, and the judge-alone arm has none.
- "The packet has no image or modern evidence to confirm a real change." Every packet lacks these, for real and false events alike.

Removing block 2 (the century summary) raised balanced accuracy by 0.079 (+0.024 to +0.143), and record `0013` kept the block because that sprint's rule removed no block. In the cache, Cannon reads the star's own decade medians as plate drift and calls planted long-term signals `calibration_seam`.

## The variants

Both change only Cannon's system text for the `judge` method. The task text, the arguments, the reply schema and every other agent are unchanged, so the base prompt's cache keys hold (checked: an offline replay of the Sprint 10 judge arms gives 0.595 and 0.675 at no cost).

- **v1, a rubric for each verdict** (`agents.ROLES["cannon_v1"]`). Cannon reads the evidence table, and the absence of Skeptic and Advocate claims is not evidence either way. real_event: the change is seen on several plates, its points agree, no flagged check accounts for most of the event's points, and the comparison stars on the event's plates (where there are any) do not shift with it. artifact: a named cause explains it (a flagged check covering most of the event's points, comparison stars that shift with it, or a series seam at the event's dates). inconclusive: the change rests on a single plate, or the two readings are about equally strong.
- **v2, v1 plus one passage** (`agents.ROLES["cannon_v2"]`): every packet lacks images, modern photometry and precedents for real and false events alike, so their absence is never by itself a reason for inconclusive, and inconclusive is not a safe default. v2 minus v1 measures that passage alone (a test checks that the two texts differ by exactly it).

On NOOA each variant is its own literal class (`NooaCannonV1`, `NooaCannonV2`), because NOOA reads method source. A test checks that their docstrings equal the specs.

## The two case sets

- **Selection set:** `data/gold/l3bench/v0/cases.json`, Sprint 10's 100 cases (50 planted, 37 constant, 13 known variables).
- **Confirmation set:** `data/gold/l3bench/v0-seed1/cases.json`, built with seed 1 and `--exclude` v0. Its 50 planted signals are all new (10 per family, on 46 host stars, 4 of them shared with v0). Its 37 constant and 13 known-variable cases are the same packets as v0's, because those groups are deterministic. The confirmation therefore tests whether a recall gain holds on new planted signals; it does not test specificity on new false triggers.

## The arms

On each set: `judge`, `judge-no-block-2`, `judge-v1`, `judge-v1-no-block-2`, `judge-v2`, `judge-v2-no-block-2`. The two base arms are cached from Sprint 10 on v0, and the 50 shared cases are cached from the v0 run when the confirmation set runs.

## The rule (fixed before the run, and coded as `l3bench.decide`)

1. **Winner:** among the four variant arms, the highest balanced accuracy on the selection set, counting only arms with specificity at least 0.97 there (at most 1 of the 37 not-real cases called real). Ties go to the arm that keeps block 2, then to v1.
2. **Prompt:** the winner's prompt is adopted if it beats the base prompt on the same packet (the winner minus `judge`, or minus `judge-no-block-2`) with a 95% paired bootstrap interval above zero on **both** sets, and its specificity on the confirmation set is at least 0.97.
3. **Block 2:** under the prompt in use after step 2, block 2 is removed if the arm without it beats the arm with it with an interval above zero on both sets, and its specificity is at least 0.97 on both.
4. The default of `crew run` becomes the resulting arm (`decide` names it), with a plan update. Otherwise nothing changes.

Each change is judged on its own paired difference, so a prompt is not adopted on the strength of the block removal, or the reverse.

## Limits, stated before the run

- The not-real group is mostly single-plate, single-series outbursts. Both variants say a single-plate change is not real_event, which is the plan's own evidence bar, but it means specificity on this set tests little beyond that rule. The base prompt already had specificity 1.000. A real test of false reals needs hand-labelled plate defects (the Sprint 11 gold labels).
- Four arms are compared on the selection set, so the best of them is optimistic there. The confirmation set is the guard against that.
- One model (`anthropic/claude-haiku-5.5`), one provider, temperature 0.

## Cost

Estimated about $0.32 for the selection set (400 new calls) and about $0.24 for the confirmation set (300 new calls), $0.56 in all, under the $2 cap per run. The CLI prints $0.60 per run because its estimate ignores the cache.

## Commands (owner's terminal)

```
export OPENROUTER_API_KEY='sk-or-...'
uv run --group crew computers crew key
uv run --group crew computers crew bench-run --yes --arms judge --blocks 2 --judge-variants v1,v2 --report l3bench-judge-v0
uv run --group crew computers crew bench-run --yes --arms judge --blocks 2 --judge-variants v1,v2 --cases data/gold/l3bench/v0-seed1/cases.json --report l3bench-judge-confirm
uv run --group crew computers crew bench-decide --report l3bench-judge-v0 --confirm-report l3bench-judge-confirm
```

## Result

Pending.
