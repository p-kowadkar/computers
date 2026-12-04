# Design: S10 crew evaluation

## Layout

```
src/computers/crew/
  l3bench.py     build the labelled case set (dev only), run the arms, score, report
  debate.py      `arm` and `summary` options; `drop_block`                       (changed)
data/gold/l3bench/v0/cases.json     the case set: id, group, label, family, packet (git-ignored; rebuilt from the snapshot)
data/reports/l3bench.json, .txt     the report
tests/golden/llm/s10/               the recorded responses (if under 5 MB)
docs/decisions/0013-crew-evaluation.md
```

`l3bench` lives in `crew/` because it calls the crew. It imports `bench` to load the dev split and its planted signals; `bench` itself never imports `crew`.

## The case set

- **Injected.** `trigger_bench.load_dev` gives the dev hosts, their contexts and the planned injections. For each family, in an order fixed by the seed, a signal is planted (`inject`), the host curve is prepared and detrended as L1 does (`recovery.host_input`), L1 runs with the registry parameters, and `recovery.matches` keeps the surviving triggers that overlap the signal and were not on the un-injected host. The first 10 recovered per family are kept. The trigger is the one of the family's own type if there is one.
- **Constant false triggers.** The same hosts, no signal, `trigger_min_series` 1. The surviving trigger of highest amplitude per host.
- **Known variables.** The dev candidate rows flagged `known_variable`, the highest L2 score per star, built as Fleming builds a packet, then with `vsx=None` and `l1_flags=[]`.

Every packet is v1 with block 4 from `fleming.ensemble_for` and an id `L3-<12 hex>` from a hash of the group, star and trigger. The candidate's L2 score is left empty for all cases, so it cannot tell the groups apart. The case order is the order of the ids, which mixes the groups.

## The arms

`run_debate(packet, agents, arm="full"|"skeptic"|"judge", summary=bool)`:

| Arm | Leavitt note | Maury | Payne | Rebuttal | Cannon sees | Summary |
|---|---|---|---|---|---|---|
| judge | no | no | no | no | evidence table; claims "(no arguments were made in this arm)" | no |
| skeptic | no | yes | no | no | table, Maury's validated claims; real claims "(none: no Advocate in this arm)" | no |
| full | as Sprint 9 | yes | yes | as Sprint 9 | as Sprint 9 | no |

`drop_block(packet, b)` returns a copy without the evidence of block `b`, its cut recorded. Evidence ids of the other items are unchanged, so claims and verdicts stay comparable.

Each case is judged with its own gateway sharing one budget, cache and log (as in Sprint 9), 4 at once.

## Scoring

For arm `a` and case `i`: `y_i` is 1 for a real case and 0 otherwise; `p_ai` is 1 when the verdict is `real_event`. Recall = mean of `p` on real cases; specificity = mean of `1 - p` on not-real cases; balanced accuracy = their mean. The paired bootstrap draws cases with replacement within each label (so both classes are always present) 2,000 times with a fixed seed and recomputes the difference of two arms on the same draw.

## Risks

- **About 100 cases gives wide intervals.** A difference of a few cases will not be shown. Decision 2 then keeps the simpler arm. That is the plan's rule, and it is stated as such in the record.
- **The negatives may be too easy** (block 9 flags them), and the positives are synthetic. A good score here does not say the crew catches real plate defects; Sprint 11's gold labels will.
- **Known variables may not look like events** (an eclipsing binary's dips on a few plates). If the crew calls them inconclusive, that is reported per group, not hidden in the average.
- **NOOA and the model may be inconsistent across arms** for reasons unrelated to the arm. Temperature 0 and the cache reduce this; the paired bootstrap accounts for case-level noise only.
