# Requirements: S10 crew evaluation, the debate ablation and the packet-block ablation

**Intent.** Score the crew for the first time, on cases whose answer is known, and decide with numbers whether the debate stays. Plan 8.3: "If the full debate doesn't change verdicts for the better, it gets cut." Plan 10.5 asks two questions here: does the debate change verdicts (Maury, then Payne), and which packet blocks pay for their tokens.

**Source:** `plan.md` 8.3, 10.3 (L3 is scored "on injected events in lightcurve-only mode"), 10.4, 10.5 and S10 in section 13; `docs/decisions/0008`, `0010`, `0012`. Spec status: **going ahead under the standing instruction** (it follows the plan; cost estimate under $5).

## Scope

In:
- **L3 benchmark v0**, built from the dev split only, with three groups of labelled cases:
  1. **Injected** (label: real): constant stars of the Leavitt Set with a planted signal that L1 recovered under its registry settings. 10 per family (outburst, dip, step, linear, wave), drawn with a fixed seed.
  2. **Constant false triggers** (label: not real): every dev constant star that raises a surviving trigger when L1's series rule is relaxed to 1 (37 stars, one trigger each). L1 strict passes only 1 of them. These are the false alarms L1 would send if the series rule were weaker.
  3. **Known variables** (label: real): one candidate per VSX-matched star on the dev tiles (13 stars), with the VSX block and the `known_variable` check removed from the packet so the answer is not in it.
- **Three debate arms** on every case, on NOOA: **judge alone** (Cannon reads the evidence table), **judge and Skeptic** (Maury, the validator, Cannon), **full debate** (Sprint 9's order, without Hoffleit's summary).
- **A packet-block ablation**: the judge-alone arm with each of blocks 2, 3, 4 and 9 removed in turn.
- Metrics, paired bootstrap intervals, a decision record `0013`, and the plan and docs updated with the result.

Out:
- Hand-labelled artifacts and image evidence (Sprints 11 and 12). Plan 10.3(a) needs them.
- The test tile. It is frozen, and this benchmark is v0 on the dev split.
- Changing L1, L2, the prompts or the model. If a result points at a prompt change, it is written up, not done here.
- Calibration of Cannon's confidence (too few cases).

## Facts found while drafting this spec

- **Labelled cases exist without human labels.** 7,797 planted signals are recovered by L1 strict on the dev split (outburst 428, dip 1,891, step 1,033, linear 713, wave 3,732). 37 dev constants raise a false trigger under the relaxed series rule (41 outbursts, 2 dips). 29 candidate rows on 13 stars are VSX matches.
- **The negatives are easy in one way.** 35 of the 37 false triggers are single-series outbursts, and block 9 says so (`series_count` flagged). A crew that reads block 9 can catch them. The report must say that a high score on this group means little, and the block-9 ablation will show how much rests on it.
- **The packets carry no sign of injection.** An injected case's packet is built from the host star's own identity and the injected curve, exactly as L1 would have seen it.
- **Cost.** An agent call is about 6,000 tokens in and 700 out on the chosen model, about $0.001. 100 cases times (1 + 2 + about 5.5 + 4) calls is about 1,250 calls, about $1.25. With the Sprint 9 live run (about $0.70) the total is about $2, under your $5 line. The run has the registry cap of $2.

## Decisions (defaults, taken)

1. **Scoring.** A case is correct when the verdict is `real_event` for a real case, and anything else (`artifact` or `inconclusive`) for a not-real case. A failed debate counts as not `real_event`, and failures are reported. The headline number is the **balanced accuracy**: the mean of the recall on real cases and the specificity on not-real cases, because the groups differ in size.
2. **The debate stays only if it helps.** The full debate (or judge and Skeptic) is kept over the judge alone only if its paired difference in balanced accuracy has a 95% bootstrap interval above zero. Otherwise the simpler arm becomes the default, and the record says so. Ties go to the simpler arm (principle 8, and it costs less).
3. **A block pays for its tokens** if removing it lowers the judge-alone balanced accuracy with an interval below zero. A block that does not is reported with the tokens it costs, and is not removed in this sprint: removing context is a decision for when the image and Gaia blocks exist.
4. **One base.** NOOA, the primary. The two-base comparison is Sprint 9's.
5. **Cause accuracy** is reported for real cases judged `real_event`: an outburst should get `real_outburst`, a dip `real_dip`, and a step, linear or wave signal `real_longterm`.

## Acceptance criteria (EARS)

**R1. The case set**
1. THE builder SHALL use the dev split only and SHALL refuse the test tile.
2. THE builder SHALL draw the injected cases with a fixed seed, 10 per family, from planted signals that L1 recovers under its registry settings and that are not planned as expected-missed, and SHALL use the matching trigger of the family's own type when there is one.
3. THE builder SHALL take, for every dev constant with a surviving trigger under `trigger_min_series` 1, the trigger of highest amplitude, as a not-real case.
4. THE builder SHALL take one candidate per known-variable star (the highest L2 score) and SHALL remove the VSX entry and the `known_variable` check from its packet.
5. EVERY case SHALL have a packet v1 built the same way as for a real candidate, an id that does not reveal its group, a label, and its group. THE set SHALL be written once with its seed and the snapshot digest, and the same inputs SHALL give the same set.
6. NO packet SHALL contain the word "injected" or any field that tells the groups apart other than the evidence itself. A test SHALL check this.

**R2. The arms**
1. THE judge-alone arm SHALL give Cannon the evidence table and an explicit note that no arguments were made.
2. THE judge-and-Skeptic arm SHALL run Maury and the validator before Cannon, with no Payne and no rebuttal.
3. THE full arm SHALL run the Sprint 9 debate without Hoffleit's summary.
4. THE block ablation SHALL remove every evidence item of one block from the packet, SHALL record the removal in the packet's cuts, and SHALL run the judge-alone arm. Blocks 1 and 7 SHALL NOT be ablated (block 1 holds the event itself; block 7 is a "no match" line on every case once the known variables' VSX entries are removed).
5. EVERY arm SHALL go through the gateway, its cache and the run's cap, and SHALL record its calls, tokens and cost.

**R3. Metrics**
1. FOR every arm and every block ablation, THE report SHALL give the verdict counts per group, the recall on real cases, the specificity on not-real cases, the balanced accuracy, the share of `inconclusive`, the cause accuracy, the failures, and the calls, tokens and cost per case.
2. THE report SHALL give the paired difference in balanced accuracy, with a 95% bootstrap interval over cases, for full minus judge, Skeptic minus judge, full minus Skeptic, and each block ablation minus judge.
3. THE report SHALL state that the not-real group is mostly single-series outbursts that block 9 flags, that the real group is planted signals and catalogued variables, and that no hand-labelled artifact is in the set.

**R4. The decision**
1. THE decision on the debate SHALL follow decision 2 and SHALL be written to `docs/decisions/0013-crew-evaluation.md` with the numbers, and folded into `plan.md`.
2. WHEN the debate is cut, THE default arm of `computers crew run` SHALL become the winning arm, and the full debate SHALL stay available as an option.

**R5. Rules**
1. TESTS SHALL NOT call a live model. THE arms, the scoring and the case set SHALL be tested with a scripted model and synthetic cases.
2. THE responses of the live run SHALL be committed as fixtures if under 5 MB, and a second run from the cache SHALL give the same report at zero cost.
3. NO key SHALL appear in any file the run writes.
